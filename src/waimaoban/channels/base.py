"""通道接口。Telegram 与微信驱动留待后续接入，这里只定义状态机和限流。"""

from __future__ import annotations

from collections import deque
from typing import Protocol

from waimaoban.errors import ChannelError

RETRY_DELAYS = (1, 2, 4, 8, 16, 32, 60)
FAIL_LIMIT = 10
RATE_PER_MINUTE = 10
RESERVED_MESSAGE = "Telegram 与微信驱动尚未接入，接口已预留"
APPROVAL_NOTICE = "需要到控制台批准"
RATE_MESSAGE = "消息过于频繁，请稍后再试"

_IM_SOURCES = frozenset({"telegram", "wechat"})


class ChannelTransport(Protocol):
    async def connect(self) -> None:
        """建立连接。失败抛 ChannelError。"""

    async def send(self, text: str) -> None:
        """把回复发回原通道。"""

    async def aclose(self) -> None:
        """释放连接。"""


class ReservedTransport:
    """占位驱动。任何连接和发送都失败关闭，不访问外网。"""

    async def connect(self) -> None:
        raise ChannelError(RESERVED_MESSAGE)

    async def send(self, text: str) -> None:
        raise ChannelError(RESERVED_MESSAGE)

    async def aclose(self) -> None:
        return None


def retry_delay(fail_count: int) -> int:
    if fail_count <= 0:
        return RETRY_DELAYS[0]
    index = min(fail_count - 1, len(RETRY_DELAYS) - 1)
    return RETRY_DELAYS[index]


def approval_notice(source: str) -> str:
    """IM 里遇到审批时提示去控制台，网页和定时任务不重复这句话。"""
    if source in _IM_SOURCES:
        return APPROVAL_NOTICE
    return ""


class RateGate:
    """每个用户 60 秒内最多 10 条。"""

    def __init__(self, limit: int = RATE_PER_MINUTE, window: float = 60) -> None:
        self._limit = limit
        self._window = window
        self._hits: dict[str, deque[float]] = {}

    def allow(self, key: str, now: float) -> bool:
        bucket = self._hits.setdefault(key, deque())
        while bucket and now - bucket[0] >= self._window:
            bucket.popleft()
        if len(bucket) >= self._limit:
            return False
        bucket.append(now)
        return True
