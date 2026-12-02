"""外贸全流程能力端点：开发信、询盘、订单履约、客诉闭环。

对应 FR-20 / FR-21 / FR-22〔PRD〕。
三条硬约束：
- 开发信与询盘回复**必须人工确认后发送**；
- 尾款未确认到账时放单**必须被拦截**（fail-closed）；
- 背调数据源不可用时**明确标注缺失**，禁止编造。
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from waimaoban.api.deps import CurrentUser, database_of, record_audit
from waimaoban.db.devmail import (
    count_sends_by_contact,
    count_sent_today,
    delete_sequence,
    get_contact,
    insert_contact,
    insert_send,
    insert_sequence,
    list_contacts,
    list_sends,
    list_sequences,
    list_steps,
    sequence_contact_ids,
)
from waimaoban.db.fulfillment import (
    complete_milestone,
    get_complaint,
    get_order,
    insert_complaint,
    insert_complaint_action,
    insert_order,
    list_complaint_actions,
    list_complaints,
    list_milestones,
    list_orders,
    update_complaint,
    update_order,
)
from waimaoban.db.inquiry_flow import (
    get_inquiry,
    insert_inquiry,
    list_customers,
    list_inquiry_flows,
    update_inquiry,
)
from waimaoban.errors import ConfigError
from waimaoban.trade.devmail import (
    DAILY_SEND_LIMIT,
    PER_CONTACT_LIMIT,
    check_draft,
    fill_placeholders,
    find_placeholders,
    suggest_send_slot,
    summarize_effectiveness,
)
from waimaoban.trade.fulfillment import (
    COMPLAINT_CATEGORIES,
    build_archive_index,
    build_complaint_plan,
    build_complaint_reply,
    build_first_article_note,
    build_inspection_note,
    build_milestone_plan,
    check_release,
)
from waimaoban.trade.inquiry import (
    TYPE_LABELS,
    build_background_brief,
    build_reply_frame,
    classify_inquiry,
    grade_customer,
    mentions_quantity,
)

router = APIRouter()


class ContactCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    company: str
    contact_name: str = ""
    country: str = ""
    timezone: str = "UTC"
    email: str = ""
    language: str = "en"
    notes: str = ""


class SequenceCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str
    contact_ids: list[str] = []
    steps: list[dict[str, object]] = []


class DraftCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    contact_id: str
    subject_template: str = ""
    body_template: str = ""
    language: str = "en"
    values: dict[str, str] = {}


class SendCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    contact_id: str
    sequence_id: str = ""
    step_index: int = 0
    subject: str = ""
    body: str = ""
    language: str = "en"
    confirmed: bool = False
    values: dict[str, str] = {}


class InquiryCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    source: str = ""
    channel: str = ""
    company: str = ""
    contact_name: str = ""
    country: str = ""
    subject: str = ""
    body: str = ""
    language: str = ""
    salesperson: str = ""


class BackgroundRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    available_dimensions: list[str] = []
    known_facts: dict[str, str] = {}


class ReplyDraftRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    questions: list[str] = []


class InquirySend(BaseModel):
    model_config = ConfigDict(extra="ignore")

    reply: str
    confirmed: bool = False


class OrderCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    order_no: str
    product: str = ""
    amount: str = ""
    currency: str = "USD"
    customer_id: str = ""
    delivery_date: str = ""
    notes: str = ""


class MilestoneComplete(BaseModel):
    model_config = ConfigDict(extra="ignore")

    note: str = ""


class OrderPatch(BaseModel):
    model_config = ConfigDict(extra="ignore")

    stage: str = ""
    payment_status: str = ""
    notes: str = ""


class ComplaintCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    title: str
    category: str = "品质"
    impact: str = ""
    order_id: str = ""
    customer_id: str = ""


class ComplaintResolution(BaseModel):
    model_config = ConfigDict(extra="ignore")

    resolution: str = ""
    reply_draft: str = ""


class ArchiveRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    customer: str = ""
    emails: list[str] = []
    quotes: list[str] = []
    contracts: list[str] = []
    documents: list[str] = []
    inspections: list[str] = []
    payments: list[str] = []


# ---------- FR-20 开发信 ----------

@router.get("/trade/devmail/contacts", response_model=None)
async def devmail_contacts(request: Request, user: CurrentUser) -> dict[str, object]:
    """联系人列表。"""
    async with database_of(request).acquire() as connection:
        contacts = await list_contacts(connection, user.id)
    return {
        "contacts": [
            {
                "id": item.id,
                "company": item.company,
                "contact_name": item.contact_name,
                "country": item.country,
                "timezone": item.timezone,
                "email": item.email,
                "language": item.language,
                "notes": item.notes,
                "created_at": item.created_at,
            }
            for item in contacts
        ]
    }


@router.post("/trade/devmail/contacts", response_model=None)
async def create_devmail_contact(
    request: Request,
    body: ContactCreate,
    user: CurrentUser,
) -> dict[str, object]:
    """新建联系人。"""
    company = body.company.strip()
    if not company:
        raise ConfigError("请填写公司名称")
    async with database_of(request).acquire() as connection:
        contact_id = await insert_contact(
            connection,
            user.id,
            company=company,
            contact_name=body.contact_name.strip(),
            country=body.country.strip(),
            timezone_name=body.timezone.strip() or "UTC",
            email=body.email.strip(),
            language=body.language.strip() or "en",
            notes=body.notes.strip(),
        )
    await record_audit(request, "devmail.contact.create", {"company": company}, user.id)
    return {"id": contact_id, "company": company}


@router.get("/trade/devmail/sequences", response_model=None)
async def devmail_sequences(request: Request, user: CurrentUser) -> dict[str, object]:
    """序列列表。"""
    async with database_of(request).acquire() as connection:
        sequences = await list_sequences(connection, user.id)
    return {
        "sequences": [
            {
                "id": item.id,
                "name": item.name,
                "status": item.status,
                "created_at": item.created_at,
            }
            for item in sequences
        ]
    }


@router.post("/trade/devmail/sequences", response_model=None)
async def create_devmail_sequence(
    request: Request,
    body: SequenceCreate,
    user: CurrentUser,
) -> dict[str, object]:
    """新建邮件序列。"""
    name = body.name.strip()
    if not name:
        raise ConfigError("请填写序列名称")
    if not body.steps:
        raise ConfigError("请至少配置一封跟进邮件")
    async with database_of(request).acquire() as connection:
        sequence_id = await insert_sequence(
            connection,
            user.id,
            name=name,
            contact_ids=body.contact_ids,
            steps=body.steps,
        )
    await record_audit(request, "devmail.sequence.create", {"name": name}, user.id)
    return {"id": sequence_id, "name": name}


@router.get("/trade/devmail/sequences/{sequence_id}", response_model=None)
async def devmail_sequence_detail(
    request: Request,
    sequence_id: str,
    user: CurrentUser,
) -> dict[str, object] | JSONResponse:
    """序列详情。"""
    async with database_of(request).acquire() as connection:
        steps = await list_steps(connection, sequence_id)
        contact_ids = await sequence_contact_ids(connection, sequence_id)
    if not steps and not contact_ids:
        return JSONResponse(
            status_code=404,
            content={"code": "not_found", "message": "序列不存在"},
        )
    return {
        "steps": [
            {
                "step_index": item.step_index,
                "day_offset": item.day_offset,
                "angle": item.angle,
                "subject": item.subject,
                "body": item.body,
            }
            for item in steps
        ],
        "contact_ids": contact_ids,
    }


@router.delete("/trade/devmail/sequences/{sequence_id}", response_model=None)
async def remove_devmail_sequence(
    request: Request,
    sequence_id: str,
    user: CurrentUser,
) -> dict[str, object] | JSONResponse:
    """删除序列。"""
    async with database_of(request).acquire() as connection:
        removed = await delete_sequence(connection, user.id, sequence_id)
    if not removed:
        return JSONResponse(
            status_code=404,
            content={"code": "not_found", "message": "序列不存在"},
        )
    await record_audit(request, "devmail.sequence.delete", {"id": sequence_id}, user.id)
    return {"deleted": True}


@router.post("/trade/devmail/drafts", response_model=None)
async def create_devmail_draft(
    request: Request,
    body: DraftCreate,
    user: CurrentUser,
) -> dict[str, object] | JSONResponse:
    """生成开发信草稿并做检查（占位符、风险措辞）。"""
    async with database_of(request).acquire() as connection:
        contact = await get_contact(connection, user.id, body.contact_id)
    if contact is None:
        return JSONResponse(
            status_code=404,
            content={"code": "not_found", "message": "联系人不存在"},
        )

    values = {
        **{
            "company": contact.company,
            "contact_name": contact.contact_name,
            "country": contact.country,
            "email": contact.email,
        },
        **body.values,
    }
    subject, missing_subject = fill_placeholders(body.subject_template, values)
    body_text, missing_body = fill_placeholders(body.body_template, values)
    missing = tuple(dict.fromkeys([*missing_subject, *missing_body]))
    check = check_draft(subject, body_text, values)
    slot = suggest_send_slot(contact.timezone)

    return {
        "subject": subject,
        "body": body_text,
        "language": body.language or contact.language,
        "placeholders": find_placeholders(f"{body.subject_template}\n{body.body_template}"),
        "missing_fields": list(missing),
        "risk_flags": list(check.risk_flags),
        "blocked": bool(missing),
        "suggested_send_at": slot.iso,
        "schedule_note": slot.moved_reason,
        "note": "本稿需人工确认后方可发送",
    }


@router.post("/trade/devmail/sends", response_model=None)
async def create_devmail_send(
    request: Request,
    body: SendCreate,
    user: CurrentUser,
) -> dict[str, object] | JSONResponse:
    """发送开发信。

    未确认、占位符未填、超过频次上限时一律拒绝（fail-closed）。
    """
    if not body.confirmed:
        return JSONResponse(
            status_code=422,
            content={
                "code": "devmail_not_confirmed",
                "message": "开发信尚未人工确认，不能发送",
            },
        )

    async with database_of(request).acquire() as connection:
        contact = await get_contact(connection, user.id, body.contact_id)
        if contact is None:
            return JSONResponse(
                status_code=404,
                content={"code": "not_found", "message": "联系人不存在"},
            )
        values = {
            "company": contact.company,
            "contact_name": contact.contact_name,
            "country": contact.country,
            **body.values,
        }
        subject, missing_subject = fill_placeholders(body.subject, values)
        body_text, missing_body = fill_placeholders(body.body, values)
        missing = tuple(dict.fromkeys([*missing_subject, *missing_body]))
        if missing:
            return JSONResponse(
                status_code=422,
                content={
                    "code": "devmail_placeholder_missing",
                    "message": "开发信还有未填写的占位符，请先补全后再发送",
                    "details": {"missing": list(missing)},
                },
            )

        already = await count_sends_by_contact(connection, user.id, body.contact_id)
        if already >= PER_CONTACT_LIMIT:
            return JSONResponse(
                status_code=422,
                content={
                    "code": "devmail_contact_limit",
                    "message": f"该联系人已发送 {already} 封，达到单客户频次上限",
                },
            )
        today = await count_sent_today(connection, user.id, _today_prefix())
        if today >= DAILY_SEND_LIMIT:
            return JSONResponse(
                status_code=422,
                content={
                    "code": "devmail_daily_limit",
                    "message": f"今日已发送 {today} 封，达到单日发送上限",
                },
            )

        check = check_draft(subject, body_text, values)
        slot = suggest_send_slot(contact.timezone)
        send_id = await insert_send(
            connection,
            user.id,
            contact_id=body.contact_id,
            sequence_id=body.sequence_id,
            step_index=body.step_index,
            subject=subject,
            body=body_text,
            language=body.language or contact.language,
            status="sent",
            scheduled_at=slot.iso,
            risk_flags=list(check.risk_flags),
        )

    await record_audit(
        request,
        "devmail.send",
        {"contact_id": body.contact_id, "risk_flags": len(check.risk_flags)},
        user.id,
    )
    return {
        "id": send_id,
        "status": "sent",
        "scheduled_at": slot.iso,
        "risk_flags": list(check.risk_flags),
    }


@router.get("/trade/devmail/stats", response_model=None)
async def devmail_stats(request: Request, user: CurrentUser) -> dict[str, object]:
    """开发信效果统计与改进建议。"""
    async with database_of(request).acquire() as connection:
        sends = await list_sends(connection, user.id)
    payload: list[dict[str, object]] = [
        {
            "delivered": item.delivered,
            "opened": item.opened,
            "clicked": item.clicked,
            "replied": item.replied,
            "bounced": item.bounced,
        }
        for item in sends
    ]
    return summarize_effectiveness(payload)


# ---------- FR-21 询盘处理 ----------

@router.get("/trade/inquiry-flow", response_model=None)
async def inquiry_flow_list(
    request: Request,
    user: CurrentUser,
    status: str = "",
    inquiry_type: str = "",
    country: str = "",
) -> dict[str, object]:
    """询盘列表（含分类判定）。"""
    async with database_of(request).acquire() as connection:
        rows = await list_inquiry_flows(
            connection, user.id, status=status, inquiry_type=inquiry_type, country=country
        )
    return {
        "inquiries": [
            {
                "id": item.id,
                "source": item.source,
                "channel": item.channel,
                "company": item.company,
                "contact_name": item.contact_name,
                "country": item.country,
                "subject": item.subject,
                "inquiry_type": item.inquiry_type,
                "type_label": TYPE_LABELS.get(item.inquiry_type, item.inquiry_type),
                "type_reason": item.type_reason,
                "type_confidence": item.type_confidence,
                "salesperson": item.salesperson,
                "status": item.status,
                "customer_id": item.customer_id,
                "background_missing": list(item.background_missing),
                "first_seen_at": item.first_seen_at,
                "responded_at": item.responded_at,
                "created_at": item.created_at,
            }
            for item in rows
        ]
    }


@router.post("/trade/inquiry-flow", response_model=None)
async def create_inquiry_flow(
    request: Request,
    body: InquiryCreate,
    user: CurrentUser,
) -> dict[str, object]:
    """登记询盘并自动分类。"""
    classification = classify_inquiry(body.subject, body.body)
    async with database_of(request).acquire() as connection:
        inquiry_id = await insert_inquiry(
            connection,
            user.id,
            source=body.source.strip(),
            channel=body.channel.strip(),
            company=body.company.strip(),
            contact_name=body.contact_name.strip(),
            country=body.country.strip(),
            subject=body.subject.strip(),
            body=body.body.strip(),
            language=body.language.strip(),
            salesperson=body.salesperson.strip(),
        )
    await record_audit(
        request,
        "inquiry.create",
        {"company": body.company, "type": classification.inquiry_type},
        user.id,
    )
    return {
        "id": inquiry_id,
        "inquiry_type": classification.inquiry_type,
        "type_label": TYPE_LABELS.get(classification.inquiry_type, classification.inquiry_type),
        "type_reason": classification.reason,
        "type_confidence": classification.confidence,
    }


@router.get("/trade/inquiry-flow/{inquiry_id}", response_model=None)
async def inquiry_flow_detail(
    request: Request,
    inquiry_id: str,
    user: CurrentUser,
) -> dict[str, object] | JSONResponse:
    """询盘详情。"""
    async with database_of(request).acquire() as connection:
        item = await get_inquiry(connection, user.id, inquiry_id)
    if item is None:
        return JSONResponse(
            status_code=404,
            content={"code": "not_found", "message": "询盘不存在"},
        )
    return {
        "id": item.id,
        "company": item.company,
        "contact_name": item.contact_name,
        "country": item.country,
        "subject": item.subject,
        "body": item.body,
        "inquiry_type": item.inquiry_type,
        "type_label": TYPE_LABELS.get(item.inquiry_type, item.inquiry_type),
        "type_reason": item.type_reason,
        "type_confidence": item.type_confidence,
        "status": item.status,
        "background": item.background,
        "background_missing": list(item.background_missing),
        "responded_at": item.responded_at,
    }


@router.post("/trade/inquiry-flow/{inquiry_id}/background", response_model=None)
async def inquiry_background(
    request: Request,
    inquiry_id: str,
    body: BackgroundRequest,
    user: CurrentUser,
) -> dict[str, object] | JSONResponse:
    """生成客户背调简报。数据源缺失的维度会逐项标注。"""
    async with database_of(request).acquire() as connection:
        item = await get_inquiry(connection, user.id, inquiry_id)
    if item is None:
        return JSONResponse(
            status_code=404,
            content={"code": "not_found", "message": "询盘不存在"},
        )
    brief = build_background_brief(
        company=item.company,
        country=item.country,
        source=item.source,
        known_facts=body.known_facts,
        available_dimensions=set(body.available_dimensions),
    )
    async with database_of(request).acquire() as connection:
        await update_inquiry(
            connection,
            user.id,
            inquiry_id,
            background=brief.summary,
            background_missing=list(brief.missing),
        )
    return {
        "summary": brief.summary,
        "missing": list(brief.missing),
        "note": "缺失维度未做任何推测，如需补全请接入数据源或人工补充",
    }


@router.post("/trade/inquiry-flow/{inquiry_id}/reply-draft", response_model=None)
async def inquiry_reply_draft(
    request: Request,
    inquiry_id: str,
    body: ReplyDraftRequest,
    user: CurrentUser,
) -> dict[str, object] | JSONResponse:
    """生成询盘回复草稿（不发送）。"""
    async with database_of(request).acquire() as connection:
        item = await get_inquiry(connection, user.id, inquiry_id)
    if item is None:
        return JSONResponse(
            status_code=404,
            content={"code": "not_found", "message": "询盘不存在"},
        )
    frame = build_reply_frame(
        inquiry_type=item.inquiry_type,
        company=item.company,
        questions=body.questions or None,
    )
    grade, grade_reason = grade_customer(
        country=item.country,
        inquiry_type=item.inquiry_type,
        has_quantity=mentions_quantity(item.body),
    )
    return {
        **frame,
        "grade": grade,
        "grade_reason": grade_reason,
    }


@router.post("/trade/inquiry-flow/{inquiry_id}/send", response_model=None)
async def inquiry_send(
    request: Request,
    inquiry_id: str,
    body: InquirySend,
    user: CurrentUser,
) -> dict[str, object] | JSONResponse:
    """发送询盘回复。未人工确认一律拒绝。"""
    if not body.confirmed:
        return JSONResponse(
            status_code=422,
            content={
                "code": "inquiry_reply_not_confirmed",
                "message": "回复尚未人工确认，不能发送",
            },
        )
    async with database_of(request).acquire() as connection:
        item = await get_inquiry(connection, user.id, inquiry_id)
        if item is None:
            return JSONResponse(
                status_code=404,
                content={"code": "not_found", "message": "询盘不存在"},
            )
        await update_inquiry(
            connection,
            user.id,
            inquiry_id,
            status="处理中",
            responded_at=_now(),
        )
    await record_audit(request, "inquiry.reply", {"id": inquiry_id}, user.id)
    return {"sent": True, "reply": body.reply}


@router.post("/trade/inquiry-flow/{inquiry_id}/archive", response_model=None)
async def inquiry_archive(
    request: Request,
    inquiry_id: str,
    user: CurrentUser,
) -> dict[str, object] | JSONResponse:
    """归档询盘（不删除原始来信）。"""
    async with database_of(request).acquire() as connection:
        item = await get_inquiry(connection, user.id, inquiry_id)
        if item is None:
            return JSONResponse(
                status_code=404,
                content={"code": "not_found", "message": "询盘不存在"},
            )
        await update_inquiry(connection, user.id, inquiry_id, status="已流失")
    await record_audit(request, "inquiry.archive", {"id": inquiry_id}, user.id)
    return {"archived": True, "note": "已归档，客户原始来信保留未删除"}


@router.get("/trade/customers", response_model=None)
async def customer_list(request: Request, user: CurrentUser) -> dict[str, object]:
    """客户档案列表。"""
    async with database_of(request).acquire() as connection:
        customers = await list_customers(connection, user.id)
    return {
        "customers": [
            {
                "id": item.id,
                "company": item.company,
                "contact_name": item.contact_name,
                "country": item.country,
                "source": item.source,
                "grade": item.grade,
                "interests": item.interests,
                "notes": item.notes,
                "created_at": item.created_at,
            }
            for item in customers
        ]
    }


# ---------- FR-22 订单与客诉 ----------

@router.get("/trade/orders", response_model=None)
async def order_list(request: Request, user: CurrentUser) -> dict[str, object]:
    """订单台账。"""
    async with database_of(request).acquire() as connection:
        orders = await list_orders(connection, user.id)
    return {
        "orders": [
            {
                "id": item.id,
                "order_no": item.order_no,
                "product": item.product,
                "amount": item.amount,
                "currency": item.currency,
                "stage": item.stage,
                "payment_status": item.payment_status,
                "delivery_date": item.delivery_date,
                "notes": item.notes,
                "created_at": item.created_at,
            }
            for item in orders
        ]
    }


@router.post("/trade/orders", response_model=None)
async def create_order(
    request: Request,
    body: OrderCreate,
    user: CurrentUser,
) -> dict[str, object] | JSONResponse:
    """新建订单并铺开里程碑。"""
    order_no = body.order_no.strip()
    if not order_no:
        raise ConfigError("请填写订单号")
    async with database_of(request).acquire() as connection:
        order_id = await insert_order(
            connection,
            user.id,
            order_no=order_no,
            product=body.product.strip(),
            amount=body.amount.strip(),
            currency=body.currency.strip() or "USD",
            customer_id=body.customer_id.strip(),
            delivery_date=body.delivery_date.strip(),
            notes=body.notes.strip(),
            milestones=build_milestone_plan(),
        )
    await record_audit(request, "order.create", {"order_no": order_no}, user.id)
    return {"id": order_id, "order_no": order_no}


@router.get("/trade/orders/{order_id}", response_model=None)
async def order_detail(
    request: Request,
    order_id: str,
    user: CurrentUser,
) -> dict[str, object] | JSONResponse:
    """订单详情与里程碑时间线。"""
    async with database_of(request).acquire() as connection:
        order = await get_order(connection, user.id, order_id)
        milestones = await list_milestones(connection, order_id)
    if order is None:
        return JSONResponse(
            status_code=404,
            content={"code": "not_found", "message": "订单不存在"},
        )
    return {
        "id": order.id,
        "order_no": order.order_no,
        "product": order.product,
        "amount": order.amount,
        "currency": order.currency,
        "stage": order.stage,
        "payment_status": order.payment_status,
        "delivery_date": order.delivery_date,
        "notes": order.notes,
        "milestones": [
            {
                "key": item.key,
                "label": item.label,
                "status": item.status,
                "completed_at": item.completed_at,
                "note": item.note,
            }
            for item in milestones
        ],
    }


@router.patch("/trade/orders/{order_id}", response_model=None)
async def patch_order(
    request: Request,
    order_id: str,
    body: OrderPatch,
    user: CurrentUser,
) -> dict[str, object] | JSONResponse:
    """更新订单字段（阶段、付款状态、备注）。

    付款状态改为「已收款」是放单的前置条件之一，
    但**不代表可以放单**——放单还要校验尾款里程碑是否完成。
    """
    async with database_of(request).acquire() as connection:
        order = await get_order(connection, user.id, order_id)
        if order is None:
            return JSONResponse(
                status_code=404,
                content={"code": "not_found", "message": "订单不存在"},
            )
        await update_order(
            connection,
            user.id,
            order_id,
            stage=body.stage.strip() or None,
            payment_status=body.payment_status.strip() or None,
            notes=body.notes.strip() or None,
        )
    await record_audit(
        request,
        "order.update",
        {"order_id": order_id, "payment_status": body.payment_status},
        user.id,
    )
    async with database_of(request).acquire() as connection:
        updated = await get_order(connection, user.id, order_id)
    return {
        "id": order_id,
        "stage": updated.stage if updated else "",
        "payment_status": updated.payment_status if updated else "",
        "notes": updated.notes if updated else "",
    }


@router.post("/trade/orders/{order_id}/milestones/{key}/complete", response_model=None)
async def complete_order_milestone(
    request: Request,
    order_id: str,
    key: str,
    body: MilestoneComplete,
    user: CurrentUser,
) -> dict[str, object] | JSONResponse:
    """标记里程碑完成。"""
    async with database_of(request).acquire() as connection:
        record = await complete_milestone(
            connection, user.id, order_id, key, note=body.note.strip()
        )
    if record is None:
        return JSONResponse(
            status_code=404,
            content={"code": "not_found", "message": "订单或里程碑不存在"},
        )
    await record_audit(request, "order.milestone", {"order_id": order_id, "key": key}, user.id)
    return {
        "key": record.key,
        "label": record.label,
        "status": record.status,
        "completed_at": record.completed_at,
    }


@router.post("/trade/orders/{order_id}/release", response_model=None)
async def release_order(
    request: Request,
    order_id: str,
    user: CurrentUser,
) -> dict[str, object] | JSONResponse:
    """放单 / 电放。

    **尾款未确认到账时一律拦截**（fail-closed），并写审计。
    """
    async with database_of(request).acquire() as connection:
        order = await get_order(connection, user.id, order_id)
        if order is None:
            return JSONResponse(
                status_code=404,
                content={"code": "not_found", "message": "订单不存在"},
            )
        milestones = await list_milestones(connection, order_id)
    status_map = {item.key: item.status for item in milestones}
    check = check_release(payment_status=order.payment_status, milestones=status_map)
    if not check.allowed:
        await record_audit(
            request,
            "order.release.blocked",
            {"order_id": order_id, "blockers": list(check.blockers)},
            user.id,
        )
        return JSONResponse(
            status_code=422,
            content={
                "code": "payment_not_received_blocked",
                "message": check.message,
                "details": {"blockers": list(check.blockers)},
            },
        )
    await record_audit(request, "order.release", {"order_id": order_id}, user.id)
    return {"released": True, "message": check.message}


@router.get("/trade/complaints", response_model=None)
async def complaint_list(request: Request, user: CurrentUser) -> dict[str, object]:
    """客诉列表。"""
    async with database_of(request).acquire() as connection:
        complaints = await list_complaints(connection, user.id)
    return {
        "complaints": [
            {
                "id": item.id,
                "title": item.title,
                "category": item.category,
                "impact": item.impact,
                "status": item.status,
                "resolution": item.resolution,
                "order_id": item.order_id,
                "created_at": item.created_at,
                "closed_at": item.closed_at,
            }
            for item in complaints
        ]
    }


@router.post("/trade/complaints", response_model=None)
async def create_complaint(
    request: Request,
    body: ComplaintCreate,
    user: CurrentUser,
) -> dict[str, object]:
    """登记客诉。"""
    title = body.title.strip()
    if not title:
        raise ConfigError("请填写客诉标题")
    async with database_of(request).acquire() as connection:
        complaint_id = await insert_complaint(
            connection,
            user.id,
            title=title,
            category=body.category.strip() or "品质",
            impact=body.impact.strip(),
            order_id=body.order_id.strip(),
            customer_id=body.customer_id.strip(),
        )
    await record_audit(request, "complaint.create", {"title": title}, user.id)
    return {"id": complaint_id, "title": title}


@router.get("/trade/complaints/{complaint_id}", response_model=None)
async def complaint_detail(
    request: Request,
    complaint_id: str,
    user: CurrentUser,
) -> dict[str, object] | JSONResponse:
    """客诉详情与闭环动作。"""
    async with database_of(request).acquire() as connection:
        complaint = await get_complaint(connection, user.id, complaint_id)
        actions = await list_complaint_actions(connection, complaint_id)
    if complaint is None:
        return JSONResponse(
            status_code=404,
            content={"code": "not_found", "message": "客诉记录不存在"},
        )
    return {
        "id": complaint.id,
        "title": complaint.title,
        "category": complaint.category,
        "impact": complaint.impact,
        "status": complaint.status,
        "resolution": complaint.resolution,
        "reply_draft": complaint.reply_draft,
        "closed_at": complaint.closed_at,
        "actions": actions,
    }


@router.post("/trade/complaints/{complaint_id}/resolution", response_model=None)
async def complaint_resolution(
    request: Request,
    complaint_id: str,
    user: CurrentUser,
) -> dict[str, object] | JSONResponse:
    """生成客诉处理方案草稿。"""
    async with database_of(request).acquire() as connection:
        complaint = await get_complaint(connection, user.id, complaint_id)
    if complaint is None:
        return JSONResponse(
            status_code=404,
            content={"code": "not_found", "message": "客诉记录不存在"},
        )
    plan = build_complaint_plan(
        title=complaint.title,
        category=complaint.category,
        impact=complaint.impact,
    )
    reply = build_complaint_reply(title=complaint.title, resolution="（待选择方案）")
    return {**plan, "reply_draft": reply}


@router.post("/trade/complaints/{complaint_id}/close", response_model=None)
async def complaint_close(
    request: Request,
    complaint_id: str,
    body: ComplaintResolution,
    user: CurrentUser,
) -> dict[str, object] | JSONResponse:
    """更新客诉方案并关闭。"""
    async with database_of(request).acquire() as connection:
        complaint = await get_complaint(connection, user.id, complaint_id)
        if complaint is None:
            return JSONResponse(
                status_code=404,
                content={"code": "not_found", "message": "客诉记录不存在"},
            )
        await update_complaint(
            connection,
            user.id,
            complaint_id,
            status="已关闭",
            resolution=body.resolution.strip(),
            reply_draft=body.reply_draft.strip(),
        )
        await insert_complaint_action(
            connection,
            complaint_id,
            action="关闭",
            detail=body.resolution.strip() or "已关闭并复盘",
        )
    await record_audit(request, "complaint.close", {"id": complaint_id}, user.id)
    return {"closed": True}


@router.post("/trade/archive", response_model=None)
async def trade_archive(
    request: Request,
    body: ArchiveRequest,
    user: CurrentUser,
) -> dict[str, object]:
    """生成业务归档索引（本地可检索，不外传）。"""
    result = build_archive_index(
        customer=body.customer,
        items={
            "邮件往来": body.emails,
            "报价记录": body.quotes,
            "合同文件": body.contracts,
            "单证": body.documents,
            "验货记录": body.inspections,
            "收汇凭证": body.payments,
        },
    )
    return result


@router.get("/trade/catalog", response_model=None)
async def trade_catalog() -> dict[str, object]:
    """外贸流程常量：里程碑、客诉分类、方案、询盘类型。"""
    return {
        "milestones": [{"key": key, "label": label} for key, label in build_milestone_plan()],
        "complaint_categories": list(COMPLAINT_CATEGORIES),
        "inquiry_types": [{"id": key, "label": label} for key, label in TYPE_LABELS.items()],
        "first_article_note": build_first_article_note(),
        "inspection_note": build_inspection_note(),
    }


def _now() -> str:
    from datetime import UTC, datetime

    return datetime.now(UTC).isoformat()


def _today_prefix() -> str:
    from datetime import UTC, datetime

    return datetime.now(UTC).date().isoformat()
