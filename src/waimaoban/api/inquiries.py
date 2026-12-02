"""询盘看板：录入、改状态、按五态汇总。"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from waimaoban.api.deps import CurrentUser, database_of, not_found, record_audit, viewer_of
from waimaoban.db.inquiries import (
    InquiryRecord,
    get_inquiry,
    insert_inquiry,
    list_inquiries,
    update_inquiry,
)
from waimaoban.trade.board import STAGES, clean_field, funnel, require_company, require_status

router = APIRouter()


class InquiryCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    company: str
    country: str = ""
    source: str = ""
    salesperson: str = ""
    summary: str = ""


class InquiryPatch(BaseModel):
    model_config = ConfigDict(extra="ignore")

    company: str | None = None
    country: str | None = None
    source: str | None = None
    salesperson: str | None = None
    summary: str | None = None
    status: str | None = None


@router.get("/trade/inquiries")
async def list_items(
    request: Request,
    user: CurrentUser,
    status: str = "",
    country: str = "",
    source: str = "",
    salesperson: str = "",
) -> dict[str, object]:
    rows = await _rows(request, user, status, country, source, salesperson)
    return {"inquiries": [_public(row) for row in rows]}


@router.get("/trade/inquiries/funnel")
async def inquiry_funnel(
    request: Request,
    user: CurrentUser,
    status: str = "",
    country: str = "",
    source: str = "",
    salesperson: str = "",
) -> dict[str, object]:
    rows = await _rows(request, user, status, country, source, salesperson)
    return funnel([_public(row) for row in rows])


@router.post("/trade/inquiries")
async def create_item(
    request: Request,
    body: InquiryCreate,
    user: CurrentUser,
) -> dict[str, object]:
    company = require_company(body.company)
    country = clean_field(body.country, "国家")
    source = clean_field(body.source, "来源")
    salesperson = clean_field(body.salesperson, "业务员")
    summary = clean_field(body.summary, "摘要")
    async with database_of(request).acquire() as connection:
        record = await insert_inquiry(
            connection,
            owner_id=user.id,
            company=company,
            country=country,
            source=source,
            salesperson=salesperson,
            summary=summary,
            status=STAGES[0],
        )
    await record_audit(
        request,
        "trade.inquiry",
        {"inquiry_id": record.id, "status": record.status},
        "已记入看板",
    )
    return _public(record)


@router.patch("/trade/inquiries/{inquiry_id}", response_model=None)
async def patch_item(
    request: Request,
    inquiry_id: str,
    body: InquiryPatch,
    user: CurrentUser,
) -> dict[str, object] | JSONResponse:
    async with database_of(request).acquire() as connection:
        current = await get_inquiry(connection, inquiry_id, viewer_of(user))
        if current is None:
            return not_found("询盘不存在")
        updated = InquiryRecord(
            id=current.id,
            owner_id=current.owner_id,
            company=_text(body.company, current.company, "客户名称"),
            country=_text(body.country, current.country, "国家"),
            source=_text(body.source, current.source, "来源"),
            salesperson=_text(body.salesperson, current.salesperson, "业务员"),
            summary=_text(body.summary, current.summary, "摘要"),
            status=require_status(body.status) if body.status is not None else current.status,
            created_at=current.created_at,
            updated_at=current.updated_at,
        )
        saved = await update_inquiry(connection, updated)
    await record_audit(
        request,
        "trade.inquiry",
        {"inquiry_id": saved.id, "status": saved.status},
        "已更新看板",
    )
    return _public(saved)


async def _rows(
    request: Request,
    user: CurrentUser,
    status: str,
    country: str,
    source: str,
    salesperson: str,
) -> list[InquiryRecord]:
    if status:
        status = require_status(status)
    async with database_of(request).acquire() as connection:
        return await list_inquiries(
            connection,
            viewer_of(user),
            status=status,
            country=country.strip(),
            source=source.strip(),
            salesperson=salesperson.strip(),
        )


def _text(value: str | None, current: str, label: str) -> str:
    if value is None:
        return current
    if label == "客户名称":
        return require_company(value)
    return clean_field(value, label)


def _public(record: InquiryRecord) -> dict[str, object]:
    payload: dict[str, object] = {
        "id": record.id,
        "company": record.company,
        "country": record.country,
        "source": record.source,
        "salesperson": record.salesperson,
        "summary": record.summary,
        "status": record.status,
        "created_at": record.created_at,
        "updated_at": record.updated_at,
    }
    return payload
