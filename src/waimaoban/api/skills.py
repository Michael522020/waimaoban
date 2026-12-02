"""技能安装、启停与原文查看。"""

from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict

from waimaoban.api.deps import (
    CurrentUser,
    database_of,
    not_found,
    record_audit,
    settings_of,
    viewer_of,
)
from waimaoban.db import SkillRecord, get_skill, list_skills
from waimaoban.errors import AuthError, ConfigError
from waimaoban.skills import SkillService
from waimaoban.skills.loader import load_bundle

router = APIRouter()


class SkillInstallRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    source_dir: str | None = None
    expert_id: str | None = None


class SkillPatchRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    enabled: bool


def _service(request: Request) -> SkillService:
    service = getattr(request.app.state, "skills", None)
    if not isinstance(service, SkillService):
        raise ConfigError("技能服务尚未就绪")
    return service


@router.get("/skills")
async def list_installed(
    request: Request,
    user: CurrentUser,
) -> dict[str, object]:
    async with database_of(request).acquire() as connection:
        records = await list_skills(connection, viewer_of(user))
    items = []
    for record in records:
        items.append(await _public(record))
    return {"skills": items}


@router.post("/skills", response_model=None)
async def install_skill(
    request: Request,
    user: CurrentUser,
) -> dict[str, object]:
    source, expert_id, payload = await _install_input(request)
    record, bundle = await _service(request).install(
        owner_id=user.id,
        source_dir=source,
        zip_bytes=payload,
        expert_id=expert_id,
    )
    await record_audit(
        request,
        "skills.install",
        {"skill_id": record.id, "name": record.name},
        "已安装",
    )
    body = await _public(record)
    body["warnings"] = list(bundle.warnings)
    body["description"] = bundle.description
    return body


@router.patch("/skills/{skill_id}", response_model=None)
async def patch_skill(
    request: Request,
    skill_id: str,
    body: SkillPatchRequest,
    user: CurrentUser,
) -> dict[str, object] | JSONResponse:
    record = await _owned(request, skill_id, viewer_of(user))
    if record is None:
        return not_found("技能不存在")
    await _service(request).set_enabled(record, body.enabled)
    await record_audit(
        request,
        "skills.patch",
        {"skill_id": skill_id, "enabled": body.enabled},
        "已更新",
    )
    updated = SkillRecord(
        id=record.id,
        name=record.name,
        path=record.path,
        enabled=body.enabled,
        expert_scope=record.expert_scope,
        owner_id=record.owner_id,
        created_at=record.created_at,
    )
    return await _public(updated)


@router.delete("/skills/{skill_id}", response_model=None)
async def remove_skill(
    request: Request,
    skill_id: str,
    user: CurrentUser,
) -> dict[str, object] | JSONResponse:
    record = await _owned(request, skill_id, viewer_of(user))
    if record is None:
        return not_found("技能不存在")
    await _service(request).uninstall(record)
    await record_audit(request, "skills.delete", {"skill_id": skill_id}, "已卸载")
    return {"deleted": True}


@router.get("/skills/{skill_id}/skill.md", response_model=None)
async def read_skill_markdown(
    request: Request,
    skill_id: str,
    user: CurrentUser,
) -> Response:
    record = await _owned(request, skill_id, viewer_of(user))
    if record is None:
        raise AuthError("技能不存在", status_code=404)
    text = await _service(request).read_markdown(record)
    return Response(content=text, media_type="text/plain; charset=utf-8")


async def _install_input(request: Request) -> tuple[Path | None, str | None, bytes | None]:
    content_type = request.headers.get("content-type", "")
    if "application/json" in content_type:
        payload = SkillInstallRequest.model_validate(await request.json())
        source = _source_dir(payload.source_dir, settings_of(request).secrets_dir)
        expert_id = payload.expert_id.strip() if payload.expert_id else None
        return source, expert_id or None, None
    form = await request.form()
    upload = form.get("file")
    raw_dir = form.get("source_dir")
    raw_expert = form.get("expert_id")
    expert_id = raw_expert.strip() if isinstance(raw_expert, str) and raw_expert.strip() else None
    raw_source = raw_dir if isinstance(raw_dir, str) else None
    source = _source_dir(raw_source, settings_of(request).secrets_dir)
    if upload is not None and hasattr(upload, "read"):
        data = await upload.read()
        if not isinstance(data, bytes):
            raise ConfigError("技能压缩包无法读取")
        return None, expert_id, data
    if source is None:
        raise ConfigError("请指定技能目录或上传压缩包")
    return source, expert_id, None


def _source_dir(raw: str | None, secrets_dir: Path) -> Path | None:
    if raw is None or not raw.strip():
        return None
    path = Path(raw.strip()).expanduser()
    if not path.is_dir():
        raise ConfigError("技能目录不存在")
    resolved = path.resolve()
    secrets = secrets_dir.resolve()
    if resolved == secrets or resolved.is_relative_to(secrets):
        raise ConfigError("不能从密钥目录安装技能")
    return resolved


async def _owned(request: Request, skill_id: str, viewer_id: str | None) -> SkillRecord | None:
    async with database_of(request).acquire() as connection:
        return await get_skill(connection, skill_id, viewer_id)


async def _public(record: SkillRecord) -> dict[str, object]:
    description = ""
    line = ""
    try:
        bundle = await asyncio.to_thread(load_bundle, Path(record.path))
        description = bundle.description
        line = bundle.line
    except ConfigError:
        description = ""
    return {
        "id": record.id,
        "name": record.name,
        "description": description,
        "line": line,
        "enabled": record.enabled,
        "expert_scope": record.expert_scope,
        "created_at": record.created_at,
    }
