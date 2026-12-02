"""模型接入层公开接口。"""

from waimaoban.errors import LLMError
from waimaoban.llm.base import (
    LLMAuthError,
    LLMMessage,
    LLMProtocolError,
    LLMProvider,
    LLMRateLimitError,
    LLMResponse,
    StreamEvent,
    ToolCall,
    ToolSpec,
    Usage,
)
from waimaoban.llm.fake import FakeProvider
from waimaoban.llm.runner import LLMRunner

__all__ = [
    "FakeProvider",
    "LLMAuthError",
    "LLMError",
    "LLMMessage",
    "LLMProtocolError",
    "LLMProvider",
    "LLMRateLimitError",
    "LLMResponse",
    "LLMRunner",
    "StreamEvent",
    "ToolCall",
    "ToolSpec",
    "Usage",
]
