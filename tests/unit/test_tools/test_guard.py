"""护栏默认拒绝危险命令，配置坏掉时也不放行。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from waimaoban.errors import ToolDeniedError
from waimaoban.tools import ToolGuard


def test_default_rules_deny_destructive_commands(tmp_path: Path) -> None:
    guard = ToolGuard(tmp_path / "security" / "tool_guard" / "rules.json")
    guard.load()
    guard.check("echo ok")
    with pytest.raises(ToolDeniedError, match="该命令被安全规则拒绝"):
        guard.check("rm -rf /")
    with pytest.raises(ToolDeniedError, match="该命令被安全规则拒绝"):
        guard.check("del /s C:\\temp")
    with pytest.raises(ToolDeniedError, match="该命令被安全规则拒绝"):
        guard.check("shutdown /s")
    with pytest.raises(ToolDeniedError, match="命令不能为空"):
        guard.check("   ")


def test_broken_rules_deny_everything(tmp_path: Path) -> None:
    path = tmp_path / "rules.json"
    path.write_text("{", encoding="utf-8")
    guard = ToolGuard(path)
    guard.load()
    with pytest.raises(ToolDeniedError, match="工具护栏配置无效"):
        guard.check("echo ok")


def test_allow_list_rejects_unmatched_command(tmp_path: Path) -> None:
    path = tmp_path / "rules.json"
    path.write_text(
        json.dumps({"deny": [r"(?i)\brm\b"], "allow": [r"^echo\b"]}),
        encoding="utf-8",
    )
    guard = ToolGuard(path)
    guard.load()
    guard.check("echo hello")
    with pytest.raises(ToolDeniedError, match="该命令不在允许范围内"):
        guard.check("dir")
