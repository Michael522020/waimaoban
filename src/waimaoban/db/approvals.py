"""审批单。超时或重启后的未决单据按拒绝处理。"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

import aiosqlite


@dataclass(frozen=True)
class ApprovalRecord:
    id: str
    tool_call_id: str
    status: str
    expires_at: str
    created_at: str
    user_id: str | None
    expert_id: str
    tool: str
    args: dict[str, Any]


def _loads(raw: object) -> dict[str, Any]:
    try:
        parsed = json.loads(str(raw)) if raw else {}
    except json.JSONDecodeError:
        return {}
    if isinstance(parsed, dict):
        return parsed
    return {}


def _record(row: aiosqlite.Row) -> ApprovalRecord:
    user_id = row["user_id"]
    return ApprovalRecord(
        id=str(row["id"]),
        tool_call_id=str(row["tool_call_id"]),
        status=str(row["status"]),
        expires_at=str(row["expires_at"]),
        created_at=str(row["created_at"]),
        user_id=str(user_id) if user_id else None,
        expert_id=str(row["expert_id"] or ""),
        tool=str(row["tool"] or ""),
        args=_loads(row["args_json"]),
    )


async def insert_approval(
    connection: aiosqlite.Connection,
    record: ApprovalRecord,
) -> None:
    await connection.execute(
        """
        INSERT INTO approvals (
            id, tool_call_id, status, expires_at, created_at,
            user_id, expert_id, tool, args_json
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            record.id,
            record.tool_call_id,
            record.status,
            record.expires_at,
            record.created_at,
            record.user_id,
            record.expert_id,
            record.tool,
            json.dumps(record.args, ensure_ascii=False),
        ),
    )
    await connection.commit()


async def get_approval(
    connection: aiosqlite.Connection,
    approval_id: str,
) -> ApprovalRecord | None:
    cursor = await connection.execute(
        "SELECT * FROM approvals WHERE id = ?",
        (approval_id,),
    )
    row = await cursor.fetchone()
    if row is None:
        return None
    return _record(row)


async def list_pending_approvals(
    connection: aiosqlite.Connection,
    user_id: str | None,
) -> list[ApprovalRecord]:
    if user_id is None:
        cursor = await connection.execute(
            """
            SELECT * FROM approvals
            WHERE status = 'pending'
            ORDER BY created_at, id
            """
        )
    else:
        cursor = await connection.execute(
            """
            SELECT * FROM approvals
            WHERE status = 'pending' AND user_id = ?
            ORDER BY created_at, id
            """,
            (user_id,),
        )
    rows = await cursor.fetchall()
    return [_record(row) for row in rows]


async def set_approval_status(
    connection: aiosqlite.Connection,
    approval_id: str,
    status: str,
) -> None:
    await connection.execute(
        "UPDATE approvals SET status = ? WHERE id = ? AND status = 'pending'",
        (status, approval_id),
    )
    await connection.commit()
