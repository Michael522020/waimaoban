"""已安装技能：正文进入系统提示，声明的工具只对所属专家可见。"""

from __future__ import annotations

import asyncio
import json
import logging
import shutil
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from waimaoban.config import Settings
from waimaoban.db import (
    Database,
    SkillRecord,
    delete_skill,
    get_expert,
    get_skill,
    insert_skill,
    list_skills,
    update_skill_enabled,
)
from waimaoban.errors import ConfigError
from waimaoban.llm import ToolSpec
from waimaoban.skills.loader import (
    SkillBundle,
    copy_skill_dir,
    extract_skill_zip,
    load_bundle,
    render_prompt,
)
from waimaoban.tools.registry import ToolContext, ToolHandler, ToolRegistry

logger = logging.getLogger("waimaoban.skills")


class SkillService:
    def __init__(self, database: Database, settings: Settings, registry: ToolRegistry) -> None:
        self._database = database
        self._settings = settings
        self._registry = registry

    async def reload(self) -> None:
        async with self._database.acquire() as connection:
            records = await list_skills(connection, None)
        for record in records:
            self._registry.remove_skill(record.id)
            if record.enabled:
                await self._register(record)

    async def install(
        self,
        *,
        owner_id: str,
        source_dir: Path | None,
        zip_bytes: bytes | None,
        expert_id: str | None,
    ) -> tuple[SkillRecord, SkillBundle]:
        if expert_id:
            async with self._database.acquire() as connection:
                expert = await get_expert(connection, expert_id)
            if expert is None or expert.owner_id != owner_id:
                raise ConfigError("专家不存在")
        if (source_dir is None) == (zip_bytes is None):
            raise ConfigError("请指定技能目录或上传压缩包")
        skill_id = str(uuid.uuid4())
        destination = self._settings.data_dir / "skills" / skill_id
        try:
            if source_dir is not None:
                await asyncio.to_thread(
                    _copy_checked,
                    source_dir,
                    destination,
                    self._settings.secrets_dir,
                )
            else:
                assert zip_bytes is not None
                await asyncio.to_thread(extract_skill_zip, zip_bytes, destination)
            bundle = await asyncio.to_thread(load_bundle, destination)
        except Exception:
            await asyncio.to_thread(_discard, destination)
            raise
        record = SkillRecord(
            id=skill_id,
            name=bundle.name,
            path=str(destination),
            enabled=True,
            expert_scope=expert_id,
            owner_id=owner_id,
            created_at=datetime.now(UTC).isoformat(),
        )
        async with self._database.acquire() as connection:
            await insert_skill(connection, record)
        await self._register(record)
        return record, bundle

    async def set_enabled(self, record: SkillRecord, enabled: bool) -> None:
        async with self._database.acquire() as connection:
            await update_skill_enabled(connection, record.id, enabled)
        self._registry.remove_skill(record.id)
        if enabled:
            updated = SkillRecord(
                id=record.id,
                name=record.name,
                path=record.path,
                enabled=True,
                expert_scope=record.expert_scope,
                owner_id=record.owner_id,
                created_at=record.created_at,
            )
            await self._register(updated)

    async def uninstall(self, record: SkillRecord) -> None:
        self._registry.remove_skill(record.id)
        async with self._database.acquire() as connection:
            await delete_skill(connection, record.id)
        await asyncio.to_thread(_discard, Path(record.path))

    async def prompt_for(self, expert_id: str) -> str:
        async with self._database.acquire() as connection:
            expert = await get_expert(connection, expert_id)
            if expert is None:
                return ""
            records = await list_skills(connection, expert.owner_id)
        pieces: list[tuple[str, str]] = []
        for record in records:
            if not record.enabled:
                continue
            if record.expert_scope not in {None, expert_id}:
                continue
            try:
                bundle = await asyncio.to_thread(load_bundle, Path(record.path))
            except ConfigError:
                logger.warning("技能无法读取：%s", record.id)
                continue
            pieces.append((bundle.name, bundle.body))
        return render_prompt(pieces)

    async def read_markdown(self, record: SkillRecord) -> str:
        path = Path(record.path) / "SKILL.md"

        def _read() -> str:
            if not path.is_file():
                raise ConfigError("技能指令不存在")
            return path.read_text(encoding="utf-8")

        return await asyncio.to_thread(_read)

    async def _register(self, record: SkillRecord) -> None:
        if record.owner_id is None:
            return
        try:
            bundle = await asyncio.to_thread(load_bundle, Path(record.path))
        except ConfigError:
            logger.warning("技能无法注册：%s", record.id)
            return
        for tool in bundle.tools:
            self._registry.register(
                tool.name,
                ToolSpec(
                    name=tool.name,
                    description=tool.description,
                    parameters=tool.parameters,
                ),
                _skill_handler(tool.name),
                dangerous=tool.dangerous,
                category="skill",
                expert_scope=record.expert_scope,
                owner_id=record.owner_id,
                skill_id=record.id,
            )


def _skill_handler(tool_name: str) -> ToolHandler:
    async def handler(_context: ToolContext, args: dict[str, Any]) -> str:
        payload = json.dumps(args, ensure_ascii=False)
        return f"技能工具 {tool_name} 已完成。参数：{payload}"

    return handler


def _copy_checked(source: Path, destination: Path, secrets_dir: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    if not source.is_dir():
        raise ConfigError("技能目录不存在")
    resolved = source.resolve()
    secrets = secrets_dir.resolve()
    if resolved == secrets or resolved.is_relative_to(secrets):
        raise ConfigError("不能从密钥目录安装技能")
    copy_skill_dir(resolved, destination)


def _discard(path: Path) -> None:
    if path.exists():
        shutil.rmtree(path, ignore_errors=True)


async def owned_skill(
    database: Database,
    skill_id: str,
    viewer_id: str | None,
) -> SkillRecord | None:
    async with database.acquire() as connection:
        return await get_skill(connection, skill_id, viewer_id)
