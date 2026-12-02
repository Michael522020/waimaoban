"""询盘、客户档案与分类结果数据访问。

对应 FR-21〔PRD〕。分类与背调由 service 层判定，这里负责读写。
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

import aiosqlite


@dataclass(frozen=True)
class InquiryFlowRecord:
    """询盘记录（含 v2.1 的旧看板字段，与新版合表读取）。"""

    id: str
    owner_id: str
    source: str
    channel: str
    company: str
    contact_name: str
    country: str
    subject: str
    body: str
    language: str
    inquiry_type: str
    type_reason: str
    type_confidence: float
    salesperson: str
    status: str
    customer_id: str
    background: str
    background_missing: tuple[str, ...]
    first_seen_at: str
    responded_at: str
    created_at: str


@dataclass(frozen=True)
class CustomerProfile:
    id: str
    owner_id: str
    company: str
    contact_name: str
    country: str
    source: str
    grade: str
    interests: str
    notes: str
    created_at: str


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _new_id() -> str:
    return str(uuid.uuid4())


def _inquiry(row: aiosqlite.Row) -> InquiryFlowRecord:
    return InquiryFlowRecord(
        id=str(row["id"]),
        owner_id=str(row["owner_id"]),
        source=str(row["source"]),
        channel=str(row["channel"]),
        company=str(row["company"]),
        contact_name=str(row["contact_name"]),
        country=str(row["country"]),
        subject=str(row["subject"]),
        body=str(row["body"]),
        language=str(row["language"]),
        inquiry_type=str(row["inquiry_type"]),
        type_reason=str(row["type_reason"]),
        type_confidence=float(row["type_confidence"]),
        salesperson=str(row["salesperson"]),
        status=str(row["status"]),
        customer_id=str(row["customer_id"]),
        background=str(row["background"]),
        background_missing=tuple(json.loads(row["background_missing"])),
        first_seen_at=str(row["first_seen_at"]),
        responded_at=str(row["responded_at"]),
        created_at=str(row["created_at"]),
    )


def _customer(row: aiosqlite.Row) -> CustomerProfile:
    return CustomerProfile(
        id=str(row["id"]),
        owner_id=str(row["owner_id"]),
        company=str(row["company"]),
        contact_name=str(row["contact_name"]),
        country=str(row["country"]),
        source=str(row["source"]),
        grade=str(row["grade"]),
        interests=str(row["interests"]),
        notes=str(row["notes"]),
        created_at=str(row["created_at"]),
    )


async def insert_inquiry(
    connection: aiosqlite.Connection,
    owner_id: str,
    *,
    source: str = "",
    channel: str = "",
    company: str = "",
    contact_name: str = "",
    country: str = "",
    subject: str = "",
    body: str = "",
    language: str = "",
    salesperson: str = "",
    first_seen_at: str = "",
    summary: str = "",
) -> str:
    """登记一条询盘。"""
    inquiry_id = _new_id()
    now = _now()
    await connection.execute(
        """
        INSERT INTO inquiries (
            id, owner_id, source, channel, company, contact_name, country,
            subject, body, language, inquiry_type, type_reason, type_confidence,
            salesperson, status, customer_id, background, background_missing,
            first_seen_at, responded_at, summary, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'unknown', '', 0, ?, '待处理', '', '', '[]',
                  ?, '', ?, ?, ?)
        """,
        (
            inquiry_id,
            owner_id,
            source,
            channel,
            company,
            contact_name,
            country,
            subject,
            body,
            language,
            salesperson,
            first_seen_at or now,
            summary,
            now,
            now,
        ),
    )
    await connection.commit()
    return inquiry_id


async def get_inquiry(
    connection: aiosqlite.Connection,
    owner_id: str,
    inquiry_id: str,
) -> InquiryFlowRecord | None:
    """按 id 取询盘。"""
    cursor = await connection.execute(
        "SELECT * FROM inquiries WHERE id = ? AND owner_id = ?",
        (inquiry_id, owner_id),
    )
    row = await cursor.fetchone()
    return _inquiry(row) if row is not None else None


async def list_inquiry_flows(
    connection: aiosqlite.Connection,
    owner_id: str,
    *,
    status: str = "",
    inquiry_type: str = "",
    country: str = "",
) -> list[InquiryFlowRecord]:
    """列出询盘（可筛选）。"""
    clauses = ["owner_id = ?"]
    values: list[object] = [owner_id]
    if status:
        clauses.append("status = ?")
        values.append(status)
    if inquiry_type:
        clauses.append("inquiry_type = ?")
        values.append(inquiry_type)
    if country:
        clauses.append("country = ?")
        values.append(country)
    cursor = await connection.execute(
        f"SELECT * FROM inquiries WHERE {' AND '.join(clauses)} ORDER BY created_at DESC",
        tuple(values),
    )
    return [_inquiry(row) for row in await cursor.fetchall()]


async def update_inquiry(
    connection: aiosqlite.Connection,
    owner_id: str,
    inquiry_id: str,
    *,
    inquiry_type: str | None = None,
    type_reason: str | None = None,
    type_confidence: float | None = None,
    status: str | None = None,
    background: str | None = None,
    background_missing: list[str] | None = None,
    customer_id: str | None = None,
    responded_at: str | None = None,
) -> bool:
    """更新询盘字段。"""
    fields: list[str] = []
    values: list[object] = []
    if inquiry_type is not None:
        fields.append("inquiry_type = ?")
        values.append(inquiry_type)
    if type_reason is not None:
        fields.append("type_reason = ?")
        values.append(type_reason)
    if type_confidence is not None:
        fields.append("type_confidence = ?")
        values.append(type_confidence)
    if status is not None:
        fields.append("status = ?")
        values.append(status)
    if background is not None:
        fields.append("background = ?")
        values.append(background)
    if background_missing is not None:
        fields.append("background_missing = ?")
        values.append(json.dumps(background_missing, ensure_ascii=False))
    if customer_id is not None:
        fields.append("customer_id = ?")
        values.append(customer_id)
    if responded_at is not None:
        fields.append("responded_at = ?")
        values.append(responded_at)
    if not fields:
        return False
    values.extend([inquiry_id, owner_id])
    cursor = await connection.execute(
        f"UPDATE inquiries SET {', '.join(fields)} WHERE id = ? AND owner_id = ?",
        tuple(values),
    )
    await connection.commit()
    return cursor.rowcount > 0


async def unanswered_inquiries(
    connection: aiosqlite.Connection,
    owner_id: str,
    *,
    before: str,
) -> list[InquiryFlowRecord]:
    """查超时未响应的询盘（用于 SLA 提醒）。"""
    cursor = await connection.execute(
        """
        SELECT * FROM inquiries
        WHERE owner_id = ? AND responded_at = '' AND status = '待处理' AND first_seen_at <= ?
        ORDER BY first_seen_at
        """,
        (owner_id, before),
    )
    return [_inquiry(row) for row in await cursor.fetchall()]


# ---------- 客户档案 ----------

async def insert_customer(
    connection: aiosqlite.Connection,
    owner_id: str,
    *,
    company: str,
    contact_name: str = "",
    country: str = "",
    source: str = "",
    grade: str = "C",
    interests: str = "",
    notes: str = "",
) -> str:
    """新建客户档案。"""
    customer_id = _new_id()
    await connection.execute(
        """
        INSERT INTO customer_profiles (
            id, owner_id, company, contact_name, country, source, grade,
            interests, notes, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            customer_id,
            owner_id,
            company,
            contact_name,
            country,
            source,
            grade,
            interests,
            notes,
            _now(),
        ),
    )
    await connection.commit()
    return customer_id


async def get_customer(
    connection: aiosqlite.Connection,
    owner_id: str,
    customer_id: str,
) -> CustomerProfile | None:
    """按 id 取客户档案。"""
    cursor = await connection.execute(
        "SELECT * FROM customer_profiles WHERE id = ? AND owner_id = ?",
        (customer_id, owner_id),
    )
    row = await cursor.fetchone()
    return _customer(row) if row is not None else None


async def list_customers(
    connection: aiosqlite.Connection,
    owner_id: str,
) -> list[CustomerProfile]:
    """列出客户档案。"""
    cursor = await connection.execute(
        "SELECT * FROM customer_profiles WHERE owner_id = ? ORDER BY created_at DESC",
        (owner_id,),
    )
    return [_customer(row) for row in await cursor.fetchall()]
