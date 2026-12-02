"""会话表读写。"""

from __future__ import annotations

from dataclasses import dataclass

import aiosqlite


@dataclass(frozen=True)
class SessionRecord:
    id: str
    expert_id: str
    user_id: str
    title: str
    created_at: str


def _session(row: aiosqlite.Row) -> SessionRecord:
    return SessionRecord(
        id=str(row["id"]),
        expert_id=str(row["expert_id"]),
        user_id=str(row["user_id"]),
        title=str(row["title"]),
        created_at=str(row["created_at"]),
    )


async def insert_session(connection: aiosqlite.Connection, record: SessionRecord) -> None:
    await connection.execute(
        """
        INSERT INTO sessions (id, expert_id, user_id, title, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (record.id, record.expert_id, record.user_id, record.title, record.created_at),
    )
    await connection.commit()


async def get_session(connection: aiosqlite.Connection, session_id: str) -> SessionRecord | None:
    cursor = await connection.execute("SELECT * FROM sessions WHERE id = ?", (session_id,))
    row = await cursor.fetchone()
    if row is None:
        return None
    return _session(row)


async def list_visible_sessions(
    connection: aiosqlite.Connection,
    viewer_id: str | None,
    *,
    expert_id: str | None = None,
) -> list[SessionRecord]:
    """viewer_id 为空时管理员查看全部会话，否则只看自己的。"""
    clauses: list[str] = []
    values: list[object] = []
    if viewer_id is not None:
        clauses.append("user_id = ?")
        values.append(viewer_id)
    if expert_id is not None:
        clauses.append("expert_id = ?")
        values.append(expert_id)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    cursor = await connection.execute(
        f"SELECT * FROM sessions {where} ORDER BY created_at DESC, id",
        tuple(values),
    )
    rows = await cursor.fetchall()
    return [_session(row) for row in rows]


async def get_visible_session(
    connection: aiosqlite.Connection,
    session_id: str,
    viewer_id: str | None,
) -> SessionRecord | None:
    record = await get_session(connection, session_id)
    if record is None:
        return None
    if viewer_id is None or record.user_id == viewer_id:
        return record
    return None


async def list_sessions(
    connection: aiosqlite.Connection,
    user_id: str,
    *,
    expert_id: str | None = None,
) -> list[SessionRecord]:
    if expert_id is None:
        cursor = await connection.execute(
            """
            SELECT * FROM sessions WHERE user_id = ?
            ORDER BY created_at DESC, id
            """,
            (user_id,),
        )
    else:
        cursor = await connection.execute(
            """
            SELECT * FROM sessions
            WHERE user_id = ? AND expert_id = ?
            ORDER BY created_at DESC, id
            """,
            (user_id, expert_id),
        )
    rows = await cursor.fetchall()
    return [_session(row) for row in rows]
