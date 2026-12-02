"""长期记忆工具。执行函数由注册表保存，回复循环经 ToolBus 调用。"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from waimaoban.errors import ConfigError
from waimaoban.llm import ToolSpec
from waimaoban.tools.registry import ToolContext, ToolHandler, ToolRegistry


def register_memory_tools(
    registry: ToolRegistry,
    factory: Callable[[str], Any],
) -> None:
    registry.register(
        "memory_write",
        ToolSpec(
            name="memory_write",
            description="把值得长期记住的信息写入当前专家的记忆",
            parameters={
                "type": "object",
                "properties": {
                    "content": {"type": "string", "description": "要记住的内容"},
                    "kind": {
                        "type": "string",
                        "enum": ["fact", "preference", "event"],
                        "description": "fact 事实，preference 偏好，event 事件",
                    },
                },
                "required": ["content", "kind"],
            },
        ),
        _write(factory),
        dangerous=False,
        category="memory",
    )
    registry.register(
        "memory_search",
        ToolSpec(
            name="memory_search",
            description="按内容检索当前专家的长期记忆",
            parameters={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "检索词"},
                    "top_k": {"type": "integer", "description": "最多返回条数，默认 5"},
                },
                "required": ["query"],
            },
        ),
        _search(factory),
        dangerous=False,
        category="memory",
    )


def _write(factory: Callable[[str], Any]) -> ToolHandler:
    async def handler(context: ToolContext, args: dict[str, Any]) -> str:
        content = args.get("content")
        kind = args.get("kind")
        if not isinstance(content, str) or not isinstance(kind, str):
            raise ConfigError("记忆参数无效")
        memory_id = await factory(context.expert_id).write(content, kind)
        return f"已写入记忆 {memory_id}"

    return handler


def _search(factory: Callable[[str], Any]) -> ToolHandler:
    async def handler(context: ToolContext, args: dict[str, Any]) -> str:
        query = args.get("query")
        if not isinstance(query, str) or not query.strip():
            raise ConfigError("记忆参数无效")
        top_k = args.get("top_k", 5)
        if not isinstance(top_k, int):
            top_k = 5
        hits = await factory(context.expert_id).search(query, top_k=top_k)
        if not hits:
            return "没有找到相关记忆"
        lines: list[str] = []
        for hit in hits:
            content = getattr(hit, "content", "")
            lines.append(f"- {content}")
        return "\n".join(lines)

    return handler
