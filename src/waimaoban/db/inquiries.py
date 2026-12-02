"""询盘按所属用户读写。"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

import aiosqlite


@dataclass(frozen=True)
class InquiryRecord:
    id: str
    owner_id: str
    company: str
    country: str
    source: str
    salesperson: str
    summary: str
    status: str
    created_at: str
    updated_at: str


def _inquiry(row: aiosqlite.Row) -> InquiryRecord:
    return InquiryRecord(
        id=str(row["id"]),
        owner_id=str(row["owner_id"]),
        company=str(row["company"]),
        country=str(row["country"]),
        source=str(row["source"]),
        salesperson=str(row["salesperson"]),
        summary=str(row["summary"]),
        status=str(row["status"]),
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
    )


async def insert_inquiry(
    connection: aiosqlite.Connection,
    *,
    owner_id: str,
    company: str,
    country: str,
    source: str,
    salesperson: str,
    summary: str,
    status: str,
) -> InquiryRecord:
    now = datetime.now(UTC).isoformat()
    record = InquiryRecord(
        id=str(uuid.uuid4()),
        owner_id=owner_id,
        company=company,
        country=country,
        source=source,
        salesperson=salesperson,
        summary=summary,
        status=status,
        created_at=now,
        updated_at=now,
    )
    await connection.execute(
        """
        INSERT INTO inquiries (
            id, owner_id, company, country, source, salesperson, summary, status,
            created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            record.id,
            record.owner_id,
            record.company,
            record.country,
            record.source,
            record.salesperson,
            record.summary,
            record.status,
            record.created_at,
            record.updated_at,
        ),
    )
    await connection.commit()
    return record


async def list_inquiries(
    connection: aiosqlite.Connection,
    owner_id: str | None,
    *,
    status: str = "",
    country: str = "",
    source: str = "",
    salesperson: str = "",
) -> list[InquiryRecord]:
    clauses = ["1 = 1"]
    params: list[str] = []
    if owner_id is not None:
        clauses.append("owner_id = ?")
        params.append(owner_id)
    for column, value in (
        ("status", status),
        ("country", country),
        ("source", source),
        ("salesperson", salesperson),
    ):
        if value:
            clauses.append(f"{column} = ?")
            params.append(value)
    cursor = await connection.execute(
        f"""
        SELECT * FROM inquiries
        WHERE {" AND ".join(clauses)}
        ORDER BY updated_at DESC, id
        """,
        params,
    )
    rows = await cursor.fetchall()
    return [_inquiry(row) for row in rows]


async def get_inquiry(
    connection: aiosqlite.Connection,
    inquiry_id: str,
    owner_id: str | None,
) -> InquiryRecord | None:
    if owner_id is None:
        cursor = await connection.execute("SELECT * FROM inquiries WHERE id = ?", (inquiry_id,))
    else:
        cursor = await connection.execute(
            "SELECT * FROM inquiries WHERE id = ? AND owner_id = ?",
            (inquiry_id, owner_id),
        )
    row = await cursor.fetchone()
    if row is None:
        return None
    return _inquiry(row)


async def update_inquiry(
    connection: aiosqlite.Connection,
    record: InquiryRecord,
) -> InquiryRecord:
    updated = InquiryRecord(
        id=record.id,
        owner_id=record.owner_id,
        company=record.company,
        country=record.country,
        source=record.source,
        salesperson=record.salesperson,
        summary=record.summary,
        status=record.status,
        created_at=record.created_at,
        updated_at=datetime.now(UTC).isoformat(),
    )
    await connection.execute(
        """
        UPDATE inquiries
        SET company = ?, country = ?, source = ?, salesperson = ?, summary = ?,
            status = ?, updated_at = ?
        WHERE id = ?
        """,
        (
            updated.company,
            updated.country,
            updated.source,
            updated.salesperson,
            updated.summary,
            updated.status,
            updated.updated_at,
            updated.id,
        ),
    )
    await connection.commit()
    return updated
