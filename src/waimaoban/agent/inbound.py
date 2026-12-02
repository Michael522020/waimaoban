"""各入口归一化后的入站消息。"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class InboundMessage:
    source: str
    session_id: str
    user_id: str
    content: str
    channel_id: str | None = None
