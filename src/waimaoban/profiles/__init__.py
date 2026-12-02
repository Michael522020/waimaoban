"""工作台（行业包）注册与装配。"""

from waimaoban.profiles.models import (
    KUAJIING_PROFILE_ID,
    TRADE_PROFILE_ID,
    ProfileCapability,
    ProfileManifest,
    ProfileRegistry,
)
from waimaoban.profiles.registry import load_builtin_registry, load_registry

__all__ = [
    "KUAJIING_PROFILE_ID",
    "TRADE_PROFILE_ID",
    "ProfileCapability",
    "ProfileManifest",
    "ProfileRegistry",
    "load_builtin_registry",
    "load_registry",
]
