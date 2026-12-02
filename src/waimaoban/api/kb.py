"""知识库的创建、上传、摄取状态和检索。"""

from __future__ import annotations

from typing import Any, cast

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from waimaoban.api.deps import (
    CurrentUser,
    not_found,
    record_audit,
    viewer_of,
)
from waimaoban.db.kb import KbDocRecord, KnowledgeBaseRecord
from waimaoban.errors import AuthError, ConfigError
from waimaoban.kb import KnowledgeService

router = APIRouter()


class KnowledgeCreateRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str
    shared: bool = False
    embedding_model_id: str = ""


class KnowledgeShareRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    shared: bool


class KnowledgeSearchRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    query: str
    kb_ids: list[str] = Field(default_factory=list)
    top_k: int = 5


def _service(request: Request) -> KnowledgeService:
    service = getattr(request.app.state, "kb", None)
    if not isinstance(service, KnowledgeService):
        raise ConfigError("知识库服务尚未就绪")
    return service


@router.get("/kb")
async def list_knowledge_bases(request: Request, user: CurrentUser) -> dict[str, object]:
    records = await _service(request).list_bases(viewer_of(user))
    return {"knowledge_bases": [_public_base(item, user.id) for item in records]}


@router.post("/kb")
async def create_knowledge_base(
    request: Request,
    body: KnowledgeCreateRequest,
    user: CurrentUser,
) -> dict[str, object]:
    record = await _service(request).create_base(
        owner_id=user.id,
        name=body.name,
        shared=body.shared,
        embedding_model_id=body.embedding_model_id,
        allow_share=user.role == "admin",
    )
    await record_audit(request, "kb.create", {"kb_id": record.id, "name": record.name}, "已创建")
    return _public_base(record, user.id)


@router.patch("/kb/{kb_id}", response_model=None)
async def share_knowledge_base(
    request: Request,
    kb_id: str,
    body: KnowledgeShareRequest,
    user: CurrentUser,
) -> dict[str, object] | JSONResponse:
    if user.role != "admin":
        raise AuthError("只有管理员可以把知识库共享给其他用户", status_code=403)
    service = _service(request)
    record = await service.visible_base(kb_id, None)
    if record is None:
        return not_found("知识库不存在")
    await service.set_shared(kb_id, body.shared, allow_share=True)
    await record_audit(request, "kb.share", {"kb_id": kb_id, "shared": body.shared}, "已更新")
    updated = await service.visible_base(kb_id, None)
    if updated is None:
        return not_found("知识库不存在")
    return _public_base(updated, user.id)


@router.post("/kb/search")
async def search_knowledge(
    request: Request,
    body: KnowledgeSearchRequest,
    user: CurrentUser,
) -> dict[str, object]:
    hits, message = await _service(request).search(
        user.id,
        body.query,
        body.kb_ids,
        top_k=body.top_k,
    )
    return {
        "hits": [
            {
                "kb_id": item.kb_id,
                "doc": item.doc,
                "chunk": item.chunk,
                "quote": item.quote,
                "score": round(item.score, 4),
            }
            for item in hits
        ],
        "message": message,
    }


@router.get("/kb/jobs/{job_id}", response_model=None)
async def read_job(
    request: Request,
    job_id: str,
    user: CurrentUser,
) -> dict[str, object] | JSONResponse:
    record = await _service(request).job(job_id, viewer_of(user))
    if record is None:
        return not_found("摄取任务不存在")
    return _public_doc(record)


@router.get("/kb/{kb_id}/docs", response_model=None)
async def list_docs(
    request: Request,
    kb_id: str,
    user: CurrentUser,
) -> dict[str, object] | JSONResponse:
    service = _service(request)
    base = await service.visible_base(kb_id, viewer_of(user))
    if base is None:
        return not_found("知识库不存在")
    docs = await service.list_docs(kb_id)
    return {"docs": [_public_doc(item) for item in docs]}


@router.post("/kb/{kb_id}/docs", response_model=None)
async def upload_doc(
    request: Request,
    kb_id: str,
    user: CurrentUser,
) -> dict[str, object] | JSONResponse:
    service = _service(request)
    base = await service.visible_base(kb_id, viewer_of(user))
    if base is None:
        return not_found("知识库不存在")
    filename, payload = await _upload_file(request)
    result = await service.accept_upload(
        base=base,
        owner_id=user.id,
        filename=filename,
        payload=payload,
    )
    await record_audit(
        request,
        "kb.upload",
        {"kb_id": kb_id, "doc_id": result.doc.id, "duplicate": result.duplicate},
        "已接收",
    )
    body = _public_doc(result.doc)
    body["duplicate"] = result.duplicate
    body["message"] = "文档已存在，已跳过重复摄取" if result.duplicate else "已开始摄取"
    return body


@router.delete("/kb/{kb_id}/docs/{doc_id}", response_model=None)
async def remove_doc(
    request: Request,
    kb_id: str,
    doc_id: str,
    user: CurrentUser,
) -> dict[str, object] | JSONResponse:
    service = _service(request)
    base = await service.visible_base(kb_id, viewer_of(user))
    if base is None:
        return not_found("知识库不存在")
    removed = await service.remove_doc(base, doc_id, user.id)
    if not removed:
        return not_found("文档不存在")
    await record_audit(request, "kb.delete", {"kb_id": kb_id, "doc_id": doc_id}, "已删除")
    return {"deleted": True}


def _public_base(record: KnowledgeBaseRecord, user_id: str) -> dict[str, object]:
    return {
        "id": record.id,
        "name": record.name,
        "shared": record.shared,
        "embedding_model_id": record.embedding_model_id,
        "embed_dim": record.embed_dim,
        "owned_by_me": record.owner_id == user_id,
        "created_at": record.created_at,
    }


def _public_doc(record: KbDocRecord) -> dict[str, object]:
    return {
        "id": record.id,
        "kb_id": record.kb_id,
        "filename": record.filename or record.file,
        "status": record.status,
        "job_id": record.job_id,
        "error": record.error,
        "created_at": record.created_at,
    }


async def _upload_file(request: Request) -> tuple[str, bytes]:
    content_type = request.headers.get("content-type", "")
    if "multipart/form-data" not in content_type:
        raise ConfigError("请用表单上传文档")
    form = await request.form()
    upload = form.get("file")
    read = getattr(upload, "read", None)
    if not callable(read):
        raise ConfigError("请选择要上传的文档")
    data = await cast(Any, read)()
    if not isinstance(data, bytes):
        raise ConfigError("文档无法读取")
    filename = getattr(upload, "filename", None)
    return filename if isinstance(filename, str) else "", data
