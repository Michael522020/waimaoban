"""长期记忆表与 FTS5 检索。"""

from __future__ import annotations

from dataclasses import dataclass

import aiosqlite


@dataclass(frozen=True)
class MemoryRecord:
    id: str
    expert_id: str
    content: str
    kind: str
    created_at: str


@dataclass(frozen=True)
class MemorySearchRow:
    record: MemoryRecord
    bm25: float


def _memory(row: aiosqlite.Row) -> MemoryRecord:
    return MemoryRecord(
        id=str(row["id"]),
        expert_id=str(row["expert_id"]),
        content=str(row["content"]),
        kind=str(row["kind"]),
        created_at=str(row["created_at"]),
    )


async def insert_memory(connection: aiosqlite.Connection, record: MemoryRecord) -> None:
    await connection.execute(
        """
        INSERT INTO memories (id, expert_id, content, kind, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (record.id, record.expert_id, record.content, record.kind, record.created_at),
    )
    await connection.commit()


async def get_memory(
    connection: aiosqlite.Connection,
    expert_id: str,
    memory_id: str,
) -> MemoryRecord | None:
    cursor = await connection.execute(
        "SELECT * FROM memories WHERE expert_id = ? AND id = ?",
        (expert_id, memory_id),
    )
    row = await cursor.fetchone()
    if row is None:
        return None
    return _memory(row)


async def delete_memory(
    connection: aiosqlite.Connection,
    expert_id: str,
    memory_id: str,
    *,
    viewer_id: str | None = None,
) -> bool:
    if viewer_id is None:
        cursor = await connection.execute(
            "DELETE FROM memories WHERE expert_id = ? AND id = ?",
            (expert_id, memory_id),
        )
    else:
        cursor = await connection.execute(
            """
            DELETE FROM memories
            WHERE expert_id = ? AND id = ?
              AND expert_id IN (SELECT id FROM experts WHERE owner_id = ?)
            """,
            (expert_id, memory_id, viewer_id),
        )
    await connection.commit()
    return int(cursor.rowcount or 0) > 0


async def list_memories(
    connection: aiosqlite.Connection,
    expert_id: str,
    *,
    limit: int,
    offset: int,
    viewer_id: str | None = None,
) -> tuple[list[MemoryRecord], int]:
    # 写事务立即取写锁，避免 WAL 下并发写升级锁时死锁。
    await connection.execute("BEGIN IMMEDIATE")
    try:
        if viewer_id is None:
            count_sql = "SELECT COUNT(*) AS total FROM memories WHERE expert_id = ?"
            count_args: tuple[object, ...] = (expert_id,)
            list_sql = """
            SELECT * FROM memories
            WHERE expert_id = ?
            ORDER BY created_at DESC, id
            LIMIT ? OFFSET ?
            """
            list_args: tuple[object, ...] = (expert_id, limit, offset)
        else:
            count_sql = """
            SELECT COUNT(*) AS total FROM memories
            JOIN experts ON experts.id = memories.expert_id
            WHERE memories.expert_id = ? AND (experts.owner_id = ? OR experts.shared = 1)
            """
            count_args = (expert_id, viewer_id)
            list_sql = """
            SELECT memories.* FROM memories
            JOIN experts ON experts.id = memories.expert_id
            WHERE memories.expert_id = ? AND (experts.owner_id = ? OR experts.shared = 1)
            ORDER BY memories.created_at DESC, memories.id
            LIMIT ? OFFSET ?
            """
            list_args = (expert_id, viewer_id, limit, offset)
        count_cursor = await connection.execute(count_sql, count_args)
        count_row = await count_cursor.fetchone()
        total = int(count_row["total"]) if count_row is not None else 0
        cursor = await connection.execute(list_sql, list_args)
        rows = await cursor.fetchall()
        await connection.commit()
    except Exception:
        await connection.rollback()
        raise
    return [_memory(row) for row in rows], total


async def list_all_memories(
    connection: aiosqlite.Connection,
    expert_id: str,
    *,
    viewer_id: str | None = None,
) -> list[MemoryRecord]:
    if viewer_id is None:
        cursor = await connection.execute(
            """
            SELECT * FROM memories
            WHERE expert_id = ?
            ORDER BY created_at, id
            """,
            (expert_id,),
        )
    else:
        cursor = await connection.execute(
            """
            SELECT memories.* FROM memories
            JOIN experts ON experts.id = memories.expert_id
            WHERE memories.expert_id = ? AND (experts.owner_id = ? OR experts.shared = 1)
            ORDER BY memories.created_at, memories.id
            """,
            (expert_id, viewer_id),
        )
    rows = await cursor.fetchall()
    return [_memory(row) for row in rows]


async def search_memories(
    connection: aiosqlite.Connection,
    expert_id: str,
    query: str,
    *,
    limit: int,
) -> list[MemorySearchRow]:
    # MySQL FULLTEXT：MATCH AGAINST 分数越大越相关，这里取负值以保持
    # combine_score() 中 “-bm25 越大越相关” 的既有语义不变。
    cursor = await connection.execute(
        """
        SELECT m.id, m.expert_id, m.content, m.kind, m.created_at,
               -MATCH(m.content) AGAINST (? IN BOOLEAN MODE) AS score
        FROM memories AS m
        WHERE MATCH(m.content) AGAINST (? IN BOOLEAN MODE)
          AND m.expert_id = ?
        ORDER BY score
        LIMIT ?
        """,
        (query, query, expert_id, limit),
    )
    rows = await cursor.fetchall()
    found: list[MemorySearchRow] = []
    for row in rows:
        found.append(MemorySearchRow(record=_memory(row), bm25=float(row["score"])))
    return found


async def search_memories_like(
    connection: aiosqlite.Connection,
    expert_id: str,
    query: str,
    *,
    limit: int,
) -> list[MemoryRecord]:
    escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    # MySQL 的 LIKE 默认以反斜杠为转义符，与上面的转义逻辑一致，
    # 无需（也不能）再写 ESCAPE '\' —— MySQL 会把 \' 当作转义引号。
    cursor = await connection.execute(
        """
        SELECT * FROM memories
        WHERE expert_id = ? AND content LIKE ?
        ORDER BY created_at DESC
        LIMIT ?
        """,
        (expert_id, f"%{escaped}%", limit),
    )
    rows = await cursor.fetchall()
    return [_memory(row) for row in rows]
