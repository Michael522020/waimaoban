"""Shell 护栏。配置无效或命中拒绝规则时一律不执行。"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path

from waimaoban.errors import ToolDeniedError

logger = logging.getLogger("waimaoban.tools")

_DEFAULT_DENY = (
    r"(?i)(^|[;&|]\s*)rm\s+(-[a-zA-Z]*\s+)*-[a-zA-Z]*r[a-zA-Z]*f",
    r"(?i)\brm\s+-rf\b",
    r"(?i)(^|[;&|]\s*)del\s+/[sq]",
    r"(?i)\bformat\s+[a-z]:",
    r"(?i)\bmkfs(\.[a-z0-9]+)?\b",
    r"(?i)\b(shutdown|reboot|poweroff)\b",
    r"(?i)\bremove-item\b.*\b-recurse\b",
    r"(?i)([a-z]:\\windows|[a-z]:\\program files|/etc/|/usr/|/bin/|/sbin/|/boot/)",
    r"(?i)\.waimaoban[/\\]secrets",
)
_DEFAULT_ALLOW = (r"(?s).*",)


class ToolGuard:
    def __init__(self, path: Path) -> None:
        self._path = path
        self._deny: list[re.Pattern[str]] = []
        self._allow: list[re.Pattern[str]] = []
        self._broken = True
        self._loaded = False

    def load(self) -> None:
        """读规则文件。缺失时写入默认拒绝清单。失败则保持拒绝全部命令。"""
        self._broken = True
        self._deny = []
        self._allow = []
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            if not self._path.is_file():
                payload = {"deny": list(_DEFAULT_DENY), "allow": list(_DEFAULT_ALLOW)}
                text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
                self._path.write_text(text, encoding="utf-8")
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError("规则不是对象")
            self._deny = _compile(raw.get("deny"), "deny")
            self._allow = _compile(raw.get("allow"), "allow")
        except (OSError, UnicodeError, json.JSONDecodeError, ValueError, re.error):
            logger.warning("工具护栏配置无效，已拒绝全部命令")
            self._broken = True
            self._loaded = True
            return
        self._broken = False
        self._loaded = True

    def check(self, command: str) -> None:
        if not self._loaded:
            self.load()
        if self._broken:
            raise ToolDeniedError("工具护栏配置无效，已拒绝执行")
        text = command.strip()
        if not text:
            raise ToolDeniedError("命令不能为空")
        for pattern in self._deny:
            if pattern.search(text):
                raise ToolDeniedError("该命令被安全规则拒绝")
        if not any(pattern.search(text) for pattern in self._allow):
            raise ToolDeniedError("该命令不在允许范围内")


def _compile(value: object, label: str) -> list[re.Pattern[str]]:
    if not isinstance(value, list) or not value:
        raise ValueError(f"{label} 规则为空")
    compiled: list[re.Pattern[str]] = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise ValueError(f"{label} 规则无效")
        compiled.append(re.compile(item))
    return compiled
