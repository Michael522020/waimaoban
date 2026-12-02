"""定时任务与网页通知。"""

from __future__ import annotations

from dataclasses import dataclass

import aiosqlite


@dataclass(frozen=True)
class CronJobRecord:
    id: str
    expert_id: str
    name: str
    expr: str
    prompt: str
    enabled: bool
    next_run: str
    last_error: str
    owner_id: str
    created_at: str


@dataclass(frozen=True)
class NotificationRecord:
    id: str
    user_id: str
    job_id: str
    expert_id: str
    title: str
    body: str
    level: str
    created_at: str


def _job(row: aiosqlite.Row) -> CronJobRecord:
    return CronJobRecord(
        id=str(row["id"]),
        expert_id=str(row["expert_id"]),
        name=str(row["name"]),
        expr=str(row["expr"]),
        prompt=str(row["prompt"]),
        enabled=bool(row["enabled"]),
        next_run=str(row["next_run"] or ""),
        last_error=str(row["last_error"] or ""),
        owner_id=str(row["owner_id"] or ""),
        created_at=str(row["created_at"]),
    )


def _note(row: aiosqlite.Row) -> NotificationRecord:
    return NotificationRecord(
        id=str(row["id"]),
        user_id=str(row["user_id"]),
        job_id=str(row["job_id"] or ""),
        expert_id=str(row["expert_id"] or ""),
        title=str(row["title"]),
        body=str(row["body"]),
        level=str(row["level"]),
        created_at=str(row["created_at"]),
    )


async def insert_cron_job(connection: aiosqlite.Connection, record: CronJobRecord) -> None:
    await connection.execute(
        """
        INSERT INTO cron_jobs (
            id, expert_id, expr, prompt, enabled, next_run, created_at, name, owner_id, last_error
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            record.id,
            record.expert_id,
            record.expr,
            record.prompt,
            1 if record.enabled else 0,
            record.next_run or None,
            record.created_at,
            record.name,
            record.owner_id,
            record.last_error,
        ),
    )
    await connection.commit()


async def list_cron_jobs(
    connection: aiosqlite.Connection,
    owner_id: str | None,
) -> list[CronJobRecord]:
    if owner_id is None:
        cursor = await connection.execute(
            "SELECT * FROM cron_jobs ORDER BY created_at, id",
        )
    else:
        cursor = await connection.execute(
            """
            SELECT * FROM cron_jobs
            WHERE owner_id = ?
            ORDER BY created_at, id
            """,
            (owner_id,),
        )
    rows = await cursor.fetchall()
    return [_job(row) for row in rows]


async def get_cron_job(connection: aiosqlite.Connection, job_id: str) -> CronJobRecord | None:
    cursor = await connection.execute("SELECT * FROM cron_jobs WHERE id = ?", (job_id,))
    row = await cursor.fetchone()
    if row is None:
        return None
    return _job(row)


async def update_cron_job(connection: aiosqlite.Connection, record: CronJobRecord) -> None:
    await connection.execute(
        """
        UPDATE cron_jobs
        SET name = ?, expr = ?, prompt = ?, enabled = ?, next_run = ?, last_error = ?, owner_id = ?
        WHERE id = ?
        """,
        (
            record.name,
            record.expr,
            record.prompt,
            1 if record.enabled else 0,
            record.next_run or None,
            record.last_error,
            record.owner_id,
            record.id,
        ),
    )
    await connection.commit()


async def delete_cron_job(connection: aiosqlite.Connection, job_id: str) -> None:
    await connection.execute("DELETE FROM cron_jobs WHERE id = ?", (job_id,))
    await connection.commit()


async def insert_notification(
    connection: aiosqlite.Connection,
    record: NotificationRecord,
) -> None:
    await connection.execute(
        """
        INSERT INTO notifications (
            id, user_id, job_id, expert_id, title, body, level, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            record.id,
            record.user_id,
            record.job_id,
            record.expert_id,
            record.title,
            record.body,
            record.level,
            record.created_at,
        ),
    )
    await connection.commit()


async def list_notifications(
    connection: aiosqlite.Connection,
    user_id: str | None,
    *,
    limit: int = 50,
) -> list[NotificationRecord]:
    if user_id is None:
        cursor = await connection.execute(
            """
            SELECT * FROM notifications
            ORDER BY created_at DESC, id DESC
            LIMIT ?
            """,
            (limit,),
        )
    else:
        cursor = await connection.execute(
            """
            SELECT * FROM notifications
            WHERE user_id = ?
            ORDER BY created_at DESC, id DESC
            LIMIT ?
            """,
            (user_id, limit),
        )
    rows = await cursor.fetchall()
    return [_note(row) for row in rows]
