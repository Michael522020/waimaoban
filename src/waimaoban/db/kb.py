"""知识库、文档和分块。"""

from __future__ import annotations

import json
import struct
from dataclasses import dataclass
from typing import Any

import aiosqlite


@dataclass(frozen=True)
class KnowledgeBaseRecord:
    id: str
    name: str
    owner_id: str | None
    shared: bool
    embedding_model_id: str
    embed_dim: int
    created_at: str


@dataclass(frozen=True)
class KbDocRecord:
    id: str
    kb_id: str
    file: str
    hash: str
    owner_id: str | None
    created_at: str
    status: str = "pending"
    job_id: str = ""
    error: str = ""
    filename: str = ""


@dataclass(frozen=True)
class KbChunkRecord:
    doc_id: str
    seq: int
    text: str
    vector: list[float]
    filename: str


def _base(row: aiosqlite.Row) -> KnowledgeBaseRecord:
    owner = row["owner_id"]
    return KnowledgeBaseRecord(
        id=str(row["id"]),
        name=str(row["name"]),
        owner_id=str(owner) if owner else None,
        shared=bool(row["shared"]),
        embedding_model_id=str(row["embedding_model_id"] or ""),
        embed_dim=int(row["embed_dim"] or 0),
        created_at=str(row["created_at"]),
    )


def _doc(row: aiosqlite.Row) -> KbDocRecord:
    owner = row["owner_id"]
    keys = set(row.keys())
    return KbDocRecord(
        id=str(row["id"]),
        kb_id=str(row["kb_id"]),
        file=str(row["file"]),
        hash=str(row["hash"]),
        owner_id=str(owner) if owner else None,
        created_at=str(row["created_at"]),
        status=str(row["status"]) if "status" in keys and row["status"] else "pending",
        job_id=str(row["job_id"]) if "job_id" in keys and row["job_id"] else "",
        error=str(row["error"]) if "error" in keys and row["error"] else "",
        filename=str(row["filename"]) if "filename" in keys and row["filename"] else "",
    )


async def insert_knowledge_base(
    connection: aiosqlite.Connection,
    record: KnowledgeBaseRecord,
) -> None:
    await connection.execute(
        """
        INSERT INTO knowledge_bases (
            id, name, owner_id, shared, embedding_model_id, embed_dim, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            record.id,
            record.name,
            record.owner_id,
            1 if record.shared else 0,
            record.embedding_model_id,
            record.embed_dim,
            record.created_at,
        ),
    )
    await connection.commit()


async def list_knowledge_bases(
    connection: aiosqlite.Connection,
    viewer_id: str | None,
) -> list[KnowledgeBaseRecord]:
    """管理员看全部。普通用户看自己的，以及别人共享出来的。"""
    if viewer_id is None:
        cursor = await connection.execute(
            "SELECT * FROM knowledge_bases ORDER BY created_at, id"
        )
    else:
        cursor = await connection.execute(
            """
            SELECT * FROM knowledge_bases
            WHERE owner_id = ? OR shared = 1
            ORDER BY created_at, id
            """,
            (viewer_id,),
        )
    rows = await cursor.fetchall()
    return [_base(row) for row in rows]


async def get_knowledge_base(
    connection: aiosqlite.Connection,
    kb_id: str,
    viewer_id: str | None,
) -> KnowledgeBaseRecord | None:
    if viewer_id is None:
        cursor = await connection.execute(
            "SELECT * FROM knowledge_bases WHERE id = ?",
            (kb_id,),
        )
    else:
        cursor = await connection.execute(
            """
            SELECT * FROM knowledge_bases
            WHERE id = ? AND (owner_id = ? OR shared = 1)
            """,
            (kb_id, viewer_id),
        )
    row = await cursor.fetchone()
    if row is None:
        return None
    return _base(row)


async def set_knowledge_base_shared(
    connection: aiosqlite.Connection,
    kb_id: str,
    shared: bool,
) -> None:
    await connection.execute(
        "UPDATE knowledge_bases SET shared = ? WHERE id = ?",
        (1 if shared else 0, kb_id),
    )
    await connection.commit()


async def set_embed_dim(connection: aiosqlite.Connection, kb_id: str, embed_dim: int) -> None:
    await connection.execute(
        "UPDATE knowledge_bases SET embed_dim = ? WHERE id = ?",
        (embed_dim, kb_id),
    )
    await connection.commit()


async def insert_kb_doc(connection: aiosqlite.Connection, record: KbDocRecord) -> None:
    await connection.execute(
        """
        INSERT INTO kb_docs (
            id, kb_id, file, hash, owner_id, created_at, status, job_id, error, filename
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            record.id,
            record.kb_id,
            record.file,
            record.hash,
            record.owner_id,
            record.created_at,
            record.status,
            record.job_id,
            record.error,
            record.filename,
        ),
    )
    await connection.commit()


async def list_kb_docs(
    connection: aiosqlite.Connection,
    viewer_id: str | None,
    *,
    kb_id: str | None = None,
) -> list[KbDocRecord]:
    """viewer_id 为空表示管理员查看全部，否则只返回该用户的文档。"""
    clauses: list[str] = []
    values: list[object] = []
    if viewer_id is not None:
        clauses.append("owner_id = ?")
        values.append(viewer_id)
    if kb_id is not None:
        clauses.append("kb_id = ?")
        values.append(kb_id)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    cursor = await connection.execute(
        f"SELECT * FROM kb_docs {where} ORDER BY created_at, id",
        tuple(values),
    )
    rows = await cursor.fetchall()
    return [_doc(row) for row in rows]


async def list_docs_for_base(connection: aiosqlite.Connection, kb_id: str) -> list[KbDocRecord]:
    cursor = await connection.execute(
        "SELECT * FROM kb_docs WHERE kb_id = ? ORDER BY created_at, id",
        (kb_id,),
    )
    rows = await cursor.fetchall()
    return [_doc(row) for row in rows]


async def get_kb_doc(connection: aiosqlite.Connection, doc_id: str) -> KbDocRecord | None:
    cursor = await connection.execute("SELECT * FROM kb_docs WHERE id = ?", (doc_id,))
    row = await cursor.fetchone()
    if row is None:
        return None
    return _doc(row)


async def find_doc_by_hash(
    connection: aiosqlite.Connection,
    kb_id: str,
    digest: str,
) -> KbDocRecord | None:
    cursor = await connection.execute(
        """
        SELECT * FROM kb_docs
        WHERE kb_id = ? AND hash = ?
        ORDER BY created_at DESC
        LIMIT 1
        """,
        (kb_id, digest),
    )
    row = await cursor.fetchone()
    if row is None:
        return None
    return _doc(row)


async def get_doc_by_job(connection: aiosqlite.Connection, job_id: str) -> KbDocRecord | None:
    cursor = await connection.execute("SELECT * FROM kb_docs WHERE job_id = ?", (job_id,))
    row = await cursor.fetchone()
    if row is None:
        return None
    return _doc(row)


async def set_doc_status(
    connection: aiosqlite.Connection,
    doc_id: str,
    status: str,
    error: str = "",
) -> None:
    await connection.execute(
        "UPDATE kb_docs SET status = ?, error = ? WHERE id = ?",
        (status, error, doc_id),
    )
    await connection.commit()


async def replace_chunks(
    connection: aiosqlite.Connection,
    doc_id: str,
    chunks: list[tuple[int, list[float], str]],
) -> None:
    await connection.execute("DELETE FROM kb_chunks WHERE doc_id = ?", (doc_id,))
    await connection.executemany(
        "INSERT INTO kb_chunks (doc_id, seq, vec, text) VALUES (?, ?, ?, ?)",
        [(doc_id, seq, pack_vector(vector), text) for seq, vector, text in chunks],
    )
    await connection.commit()


async def list_chunks_for_base(
    connection: aiosqlite.Connection,
    kb_id: str,
) -> list[KbChunkRecord]:
    cursor = await connection.execute(
        """
        SELECT c.doc_id, c.seq, c.vec, c.text, d.filename
        FROM kb_chunks AS c
        JOIN kb_docs AS d ON d.id = c.doc_id
        WHERE d.kb_id = ? AND d.status = 'done'
        ORDER BY c.doc_id, c.seq
        """,
        (kb_id,),
    )
    rows = await cursor.fetchall()
    records: list[KbChunkRecord] = []
    for row in rows:
        records.append(
            KbChunkRecord(
                doc_id=str(row["doc_id"]),
                seq=int(row["seq"]),
                text=str(row["text"]),
                vector=unpack_vector(row["vec"]),
                filename=str(row["filename"] or ""),
            )
        )
    return records


async def delete_kb_doc(connection: aiosqlite.Connection, doc_id: str) -> None:
    await connection.execute("DELETE FROM kb_chunks WHERE doc_id = ?", (doc_id,))
    await connection.execute("DELETE FROM kb_docs WHERE id = ?", (doc_id,))
    await connection.commit()


async def list_open_docs(connection: aiosqlite.Connection) -> list[KbDocRecord]:
    cursor = await connection.execute(
        """
        SELECT * FROM kb_docs
        WHERE status IN ('pending', 'running')
        ORDER BY created_at, id
        """
    )
    rows = await cursor.fetchall()
    return [_doc(row) for row in rows]


def pack_vector(vector: list[float]) -> bytes:
    return struct.pack(f"<{len(vector)}f", *vector)


def unpack_vector(blob: object) -> list[float]:
    if not isinstance(blob, (bytes, bytearray)) or not blob:
        return []
    count = len(blob) // 4
    return list(struct.unpack(f"<{count}f", blob[: count * 4]))


def dumps_index(dim: int, chunks: list[dict[str, Any]]) -> str:
    return json.dumps({"dim": dim, "chunks": chunks}, ensure_ascii=False)
