"""在专家工作区执行命令。调用前必须先通过护栏，且危险命令要审批。"""

from __future__ import annotations

import asyncio
import os
from typing import Any

from waimaoban.errors import ToolDeniedError
from waimaoban.llm import ToolSpec
from waimaoban.tools.guard import ToolGuard
from waimaoban.tools.registry import ToolContext, ToolHandler, ToolRegistry

_COMMAND_TIMEOUT = 20
_OUTPUT_LIMIT = 2000
_SECRET_MARKS = ("SECRET", "TOKEN", "PASSWORD", "API_KEY", "ACCESS_KEY")


def register_shell_tool(registry: ToolRegistry, guard: ToolGuard) -> None:
    registry.register(
        "shell",
        ToolSpec(
            name="shell",
            description="在当前专家工作区执行一条命令。危险命令需要批准后才会运行",
            parameters={
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "要执行的命令"},
                },
                "required": ["command"],
            },
        ),
        _handler(guard),
        dangerous=True,
        category="shell",
    )


def _handler(guard: ToolGuard) -> ToolHandler:
    async def handler(context: ToolContext, args: dict[str, Any]) -> str:
        command = args.get("command")
        if not isinstance(command, str):
            raise ToolDeniedError("命令不能为空")
        guard.check(command)
        process = await asyncio.create_subprocess_shell(
            command,
            cwd=context.workspace,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=_safe_env(),
        )
        try:
            stdout, stderr = await asyncio.wait_for(process.communicate(), _COMMAND_TIMEOUT)
        except TimeoutError:
            process.kill()
            await process.communicate()
            raise ToolDeniedError("命令执行超时，已终止") from None
        text = stdout.decode("utf-8", errors="replace").strip()
        error = stderr.decode("utf-8", errors="replace").strip()
        if process.returncode not in {0, None}:
            detail = error or text or "无输出"
            return f"命令退出码 {process.returncode}\n{detail}"[:_OUTPUT_LIMIT]
        return (text or "命令已执行")[:_OUTPUT_LIMIT]

    return handler


def _safe_env() -> dict[str, str]:
    cleaned: dict[str, str] = {}
    for key, value in os.environ.items():
        upper = key.upper()
        if upper.startswith("WAIMAOBAN_"):
            continue
        if any(mark in upper for mark in _SECRET_MARKS):
            continue
        cleaned[key] = value
    return cleaned
