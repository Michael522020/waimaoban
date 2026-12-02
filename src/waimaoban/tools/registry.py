"""工具注册表。内置工具与技能工具按专家范围隔离。"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from waimaoban.errors import ConfigError
from waimaoban.llm import ToolSpec

ToolHandler = Callable[["ToolContext", dict[str, Any]], Awaitable[str]]


@dataclass(frozen=True)
class ToolContext:
    expert_id: str
    user_id: str | None
    owner_id: str | None
    workspace: Path


@dataclass(frozen=True)
class RegisteredTool:
    spec: ToolSpec
    handler: ToolHandler
    dangerous: bool
    category: str
    expert_scope: str | None = None
    owner_id: str | None = None
    skill_id: str = ""


class ToolRegistry:
    def __init__(self) -> None:
        self._items: list[RegisteredTool] = []

    def register(
        self,
        name: str,
        spec: ToolSpec,
        handler: ToolHandler,
        *,
        dangerous: bool = False,
        category: str = "general",
        expert_scope: str | None = None,
        owner_id: str | None = None,
        skill_id: str = "",
    ) -> None:
        if spec.name != name:
            raise ConfigError("工具名称不一致")
        self._items = [
            item
            for item in self._items
            if not (
                item.spec.name == name
                and item.skill_id == skill_id
                and item.expert_scope == expert_scope
                and item.owner_id == owner_id
            )
        ]
        self._items.append(
            RegisteredTool(
                spec=spec,
                handler=handler,
                dangerous=dangerous,
                category=category,
                expert_scope=expert_scope,
                owner_id=owner_id,
                skill_id=skill_id,
            )
        )

    def remove_skill(self, skill_id: str) -> None:
        self._items = [item for item in self._items if item.skill_id != skill_id]

    def names(self) -> list[str]:
        return sorted({item.spec.name for item in self._items})

    def spec(self, name: str) -> ToolSpec | None:
        for item in self._items:
            if item.spec.name == name and item.skill_id == "":
                return item.spec
        return None

    def specs_for(self, expert_id: str, owner_id: str | None) -> list[ToolSpec]:
        chosen = self._choose(expert_id, owner_id)
        return [chosen[name].spec for name in sorted(chosen)]

    def resolve(
        self,
        name: str,
        expert_id: str,
        owner_id: str | None,
    ) -> RegisteredTool | None:
        chosen = self._choose(expert_id, owner_id)
        return chosen.get(name)

    async def execute(self, name: str, expert_id: str, args: dict[str, Any]) -> str:
        """供记忆等不依赖工作区的工具直接调用。文件与 shell 走 ToolBus。"""
        tool = self.resolve(name, expert_id, None)
        if tool is None or tool.skill_id:
            raise ConfigError("工具不存在")
        context = ToolContext(
            expert_id=expert_id,
            user_id=None,
            owner_id=None,
            workspace=Path("."),
        )
        return await tool.handler(context, args)

    def _choose(self, expert_id: str, owner_id: str | None) -> dict[str, RegisteredTool]:
        chosen: dict[str, RegisteredTool] = {}
        for item in self._items:
            if not _visible(item, expert_id, owner_id):
                continue
            current = chosen.get(item.spec.name)
            if current is None or _more_specific(item, current):
                chosen[item.spec.name] = item
        return chosen


def _visible(item: RegisteredTool, expert_id: str, owner_id: str | None) -> bool:
    if item.owner_id is not None and item.owner_id != owner_id:
        return False
    return item.expert_scope is None or item.expert_scope == expert_id


def _more_specific(item: RegisteredTool, current: RegisteredTool) -> bool:
    return item.expert_scope is not None and current.expert_scope is None
