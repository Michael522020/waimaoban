"""专家表读写。"""

from __future__ import annotations

from dataclasses import dataclass

import aiosqlite

from waimaoban.errors import StorageError


@dataclass(frozen=True)
class ExpertRecord:
    id: str
    owner_id: str
    name: str
    soul_md: str
    persona: str
    model_id: str | None
    workspace_path: str
    shared: bool
    status: str
    created_at: str
    updated_at: str


def _expert(row: aiosqlite.Row) -> ExpertRecord:
    model_id = row["model_id"]
    return ExpertRecord(
        id=str(row["id"]),
        owner_id=str(row["owner_id"]),
        name=str(row["name"]),
        soul_md=str(row["soul_md"]),
        persona=str(row["persona"]),
        model_id=str(model_id) if model_id else None,
        workspace_path=str(row["workspace_path"]),
        shared=bool(row["shared"]),
        status=str(row["status"]),
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
    )


async def insert_expert(connection: aiosqlite.Connection, record: ExpertRecord) -> None:
    await connection.execute(
        """
        INSERT INTO experts (
            id, owner_id, name, soul_md, persona, model_id, workspace_path,
            shared, status, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            record.id,
            record.owner_id,
            record.name,
            record.soul_md,
            record.persona,
            record.model_id,
            record.workspace_path,
            1 if record.shared else 0,
            record.status,
            record.created_at,
            record.updated_at,
        ),
    )
    await connection.commit()


async def get_expert(connection: aiosqlite.Connection, expert_id: str) -> ExpertRecord | None:
    cursor = await connection.execute("SELECT * FROM experts WHERE id = ?", (expert_id,))
    row = await cursor.fetchone()
    if row is None:
        return None
    return _expert(row)


async def list_experts(
    connection: aiosqlite.Connection,
    owner_id: str,
    *,
    include_deleted: bool = False,
) -> list[ExpertRecord]:
    if include_deleted:
        cursor = await connection.execute(
            "SELECT * FROM experts WHERE owner_id = ? ORDER BY created_at, id",
            (owner_id,),
        )
    else:
        cursor = await connection.execute(
            """
            SELECT * FROM experts
            WHERE owner_id = ? AND status != 'deleted'
            ORDER BY created_at, id
            """,
            (owner_id,),
        )
    rows = await cursor.fetchall()
    return [_expert(row) for row in rows]


async def list_visible_experts(
    connection: aiosqlite.Connection,
    viewer_id: str | None,
) -> list[ExpertRecord]:
    """viewer_id 为空时管理员查看全部未删除专家；否则只看自己的和已共享的。"""
    if viewer_id is None:
        cursor = await connection.execute(
            """
            SELECT * FROM experts
            WHERE status != 'deleted'
            ORDER BY created_at, id
            """
        )
    else:
        cursor = await connection.execute(
            """
            SELECT * FROM experts
            WHERE status != 'deleted' AND (owner_id = ? OR shared = 1)
            ORDER BY created_at, id
            """,
            (viewer_id,),
        )
    rows = await cursor.fetchall()
    return [_expert(row) for row in rows]


async def get_visible_expert(
    connection: aiosqlite.Connection,
    expert_id: str,
    viewer_id: str | None,
) -> ExpertRecord | None:
    record = await get_expert(connection, expert_id)
    if record is None or record.status == "deleted":
        return None
    if viewer_id is None or record.owner_id == viewer_id or record.shared:
        return record
    return None


async def list_runnable_experts(connection: aiosqlite.Connection) -> list[ExpertRecord]:
    cursor = await connection.execute(
        """
        SELECT * FROM experts
        WHERE status != 'deleted'
        ORDER BY created_at, id
        """
    )
    rows = await cursor.fetchall()
    return [_expert(row) for row in rows]


_UPDATABLE = frozenset(
    {
        "name",
        "soul_md",
        "persona",
        "model_id",
        "workspace_path",
        "shared",
        "status",
        "updated_at",
    }
)


async def update_expert(
    connection: aiosqlite.Connection,
    expert_id: str,
    fields: dict[str, object],
) -> None:
    if not fields:
        return
    unknown = set(fields) - _UPDATABLE
    if unknown:
        raise StorageError("专家字段无效")
    assignments = ", ".join(f"{key} = ?" for key in fields)
    await connection.execute(
        f"UPDATE experts SET {assignments} WHERE id = ?",
        (*fields.values(), expert_id),
    )
    await connection.commit()
