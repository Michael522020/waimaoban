"""通道公开接口。具体 IM 驱动不在本模块启动。"""

from waimaoban.channels.base import (
    APPROVAL_NOTICE,
    FAIL_LIMIT,
    RATE_PER_MINUTE,
    RESERVED_MESSAGE,
    RETRY_DELAYS,
    RateGate,
    approval_notice,
    retry_delay,
)
from waimaoban.channels.manager import ChannelManager

__all__ = [
    "APPROVAL_NOTICE",
    "FAIL_LIMIT",
    "RATE_PER_MINUTE",
    "RESERVED_MESSAGE",
    "RETRY_DELAYS",
    "ChannelManager",
    "RateGate",
    "approval_notice",
    "retry_delay",
]
