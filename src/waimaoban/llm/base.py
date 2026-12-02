"""模型提供方接口与流式事件。"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from typing import Any

from waimaoban.errors import LLMError


class LLMAuthError(LLMError):
    """密钥无效，不可重试。"""

    def __init__(self, message: str, *, provider: str) -> None:
        super().__init__(message, provider=provider, retryable=False)


class LLMRateLimitError(LLMError):
    """触发限流，可以稍后重试。"""

    def __init__(self, message: str, *, provider: str) -> None:
        super().__init__(message, provider=provider, retryable=True)


class LLMProtocolError(LLMError):
    """响应无法按协议解析，或模型不支持所需能力。"""

    def __init__(self, message: str, *, provider: str) -> None:
        super().__init__(message, provider=provider, retryable=False)


@dataclass(frozen=True)
class LLMMessage:
    role: str
    content: str
    tool_call_id: str = ""
    name: str = ""
    tool_calls: tuple[ToolCall, ...] = ()


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]


@dataclass(frozen=True)
class ToolCall:
    name: str
    args: dict[str, Any]
    call_id: str


@dataclass(frozen=True)
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass(frozen=True)
class LLMResponse:
    text: str
    tool_calls: list[ToolCall]
    usage: Usage


@dataclass(frozen=True)
class StreamEvent:
    """流式事件：token / tool_calls / done。"""

    kind: str
    text: str = ""
    tool_calls: tuple[ToolCall, ...] = ()
    usage: Usage | None = None

    @staticmethod
    def token(text: str) -> StreamEvent:
        return StreamEvent(kind="token", text=text)

    @staticmethod
    def with_tool_calls(calls: Sequence[ToolCall]) -> StreamEvent:
        return StreamEvent(kind="tool_calls", tool_calls=tuple(calls))

    @staticmethod
    def done(usage: Usage) -> StreamEvent:
        return StreamEvent(kind="done", usage=usage)


class LLMProvider(ABC):
    """统一的模型调用接口。"""

    provider_name: str

    @abstractmethod
    async def stream(
        self,
        messages: Sequence[LLMMessage],
        tools: Sequence[ToolSpec],
        model: str,
        *,
        max_tokens: int | None = None,
    ) -> AsyncIterator[StreamEvent]:
        """产出 token、tool_calls 与结尾的 done。"""
        if False:
            yield StreamEvent.token("")
        raise NotImplementedError

    async def call(
        self,
        messages: Sequence[LLMMessage],
        tools: Sequence[ToolSpec],
        model: str,
        *,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        texts: list[str] = []
        tool_calls: list[ToolCall] = []
        usage = Usage()
        async for event in self.stream(messages, tools, model, max_tokens=max_tokens):
            if event.kind == "token":
                texts.append(event.text)
            elif event.kind == "tool_calls":
                tool_calls.extend(event.tool_calls)
            elif event.kind == "done" and event.usage is not None:
                usage = event.usage
        return LLMResponse(text="".join(texts), tool_calls=tool_calls, usage=usage)

    async def embed(self, texts: Sequence[str], model: str) -> list[list[float]]:
        """默认不支持向量化，由具体提供方实现。"""
        _ = (texts, model)
        raise LLMProtocolError("该模型不支持向量化", provider=self.provider_name)

    async def aclose(self) -> None:
        return None
