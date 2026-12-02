"""专家、人设与长期记忆接口。"""

from __future__ import annotations

import asyncio
import shutil
import sqlite3
import uuid
from datetime import UTC, datetime
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict

from waimaoban.agent import Expert, compose_soul, persona_catalog, persona_name, resolve_persona
from waimaoban.api.deps import (
    CurrentUser,
    database_of,
    not_found,
    page_window,
    processor_of,
    record_audit,
    settings_of,
    viewer_of,
)
from waimaoban.db import (
    Database,
    ExpertRecord,
    MemoryRecord,
    UserRecord,
    get_expert,
    get_model,
    get_visible_expert,
    insert_expert,
    list_visible_experts,
    update_expert,
)
from waimaoban.errors import AuthError, ConfigError, StorageError

router = APIRouter()


class ExpertCreateRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str
    persona: str
    model_id: str
    soul_md: str | None = None
    mbti: str | None = None


class ExpertPatchRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str | None = None
    persona: str | None = None
    model_id: str | None = None
    soul_md: str | None = None
    mbti: str | None = None
    status: str | None = None


@router.get("/personas")
async def list_personas(
    request: Request,
    user: CurrentUser,
) -> dict[str, object]:
    _ = request, user
    return persona_catalog()


@router.get("/experts")
async def list_owned_experts(
    request: Request,
    user: CurrentUser,
) -> dict[str, object]:
    database = database_of(request)
    async with database.acquire() as connection:
        records = await list_visible_experts(connection, viewer_of(user))
    return {"experts": [_public_record(record, user.id) for record in records]}


@router.post("/experts", response_model=None)
async def create_expert(
    request: Request,
    body: ExpertCreateRequest,
    user: CurrentUser,
) -> dict[str, object] | JSONResponse:
    database = database_of(request)
    settings = settings_of(request)
    name = _clean_name(body.name)
    await _require_model(database, body.model_id)
    template = resolve_persona(body.persona)
    soul = await asyncio.to_thread(
        compose_soul,
        template.id,
        body.soul_md,
        body.mbti,
        with_mbti="mbti" in body.model_fields_set,
    )
    now = datetime.now(UTC).isoformat()
    expert_id = str(uuid.uuid4())
    record = ExpertRecord(
        id=expert_id,
        owner_id=user.id,
        name=name,
        soul_md=soul,
        persona=template.id,
        model_id=body.model_id,
        workspace_path=str(settings.agents_dir / expert_id),
        shared=False,
        status="active",
        created_at=now,
        updated_at=now,
    )
    expert = Expert.from_record(record)
    await asyncio.to_thread(expert.ensure_workspace, settings.agents_dir)
    try:
        async with database.acquire() as connection:
            await insert_expert(connection, record)
    except sqlite3.IntegrityError as exc:
        await asyncio.to_thread(_remove_tree, Path(record.workspace_path))
        raise StorageError("专家保存失败") from exc
    processor_of(request).upsert(expert)
    await record_audit(
        request,
        "experts.create",
        {"expert_id": expert.id, "name": expert.name},
        "成功",
    )
    return _public(expert, user.id)


@router.get("/experts/{expert_id}", response_model=None)
async def get_owned_expert(
    request: Request,
    expert_id: str,
    user: CurrentUser,
) -> dict[str, object] | JSONResponse:
    record = await _visible(database_of(request), user, expert_id)
    if record is None:
        return not_found("专家不存在")
    return _public_record(record, user.id)


@router.patch("/experts/{expert_id}", response_model=None)
async def patch_expert(
    request: Request,
    expert_id: str,
    body: ExpertPatchRequest,
    user: CurrentUser,
) -> dict[str, object] | JSONResponse:
    database = database_of(request)
    settings = settings_of(request)
    current = await _visible(database, user, expert_id)
    if current is None:
        return not_found("专家不存在")
    _ensure_edit(user, current)
    changed = body.model_fields_set.intersection(
        {"name", "persona", "model_id", "soul_md", "mbti", "status"}
    )
    if not changed:
        return _public_record(current, user.id)
    fields: dict[str, object] = {"updated_at": datetime.now(UTC).isoformat()}
    persona_id = current.persona
    if "persona" in changed:
        if body.persona is None or not body.persona.strip():
            raise ConfigError("人设模板不存在")
        persona_id = resolve_persona(body.persona).id
        fields["persona"] = persona_id
    if "name" in changed:
        if body.name is None:
            raise ConfigError("专家名称不能为空")
        fields["name"] = _clean_name(body.name)
    if "model_id" in changed:
        if not body.model_id:
            raise ConfigError("模型不存在")
        await _require_model(database, body.model_id)
        fields["model_id"] = body.model_id
    if "status" in changed:
        if body.status not in {"active", "disabled"}:
            raise ConfigError("专家状态无效")
        fields["status"] = body.status
    soul_changed = bool(changed.intersection({"persona", "soul_md", "mbti"}))
    if soul_changed:
        if "soul_md" in changed:
            soul_input: str | None = body.soul_md
        elif "persona" in changed:
            soul_input = None
        else:
            soul_input = current.soul_md
        fields["soul_md"] = await asyncio.to_thread(
            compose_soul,
            persona_id,
            soul_input,
            body.mbti if "mbti" in changed else None,
            with_mbti="mbti" in changed,
        )
    async with database.acquire() as connection:
        await update_expert(connection, expert_id, fields)
        updated = await get_expert(connection, expert_id)
    if updated is None:
        raise StorageError("专家保存失败")
    expert = Expert.from_record(updated)
    if soul_changed:
        await asyncio.to_thread(expert.save_soul, settings.agents_dir)
    processor_of(request).upsert(expert)
    await record_audit(request, "experts.update", {"expert_id": expert.id}, "成功")
    return _public(expert, user.id)


@router.delete("/experts/{expert_id}", response_model=None)
async def delete_expert(
    request: Request,
    expert_id: str,
    user: CurrentUser,
    confirm: bool = False,
) -> dict[str, object] | JSONResponse:
    if not confirm:
        raise ConfigError("删除专家需要确认")
    database = database_of(request)
    current = await _visible(database, user, expert_id)
    if current is None:
        return not_found("专家不存在")
    _ensure_edit(user, current)
    async with database.acquire() as connection:
        await update_expert(
            connection,
            expert_id,
            {"status": "deleted", "updated_at": datetime.now(UTC).isoformat()},
        )
    processor_of(request).drop(expert_id)
    await record_audit(request, "experts.delete", {"expert_id": expert_id}, "成功")
    return {"message": "专家已删除"}


@router.get("/experts/{expert_id}/memories", response_model=None)
async def list_expert_memories(
    request: Request,
    expert_id: str,
    user: CurrentUser,
    page: int = 1,
    page_size: int = 20,
) -> dict[str, object] | JSONResponse:
    if await _visible(database_of(request), user, expert_id) is None:
        return not_found("专家不存在")
    limit, offset = page_window(page, page_size, max_size=100)
    records, total = await processor_of(request).memory_service(expert_id).page(
        limit=limit,
        offset=offset,
        viewer_id=viewer_of(user),
    )
    return {
        "memories": [_public_memory(item) for item in records],
        "page": page,
        "page_size": page_size,
        "total": total,
    }


@router.get("/experts/{expert_id}/memories/export", response_model=None)
async def export_expert_memories(
    request: Request,
    expert_id: str,
    user: CurrentUser,
) -> Response | JSONResponse:
    if await _visible(database_of(request), user, expert_id) is None:
        return not_found("专家不存在")
    text = await processor_of(request).memory_service(expert_id).export_jsonl(
        viewer_id=viewer_of(user),
    )
    return Response(
        content=text,
        media_type="application/x-ndjson",
        headers={"Content-Disposition": 'attachment; filename="memory.jsonl"'},
    )


@router.delete("/experts/{expert_id}/memories/{memory_id}", response_model=None)
async def delete_expert_memory(
    request: Request,
    expert_id: str,
    memory_id: str,
    user: CurrentUser,
) -> dict[str, object] | JSONResponse:
    current = await _visible(database_of(request), user, expert_id)
    if current is None:
        return not_found("专家不存在")
    _ensure_edit(user, current)
    removed = await processor_of(request).memory_service(expert_id).delete(
        memory_id,
        viewer_id=None if user.role == "admin" else user.id,
    )
    if not removed:
        return not_found("记忆不存在")
    await record_audit(
        request,
        "memories.delete",
        {"expert_id": expert_id, "memory_id": memory_id},
        "成功",
    )
    return {"message": "记忆已删除"}


async def _visible(
    database: Database,
    user: UserRecord,
    expert_id: str,
) -> ExpertRecord | None:
    async with database.acquire() as connection:
        return await get_visible_expert(connection, expert_id, viewer_of(user))


def _ensure_edit(user: UserRecord, record: ExpertRecord) -> None:
    if user.role != "admin" and record.owner_id != user.id:
        raise AuthError("无权修改该专家", status_code=403)


async def _require_model(database: Database, model_id: str) -> None:
    async with database.acquire() as connection:
        record = await get_model(connection, model_id)
    if record is None:
        raise ConfigError("模型不存在")


def _clean_name(value: str) -> str:
    name = value.strip()
    if not name:
        raise ConfigError("专家名称不能为空")
    if len(name) > 64:
        raise ConfigError("专家名称不能超过 64 个字符")
    return name


def _public(expert: Expert, viewer_id: str) -> dict[str, object]:
    return {
        "id": expert.id,
        "name": expert.name,
        "persona": expert.persona,
        "persona_name": persona_name(expert.persona),
        "model_id": expert.model_id,
        "soul_md": expert.soul_md,
        "status": expert.status,
        "shared": expert.shared,
        "owner_id": expert.owner_id,
        "owned_by_me": expert.owner_id == viewer_id,
        "workspace_path": expert.workspace_path,
        "created_at": expert.created_at,
        "updated_at": expert.updated_at,
    }


def _public_record(record: ExpertRecord, viewer_id: str) -> dict[str, object]:
    return _public(Expert.from_record(record), viewer_id)


def _public_memory(record: MemoryRecord) -> dict[str, object]:
    return {
        "id": record.id,
        "content": record.content,
        "kind": record.kind,
        "created_at": record.created_at,
    }


def _remove_tree(path: Path) -> None:
    shutil.rmtree(path, ignore_errors=True)
