"""可脚本化的假模型，测试时禁止访问真实云服务。"""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass

from waimaoban.llm.base import LLMMessage, LLMProvider, StreamEvent, ToolSpec


@dataclass(frozen=True)
class FakeCall:
    messages: tuple[LLMMessage, ...]
    tools: tuple[ToolSpec, ...]
    model: str
    max_tokens: int | None


class FakeProvider(LLMProvider):
    provider_name = "fake"

    def __init__(self, script: Sequence[StreamEvent]) -> None:
        self._script = list(script)
        self._queue: list[list[StreamEvent]] = []
        self.calls: list[FakeCall] = []

    def enqueue(self, scripts: Sequence[Sequence[StreamEvent]]) -> None:
        """按调用顺序回放多段脚本；最后一段会重复使用。"""
        self._queue = [list(item) for item in scripts]

    async def stream(
        self,
        messages: Sequence[LLMMessage],
        tools: Sequence[ToolSpec],
        model: str,
        *,
        max_tokens: int | None = None,
    ) -> AsyncIterator[StreamEvent]:
        self.calls.append(
            FakeCall(
                messages=tuple(messages),
                tools=tuple(tools),
                model=model,
                max_tokens=max_tokens,
            )
        )
        if self._queue:
            current = self._queue.pop(0) if len(self._queue) > 1 else self._queue[0]
        else:
            current = self._script
        for event in current:
            yield event
