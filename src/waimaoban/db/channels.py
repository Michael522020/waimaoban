"""通道登记。凭据只存路径，不把密钥放进查询结果。"""

from __future__ import annotations

from dataclasses import dataclass

import aiosqlite


@dataclass(frozen=True)
class ChannelRecord:
    id: str
    type: str
    expert_id: str
    credential_ref: str
    status: str
    owner_id: str
    last_error: str
    fail_count: int
    created_at: str
    updated_at: str


def _channel(row: aiosqlite.Row) -> ChannelRecord:
    return ChannelRecord(
        id=str(row["id"]),
        type=str(row["type"]),
        expert_id=str(row["expert_id"]),
        credential_ref=str(row["credential_ref"]),
        status=str(row["status"]),
        owner_id=str(row["owner_id"]),
        last_error=str(row["last_error"]),
        fail_count=int(row["fail_count"]),
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
    )


async def insert_channel(connection: aiosqlite.Connection, record: ChannelRecord) -> None:
    await connection.execute(
        """
        INSERT INTO channels (
            id, type, expert_id, credential_ref, status, owner_id,
            last_error, fail_count, created_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            record.id,
            record.type,
            record.expert_id,
            record.credential_ref,
            record.status,
            record.owner_id,
            record.last_error,
            record.fail_count,
            record.created_at,
            record.updated_at,
        ),
    )
    await connection.commit()


async def list_channels(
    connection: aiosqlite.Connection,
    owner_id: str | None,
) -> list[ChannelRecord]:
    if owner_id is None:
        cursor = await connection.execute(
            "SELECT * FROM channels ORDER BY created_at, id",
        )
    else:
        cursor = await connection.execute(
            """
            SELECT * FROM channels
            WHERE owner_id = ?
            ORDER BY created_at, id
            """,
            (owner_id,),
        )
    rows = await cursor.fetchall()
    return [_channel(row) for row in rows]


async def get_channel(connection: aiosqlite.Connection, channel_id: str) -> ChannelRecord | None:
    cursor = await connection.execute("SELECT * FROM channels WHERE id = ?", (channel_id,))
    row = await cursor.fetchone()
    if row is None:
        return None
    return _channel(row)


async def update_channel(connection: aiosqlite.Connection, record: ChannelRecord) -> None:
    await connection.execute(
        """
        UPDATE channels
        SET status = ?, last_error = ?, fail_count = ?, credential_ref = ?, updated_at = ?
        WHERE id = ?
        """,
        (
            record.status,
            record.last_error,
            record.fail_count,
            record.credential_ref,
            record.updated_at,
            record.id,
        ),
    )
    await connection.commit()


async def delete_channel(connection: aiosqlite.Connection, channel_id: str) -> None:
    await connection.execute("DELETE FROM channels WHERE id = ?", (channel_id,))
    await connection.commit()
