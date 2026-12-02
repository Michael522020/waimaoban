"""模型登记与连通性测试。查看对已登录用户开放，登记与测试仅管理员。"""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime
from typing import Any, cast

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from waimaoban.api.deps import AdminUser, CurrentUser, record_audit
from waimaoban.config import Settings, delete_secret, write_secret
from waimaoban.db import (
    Database,
    ModelRecord,
    count_model_references,
    delete_model,
    get_model,
    insert_model,
    list_models,
    update_model,
)
from waimaoban.errors import ConfigError

router = APIRouter()

_PROVIDERS = frozenset({"openai_compatible", "ollama"})
_OLLAMA_DEFAULT = "http://127.0.0.1:11434"


class ModelCreateRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    provider: str
    base_url: str = ""
    api_key: str = ""
    model_name: str = Field(min_length=1)


class ModelUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    provider: str
    base_url: str = ""
    api_key: str = ""
    model_name: str = Field(min_length=1)


@router.get("/models")
async def list_registered_models(
    request: Request,
    user: CurrentUser,
) -> dict[str, object]:
    _ = user
    database = _database(request)
    async with database.acquire() as connection:
        records = await list_models(connection)
    return {"models": [_public(record) for record in records]}


@router.post("/models")
async def register_model(
    request: Request,
    body: ModelCreateRequest,
    user: AdminUser,
) -> dict[str, object]:
    _ = user
    database = _database(request)
    settings = _settings(request)
    provider = body.provider.strip()
    model_name = body.model_name.strip()
    base_url = body.base_url.strip()
    api_key = body.api_key.strip()
    _validate(provider, model_name, base_url, api_key)
    if provider == "ollama" and not base_url:
        base_url = _OLLAMA_DEFAULT
    model_id = str(uuid.uuid4())
    secret_ref = ""
    if api_key:
        secret_ref = await asyncio.to_thread(
            write_secret,
            settings,
            f"models/{model_id}.key",
            api_key,
        )
    record = ModelRecord(
        id=model_id,
        provider=provider,
        base_url=base_url,
        api_key_ref=secret_ref,
        model_name=model_name,
        input_tokens=0,
        output_tokens=0,
        created_at=datetime.now(UTC).isoformat(),
    )
    try:
        async with database.acquire() as connection:
            await insert_model(connection, record)
    except Exception:
        if secret_ref:
            await asyncio.to_thread(delete_secret, settings, secret_ref)
        raise
    await record_audit(
        request,
        "models.create",
        {"model_id": record.id, "provider": record.provider, "api_key": body.api_key},
        "成功",
    )
    return _public(record)

@router.put("/models/{model_id}", response_model=None)
async def update_registered_model(
    request: Request,
    model_id: str,
    body: ModelUpdateRequest,
    user: AdminUser,
) -> dict[str, object] | JSONResponse:
    """更新模型登记信息。提供 api_key 时重写密钥文件，留空则保留原密钥。"""
    _ = user
    database = _database(request)
    settings = _settings(request)
    async with database.acquire() as connection:
        record = await get_model(connection, model_id)
    if record is None:
        return JSONResponse(
            status_code=404,
            content={"code": "not_found", "message": "模型不存在"},
        )
    provider = body.provider.strip()
    model_name = body.model_name.strip()
    base_url = body.base_url.strip()
    api_key = body.api_key.strip()
    try:
        _validate(provider, model_name, base_url, record.api_key_ref and "" or api_key)
        if provider == "ollama" and not base_url:
            base_url = _OLLAMA_DEFAULT
        secret_ref = record.api_key_ref
        if api_key:
            secret_ref = await asyncio.to_thread(
                write_secret,
                settings,
                f"models/{model_id}.key",
                api_key,
            )
        updated = ModelRecord(
            id=model_id,
            provider=provider,
            base_url=base_url,
            api_key_ref=secret_ref,
            model_name=model_name,
            input_tokens=record.input_tokens,
            output_tokens=record.output_tokens,
            created_at=record.created_at,
        )
        async with database.acquire() as connection:
            await update_model(connection, updated)
    except ConfigError as exc:
        return JSONResponse(
            status_code=422,
            content={"code": "config_error", "message": exc.message},
        )
    await record_audit(
        request,
        "models.update",
        {"model_id": model_id, "provider": provider, "api_key": bool(api_key)},
        "成功",
    )
    return _public(updated)


@router.delete("/models/{model_id}", response_model=None)
async def remove_registered_model(
    request: Request,
    model_id: str,
    user: AdminUser,
) -> dict[str, object] | JSONResponse:
    """删除模型登记。仍被专家或知识库引用时拒绝（fail-closed）。"""
    _ = user
    database = _database(request)
    settings = _settings(request)
    async with database.acquire() as connection:
        record = await get_model(connection, model_id)
        if record is None:
            return JSONResponse(
                status_code=404,
                content={"code": "not_found", "message": "模型不存在"},
            )
        references = await count_model_references(connection, model_id)
    used_by = [name for name, count in references.items() if count > 0]
    if used_by:
        labels = {"experts": "专家", "knowledge_bases": "知识库"}
        detail = "、".join(f"{labels[name]} {references[name]} 个" for name in used_by)
        return JSONResponse(
            status_code=409,
            content={
                "code": "model_in_use",
                "message": f"该模型仍被引用（{detail}），请先改绑后再删除",
                "details": references,
            },
        )
    async with database.acquire() as connection:
        await delete_model(connection, model_id)
    if record.api_key_ref:
        await asyncio.to_thread(delete_secret, settings, record.api_key_ref)
    await record_audit(
        request,
        "models.delete",
        {"model_id": model_id, "model_name": record.model_name},
        "成功",
    )
    return {"ok": True, "id": model_id}


@router.get("/models/usage")
async def model_usage(
    request: Request,
    user: CurrentUser,
) -> dict[str, object]:
    _ = user
    database = _database(request)
    async with database.acquire() as connection:
        records = await list_models(connection)
    items = [
        {
            "id": record.id,
            "model_name": record.model_name,
            "provider": record.provider,
            "input_tokens": record.input_tokens,
            "output_tokens": record.output_tokens,
            "total_tokens": record.input_tokens + record.output_tokens,
        }
        for record in records
    ]
    input_tokens = sum(record.input_tokens for record in records)
    output_tokens = sum(record.output_tokens for record in records)
    return {
        "models": items,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": input_tokens + output_tokens,
    }


@router.post("/models/{model_id}/test", response_model=None)
async def test_registered_model(
    request: Request,
    model_id: str,
    user: AdminUser,
) -> dict[str, object] | JSONResponse:
    _ = user
    database = _database(request)
    async with database.acquire() as connection:
        record = await get_model(connection, model_id)
    if record is None:
        return JSONResponse(
            status_code=404,
            content={"code": "not_found", "message": "模型不存在"},
        )
    tester = _tester(request)
    result = await tester.test_model(model_id)
    await record_audit(request, "models.test", {"model_id": model_id}, "成功")
    return cast(dict[str, object], result)


def _validate(provider: str, model_name: str, base_url: str, api_key: str) -> None:
    if provider not in _PROVIDERS:
        raise ConfigError("模型提供方无效，仅支持 openai_compatible 或 ollama")
    if not model_name:
        raise ConfigError("模型名称不能为空")
    if provider == "openai_compatible" and not base_url:
        raise ConfigError("请填写模型服务地址")
    if provider == "openai_compatible" and not api_key:
        raise ConfigError("请填写模型 API 密钥")


def _public(record: ModelRecord) -> dict[str, object]:
    return {
        "id": record.id,
        "provider": record.provider,
        "base_url": record.base_url,
        "model_name": record.model_name,
        "has_api_key": bool(record.api_key_ref),
        "input_tokens": record.input_tokens,
        "output_tokens": record.output_tokens,
        "created_at": record.created_at,
    }


def _database(request: Request) -> Database:
    database = getattr(request.app.state, "db", None)
    if not isinstance(database, Database):
        raise ConfigError("数据库尚未就绪")
    return database


def _settings(request: Request) -> Settings:
    settings = getattr(request.app.state, "settings", None)
    if not isinstance(settings, Settings):
        raise ConfigError("配置尚未就绪")
    return settings


def _tester(request: Request) -> Any:
    tester = getattr(request.app.state, "llm_runner", None)
    test_model = getattr(tester, "test_model", None)
    if not callable(test_model):
        raise ConfigError("模型服务尚未就绪")
    return tester
