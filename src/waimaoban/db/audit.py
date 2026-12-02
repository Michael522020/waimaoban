"""审计日志。参数里的口令与密钥在写入前打掉。"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import aiosqlite

_SECRET_KEYS = frozenset({"password", "api_key", "authorization", "access_token", "secret"})


@dataclass(frozen=True)
class AuditRecord:
    id: str
    user_id: str | None
    tool: str
    args: dict[str, Any]
    result: str
    created_at: str


def redact(value: object) -> object:
    if isinstance(value, dict):
        cleaned: dict[str, object] = {}
        for key, item in value.items():
            name = str(key)
            if name.lower() in _SECRET_KEYS:
                cleaned[name] = "***"
            else:
                cleaned[name] = redact(item)
        return cleaned
    if isinstance(value, list):
        return [redact(item) for item in value]
    return value


async def insert_audit(
    connection: aiosqlite.Connection,
    *,
    user_id: str | None,
    tool: str,
    args: dict[str, Any],
    result: str,
) -> None:
    safe = redact(args)
    payload = json.dumps(safe, ensure_ascii=False) if isinstance(safe, dict) else "{}"
    await connection.execute(
        """
        INSERT INTO audit_log (id, user_id, tool, args_json, result, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            str(uuid.uuid4()),
            user_id,
            tool,
            payload,
            result[:500],
            datetime.now(UTC).isoformat(),
        ),
    )
    await connection.commit()


async def list_audit(
    connection: aiosqlite.Connection,
    *,
    user_id: str | None,
    tool: str | None,
    limit: int,
    offset: int,
) -> tuple[list[AuditRecord], int]:
    clauses: list[str] = []
    values: list[object] = []
    if user_id:
        clauses.append("user_id = ?")
        values.append(user_id)
    if tool:
        clauses.append("tool = ?")
        values.append(tool)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    count_cursor = await connection.execute(
        f"SELECT COUNT(*) AS total FROM audit_log {where}",
        tuple(values),
    )
    count_row = await count_cursor.fetchone()
    total = int(count_row["total"]) if count_row is not None else 0
    cursor = await connection.execute(
        f"""
        SELECT * FROM audit_log
        {where}
        ORDER BY created_at DESC, id
        LIMIT ? OFFSET ?
        """,
        (*values, limit, offset),
    )
    rows = await cursor.fetchall()
    return [_audit(row) for row in rows], total


def _audit(row: aiosqlite.Row) -> AuditRecord:
    raw = row["args_json"]
    try:
        parsed = json.loads(str(raw)) if raw else {}
    except json.JSONDecodeError:
        parsed = {}
    user_id = row["user_id"]
    return AuditRecord(
        id=str(row["id"]),
        user_id=str(user_id) if user_id else None,
        tool=str(row["tool"]),
        args=parsed if isinstance(parsed, dict) else {},
        result=str(row["result"]),
        created_at=str(row["created_at"]),
    )
