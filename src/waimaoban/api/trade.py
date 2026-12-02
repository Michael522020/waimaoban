"""外贸包接口：单证勾稽、汇率、编码、术语和报价底线。"""

from __future__ import annotations

import asyncio
import tempfile
import uuid
from collections.abc import Sequence
from pathlib import Path
from typing import cast

from fastapi import APIRouter, Request, UploadFile
from pydantic import BaseModel, ConfigDict

from waimaoban.api.deps import CurrentUser, record_audit
from waimaoban.channels import ChannelManager
from waimaoban.errors import ConfigError
from waimaoban.kb.parse import read_document
from waimaoban.llm import ToolCall
from waimaoban.tools import ToolBus, ToolContext
from waimaoban.trade import (
    DISCLAIMER,
    TradeDocument,
    assess_quote,
    check_documents,
    find_floor,
    format_rates,
    lookup_hs,
    lookup_incoterms,
    middle_rates,
)
from waimaoban.trade.desk import draft_mail, follow_sheet
from waimaoban.trade.ocr import recognize_image

router = APIRouter()
_KINDS = frozenset({"lc", "invoice", "packing", "bl", "origin", "insurance"})
_LIMIT = 50 * 1024 * 1024
_IMAGES = frozenset({".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"})
_TEXT_FILES = frozenset({".pdf", ".docx", ".md", ".markdown", ".txt"})


class DocItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    kind: str
    name: str = ""
    text: str


class DocRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    documents: list[DocItem]


class QuoteRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    price: float
    floor: float | None = None
    texts: list[str] = []
    expert_id: str = ""


class FollowUpRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    order_no: str
    buyer: str
    ship_date: str = ""
    payment: str = ""
    documents: list[str] = []


class MailRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    kind: str
    buyer: str
    facts: str


class FxWatch(BaseModel):
    model_config = ConfigDict(extra="ignore")

    expert_id: str = ""


def _bus(request: Request) -> ToolBus:
    bus = getattr(request.app.state, "tool_bus", None)
    if not isinstance(bus, ToolBus):
        raise ConfigError("工具服务尚未就绪")
    return bus


@router.post("/trade/doc-check")
async def doc_check(request: Request, user: CurrentUser) -> dict[str, object]:
    documents = await _documents(request)
    result = await asyncio.to_thread(check_documents, documents)
    result["sources"] = [
        {"kind": item.kind, "name": item.name, "text": item.text} for item in documents
    ]
    await record_audit(
        request,
        "trade.doc_check",
        {
            "count": len(documents),
            "findings": len(result["findings"]) if isinstance(result["findings"], list) else 0,
        },
        "已生成差异清单",
    )
    _ = user
    return result


@router.post("/trade/follow-up")
async def follow_up(body: FollowUpRequest, user: CurrentUser) -> dict[str, object]:
    _ = user
    return follow_sheet(body.order_no, body.buyer, body.ship_date, body.payment, body.documents)


@router.post("/trade/mail")
async def mail(body: MailRequest, user: CurrentUser) -> dict[str, str]:
    _ = user
    return draft_mail(body.kind, body.buyer, body.facts)


@router.get("/trade/fx")
async def fx_board(request: Request, user: CurrentUser) -> dict[str, object]:
    board = await middle_rates()
    board["text"] = format_rates(board)
    _ = (request, user)
    return board


@router.post("/trade/fx/notify")
async def fx_notify(request: Request, body: FxWatch, user: CurrentUser) -> dict[str, object]:
    board = await middle_rates()
    text = format_rates(board)
    channels = getattr(request.app.state, "channels", None)
    delivered = False
    if isinstance(channels, ChannelManager):
        delivered = await channels.notify(user.id, "汇率中间价", text, expert_id=body.expert_id)
    return {
        "delivered": delivered,
        "text": text,
        "notice": "即时通讯通道未接入，结果已写入任务通知",
    }


@router.get("/trade/hs")
async def hs_search(query: str, user: CurrentUser) -> dict[str, object]:
    _ = user
    found = await asyncio.to_thread(lookup_hs, query)
    return {"items": found, "message": "" if found else "离线编码表里没有这条记录"}


@router.get("/trade/incoterms")
async def incoterms(term: str, user: CurrentUser) -> dict[str, str]:
    _ = user
    return await asyncio.to_thread(lookup_incoterms, term)


@router.post("/trade/quote")
async def quote(request: Request, body: QuoteRequest, user: CurrentUser) -> dict[str, object]:
    floor = body.floor if body.floor is not None else find_floor(body.texts)
    if floor is None:
        raise ConfigError("没有找到报价底线，请在资料中写明「报价底线：数字」")
    decision = assess_quote(body.price, floor)
    if not decision["over"]:
        return {"allowed": True, **decision}
    bus = _bus(request)
    context = ToolContext(
        expert_id=body.expert_id,
        user_id=user.id,
        owner_id=user.id,
        workspace=Path("."),
    )
    step = await bus.begin(
        context,
        ToolCall(
            name="quote_issue",
            args={"price": body.price, "floor": floor},
            call_id=str(uuid.uuid4()),
        ),
    )
    if step.pending is None:
        raise ConfigError("报价审批没有建立")
    pending = step.pending
    task = asyncio.create_task(bus.complete(context, pending, asyncio.Event()))
    tasks = getattr(request.app.state, "quote_tasks", None)
    if not isinstance(tasks, set):
        tasks = set()
        request.app.state.quote_tasks = tasks
    tasks.add(task)
    task.add_done_callback(tasks.discard)
    return {
        "allowed": False,
        "over": True,
        "warning": "已越线，需人工确认",
        "approval_id": pending.approval_id,
        "price": body.price,
        "floor": floor,
        "disclaimer": DISCLAIMER,
    }


async def _documents(request: Request) -> list[TradeDocument]:
    content_type = request.headers.get("content-type", "")
    if "multipart/form-data" not in content_type:
        payload = DocRequest.model_validate(await request.json())
        if not payload.documents:
            raise ConfigError("请提供要勾稽的单证")
        return [
            TradeDocument(kind=item.kind, name=item.name or item.kind, text=item.text)
            for item in payload.documents
        ]
    form = await request.form()
    uploads = [cast(UploadFile, item) for item in form.getlist("file") if _is_upload(item)]
    documents: list[TradeDocument] = []
    documents.extend(
        _pasted(form.getlist("text"), form.getlist("text_kind"), form.getlist("text_name"))
    )
    for upload in uploads:
        filename = upload.filename or ""
        data = await upload.read()
        if len(data) > _LIMIT:
            raise ConfigError("文档不能超过 50MB")
        kind = _kind_of(filename)
        text = await asyncio.to_thread(_read_upload, filename, data)
        documents.append(TradeDocument(kind=kind, name=filename, text=text))
    if not documents:
        raise ConfigError("请上传要勾稽的单证")
    return documents


def _is_upload(item: object) -> bool:
    filename = getattr(item, "filename", None)
    read = getattr(item, "read", None)
    return isinstance(filename, str) and callable(read)


def _pasted(
    texts: Sequence[object], kinds: Sequence[object], names: Sequence[object]
) -> list[TradeDocument]:
    documents: list[TradeDocument] = []
    for index, text in enumerate(texts):
        if not isinstance(text, str) or not text.strip():
            continue
        kind = kinds[index] if index < len(kinds) else ""
        if not isinstance(kind, str) or kind not in _KINDS:
            raise ConfigError("请标明单证类型")
        raw_name = names[index] if index < len(names) else ""
        label = raw_name.strip() if isinstance(raw_name, str) else ""
        documents.append(TradeDocument(kind=kind, name=label or kind, text=text))
    return documents


def _kind_of(filename: str) -> str:
    stem = Path(filename).stem.lower()
    for kind in _KINDS:
        if stem == kind or stem.startswith(f"{kind}-") or stem.startswith(f"{kind}_"):
            return kind
    raise ConfigError("请在文件名中标明单证类型，例如 invoice-测试.txt")


def _read_upload(filename: str, data: bytes) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix not in _IMAGES | _TEXT_FILES:
        raise ConfigError("只支持 PDF、Word、Markdown、TXT 和常见图片（PNG、JPG、BMP、TIFF、WEBP）")
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as handle:
        handle.write(data)
        path = Path(handle.name)
    try:
        if suffix in _IMAGES:
            return recognize_image(path)
        text = read_document(path)
        if suffix == ".pdf" and not text.strip():
            raise ConfigError("这份 PDF 没有可复制的文字。请上传清晰图片，或使用带文字层的 PDF。")
        return text
    finally:
        path.unlink(missing_ok=True)
