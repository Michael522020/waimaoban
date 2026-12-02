"""消息表读写与崩溃恢复。"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

import aiosqlite

_RESTART_REASON = "服务重启中断"


@dataclass(frozen=True)
class MessageRecord:
    id: str
    session_id: str
    role: str
    content: str
    tool_calls: list[dict[str, Any]]
    refs: list[dict[str, Any]]
    status: str
    usage: dict[str, Any]
    created_at: str


def _loads(raw: object, fallback: Any) -> Any:
    if not isinstance(raw, str) or not raw:
        return fallback
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return fallback
    return parsed


def _message(row: aiosqlite.Row) -> MessageRecord:
    tool_calls = _loads(row["tool_calls_json"], [])
    refs = _loads(row["refs_json"], [])
    usage = _loads(row["usage_json"], {})
    return MessageRecord(
        id=str(row["id"]),
        session_id=str(row["session_id"]),
        role=str(row["role"]),
        content=str(row["content"]),
        tool_calls=tool_calls if isinstance(tool_calls, list) else [],
        refs=refs if isinstance(refs, list) else [],
        status=str(row["status"]),
        usage=usage if isinstance(usage, dict) else {},
        created_at=str(row["created_at"]),
    )


async def insert_message(connection: aiosqlite.Connection, record: MessageRecord) -> None:
    await connection.execute(
        """
        INSERT INTO messages (
            id, session_id, role, content, tool_calls_json, refs_json,
            status, usage_json, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            record.id,
            record.session_id,
            record.role,
            record.content,
            json.dumps(record.tool_calls, ensure_ascii=False),
            json.dumps(record.refs, ensure_ascii=False),
            record.status,
            json.dumps(record.usage, ensure_ascii=False),
            record.created_at,
        ),
    )
    await connection.commit()


async def update_message(
    connection: aiosqlite.Connection,
    message_id: str,
    *,
    content: str | None = None,
    status: str | None = None,
    tool_calls: list[dict[str, Any]] | None = None,
    usage: dict[str, Any] | None = None,
    refs: list[dict[str, Any]] | None = None,
) -> None:
    fields: list[str] = []
    values: list[object] = []
    if content is not None:
        fields.append("content = ?")
        values.append(content)
    if status is not None:
        fields.append("status = ?")
        values.append(status)
    if tool_calls is not None:
        fields.append("tool_calls_json = ?")
        values.append(json.dumps(tool_calls, ensure_ascii=False))
    if usage is not None:
        fields.append("usage_json = ?")
        values.append(json.dumps(usage, ensure_ascii=False))
    if refs is not None:
        fields.append("refs_json = ?")
        values.append(json.dumps(refs, ensure_ascii=False))
    if not fields:
        return
    values.append(message_id)
    await connection.execute(
        f"UPDATE messages SET {', '.join(fields)} WHERE id = ?",
        tuple(values),
    )
    await connection.commit()


async def list_messages(
    connection: aiosqlite.Connection,
    session_id: str,
    *,
    limit: int = 50,
    offset: int = 0,
    viewer_id: str | None = None,
) -> list[MessageRecord]:
    if viewer_id is None:
        cursor = await connection.execute(
            """
            SELECT * FROM messages
            WHERE session_id = ?
            ORDER BY created_at, id
            LIMIT ? OFFSET ?
            """,
            (session_id, limit, offset),
        )
    else:
        cursor = await connection.execute(
            """
            SELECT messages.* FROM messages
            JOIN sessions ON sessions.id = messages.session_id
            WHERE messages.session_id = ? AND sessions.user_id = ?
            ORDER BY messages.created_at, messages.id
            LIMIT ? OFFSET ?
            """,
            (session_id, viewer_id, limit, offset),
        )
    rows = await cursor.fetchall()
    return [_message(row) for row in rows]


async def count_messages(
    connection: aiosqlite.Connection,
    session_id: str,
    *,
    viewer_id: str | None = None,
) -> int:
    if viewer_id is None:
        cursor = await connection.execute(
            "SELECT COUNT(*) AS total FROM messages WHERE session_id = ?",
            (session_id,),
        )
    else:
        cursor = await connection.execute(
            """
            SELECT COUNT(*) AS total FROM messages
            JOIN sessions ON sessions.id = messages.session_id
            WHERE messages.session_id = ? AND sessions.user_id = ?
            """,
            (session_id, viewer_id),
        )
    row = await cursor.fetchone()
    if row is None:
        return 0
    return int(row["total"])


async def recent_dialogue(
    connection: aiosqlite.Connection,
    session_id: str,
    *,
    limit: int,
) -> list[MessageRecord]:
    cursor = await connection.execute(
        """
        SELECT * FROM (
            SELECT * FROM messages
            WHERE session_id = ?
              AND status = 'done'
              AND role IN ('user', 'assistant')
            ORDER BY created_at DESC, id DESC
            LIMIT ?
        ) AS recent
        ORDER BY created_at, id
        """,
        (session_id, limit),
    )
    rows = await cursor.fetchall()
    return [_message(row) for row in rows]


async def fail_interrupted(connection: aiosqlite.Connection) -> int:
    """把未结束的消息标为失败，空内容写入中文原因。"""
    cursor = await connection.execute(
        """
        UPDATE messages
        SET status = 'failed',
            content = CASE WHEN content = '' THEN ? ELSE content END
        WHERE status NOT IN ('done', 'failed')
        """,
        (_RESTART_REASON,),
    )
    await connection.commit()
    return int(cursor.rowcount or 0)
