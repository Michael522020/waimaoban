"""对外 SSE 事件。名称与 docs/API.md 一致，不得改名。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from waimaoban.errors import (
    ApprovalTimeoutError,
    ConfigError,
    StorageError,
    ToolDeniedError,
    error_to_message,
)
from waimaoban.llm import LLMAuthError, LLMError, LLMProtocolError, LLMRateLimitError


@dataclass(frozen=True)
class StreamEvent:
    event: str
    data: dict[str, Any] | list[dict[str, Any]]


def error_event(exc: Exception) -> StreamEvent:
    return StreamEvent(event="error", data={"code": _code(exc), "message": error_to_message(exc)})


def _code(exc: Exception) -> str:
    if isinstance(exc, LLMAuthError):
        return "llm_auth"
    if isinstance(exc, LLMRateLimitError):
        return "llm_rate_limit"
    if isinstance(exc, LLMProtocolError):
        return "llm_protocol"
    if isinstance(exc, LLMError):
        return "llm_error"
    if isinstance(exc, ToolDeniedError):
        return "tool_denied"
    if isinstance(exc, ApprovalTimeoutError):
        return "approval_timeout"
    if isinstance(exc, StorageError):
        return "storage_error"
    if isinstance(exc, ConfigError):
        return "config_error"
    return "internal_error"
