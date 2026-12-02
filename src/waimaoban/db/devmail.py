"""开发信数据访问：联系人、序列、发送记录与效果统计。

对应 FR-20〔PRD〕。跨序列去重与时区排期在 service 层完成，这里只负责读写。
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

import aiosqlite

from waimaoban.errors import StorageError


@dataclass(frozen=True)
class DevmailContact:
    id: str
    owner_id: str
    company: str
    contact_name: str
    country: str
    timezone: str
    email: str
    language: str
    notes: str
    created_at: str


@dataclass(frozen=True)
class DevmailSequence:
    id: str
    owner_id: str
    name: str
    status: str
    created_at: str


@dataclass(frozen=True)
class DevmailStep:
    id: str
    sequence_id: str
    step_index: int
    day_offset: int
    angle: str
    subject: str
    body: str


@dataclass(frozen=True)
class DevmailSend:
    id: str
    owner_id: str
    contact_id: str
    sequence_id: str
    step_index: int
    subject: str
    body: str
    language: str
    status: str
    scheduled_at: str
    sent_at: str
    delivered: bool
    opened: bool
    clicked: bool
    replied: bool
    bounced: bool
    risk_flags: tuple[str, ...]
    missing_fields: tuple[str, ...]
    created_at: str


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _new_id() -> str:
    return str(uuid.uuid4())


def _contact(row: aiosqlite.Row) -> DevmailContact:
    return DevmailContact(
        id=str(row["id"]),
        owner_id=str(row["owner_id"]),
        company=str(row["company"]),
        contact_name=str(row["contact_name"]),
        country=str(row["country"]),
        timezone=str(row["timezone"]),
        email=str(row["email"]),
        language=str(row["language"]),
        notes=str(row["notes"]),
        created_at=str(row["created_at"]),
    )


def _sequence(row: aiosqlite.Row) -> DevmailSequence:
    return DevmailSequence(
        id=str(row["id"]),
        owner_id=str(row["owner_id"]),
        name=str(row["name"]),
        status=str(row["status"]),
        created_at=str(row["created_at"]),
    )


def _step(row: aiosqlite.Row) -> DevmailStep:
    return DevmailStep(
        id=str(row["id"]),
        sequence_id=str(row["sequence_id"]),
        step_index=int(row["step_index"]),
        day_offset=int(row["day_offset"]),
        angle=str(row["angle"]),
        subject=str(row["subject"]),
        body=str(row["body"]),
    )


def _send(row: aiosqlite.Row) -> DevmailSend:
    return DevmailSend(
        id=str(row["id"]),
        owner_id=str(row["owner_id"]),
        contact_id=str(row["contact_id"]),
        sequence_id=str(row["sequence_id"]),
        step_index=int(row["step_index"]),
        subject=str(row["subject"]),
        body=str(row["body"]),
        language=str(row["language"]),
        status=str(row["status"]),
        scheduled_at=str(row["scheduled_at"]),
        sent_at=str(row["sent_at"]),
        delivered=bool(row["delivered"]),
        opened=bool(row["opened"]),
        clicked=bool(row["clicked"]),
        replied=bool(row["replied"]),
        bounced=bool(row["bounced"]),
        risk_flags=tuple(json.loads(row["risk_flags"])),
        missing_fields=tuple(json.loads(row["missing_fields"])),
        created_at=str(row["created_at"]),
    )


async def insert_contact(
    connection: aiosqlite.Connection,
    owner_id: str,
    *,
    company: str,
    contact_name: str = "",
    country: str = "",
    timezone_name: str = "UTC",
    email: str = "",
    language: str = "en",
    notes: str = "",
) -> str:
    """新建联系人。"""
    contact_id = _new_id()
    await connection.execute(
        """
        INSERT INTO devmail_contacts (
            id, owner_id, company, contact_name, country, timezone, email,
            language, notes, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            contact_id,
            owner_id,
            company,
            contact_name,
            country,
            timezone_name,
            email,
            language,
            notes,
            _now(),
        ),
    )
    await connection.commit()
    return contact_id


async def list_contacts(
    connection: aiosqlite.Connection,
    owner_id: str,
) -> list[DevmailContact]:
    """列出联系人。"""
    cursor = await connection.execute(
        "SELECT * FROM devmail_contacts WHERE owner_id = ? ORDER BY created_at DESC",
        (owner_id,),
    )
    return [_contact(row) for row in await cursor.fetchall()]


async def get_contact(
    connection: aiosqlite.Connection,
    owner_id: str,
    contact_id: str,
) -> DevmailContact | None:
    """按 id 取联系人（限本人）。"""
    cursor = await connection.execute(
        "SELECT * FROM devmail_contacts WHERE id = ? AND owner_id = ?",
        (contact_id, owner_id),
    )
    row = await cursor.fetchone()
    return _contact(row) if row is not None else None


async def insert_sequence(
    connection: aiosqlite.Connection,
    owner_id: str,
    *,
    name: str,
    contact_ids: list[str],
    steps: list[dict[str, object]],
) -> str:
    """新建序列并写入步骤与联系人关联。"""
    sequence_id = _new_id()
    now = _now()
    await connection.execute(
        "INSERT INTO devmail_sequences (id, owner_id, name, status, created_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (sequence_id, owner_id, name, "active", now),
    )
    for contact_id in contact_ids:
        await connection.execute(
            "INSERT OR IGNORE INTO devmail_sequence_contacts (sequence_id, contact_id) "
            "VALUES (?, ?)",
            (sequence_id, contact_id),
        )
    for index, step in enumerate(steps):
        raw_offset = step.get("day_offset", 0)
        day_offset = raw_offset if isinstance(raw_offset, int) else 0
        await connection.execute(
            """
            INSERT INTO devmail_steps (
                id, sequence_id, step_index, day_offset, angle, subject, body, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                _new_id(),
                sequence_id,
                index,
                day_offset,
                str(step.get("angle", "价值点")),
                str(step.get("subject", "")),
                str(step.get("body", "")),
                now,
            ),
        )
    await connection.commit()
    return sequence_id


async def list_sequences(
    connection: aiosqlite.Connection,
    owner_id: str,
) -> list[DevmailSequence]:
    """列出序列。"""
    cursor = await connection.execute(
        "SELECT * FROM devmail_sequences WHERE owner_id = ? ORDER BY created_at DESC",
        (owner_id,),
    )
    return [_sequence(row) for row in await cursor.fetchall()]


async def list_steps(
    connection: aiosqlite.Connection,
    sequence_id: str,
) -> list[DevmailStep]:
    """列出序列的步骤。"""
    cursor = await connection.execute(
        "SELECT * FROM devmail_steps WHERE sequence_id = ? ORDER BY step_index",
        (sequence_id,),
    )
    return [_step(row) for row in await cursor.fetchall()]


async def sequence_contact_ids(
    connection: aiosqlite.Connection,
    sequence_id: str,
) -> list[str]:
    """取序列关联的联系人 id。"""
    cursor = await connection.execute(
        "SELECT contact_id FROM devmail_sequence_contacts WHERE sequence_id = ?",
        (sequence_id,),
    )
    return [str(row[0]) for row in await cursor.fetchall()]


async def contact_in_active_sequences(
    connection: aiosqlite.Connection,
    owner_id: str,
    contact_id: str,
) -> list[str]:
    """查联系人已参与哪些进行中的序列（用于跨序列去重）。"""
    cursor = await connection.execute(
        """
        SELECT s.id
        FROM devmail_sequences AS s
        JOIN devmail_sequence_contacts AS c ON c.sequence_id = s.id
        WHERE c.contact_id = ? AND s.owner_id = ? AND s.status = 'active'
        """,
        (contact_id, owner_id),
    )
    return [str(row[0]) for row in await cursor.fetchall()]


async def insert_send(
    connection: aiosqlite.Connection,
    owner_id: str,
    *,
    contact_id: str,
    sequence_id: str,
    step_index: int,
    subject: str,
    body: str,
    language: str,
    status: str = "draft",
    scheduled_at: str = "",
    risk_flags: list[str] | None = None,
    missing_fields: list[str] | None = None,
) -> str:
    """写入一条发送记录。"""
    send_id = _new_id()
    await connection.execute(
        """
        INSERT INTO devmail_sends (
            id, owner_id, contact_id, sequence_id, step_index, subject, body, language,
            status, scheduled_at, sent_at, delivered, opened, clicked, replied, bounced,
            risk_flags, missing_fields, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '', 0, 0, 0, 0, 0, ?, ?, ?)
        """,
        (
            send_id,
            owner_id,
            contact_id,
            sequence_id,
            step_index,
            subject,
            body,
            language,
            status,
            scheduled_at,
            json.dumps(risk_flags or [], ensure_ascii=False),
            json.dumps(missing_fields or [], ensure_ascii=False),
            _now(),
        ),
    )
    await connection.commit()
    return send_id


async def get_send(
    connection: aiosqlite.Connection,
    owner_id: str,
    send_id: str,
) -> DevmailSend | None:
    """按 id 取发送记录。"""
    cursor = await connection.execute(
        "SELECT * FROM devmail_sends WHERE id = ? AND owner_id = ?",
        (send_id, owner_id),
    )
    row = await cursor.fetchone()
    return _send(row) if row is not None else None


async def list_sends(
    connection: aiosqlite.Connection,
    owner_id: str,
) -> list[DevmailSend]:
    """列出全部发送记录。"""
    cursor = await connection.execute(
        "SELECT * FROM devmail_sends WHERE owner_id = ? ORDER BY created_at DESC",
        (owner_id,),
    )
    return [_send(row) for row in await cursor.fetchall()]


async def mark_sent(
    connection: aiosqlite.Connection,
    send_id: str,
    *,
    sent_at: str,
) -> None:
    """标记已发送。"""
    await connection.execute(
        "UPDATE devmail_sends SET status = 'sent', sent_at = ? WHERE id = ?",
        (sent_at, send_id),
    )
    await connection.commit()


async def count_sends_by_contact(
    connection: aiosqlite.Connection,
    owner_id: str,
    contact_id: str,
) -> int:
    """统计某联系人的已发送条数（用于频次上限）。"""
    cursor = await connection.execute(
        "SELECT COUNT(*) FROM devmail_sends "
        "WHERE owner_id = ? AND contact_id = ? AND status = 'sent'",
        (owner_id, contact_id),
    )
    row = await cursor.fetchone()
    return int(row[0]) if row is not None else 0


async def count_sent_today(
    connection: aiosqlite.Connection,
    owner_id: str,
    today_prefix: str,
) -> int:
    """统计今日已发送条数（用于单日上限）。"""
    cursor = await connection.execute(
        "SELECT COUNT(*) FROM devmail_sends WHERE owner_id = ? AND sent_at LIKE ?",
        (owner_id, f"{today_prefix}%"),
    )
    row = await cursor.fetchone()
    return int(row[0]) if row is not None else 0


async def delete_sequence(
    connection: aiosqlite.Connection,
    owner_id: str,
    sequence_id: str,
) -> bool:
    """删除序列及其步骤、联系人关联。"""
    cursor = await connection.execute(
        "SELECT id FROM devmail_sequences WHERE id = ? AND owner_id = ?",
        (sequence_id, owner_id),
    )
    if await cursor.fetchone() is None:
        return False
    await connection.execute("DELETE FROM devmail_steps WHERE sequence_id = ?", (sequence_id,))
    await connection.execute(
        "DELETE FROM devmail_sequence_contacts WHERE sequence_id = ?", (sequence_id,)
    )
    await connection.execute("DELETE FROM devmail_sequences WHERE id = ?", (sequence_id,))
    await connection.commit()
    return True


async def raise_storage_error(message: str) -> None:
    """统一抛出存储错误。"""
    raise StorageError(message)
