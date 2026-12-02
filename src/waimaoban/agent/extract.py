"""从一轮对话里抽取长期记忆。失败只记日志，不把错误返回给用户。"""

from __future__ import annotations

import json
import logging
from typing import Any

from waimaoban.llm import LLMMessage, LLMRunner
from waimaoban.memory import MemoryService

logger = logging.getLogger("waimaoban.agent")

_KINDS = frozenset({"fact", "preference", "event"})
_PROMPT = """你是记忆抽取器。根据下面这一轮对话，提取 0 到 3 条值得长期保存的信息。
只输出 JSON 数组，不要解释。每条格式：{{"content":"中文短句","kind":"fact"}}。
kind 只能是 fact、preference、event。
没有值得保存的信息时输出 []。
不要保存寒暄、一次性问答和任何密钥。

用户：{user}
助手：{assistant}
"""


async def extract_and_store(
    runner: LLMRunner,
    memory: MemoryService,
    model_id: str,
    user_text: str,
    assistant_text: str,
) -> None:
    if not assistant_text.strip():
        return
    prompt = _PROMPT.format(user=user_text, assistant=assistant_text)
    message = LLMMessage(role="user", content=prompt)
    for attempt in range(2):
        try:
            response = await runner.call(model_id, [message], [])
            items = parse_memory_items(response.text)
            for content, kind in items:
                await memory.write(content, kind)
            return
        except Exception as exc:
            if attempt == 0:
                logger.warning("记忆抽取失败，将静默重试一次：%s", type(exc).__name__)
            else:
                logger.error("记忆抽取已放弃：%s", type(exc).__name__)


def parse_memory_items(text: str) -> list[tuple[str, str]]:
    raw = _unwrap(text.strip())
    parsed = json.loads(raw)
    if not isinstance(parsed, list):
        raise ValueError("记忆抽取结果不是数组")
    items: list[tuple[str, str]] = []
    for entry in parsed:
        if len(items) >= 3:
            break
        item = _one(entry)
        if item is not None:
            items.append(item)
    return items


def _unwrap(text: str) -> str:
    if not text.startswith("```"):
        return text
    lines = text.splitlines()
    body = lines[1:] if len(lines) > 1 else []
    if body and body[-1].strip().startswith("```"):
        body = body[:-1]
    return "\n".join(body).strip()


def _one(entry: object) -> tuple[str, str] | None:
    if not isinstance(entry, dict):
        return None
    data: dict[str, Any] = entry
    content = data.get("content")
    kind = data.get("kind")
    if not isinstance(content, str) or not isinstance(kind, str):
        return None
    text = content.strip()[:500]
    if not text or kind not in _KINDS:
        return None
    return text, kind
