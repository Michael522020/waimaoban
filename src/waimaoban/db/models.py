"""模型登记与用量。"""

from __future__ import annotations

from dataclasses import dataclass

import aiosqlite

from waimaoban.db.pool import Database


@dataclass(frozen=True)
class ModelRecord:
    id: str
    provider: str
    base_url: str
    api_key_ref: str
    model_name: str
    input_tokens: int
    output_tokens: int
    created_at: str


def _record(row: aiosqlite.Row) -> ModelRecord:
    return ModelRecord(
        id=str(row["id"]),
        provider=str(row["provider"]),
        base_url=str(row["base_url"]),
        api_key_ref=str(row["api_key_ref"]),
        model_name=str(row["model_name"]),
        input_tokens=int(row["input_tokens"]),
        output_tokens=int(row["output_tokens"]),
        created_at=str(row["created_at"]),
    )


async def insert_model(connection: aiosqlite.Connection, record: ModelRecord) -> None:
    await connection.execute(
        """
        INSERT INTO models (
            id, provider, base_url, api_key_ref, model_name,
            input_tokens, output_tokens, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            record.id,
            record.provider,
            record.base_url,
            record.api_key_ref,
            record.model_name,
            record.input_tokens,
            record.output_tokens,
            record.created_at,
        ),
    )
    await connection.commit()


async def list_models(connection: aiosqlite.Connection) -> list[ModelRecord]:
    cursor = await connection.execute(
        "SELECT * FROM models ORDER BY created_at, id"
    )
    rows = await cursor.fetchall()
    return [_record(row) for row in rows]


async def get_model(connection: aiosqlite.Connection, model_id: str) -> ModelRecord | None:
    cursor = await connection.execute("SELECT * FROM models WHERE id = ?", (model_id,))
    row = await cursor.fetchone()
    if row is None:
        return None
    return _record(row)


async def add_model_usage(
    database: Database,
    model_id: str,
    input_tokens: int,
    output_tokens: int,
) -> None:
    if input_tokens == 0 and output_tokens == 0:
        return
    async with database.acquire() as connection:
        await connection.execute(
            """
            UPDATE models
            SET input_tokens = input_tokens + ?, output_tokens = output_tokens + ?
            WHERE id = ?
            """,
            (input_tokens, output_tokens, model_id),
        )
        await connection.commit()


async def update_model(connection: aiosqlite.Connection, record: ModelRecord) -> None:
    """按 id 更新模型登记信息（不含用量计数）。"""
    await connection.execute(
        """
        UPDATE models
        SET provider = ?, base_url = ?, api_key_ref = ?, model_name = ?
        WHERE id = ?
        """,
        (
            record.provider,
            record.base_url,
            record.api_key_ref,
            record.model_name,
            record.id,
        ),
    )
    await connection.commit()


async def delete_model(connection: aiosqlite.Connection, model_id: str) -> None:
    await connection.execute("DELETE FROM models WHERE id = ?", (model_id,))
    await connection.commit()


async def count_model_references(
    connection: aiosqlite.Connection, model_id: str
) -> dict[str, int]:
    """统计专家与知识库对该模型的引用数，删除前用于拦截。"""
    experts = await connection.execute(
        "SELECT COUNT(*) FROM experts WHERE model_id = ?", (model_id,)
    )
    kbs = await connection.execute(
        "SELECT COUNT(*) FROM knowledge_bases WHERE embedding_model_id = ?", (model_id,)
    )
    expert_row = await experts.fetchone()
    kb_row = await kbs.fetchone()
    return {
        "experts": int(expert_row[0]) if expert_row else 0,
        "knowledge_bases": int(kb_row[0]) if kb_row else 0,
    }
