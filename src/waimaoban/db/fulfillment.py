"""订单履约与客诉闭环数据访问。

对应 FR-22〔PRD〕。放单前置检查（尾款未到账即拦截）在 service 层实现。
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

import aiosqlite


@dataclass(frozen=True)
class OrderRecord:
    id: str
    owner_id: str
    customer_id: str
    order_no: str
    product: str
    amount: str
    currency: str
    stage: str
    payment_status: str
    delivery_date: str
    notes: str
    created_at: str


@dataclass(frozen=True)
class MilestoneRecord:
    id: str
    order_id: str
    key: str
    label: str
    status: str
    completed_at: str
    note: str


@dataclass(frozen=True)
class ComplaintRecord:
    id: str
    owner_id: str
    order_id: str
    customer_id: str
    title: str
    category: str
    impact: str
    status: str
    resolution: str
    reply_draft: str
    closed_at: str
    created_at: str


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _new_id() -> str:
    return str(uuid.uuid4())


def _order(row: aiosqlite.Row) -> OrderRecord:
    return OrderRecord(
        id=str(row["id"]),
        owner_id=str(row["owner_id"]),
        customer_id=str(row["customer_id"]),
        order_no=str(row["order_no"]),
        product=str(row["product"]),
        amount=str(row["amount"]),
        currency=str(row["currency"]),
        stage=str(row["stage"]),
        payment_status=str(row["payment_status"]),
        delivery_date=str(row["delivery_date"]),
        notes=str(row["notes"]),
        created_at=str(row["created_at"]),
    )


def _milestone(row: aiosqlite.Row) -> MilestoneRecord:
    return MilestoneRecord(
        id=str(row["id"]),
        order_id=str(row["order_id"]),
        key=str(row["key"]),
        label=str(row["label"]),
        status=str(row["status"]),
        completed_at=str(row["completed_at"]),
        note=str(row["note"]),
    )


def _complaint(row: aiosqlite.Row) -> ComplaintRecord:
    return ComplaintRecord(
        id=str(row["id"]),
        owner_id=str(row["owner_id"]),
        order_id=str(row["order_id"]),
        customer_id=str(row["customer_id"]),
        title=str(row["title"]),
        category=str(row["category"]),
        impact=str(row["impact"]),
        status=str(row["status"]),
        resolution=str(row["resolution"]),
        reply_draft=str(row["reply_draft"]),
        closed_at=str(row["closed_at"]),
        created_at=str(row["created_at"]),
    )


# ---------- 订单 ----------

async def insert_order(
    connection: aiosqlite.Connection,
    owner_id: str,
    *,
    order_no: str,
    product: str = "",
    amount: str = "",
    currency: str = "USD",
    customer_id: str = "",
    delivery_date: str = "",
    notes: str = "",
    milestones: list[tuple[str, str]] | None = None,
) -> str:
    """新建订单并铺开里程碑节点。"""
    order_id = _new_id()
    now = _now()
    await connection.execute(
        """
        INSERT INTO orders (
            id, owner_id, customer_id, order_no, product, amount, currency,
            stage, payment_status, delivery_date, notes, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            order_id,
            owner_id,
            customer_id,
            order_no,
            product,
            amount,
            currency,
            "已下单",
            "未收款",
            delivery_date,
            notes,
            now,
        ),
    )
    for key, label in milestones or []:
        await connection.execute(
            """
            INSERT INTO order_milestones (id, order_id, `key`, label, status, completed_at, note)
            VALUES (?, ?, ?, ?, 'pending', '', '')
            """,
            (_new_id(), order_id, key, label),
        )
    await connection.commit()
    return order_id


async def get_order(
    connection: aiosqlite.Connection,
    owner_id: str,
    order_id: str,
) -> OrderRecord | None:
    """按 id 取订单。"""
    cursor = await connection.execute(
        "SELECT * FROM orders WHERE id = ? AND owner_id = ?",
        (order_id, owner_id),
    )
    row = await cursor.fetchone()
    return _order(row) if row is not None else None


async def list_orders(
    connection: aiosqlite.Connection,
    owner_id: str,
) -> list[OrderRecord]:
    """列出订单。"""
    cursor = await connection.execute(
        "SELECT * FROM orders WHERE owner_id = ? ORDER BY created_at DESC",
        (owner_id,),
    )
    return [_order(row) for row in await cursor.fetchall()]


async def update_order(
    connection: aiosqlite.Connection,
    owner_id: str,
    order_id: str,
    *,
    stage: str | None = None,
    payment_status: str | None = None,
    notes: str | None = None,
) -> bool:
    """更新订单字段。返回是否命中。"""
    fields: list[str] = []
    values: list[object] = []
    if stage is not None:
        fields.append("stage = ?")
        values.append(stage)
    if payment_status is not None:
        fields.append("payment_status = ?")
        values.append(payment_status)
    if notes is not None:
        fields.append("notes = ?")
        values.append(notes)
    if not fields:
        return False
    values.extend([order_id, owner_id])
    cursor = await connection.execute(
        f"UPDATE orders SET {', '.join(fields)} WHERE id = ? AND owner_id = ?",
        tuple(values),
    )
    await connection.commit()
    return cursor.rowcount > 0


async def list_milestones(
    connection: aiosqlite.Connection,
    order_id: str,
) -> list[MilestoneRecord]:
    """列出订单的里程碑。"""
    cursor = await connection.execute(
        "SELECT * FROM order_milestones WHERE order_id = ?",
        (order_id,),
    )
    return [_milestone(row) for row in await cursor.fetchall()]


async def complete_milestone(
    connection: aiosqlite.Connection,
    owner_id: str,
    order_id: str,
    key: str,
    *,
    note: str = "",
) -> MilestoneRecord | None:
    """标记里程碑完成。"""
    cursor = await connection.execute(
        """
        UPDATE order_milestones
        SET status = 'done', completed_at = ?, note = ?
        WHERE order_id = ? AND `key` = ?
          AND order_id IN (SELECT id FROM orders WHERE id = ? AND owner_id = ?)
        """,
        (_now(), note, order_id, key, order_id, owner_id),
    )
    await connection.commit()
    if cursor.rowcount == 0:
        return None
    cursor = await connection.execute(
        "SELECT * FROM order_milestones WHERE order_id = ? AND `key` = ?",
        (order_id, key),
    )
    row = await cursor.fetchone()
    return _milestone(row) if row is not None else None


# ---------- 客诉 ----------

async def insert_complaint(
    connection: aiosqlite.Connection,
    owner_id: str,
    *,
    title: str,
    category: str = "品质",
    impact: str = "",
    order_id: str = "",
    customer_id: str = "",
) -> str:
    """登记客诉。"""
    complaint_id = _new_id()
    await connection.execute(
        """
        INSERT INTO complaints (
            id, owner_id, order_id, customer_id, title, category, impact,
            status, resolution, reply_draft, closed_at, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, '', '', '', ?)
        """,
        (
            complaint_id,
            owner_id,
            order_id,
            customer_id,
            title,
            category,
            impact,
            "已登记",
            _now(),
        ),
    )
    await connection.commit()
    return complaint_id


async def get_complaint(
    connection: aiosqlite.Connection,
    owner_id: str,
    complaint_id: str,
) -> ComplaintRecord | None:
    """按 id 取客诉。"""
    cursor = await connection.execute(
        "SELECT * FROM complaints WHERE id = ? AND owner_id = ?",
        (complaint_id, owner_id),
    )
    row = await cursor.fetchone()
    return _complaint(row) if row is not None else None


async def list_complaints(
    connection: aiosqlite.Connection,
    owner_id: str,
) -> list[ComplaintRecord]:
    """列出客诉。"""
    cursor = await connection.execute(
        "SELECT * FROM complaints WHERE owner_id = ? ORDER BY created_at DESC",
        (owner_id,),
    )
    return [_complaint(row) for row in await cursor.fetchall()]


async def update_complaint(
    connection: aiosqlite.Connection,
    owner_id: str,
    complaint_id: str,
    *,
    status: str | None = None,
    resolution: str | None = None,
    reply_draft: str | None = None,
    impact: str | None = None,
) -> bool:
    """更新客诉字段。"""
    fields: list[str] = []
    values: list[object] = []
    if status is not None:
        fields.append("status = ?")
        values.append(status)
    if resolution is not None:
        fields.append("resolution = ?")
        values.append(resolution)
    if reply_draft is not None:
        fields.append("reply_draft = ?")
        values.append(reply_draft)
    if impact is not None:
        fields.append("impact = ?")
        values.append(impact)
    if not fields:
        return False
    if status == "已关闭":
        fields.append("closed_at = ?")
        values.append(_now())
    values.extend([complaint_id, owner_id])
    cursor = await connection.execute(
        f"UPDATE complaints SET {', '.join(fields)} WHERE id = ? AND owner_id = ?",
        tuple(values),
    )
    await connection.commit()
    return cursor.rowcount > 0


async def insert_complaint_action(
    connection: aiosqlite.Connection,
    complaint_id: str,
    *,
    action: str,
    detail: str = "",
) -> str:
    """写入客诉闭环动作。"""
    action_id = _new_id()
    await connection.execute(
        "INSERT INTO complaint_actions (id, complaint_id, action, detail, created_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (action_id, complaint_id, action, detail, _now()),
    )
    await connection.commit()
    return action_id


async def list_complaint_actions(
    connection: aiosqlite.Connection,
    complaint_id: str,
) -> list[dict[str, str]]:
    """列出客诉的闭环动作。"""
    cursor = await connection.execute(
        "SELECT * FROM complaint_actions WHERE complaint_id = ? ORDER BY created_at",
        (complaint_id,),
    )
    return [
        {
            "id": str(row["id"]),
            "action": str(row["action"]),
            "detail": str(row["detail"]),
            "created_at": str(row["created_at"]),
        }
        for row in await cursor.fetchall()
    ]
