"""把随包技能和贸易资料放到数据目录。没有模型时不建知识库。"""

from __future__ import annotations

import asyncio
import logging
import shutil
from pathlib import Path
from typing import TYPE_CHECKING

from waimaoban.config import Settings
from waimaoban.db import Database, get_admin_id, list_models
from waimaoban.errors import ConfigError
from waimaoban.kb.service import KnowledgeService
from waimaoban.skills.loader import ensure_skill_line, load_bundle

if TYPE_CHECKING:
    from waimaoban.skills.service import SkillService

logger = logging.getLogger(__name__)

_SKILLS = Path(__file__).resolve().parents[1] / "skills" / "trade"
_KUAJING = Path(__file__).resolve().parents[1] / "skills" / "kuajing"
_BUNDLED = (
    _SKILLS / "doc-check",
    _SKILLS / "fx",
    _SKILLS / "hs",
    _SKILLS / "incoterms",
    _KUAJING / "radar",
    _KUAJING / "follow",
    _KUAJING / "predict",
    _KUAJING / "script",
    _KUAJING / "comments",
    _KUAJING / "site",
)


def bundled_skill_dirs() -> list[Path]:
    return list(_BUNDLED)


def knowledge_files() -> list[Path]:
    folder = _SKILLS / "knowledge"
    return sorted(path for path in folder.glob("*.md") if path.is_file())


async def install_bundled(database: Database, settings: Settings, skills: SkillService) -> None:
    async with database.acquire() as connection:
        owner_id = await get_admin_id(connection)
        records = await connection.execute("SELECT name, path FROM skills")
        rows = await records.fetchall()
    if owner_id is None:
        return
    existing = {str(row["name"]): str(row["path"]) for row in rows}
    for directory in bundled_skill_dirs():
        bundle = load_bundle(directory)
        installed = existing.get(bundle.name)
        if installed is None:
            await skills.install(
                owner_id=owner_id,
                source_dir=directory,
                zip_bytes=None,
                expert_id=None,
            )
            existing[bundle.name] = ""
            continue
        if not bundle.line:
            continue
        try:
            await asyncio.to_thread(ensure_skill_line, Path(installed), bundle.line)
        except ConfigError:
            logger.warning("未能标出技能产品线：%s", bundle.name)


async def seed_knowledge(
    database: Database, settings: Settings, knowledge: KnowledgeService
) -> None:
    target = settings.data_dir / "knowledge" / "trade"
    target.mkdir(parents=True, exist_ok=True)
    for path in knowledge_files():
        destination = target / path.name
        if not destination.exists():
            await asyncio.to_thread(shutil.copyfile, path, destination)
    async with database.acquire() as connection:
        owner_id = await get_admin_id(connection)
        models = await list_models(connection)
        bases = await connection.execute(
            "SELECT id FROM knowledge_bases WHERE name = ?",
            ("贸易常识",),
        )
        existing = await bases.fetchone()
    if owner_id is None or not models or existing is not None:
        return
    base = await knowledge.create_base(
        owner_id=owner_id,
        name="贸易常识",
        shared=True,
        embedding_model_id=models[0].id,
        allow_share=True,
    )
    for path in knowledge_files():
        payload = path.read_bytes()
        await knowledge.accept_upload(
            base=base,
            owner_id=owner_id,
            filename=path.name,
            payload=payload,
        )
