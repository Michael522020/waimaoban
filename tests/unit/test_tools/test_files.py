"""文件工具不能走出专家工作区。"""

from __future__ import annotations

from pathlib import Path

import pytest

from waimaoban.errors import ToolDeniedError
from waimaoban.tools.builtin.files import read_file, resolve_workspace_file, write_file
from waimaoban.tools.registry import ToolContext


def _context(workspace: Path) -> ToolContext:
    return ToolContext(expert_id="expert", user_id="user", owner_id="user", workspace=workspace)


def test_path_escape_is_rejected(tmp_path: Path) -> None:
    workspace = tmp_path / "agent"
    workspace.mkdir()
    outside = tmp_path / "secret.txt"
    outside.write_text("密钥", encoding="utf-8")
    with pytest.raises(ToolDeniedError, match="路径不能超出专家工作区"):
        resolve_workspace_file(workspace, "../secret.txt")
    with pytest.raises(ToolDeniedError, match="路径不能超出专家工作区"):
        resolve_workspace_file(workspace, str(outside))


@pytest.mark.asyncio
async def test_write_and_read_stay_inside_workspace(tmp_path: Path) -> None:
    workspace = tmp_path / "agent"
    workspace.mkdir()
    context = _context(workspace)
    written = await write_file(context, {"path": "notes/a.txt", "content": "海运"})
    assert written.startswith("已写入")
    assert (workspace / "notes" / "a.txt").read_text(encoding="utf-8") == "海运"
    assert await read_file(context, {"path": "notes/a.txt"}) == "海运"
    with pytest.raises(ToolDeniedError, match="路径不能超出专家工作区"):
        await write_file(context, {"path": "../outside.txt", "content": "no"})
    assert not (tmp_path / "outside.txt").exists()
