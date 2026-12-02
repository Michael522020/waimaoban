"""工作区内的文件读写。路径一旦越界就拒绝。"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from waimaoban.errors import ToolDeniedError
from waimaoban.llm import ToolSpec
from waimaoban.tools.registry import ToolContext, ToolRegistry

_READ_LIMIT = 100_000
_WRITE_LIMIT = 100_000


def register_file_tools(registry: ToolRegistry) -> None:
    registry.register(
        "file_read",
        ToolSpec(
            name="file_read",
            description="读取当前专家工作区内的文本文件",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "相对工作区的路径"},
                },
                "required": ["path"],
            },
        ),
        read_file,
        dangerous=False,
        category="file",
    )
    registry.register(
        "file_write",
        ToolSpec(
            name="file_write",
            description="把文本写入当前专家工作区内的文件",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "相对工作区的路径"},
                    "content": {"type": "string", "description": "要写入的文本"},
                },
                "required": ["path", "content"],
            },
        ),
        write_file,
        dangerous=False,
        category="file",
    )


async def read_file(context: ToolContext, args: dict[str, Any]) -> str:
    target = resolve_workspace_file(context.workspace, args.get("path"))
    if not target.is_file():
        raise ToolDeniedError("文件不存在")
    text = await asyncio.to_thread(target.read_text, encoding="utf-8")
    if len(text) > _READ_LIMIT:
        return text[:_READ_LIMIT] + "\n（内容已截断）"
    return text


async def write_file(context: ToolContext, args: dict[str, Any]) -> str:
    content = args.get("content")
    if not isinstance(content, str):
        raise ToolDeniedError("写入内容无效")
    if len(content) > _WRITE_LIMIT:
        raise ToolDeniedError("写入内容过长")
    target = resolve_workspace_file(context.workspace, args.get("path"))

    def _write() -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    await asyncio.to_thread(_write)
    return f"已写入 {target.name}"


def resolve_workspace_file(workspace: Path, raw: object) -> Path:
    if not isinstance(raw, str) or not raw.strip():
        raise ToolDeniedError("路径不能为空")
    relative = Path(raw)
    if relative.is_absolute() or ".." in relative.parts:
        raise ToolDeniedError("路径不能超出专家工作区")
    root = workspace.resolve()
    target = (root / relative).resolve()
    if target != root and not target.is_relative_to(root):
        raise ToolDeniedError("路径不能超出专家工作区")
    if target == root:
        raise ToolDeniedError("路径不能超出专家工作区")
    return target
