"""从 cron_jobs 恢复调度。没有 IM 通道时，结果写入通知表供页面轮询。"""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Callable, Coroutine
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from waimaoban.agent import InboundMessage, Processor
from waimaoban.config import Settings
from waimaoban.cron.parse import SHANGHAI, ensure_expr, next_run_at, parse_natural
from waimaoban.db import (
    Database,
    ExpertRecord,
    SessionRecord,
    get_expert,
    insert_audit,
    insert_session,
)
from waimaoban.db.cron import (
    CronJobRecord,
    NotificationRecord,
    delete_cron_job,
    get_cron_job,
    insert_cron_job,
    insert_notification,
    list_cron_jobs,
    list_notifications,
    update_cron_job,
)
from waimaoban.errors import ConfigError, error_to_message
from waimaoban.llm import LLMRunner

logger = logging.getLogger("waimaoban.cron")

RUN_TIMEOUT_SECONDS = 300
Clock = Callable[[], datetime]


def _now() -> datetime:
    return datetime.now(SHANGHAI)


class CronService:
    def __init__(
        self,
        database: Database,
        settings: Settings,
        processor: Processor,
        runner: LLMRunner,
        clock: Clock | None = None,
    ) -> None:
        self._database = database
        self._settings = settings
        self._processor = processor
        self._runner = runner
        self._clock = clock or _now
        self._scheduler = AsyncIOScheduler(timezone=SHANGHAI)
        self._running: set[str] = set()
        self._tasks: set[asyncio.Task[None]] = set()
        self._gate = asyncio.Lock()
        self._closed = False

    async def startup(self) -> None:
        if not self._scheduler.running:
            self._scheduler.start()
        async with self._database.acquire() as connection:
            jobs = await list_cron_jobs(connection, None)
        for job in jobs:
            if not job.enabled:
                continue
            self._arm(job)
            await self._touch(job.id)

    async def shutdown(self) -> None:
        self._closed = True
        if self._scheduler.running:
            self._scheduler.shutdown(wait=False)
        tasks = list(self._tasks)
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    async def preview(self, owner_id: str, expert_id: str, natural: str) -> dict[str, str]:
        if not expert_id.strip():
            raise ConfigError("请选择专家")
        expert = await self._owned_expert(expert_id, owner_id)
        if expert.model_id is None:
            raise ConfigError("专家尚未绑定模型")
        return await parse_natural(self._runner, expert.model_id, natural)

    async def visible_job(self, job_id: str, owner_id: str | None) -> CronJobRecord:
        return await self._require(job_id, owner_id)

    async def list_jobs(self, owner_id: str | None) -> list[CronJobRecord]:
        async with self._database.acquire() as connection:
            return await list_cron_jobs(connection, owner_id)

    async def list_notes(self, user_id: str | None) -> list[NotificationRecord]:
        async with self._database.acquire() as connection:
            return await list_notifications(connection, user_id)

    async def create(
        self,
        owner_id: str,
        expert_id: str,
        expr: str,
        prompt: str,
        name: str,
    ) -> CronJobRecord:
        checked = ensure_expr(expr)
        body = prompt.strip()
        if not body:
            raise ConfigError("请填写到点后要做的事")
        expert = await self._owned_expert(expert_id, owner_id)
        record = CronJobRecord(
            id=str(uuid.uuid4()),
            expert_id=expert.id,
            name=(name.strip() or body[:20])[:40],
            expr=checked,
            prompt=body[:2000],
            enabled=True,
            next_run=next_run_at(checked, self._clock()),
            last_error="",
            owner_id=expert.owner_id,
            created_at=datetime.now(UTC).isoformat(),
        )
        async with self._database.acquire() as connection:
            await insert_cron_job(connection, record)
        self._arm(record)
        return record

    async def set_enabled(
        self,
        job_id: str,
        owner_id: str | None,
        enabled: bool,
    ) -> CronJobRecord:
        current = await self._require(job_id, owner_id)
        updated = replace(
            current,
            enabled=enabled,
            last_error="" if enabled else current.last_error,
        )
        if enabled:
            updated = replace(updated, next_run=next_run_at(updated.expr, self._clock()))
        async with self._database.acquire() as connection:
            await update_cron_job(connection, updated)
        if enabled:
            self._arm(updated)
        else:
            self._disarm(job_id)
        return updated

    async def remove(self, job_id: str, owner_id: str | None) -> None:
        await self._require(job_id, owner_id)
        self._disarm(job_id)
        async with self._database.acquire() as connection:
            await delete_cron_job(connection, job_id)

    def run_now(self, job_id: str) -> None:
        self._spawn(self._fire(job_id))

    async def _fire(self, job_id: str) -> None:
        async with self._gate:
            if self._closed:
                return
            busy = job_id in self._running
            if not busy:
                self._running.add(job_id)
        if busy:
            await self._skip(job_id)
            return
        try:
            await asyncio.wait_for(self._execute(job_id), RUN_TIMEOUT_SECONDS)
        except TimeoutError:
            await self._fail(job_id, "定时任务执行超过 5 分钟，已终止")
        except ConfigError as exc:
            await self._fail(job_id, exc.message)
        except Exception as exc:
            logger.warning("定时任务失败：%s %s", job_id, type(exc).__name__)
            await self._fail(job_id, error_to_message(exc))
        finally:
            self._running.discard(job_id)
            await self._touch(job_id)

    async def _execute(self, job_id: str) -> None:
        job = await self._load(job_id)
        if job is None or not job.enabled:
            return
        async with self._database.acquire() as connection:
            expert = await get_expert(connection, job.expert_id)
        if expert is None or expert.status == "deleted":
            raise ConfigError("专家不存在")
        if expert.status == "disabled":
            raise ConfigError("该专家已停用")
        if expert.model_id is None:
            raise ConfigError("专家尚未绑定模型")
        session_id = str(uuid.uuid4())
        session = SessionRecord(
            id=session_id,
            expert_id=expert.id,
            user_id=expert.owner_id,
            title=f"定时：{job.name or '任务'}"[:40],
            created_at=datetime.now(UTC).isoformat(),
        )
        async with self._database.acquire() as connection:
            await insert_session(connection, session)
        message = InboundMessage(
            source="cron",
            session_id=session_id,
            user_id=expert.owner_id,
            content=job.prompt,
        )
        try:
            await self._processor.open_run(message)
            parts: list[str] = []
            async for event in self._processor.stream(message):
                if event.event == "token" and isinstance(event.data, dict):
                    delta = event.data.get("delta")
                    if isinstance(delta, str):
                        parts.append(delta)
                elif event.event == "error" and isinstance(event.data, dict):
                    detail = event.data.get("message")
                    text = detail if isinstance(detail, str) and detail else "定时任务执行失败"
                    raise ConfigError(text)
            reply = "".join(parts).strip() or "定时任务已执行，没有生成文字回复"
        finally:
            self._processor.release(session_id)
        await self._clear_error(job_id)
        await self._notify(job, job.name or "定时任务", reply, "info")
        await self._audit(job.owner_id, job.id, reply)

    async def _skip(self, job_id: str) -> None:
        job = await self._load(job_id)
        if job is None:
            return
        text = "上一次还在执行，本次已跳过"
        await self._notify(job, "定时任务已跳过", text, "error")
        await self._audit(job.owner_id, job.id, text)

    async def _fail(self, job_id: str, message: str) -> None:
        job = await self._load(job_id)
        if job is None:
            return
        updated = replace(job, last_error=message)
        async with self._database.acquire() as connection:
            await update_cron_job(connection, updated)
        await self._notify(updated, "定时任务失败", message, "error")
        await self._audit(updated.owner_id, updated.id, message)

    async def _notify(self, job: CronJobRecord, title: str, body: str, level: str) -> None:
        record = NotificationRecord(
            id=str(uuid.uuid4()),
            user_id=job.owner_id,
            job_id=job.id,
            expert_id=job.expert_id,
            title=title[:40],
            body=body[:4000],
            level=level,
            created_at=datetime.now(UTC).isoformat(),
        )
        async with self._database.acquire() as connection:
            await insert_notification(connection, record)

    async def _audit(self, user_id: str, job_id: str, result: str) -> None:
        async with self._database.acquire() as connection:
            await insert_audit(
                connection,
                user_id=user_id or None,
                tool="cron",
                args={"job_id": job_id},
                result=result[:2000],
            )

    async def _touch(self, job_id: str) -> None:
        job = await self._load(job_id)
        if job is None or not job.enabled:
            return
        updated = replace(job, next_run=next_run_at(job.expr, self._clock()))
        async with self._database.acquire() as connection:
            await update_cron_job(connection, updated)

    async def _clear_error(self, job_id: str) -> None:
        job = await self._load(job_id)
        if job is None or not job.last_error:
            return
        async with self._database.acquire() as connection:
            await update_cron_job(connection, replace(job, last_error=""))

    async def _require(self, job_id: str, owner_id: str | None) -> CronJobRecord:
        job = await self._load(job_id)
        if job is None or (owner_id is not None and job.owner_id != owner_id):
            raise ConfigError("定时任务不存在")
        return job

    async def _load(self, job_id: str) -> CronJobRecord | None:
        async with self._database.acquire() as connection:
            return await get_cron_job(connection, job_id)

    async def _owned_expert(self, expert_id: str, owner_id: str) -> ExpertRecord:
        async with self._database.acquire() as connection:
            expert = await get_expert(connection, expert_id)
        if expert is None or expert.status == "deleted" or expert.owner_id != owner_id:
            raise ConfigError("专家不存在")
        if expert.model_id is None:
            raise ConfigError("专家尚未绑定模型")
        return expert

    def _arm(self, job: CronJobRecord) -> None:
        if self._closed:
            return
        self._scheduler.add_job(
            self._fire,
            trigger="cron",
            id=job.id,
            args=[job.id],
            replace_existing=True,
            max_instances=1,
            coalesce=True,
            misfire_grace_time=60,
            timezone=SHANGHAI,
            **_cron_kwargs(job.expr),
        )

    def _disarm(self, job_id: str) -> None:
        scheduled = self._scheduler.get_job(job_id)
        if scheduled is not None:
            scheduled.remove()

    def _spawn(self, coro: Coroutine[Any, Any, None]) -> None:
        task: asyncio.Task[None] = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)


def _cron_kwargs(expr: str) -> dict[str, str]:
    minute, hour, day, month, day_of_week = ensure_expr(expr).split(" ")
    return {
        "minute": minute,
        "hour": hour,
        "day": day,
        "month": month,
        "day_of_week": day_of_week,
    }
