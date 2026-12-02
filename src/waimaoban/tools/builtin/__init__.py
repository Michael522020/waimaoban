"""登记内置工具。"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from waimaoban.tools.builtin.files import register_file_tools
from waimaoban.tools.builtin.memory import register_memory_tools
from waimaoban.tools.builtin.shell import register_shell_tool
from waimaoban.tools.builtin.trade_tools import register_trade_tools
from waimaoban.tools.guard import ToolGuard
from waimaoban.tools.registry import ToolRegistry


def register_builtins(
    registry: ToolRegistry,
    memory_for: Callable[[str], Any],
    guard: ToolGuard,
) -> None:
    register_memory_tools(registry, memory_for)
    register_file_tools(registry)
    register_shell_tool(registry, guard)
    register_trade_tools(registry)
