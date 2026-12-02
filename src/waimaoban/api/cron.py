"""定时任务的创建、确认、启停和立即执行。"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from waimaoban.api.deps import CurrentUser, not_found, record_audit, viewer_of
from waimaoban.cron import CronService
from waimaoban.db.cron import CronJobRecord, NotificationRecord
from waimaoban.errors import ConfigError

router = APIRouter()


class CronWriteRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    expert_id: str = ""
    expr: str = ""
    prompt: str = ""
    name: str = ""
    natural: str = ""
    enabled: bool | None = None


def _service(request: Request) -> CronService:
    service = getattr(request.app.state, "cron", None)
    if not isinstance(service, CronService):
        raise ConfigError("定时任务尚未就绪")
    return service


def _missing(exc: ConfigError) -> JSONResponse | None:
    if exc.message == "定时任务不存在":
        return not_found(exc.message)
    return None


@router.get("/cron")
async def list_cron(request: Request, user: CurrentUser) -> dict[str, object]:
    jobs = await _service(request).list_jobs(viewer_of(user))
    return {"jobs": [_job(item) for item in jobs]}


@router.post("/cron", response_model=None)
async def create_cron(
    request: Request,
    body: CronWriteRequest,
    user: CurrentUser,
) -> dict[str, object] | JSONResponse:
    service = _service(request)
    if body.natural.strip():
        try:
            parsed = await service.preview(user.id, body.expert_id.strip(), body.natural)
        except ConfigError as exc:
            if exc.message == "专家不存在":
                return not_found(exc.message)
            raise
        return {"confirmed": False, **parsed}
    try:
        record = await service.create(
            user.id,
            body.expert_id.strip(),
            body.expr,
            body.prompt,
            body.name,
        )
    except ConfigError as exc:
        if exc.message == "专家不存在":
            return not_found(exc.message)
        raise
    await record_audit(request, "cron.create", {"job_id": record.id}, "已创建")
    return _job(record)


@router.get("/notifications")
async def list_notes(request: Request, user: CurrentUser) -> dict[str, object]:
    notes = await _service(request).list_notes(viewer_of(user))
    return {"notifications": [_note(item) for item in notes]}


@router.patch("/cron/{job_id}", response_model=None)
async def update_cron(
    request: Request,
    job_id: str,
    body: CronWriteRequest,
    user: CurrentUser,
) -> dict[str, object] | JSONResponse:
    service = _service(request)
    if body.enabled is None:
        raise ConfigError("请指定是否启用")
    try:
        record = await service.set_enabled(job_id, viewer_of(user), body.enabled)
    except ConfigError as exc:
        missing = _missing(exc)
        if missing is not None:
            return missing
        raise
    await record_audit(request, "cron.update", {"job_id": job_id}, "已更新")
    return _job(record)


@router.delete("/cron/{job_id}", response_model=None)
async def delete_cron(
    request: Request,
    job_id: str,
    user: CurrentUser,
) -> dict[str, object] | JSONResponse:
    service = _service(request)
    try:
        await service.remove(job_id, viewer_of(user))
    except ConfigError as exc:
        missing = _missing(exc)
        if missing is not None:
            return missing
        raise
    await record_audit(request, "cron.delete", {"job_id": job_id}, "已删除")
    return {"deleted": True}


@router.post("/cron/{job_id}/run_now", response_model=None)
async def run_cron_now(
    request: Request,
    job_id: str,
    user: CurrentUser,
) -> dict[str, object] | JSONResponse:
    service = _service(request)
    try:
        job = await service.visible_job(job_id, viewer_of(user))
    except ConfigError as exc:
        missing = _missing(exc)
        if missing is not None:
            return missing
        raise
    if not job.enabled:
        raise ConfigError("该任务已停用")
    service.run_now(job_id)
    await record_audit(request, "cron.run_now", {"job_id": job_id}, "已开始执行")
    return {"started": True}


def _job(record: CronJobRecord) -> dict[str, object]:
    return {
        "id": record.id,
        "expert_id": record.expert_id,
        "name": record.name,
        "expr": record.expr,
        "prompt": record.prompt,
        "enabled": record.enabled,
        "next_run": record.next_run,
        "last_error": record.last_error,
        "created_at": record.created_at,
    }


def _note(record: NotificationRecord) -> dict[str, object]:
    return {
        "id": record.id,
        "job_id": record.job_id,
        "expert_id": record.expert_id,
        "title": record.title,
        "body": record.body,
        "level": record.level,
        "created_at": record.created_at,
    }
