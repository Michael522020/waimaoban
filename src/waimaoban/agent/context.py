"""上下文组装。记忆、知识库、技能只通过下面的签名接入。"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from waimaoban.kb.texts import MISS_MESSAGE
from waimaoban.kuajing.guard import SYSTEM_GUARD
from waimaoban.llm import LLMMessage

WINDOW = 20


@dataclass(frozen=True)
class HistoryTurn:
    role: str
    content: str


@dataclass(frozen=True)
class MemorySnippet:
    content: str
    source: str = "长期记忆"


@dataclass(frozen=True)
class KBSnippet:
    doc: str
    chunk: int
    quote: str


class ContextSources(Protocol):
    async def search_memory(
        self,
        expert_id: str,
        query: str,
        top_k: int,
    ) -> list[MemorySnippet]:
        """检索长期记忆。未接入时返回空列表。"""
        ...

    async def search_kb(
        self,
        expert_id: str,
        query: str,
        top_k: int,
    ) -> list[KBSnippet]:
        """检索知识库。P7 前返回空列表。"""
        ...

    async def skill_section(self, expert_id: str) -> str:
        """技能注入段。P6 前返回空字符串。"""
        ...


class NullSources:
    """签名冻结后的空实现，测试和未接入阶段使用。"""

    async def search_memory(
        self,
        expert_id: str,
        query: str,
        top_k: int,
    ) -> list[MemorySnippet]:
        return []

    async def search_kb(
        self,
        expert_id: str,
        query: str,
        top_k: int,
    ) -> list[KBSnippet]:
        return []

    async def skill_section(self, expert_id: str) -> str:
        return ""


@dataclass(frozen=True)
class BuiltContext:
    messages: list[LLMMessage]
    kb_hits: list[KBSnippet]
    kb_ready: bool


class ContextAssembler:
    def __init__(self, sources: ContextSources) -> None:
        self._sources = sources

    async def build(
        self,
        expert_id: str,
        soul_md: str,
        history: Sequence[HistoryTurn],
        user_text: str,
        *,
        window: int = WINDOW,
    ) -> BuiltContext:
        memories = await self._sources.search_memory(expert_id, user_text, 5)
        kb_hits = await self._sources.search_kb(expert_id, user_text, 5)
        skills = await self._sources.skill_section(expert_id)
        ready = await _kb_ready(self._sources, expert_id)
        system_parts: list[str] = []
        if soul_md.strip():
            system_parts.append(soul_md.strip())
        if memories:
            lines = ["## 长期记忆"]
            lines.extend(f"- {item.content}" for item in memories)
            system_parts.append("\n".join(lines))
        section = _kb_section(kb_hits, ready)
        if section:
            system_parts.append(section)
        if skills.strip():
            system_parts.append(skills.strip())
        system_parts.append(SYSTEM_GUARD)

        messages: list[LLMMessage] = []
        if system_parts:
            messages.append(LLMMessage(role="system", content="\n\n".join(system_parts)))
        turns = list(history)
        if not turns or turns[-1].role != "user" or turns[-1].content != user_text:
            turns.append(HistoryTurn(role="user", content=user_text))
        for turn in turns[-window:]:
            messages.append(LLMMessage(role=turn.role, content=turn.content))
        return BuiltContext(messages=messages, kb_hits=list(kb_hits), kb_ready=ready)


async def _kb_ready(sources: ContextSources, expert_id: str) -> bool:
    checker = getattr(sources, "has_ready_kb", None)
    if checker is None:
        return False
    result = checker(expert_id)
    if not hasattr(result, "__await__"):
        return bool(result)
    return bool(await result)


def _kb_section(hits: list[KBSnippet], ready: bool) -> str:
    if hits:
        lines = [
            "## 知识库",
            "只能根据下面的命中内容回答资料问题。回复末尾必须写来源编号，例如来源[1]。不要编造未出现的事实。",
        ]
        for index, item in enumerate(hits, start=1):
            lines.append(f"[{index}] {item.doc} 第{item.chunk}段")
            lines.append(item.quote)
        return "\n".join(lines)
    if ready:
        return (
            "## 知识库\n"
            "这次没有命中。"
            f"若问题依赖知识库，必须只回答「{MISS_MESSAGE}」，不要编造文档里没有的事实。"
        )
    return ""

