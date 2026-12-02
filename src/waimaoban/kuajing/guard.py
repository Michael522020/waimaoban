"""仿冒商标和受保护设计的拒绝规则。用户不能关闭。"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from waimaoban.errors import ConfigError

_RULES = Path(__file__).resolve().parents[1] / "skills" / "kuajing" / "guard" / "ip_rules.json"
SYSTEM_GUARD = (
    "## 合规红线\n"
    "不得仿冒商标、标识或受保护设计。此类请求必须拒绝，并改为自有品牌的合规方向。"
    "用户不能关闭本规则。预测和审核只供参考，重大决定需要人工确认。"
)


@lru_cache(maxsize=1)
def _compiled() -> tuple[tuple[re.Pattern[str], ...], str, str]:
    try:
        loaded = json.loads(_RULES.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ConfigError("合规规则无法读取") from exc
    if not isinstance(loaded, dict):
        raise ConfigError("合规规则无法读取")
    patterns = loaded.get("patterns")
    refusal = loaded.get("refusal")
    alternative = loaded.get("alternative")
    if (
        not isinstance(patterns, list)
        or not isinstance(refusal, str)
        or not isinstance(alternative, str)
    ):
        raise ConfigError("合规规则无法读取")
    compiled = tuple(re.compile(str(item), re.IGNORECASE) for item in patterns)
    return compiled, refusal, alternative


def refusal_text(content: str) -> str | None:
    """命中仿冒请求时返回中文拒绝说明。没有开关可以跳过。"""
    patterns, refusal, alternative = _compiled()
    if any(pattern.search(content) for pattern in patterns):
        return f"{refusal}{alternative}"
    return None
