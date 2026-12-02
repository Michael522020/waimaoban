"""跨境包接口：雷达、跟款、预测、脚本、样片、评论和巡检。"""

from __future__ import annotations

import asyncio
import re
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from waimaoban.api.deps import CurrentUser, not_found, record_audit
from waimaoban.channels import ChannelManager
from waimaoban.cron import CronService
from waimaoban.errors import ConfigError
from waimaoban.kuajing.guard import refusal_text
from waimaoban.kuajing.pack import (
    breakdown,
    build_script,
    classify_comments,
    inspect_site,
    seo_drafts,
)
from waimaoban.kuajing.service import KuajingService

router = APIRouter()


class CardCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    keyword: str
    category: str = ""


class CsvImport(BaseModel):
    model_config = ConfigDict(extra="ignore")

    csv: str


class FollowRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    text: str
    price: float = 0
    reviews: list[str] = []


class PlanRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    expert_id: str
    keyword: str
    values: dict[str, float]


class ScriptRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    topic: str
    platform: str = "TikTok"
    expert_id: str = ""


class CommentRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    comments: list[str]


class SiteRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    url: str
    expert_id: str = ""


class DraftRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    keyword: str
    count: int = 3


def _service(request: Request) -> KuajingService:
    service = getattr(request.app.state, "kuajing", None)
    if not isinstance(service, KuajingService):
        raise ConfigError("跨境包尚未就绪")
    return service


@router.post("/kuajing/radar/cards")
async def create_card(request: Request, body: CardCreate, user: CurrentUser) -> dict[str, object]:
    return await _service(request).add_card(user.id, body.keyword, body.category)


@router.get("/kuajing/radar/cards")
async def list_cards(request: Request, user: CurrentUser) -> dict[str, object]:
    return {"cards": await _service(request).list_cards(user.id)}


@router.post("/kuajing/radar/cards/{card_id}/import", response_model=None)
async def import_card(
    request: Request,
    card_id: str,
    body: CsvImport,
    user: CurrentUser,
) -> dict[str, object] | JSONResponse:
    try:
        result = await _service(request).import_csv(user.id, card_id, body.csv)
    except ConfigError as exc:
        if exc.message == "跟踪卡不存在":
            return not_found(exc.message)
        raise
    alerts = result.get("alerts")
    if isinstance(alerts, list) and alerts:
        channels = getattr(request.app.state, "channels", None)
        if isinstance(channels, ChannelManager):
            await channels.notify(
                user.id,
                "跟踪波动",
                f"以下维度周环比超过 50%：{'、'.join(str(item) for item in alerts)}",
            )
    return result


@router.get("/kuajing/radar/cards/{card_id}/report", response_model=None)
async def card_report(
    request: Request,
    card_id: str,
    user: CurrentUser,
) -> dict[str, object] | JSONResponse:
    try:
        return await _service(request).report(user.id, card_id)
    except ConfigError as exc:
        if exc.message == "跟踪卡不存在":
            return not_found(exc.message)
        raise


@router.post("/kuajing/follow")
async def follow(request: Request, body: FollowRequest, user: CurrentUser) -> dict[str, object]:
    result = breakdown(body.text, price=body.price, reviews=body.reviews)
    await record_audit(request, "kuajing.follow", {"refused": bool(result["refused"])}, "已处理")
    _ = user
    return result


@router.post("/kuajing/plans", response_model=None)
async def create_plan(
    request: Request,
    body: PlanRequest,
    user: CurrentUser,
) -> dict[str, object] | JSONResponse:
    refused = refusal_text(body.keyword)
    if refused is not None:
        raise ConfigError(refused)
    folder = _workspace(request, body.expert_id) / "plans" / _safe_name(body.keyword)
    result = await asyncio.to_thread(
        _service(request).plan_files, folder, body.keyword, body.values
    )
    reminders = result.get("reminders")
    if result.get("created") and isinstance(reminders, list):
        cron = getattr(request.app.state, "cron", None)
        if isinstance(cron, CronService):
            for item in reminders:
                if not isinstance(item, dict):
                    continue
                await cron.create(
                    user.id,
                    body.expert_id,
                    str(item.get("expr") or ""),
                    str(item.get("prompt") or ""),
                    str(item.get("name") or ""),
                )
    await record_audit(request, "kuajing.plan", {"created": bool(result.get("created"))}, "已处理")
    return result


@router.post("/kuajing/scripts")
async def scripts(body: ScriptRequest, user: CurrentUser) -> dict[str, object]:
    _ = user
    return build_script(body.topic, body.platform)


@router.post("/kuajing/media", response_model=None)
async def media(
    request: Request, body: ScriptRequest, user: CurrentUser
) -> dict[str, object] | JSONResponse:
    script = build_script(body.topic, body.platform)
    if script.get("refused"):
        raise ConfigError(str(script.get("message") or "已拒绝"))
    try:
        stored = await _service(request).save_clip(user.id, body.expert_id, str(script))
    except ConfigError as exc:
        if "密钥" in exc.message:
            return JSONResponse(
                status_code=400, content={"code": "config_error", "message": exc.message}
            )
        raise
    await record_audit(
        request,
        "media.generate",
        {"sha256": stored["sha256"], "provider": stored["provider"], "units": stored["units"]},
        "已入库",
    )
    return stored


@router.get("/kuajing/usage")
async def usage(request: Request, user: CurrentUser) -> dict[str, object]:
    return await _service(request).usage(user.id)


@router.post("/kuajing/comments")
async def comments(body: CommentRequest, user: CurrentUser) -> dict[str, object]:
    _ = user
    return {"drafts": classify_comments(body.comments), "sent": False}


@router.post("/kuajing/drafts")
async def drafts(body: DraftRequest, user: CurrentUser) -> dict[str, object]:
    _ = user
    return {"drafts": seo_drafts(body.keyword, body.count), "status": "草稿"}


@router.post("/kuajing/inspect")
async def inspect(request: Request, body: SiteRequest, user: CurrentUser) -> dict[str, object]:
    service = _service(request)
    probe = getattr(service, "probe", None)

    async def _default(url: str) -> dict[str, object]:
        if probe is not None:
            loaded = await probe(url)
            if isinstance(loaded, dict):
                return loaded
        return {"reachable": False, "ssl_days": None, "broken": 0}

    result = await inspect_site(body.url, _default)
    alerts = result.get("alerts")
    if isinstance(alerts, list) and alerts:
        channels = getattr(request.app.state, "channels", None)
        if isinstance(channels, ChannelManager):
            await channels.notify(
                user.id,
                "站点巡检",
                f"{body.url}：" + "；".join(str(item) for item in alerts),
                level="error",
                expert_id=body.expert_id,
            )
    return result


def _safe_name(value: str) -> str:
    cleaned = re.sub(r"[^\w\u4e00-\u9fff-]+", "-", value, flags=re.UNICODE).strip("-")
    return (cleaned or "方案")[:40]


def _workspace(request: Request, expert_id: str) -> Path:
    settings = getattr(request.app.state, "settings", None)
    if settings is None:
        raise ConfigError("配置尚未就绪")
    root = Path(settings.agents_dir) / expert_id
    if not expert_id or not root.is_dir():
        raise ConfigError("专家不存在")
    return root
