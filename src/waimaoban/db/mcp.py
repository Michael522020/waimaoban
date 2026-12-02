"""MCP 服务登记与专家绑定。"""

from __future__ import annotations

import json
from dataclasses import dataclass

import aiosqlite


@dataclass(frozen=True)
class McpServerRecord:
    id: str
    name: str
    transport: str
    command: str
    args: tuple[str, ...]
    url: str
    credential_ref: str
    enabled: bool
    require_approval: bool
    owner_id: str | None
    status: str
    last_error: str
    fail_count: int
    created_at: str


def _server(row: aiosqlite.Row) -> McpServerRecord:
    raw_args = row["args_json"]
    parsed = json.loads(str(raw_args)) if raw_args else []
    args = tuple(str(item) for item in parsed) if isinstance(parsed, list) else ()
    owner = row["owner_id"]
    return McpServerRecord(
        id=str(row["id"]),
        name=str(row["name"]),
        transport=str(row["transport"]),
        command=str(row["command"] or ""),
        args=args,
        url=str(row["url"] or ""),
        credential_ref=str(row["credential_ref"] or ""),
        enabled=bool(row["enabled"]),
        require_approval=bool(row["require_approval"]),
        owner_id=str(owner) if owner else None,
        status=str(row["status"] or "configuring"),
        last_error=str(row["last_error"] or ""),
        fail_count=int(row["fail_count"] or 0),
        created_at=str(row["created_at"]),
    )


async def insert_mcp_server(connection: aiosqlite.Connection, record: McpServerRecord) -> None:
    await connection.execute(
        """
        INSERT INTO mcp_servers (
            id, name, transport, command, args_json, url, credential_ref,
            enabled, require_approval, owner_id, status, last_error, fail_count, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            record.id,
            record.name,
            record.transport,
            record.command,
            json.dumps(list(record.args), ensure_ascii=False),
            record.url,
            record.credential_ref,
            1 if record.enabled else 0,
            1 if record.require_approval else 0,
            record.owner_id,
            record.status,
            record.last_error,
            record.fail_count,
            record.created_at,
        ),
    )
    await connection.commit()


async def list_mcp_servers(
    connection: aiosqlite.Connection,
    viewer_id: str | None,
) -> list[McpServerRecord]:
    if viewer_id is None:
        cursor = await connection.execute("SELECT * FROM mcp_servers ORDER BY created_at, id")
    else:
        cursor = await connection.execute(
            """
            SELECT * FROM mcp_servers
            WHERE owner_id = ?
            ORDER BY created_at, id
            """,
            (viewer_id,),
        )
    rows = await cursor.fetchall()
    return [_server(row) for row in rows]


async def get_mcp_server(
    connection: aiosqlite.Connection,
    server_id: str,
    viewer_id: str | None,
) -> McpServerRecord | None:
    if viewer_id is None:
        cursor = await connection.execute("SELECT * FROM mcp_servers WHERE id = ?", (server_id,))
    else:
        cursor = await connection.execute(
            "SELECT * FROM mcp_servers WHERE id = ? AND owner_id = ?",
            (server_id, viewer_id),
        )
    row = await cursor.fetchone()
    if row is None:
        return None
    return _server(row)


async def update_mcp_server(connection: aiosqlite.Connection, record: McpServerRecord) -> None:
    await connection.execute(
        """
        UPDATE mcp_servers
        SET name = ?, transport = ?, command = ?, args_json = ?, url = ?,
            credential_ref = ?, enabled = ?, require_approval = ?, status = ?,
            last_error = ?, fail_count = ?
        WHERE id = ?
        """,
        (
            record.name,
            record.transport,
            record.command,
            json.dumps(list(record.args), ensure_ascii=False),
            record.url,
            record.credential_ref,
            1 if record.enabled else 0,
            1 if record.require_approval else 0,
            record.status,
            record.last_error,
            record.fail_count,
            record.id,
        ),
    )
    await connection.commit()


async def delete_mcp_server(connection: aiosqlite.Connection, server_id: str) -> None:
    await connection.execute("DELETE FROM mcp_bindings WHERE server_id = ?", (server_id,))
    await connection.execute("DELETE FROM mcp_servers WHERE id = ?", (server_id,))
    await connection.commit()


async def replace_mcp_bindings(
    connection: aiosqlite.Connection,
    server_id: str,
    expert_ids: list[str],
) -> None:
    await connection.execute("DELETE FROM mcp_bindings WHERE server_id = ?", (server_id,))
    await connection.executemany(
        "INSERT INTO mcp_bindings (server_id, expert_id) VALUES (?, ?)",
        [(server_id, expert_id) for expert_id in expert_ids],
    )
    await connection.commit()


async def list_mcp_bindings(connection: aiosqlite.Connection) -> dict[str, tuple[str, ...]]:
    cursor = await connection.execute(
        "SELECT server_id, expert_id FROM mcp_bindings ORDER BY server_id, expert_id"
    )
    rows = await cursor.fetchall()
    grouped: dict[str, list[str]] = {}
    for row in rows:
        grouped.setdefault(str(row["server_id"]), []).append(str(row["expert_id"]))
    return {key: tuple(value) for key, value in grouped.items()}
