"""通道登记接口。不连接 Telegram 或微信。"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from waimaoban.api.deps import CurrentUser, not_found, record_audit, viewer_of
from waimaoban.channels import RESERVED_MESSAGE, ChannelManager
from waimaoban.db.channels import ChannelRecord
from waimaoban.errors import ConfigError

router = APIRouter()


class ChannelCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    type: str
    expert_id: str
    credential: str = ""


class ChannelPatch(BaseModel):
    model_config = ConfigDict(extra="ignore")

    enabled: bool


class ChannelTest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    text: str = ""


def _manager(request: Request) -> ChannelManager:
    manager = getattr(request.app.state, "channels", None)
    if not isinstance(manager, ChannelManager):
        raise ConfigError("通道服务尚未就绪")
    return manager


def _public(record: ChannelRecord) -> dict[str, object]:
    return {
        "id": record.id,
        "type": record.type,
        "expert_id": record.expert_id,
        "status": record.status,
        "last_error": record.last_error,
        "fail_count": record.fail_count,
        "has_credential": bool(record.credential_ref),
        "created_at": record.created_at,
        "updated_at": record.updated_at,
        "notice": RESERVED_MESSAGE,
    }


@router.get("/channels")
async def list_channels(request: Request, user: CurrentUser) -> dict[str, object]:
    records = await _manager(request).list_channels(viewer_of(user))
    return {"channels": [_public(item) for item in records], "notice": RESERVED_MESSAGE}


@router.post("/channels", response_model=None)
async def create_channel(
    request: Request,
    body: ChannelCreate,
    user: CurrentUser,
) -> dict[str, object] | JSONResponse:
    try:
        record = await _manager(request).create(
            user.id,
            body.expert_id.strip(),
            body.type.strip(),
            body.credential,
        )
    except ConfigError as exc:
        if exc.message == "专家不存在":
            return not_found(exc.message)
        raise
    await record_audit(
        request, "channels.create", {"channel_id": record.id, "type": record.type}, "已登记"
    )
    return _public(record)


@router.post("/channels/{channel_id}/test", response_model=None)
async def test_channel(
    request: Request,
    channel_id: str,
    body: ChannelTest,
    user: CurrentUser,
) -> dict[str, object] | JSONResponse:
    record = await _manager(request).visible(channel_id, viewer_of(user))
    if record is None:
        return not_found("通道不存在")
    result = await _manager(request).test(record, body.text)
    await record_audit(request, "channels.test", {"channel_id": channel_id}, str(result["message"]))
    return result


@router.patch("/channels/{channel_id}", response_model=None)
async def patch_channel(
    request: Request,
    channel_id: str,
    body: ChannelPatch,
    user: CurrentUser,
) -> dict[str, object] | JSONResponse:
    manager = _manager(request)
    record = await manager.visible(channel_id, viewer_of(user))
    if record is None:
        return not_found("通道不存在")
    updated = await manager.set_enabled(record, body.enabled)
    await record_audit(
        request,
        "channels.patch",
        {"channel_id": channel_id, "enabled": body.enabled},
        updated.status,
    )
    return _public(updated)


@router.delete("/channels/{channel_id}", response_model=None)
async def delete_channel_route(
    request: Request,
    channel_id: str,
    user: CurrentUser,
) -> dict[str, object] | JSONResponse:
    manager = _manager(request)
    record = await manager.visible(channel_id, viewer_of(user))
    if record is None:
        return not_found("通道不存在")
    await manager.remove(record)
    await record_audit(request, "channels.delete", {"channel_id": channel_id}, "已删除")
    return {"deleted": True}
