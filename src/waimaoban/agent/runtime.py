"""单个专家的回复循环。工具调用经 ToolBus 执行，危险工具先审批。"""

from __future__ import annotations

import asyncio
import logging
import re
import uuid
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from waimaoban.agent.context import WINDOW, BuiltContext, ContextAssembler, HistoryTurn, KBSnippet
from waimaoban.agent.events import StreamEvent, error_event
from waimaoban.agent.expert import Expert
from waimaoban.agent.inbound import InboundMessage
from waimaoban.channels.base import approval_notice
from waimaoban.db import (
    Database,
    MessageRecord,
    insert_message,
    recent_dialogue,
    update_message,
)
from waimaoban.errors import error_to_message
from waimaoban.kb.texts import MISS_MESSAGE
from waimaoban.kuajing.guard import refusal_text
from waimaoban.llm import LLMMessage, LLMRunner, ToolCall, Usage
from waimaoban.tools import ToolBus, ToolContext

logger = logging.getLogger("waimaoban.agent")

ExtractHook = Callable[[str, str, str, str], None]
MAX_TOOL_ROUNDS = 8


class AgentRuntime:
    def __init__(
        self,
        expert: Expert,
        database: Database,
        runner: LLMRunner,
        assembler: ContextAssembler,
        on_extract: ExtractHook,
        bus: ToolBus,
        agents_dir: Path,
    ) -> None:
        self.expert = expert
        self._database = database
        self._runner = runner
        self._assembler = assembler
        self._on_extract = on_extract
        self._bus = bus
        self._agents_dir = agents_dir

    async def process(
        self,
        message: InboundMessage,
        stop: asyncio.Event,
    ) -> AsyncIterator[StreamEvent]:
        try:
            await self._insert_user(message)
        except Exception as exc:
            logger.warning("用户消息写入失败：%s", type(exc).__name__)
            yield error_event(exc)
            return

        assistant_id = str(uuid.uuid4())
        parts: list[str] = []
        tool_calls: list[dict[str, Any]] = []
        usage = Usage()
        usage_box = [usage]
        inserted = False
        try:
            await self._insert_assistant(message.session_id, assistant_id)
            inserted = True
            await self._status(assistant_id, "routing")
            await self._status(assistant_id, "context_building")
            history = await self._history(message.session_id)
            built = await self._assembler.build(
                self.expert.id,
                self.expert.soul_md,
                history,
                message.content,
                window=WINDOW,
            )
            refused = refusal_text(message.content)
            if refused is not None:
                parts.append(refused)
                yield StreamEvent(event="token", data={"delta": refused})
            else:
                async for event in self._generate(
                    message,
                    assistant_id,
                    built,
                    parts,
                    tool_calls,
                    stop,
                    usage_box,
                ):
                    yield event
            text = _with_citations("".join(parts), built.kb_hits, built.kb_ready)
            if text != "".join(parts):
                extra = text[len("".join(parts)) :]
                if extra:
                    parts.append(extra)
                    yield StreamEvent(event="token", data={"delta": extra})
            usage_payload = {
                "input_tokens": usage_box[0].input_tokens,
                "output_tokens": usage_box[0].output_tokens,
            }
            await self._save(
                assistant_id,
                content=text,
                status="done",
                tool_calls=tool_calls,
                usage=usage_payload,
                refs=_ref_payload(built.kb_hits),
            )
            if text.strip() and self.expert.model_id and refused is None:
                self._on_extract(
                    self.expert.id,
                    self.expert.model_id,
                    message.content,
                    text,
                )
            yield StreamEvent(
                event="done",
                data={"message_id": assistant_id, "usage": usage_payload},
            )
        except Exception as exc:
            logger.warning("回复失败：%s", type(exc).__name__, exc_info=exc)
            if inserted:
                failed_text = "".join(parts) or error_to_message(exc)
                await self._save(assistant_id, content=failed_text, status="failed")
            yield error_event(exc)

    async def _generate(
        self,
        message: InboundMessage,
        assistant_id: str,
        built: BuiltContext,
        parts: list[str],
        tool_calls: list[dict[str, Any]],
        stop: asyncio.Event,
        usage_box: list[Usage],
    ) -> AsyncIterator[StreamEvent]:
        await self._status(assistant_id, "llm_streaming")
        workspace = await asyncio.to_thread(self.expert.workspace_root, self._agents_dir)
        context = ToolContext(
            expert_id=self.expert.id,
            user_id=message.user_id,
            owner_id=self.expert.owner_id,
            workspace=workspace,
        )
        tools = self._bus.specs_for(self.expert.id, self.expert.owner_id)
        messages = list(built.messages)
        model_id = self.expert.model_id or ""
        usage = usage_box[0]
        if built.kb_hits:
            yield StreamEvent(event="refs", data=_ref_payload(built.kb_hits))
        for round_index in range(MAX_TOOL_ROUNDS):
            if stop.is_set():
                break
            round_parts: list[str] = []
            round_calls: list[ToolCall] = []
            async for event in self._runner.stream(model_id, messages, tools):
                if stop.is_set():
                    break
                if event.kind == "token":
                    round_parts.append(event.text)
                    parts.append(event.text)
                    yield StreamEvent(event="token", data={"delta": event.text})
                elif event.kind == "tool_calls":
                    round_calls.extend(event.tool_calls)
                elif event.kind == "done" and event.usage is not None:
                    usage = Usage(
                        usage.input_tokens + event.usage.input_tokens,
                        usage.output_tokens + event.usage.output_tokens,
                    )
                    usage_box[0] = usage
            if stop.is_set() or not round_calls:
                break
            if round_index == MAX_TOOL_ROUNDS - 1:
                notice = "工具调用次数已达上限，已停止继续调用。"
                parts.append(notice)
                yield StreamEvent(event="token", data={"delta": notice})
                break
            messages.append(
                LLMMessage(
                    role="assistant",
                    content="".join(round_parts),
                    tool_calls=tuple(round_calls),
                )
            )
            for call in round_calls:
                if stop.is_set():
                    break
                payload = {"name": call.name, "args": call.args, "call_id": call.call_id}
                tool_calls.append(payload)
                await self._save(
                    assistant_id,
                    content="".join(parts),
                    status="tool_pending",
                    tool_calls=tool_calls,
                )
                yield StreamEvent(event="tool_call", data=payload)
                step = await self._bus.begin(context, call)
                if step.pending is None:
                    result = step.text
                else:
                    approval = step.approval_event() or {}
                    yield StreamEvent(event="approval", data=approval)
                    notice = approval_notice(message.source)
                    if notice:
                        parts.append(notice)
                        yield StreamEvent(event="token", data={"delta": notice})
                    await self._status(assistant_id, "approval_wait")
                    result = await self._bus.complete(context, step.pending, stop)
                await self._status(assistant_id, "tool_done")
                messages.append(
                    LLMMessage(
                        role="tool",
                        content=result,
                        tool_call_id=call.call_id,
                        name=call.name,
                    )
                )

    async def _history(self, session_id: str) -> list[HistoryTurn]:
        async with self._database.acquire() as connection:
            rows = await recent_dialogue(connection, session_id, limit=WINDOW)
        return [HistoryTurn(role=row.role, content=row.content) for row in rows]

    async def _insert_user(self, message: InboundMessage) -> None:
        record = MessageRecord(
            id=str(uuid.uuid4()),
            session_id=message.session_id,
            role="user",
            content=message.content,
            tool_calls=[],
            refs=[],
            status="done",
            usage={},
            created_at=_stamp(),
        )
        async with self._database.acquire() as connection:
            await insert_message(connection, record)

    async def _insert_assistant(self, session_id: str, message_id: str) -> None:
        record = MessageRecord(
            id=message_id,
            session_id=session_id,
            role="assistant",
            content="",
            tool_calls=[],
            refs=[],
            status="received",
            usage={},
            created_at=_stamp(1),
        )
        async with self._database.acquire() as connection:
            await insert_message(connection, record)

    async def _status(self, message_id: str, status: str) -> None:
        async with self._database.acquire() as connection:
            await update_message(connection, message_id, status=status)

    async def _save(
        self,
        message_id: str,
        *,
        content: str,
        status: str,
        tool_calls: list[dict[str, Any]] | None = None,
        usage: dict[str, Any] | None = None,
        refs: list[dict[str, Any]] | None = None,
    ) -> None:
        async with self._database.acquire() as connection:
            await update_message(
                connection,
                message_id,
                content=content,
                status=status,
                tool_calls=tool_calls,
                usage=usage,
                refs=refs,
            )


def _stamp(offset_us: int = 0) -> str:
    moment = datetime.now(UTC) + timedelta(microseconds=offset_us)
    return moment.isoformat(timespec="microseconds")


def _ref_payload(hits: list[KBSnippet]) -> list[dict[str, Any]]:
    return [{"doc": item.doc, "chunk": item.chunk, "quote": item.quote} for item in hits]


_INVALID_CITATION = re.compile(r"来源\[(无|0|未知|none|n/a)\]", re.IGNORECASE)


def _with_citations(raw: str, hits: list[KBSnippet], ready: bool) -> str:
    # 清理模型自造的无效来源标注（如「来源[无]」），有真实命中时下面会补标准格式。
    raw = _INVALID_CITATION.sub("", raw).rstrip()
    if hits and "来源[" not in raw:
        lines = [
            f"来源[{index}] {item.doc} 第{item.chunk}段" for index, item in enumerate(hits, start=1)
        ]
        separator = "\n" if raw else ""
        return f"{raw}{separator}" + "\n".join(lines)
    if not hits and ready and MISS_MESSAGE not in raw:
        separator = "\n" if raw else ""
        return f"{raw}{separator}{MISS_MESSAGE}"
    return raw
