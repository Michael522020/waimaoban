"""技能表按所属用户过滤。"""

from __future__ import annotations

from dataclasses import dataclass

import aiosqlite


@dataclass(frozen=True)
class SkillRecord:
    id: str
    name: str
    path: str
    enabled: bool
    expert_scope: str | None
    owner_id: str | None
    created_at: str


def _skill(row: aiosqlite.Row) -> SkillRecord:
    scope = row["expert_scope"]
    owner = row["owner_id"]
    return SkillRecord(
        id=str(row["id"]),
        name=str(row["name"]),
        path=str(row["path"]),
        enabled=bool(row["enabled"]),
        expert_scope=str(scope) if scope else None,
        owner_id=str(owner) if owner else None,
        created_at=str(row["created_at"]),
    )


async def list_skills(
    connection: aiosqlite.Connection,
    viewer_id: str | None,
) -> list[SkillRecord]:
    """viewer_id 为空表示管理员查看全部，否则只返回该用户的技能。"""
    if viewer_id is None:
        cursor = await connection.execute(
            "SELECT * FROM skills ORDER BY created_at, id"
        )
    else:
        cursor = await connection.execute(
            "SELECT * FROM skills WHERE owner_id = ? ORDER BY created_at, id",
            (viewer_id,),
        )
    rows = await cursor.fetchall()
    return [_skill(row) for row in rows]


async def insert_skill(connection: aiosqlite.Connection, record: SkillRecord) -> None:
    await connection.execute(
        """
        INSERT INTO skills (id, name, path, enabled, expert_scope, owner_id, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            record.id,
            record.name,
            record.path,
            1 if record.enabled else 0,
            record.expert_scope,
            record.owner_id,
            record.created_at,
        ),
    )
    await connection.commit()


async def update_skill_enabled(
    connection: aiosqlite.Connection,
    skill_id: str,
    enabled: bool,
) -> None:
    await connection.execute(
        "UPDATE skills SET enabled = ? WHERE id = ?",
        (1 if enabled else 0, skill_id),
    )
    await connection.commit()


async def delete_skill(connection: aiosqlite.Connection, skill_id: str) -> None:
    await connection.execute("DELETE FROM skills WHERE id = ?", (skill_id,))
    await connection.commit()


async def get_skill(
    connection: aiosqlite.Connection,
    skill_id: str,
    viewer_id: str | None,
) -> SkillRecord | None:
    if viewer_id is None:
        cursor = await connection.execute("SELECT * FROM skills WHERE id = ?", (skill_id,))
    else:
        cursor = await connection.execute(
            "SELECT * FROM skills WHERE id = ? AND owner_id = ?",
            (skill_id, viewer_id),
        )
    row = await cursor.fetchone()
    if row is None:
        return None
    return _skill(row)
