"""会话、历史与流式对话。"""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict

from waimaoban.agent import InboundMessage, StreamEvent
from waimaoban.api.deps import (
    CurrentUser,
    database_of,
    not_found,
    page_window,
    processor_of,
    record_audit,
    viewer_of,
)
from waimaoban.db import (
    SessionRecord,
    count_messages,
    get_visible_expert,
    get_visible_session,
    insert_session,
    list_messages,
    list_visible_sessions,
)
from waimaoban.errors import AuthError, ConfigError

router = APIRouter()


class SessionCreateRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    expert_id: str
    title: str | None = None


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    content: str


@router.get("/sessions")
async def list_owned_sessions(
    request: Request,
    user: CurrentUser,
    expert_id: str | None = None,
) -> dict[str, object]:
    async with database_of(request).acquire() as connection:
        records = await list_visible_sessions(
            connection,
            viewer_of(user),
            expert_id=expert_id,
        )
    return {"sessions": [_public_session(record, user.id) for record in records]}


@router.post("/sessions", response_model=None)
async def create_session(
    request: Request,
    body: SessionCreateRequest,
    user: CurrentUser,
) -> dict[str, object] | JSONResponse:
    async with database_of(request).acquire() as connection:
        expert = await get_visible_expert(connection, body.expert_id, viewer_of(user))
    if expert is None:
        return not_found("专家不存在")
    record = SessionRecord(
        id=str(uuid.uuid4()),
        expert_id=expert.id,
        user_id=user.id,
        title=_title(body.title),
        created_at=datetime.now(UTC).isoformat(),
    )
    async with database_of(request).acquire() as connection:
        await insert_session(connection, record)
    await record_audit(
        request,
        "sessions.create",
        {"session_id": record.id, "expert_id": expert.id},
        "成功",
    )
    return _public_session(record, user.id)


@router.get("/sessions/{session_id}/messages", response_model=None)
async def list_session_messages(
    request: Request,
    session_id: str,
    user: CurrentUser,
    page: int = 1,
    page_size: int = 50,
) -> dict[str, object] | JSONResponse:
    viewer = viewer_of(user)
    async with database_of(request).acquire() as connection:
        session = await get_visible_session(connection, session_id, viewer)
        if session is None:
            return not_found("会话不存在")
        limit, offset = page_window(page, page_size, max_size=100)
        records = await list_messages(
            connection,
            session_id,
            limit=limit,
            offset=offset,
            viewer_id=viewer,
        )
        total = await count_messages(connection, session_id, viewer_id=viewer)
    return {
        "messages": [
            {
                "id": item.id,
                "role": item.role,
                "content": item.content,
                "status": item.status,
                "tool_calls": item.tool_calls,
                "refs": item.refs,
                "usage": item.usage,
                "created_at": item.created_at,
            }
            for item in records
        ],
        "page": page,
        "page_size": page_size,
        "total": total,
    }


@router.post("/sessions/{session_id}/chat", response_model=None)
async def chat(
    request: Request,
    session_id: str,
    body: ChatRequest,
    user: CurrentUser,
) -> StreamingResponse:
    content = body.content.strip()
    if not content:
        raise ConfigError("消息不能为空")
    async with database_of(request).acquire() as connection:
        session = await get_visible_session(connection, session_id, viewer_of(user))
    if session is None:
        raise AuthError("会话不存在", status_code=404)
    if session.user_id != user.id:
        raise AuthError("只能在自己的会话里发消息", status_code=403)
    message = InboundMessage(
        source="web",
        session_id=session_id,
        user_id=user.id,
        content=content,
    )
    processor = processor_of(request)
    await processor.open_run(message)
    await record_audit(
        request,
        "sessions.chat",
        {"session_id": session_id, "chars": len(content)},
        "已开始",
    )
    return StreamingResponse(
        _frames(request, processor.stream(message)),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/sessions/{session_id}/stop", response_model=None)
async def stop_session(
    request: Request,
    session_id: str,
    user: CurrentUser,
) -> dict[str, object] | JSONResponse:
    async with database_of(request).acquire() as connection:
        session = await get_visible_session(connection, session_id, viewer_of(user))
    if session is None:
        return not_found("会话不存在")
    if session.user_id != user.id:
        raise AuthError("只能停止自己的会话", status_code=403)
    stopped = processor_of(request).request_stop(session_id)
    await record_audit(request, "sessions.stop", {"session_id": session_id}, "成功")
    if stopped:
        return {"stopped": True, "message": "已停止生成"}
    return {"stopped": False, "message": "当前没有进行中的回复"}


def _title(value: str | None) -> str:
    if value is None or not value.strip():
        return "新会话"
    title = value.strip()
    if len(title) > 80:
        raise ConfigError("会话标题不能超过 80 个字符")
    return title


def _public_session(record: SessionRecord, viewer_id: str) -> dict[str, object]:
    return {
        "id": record.id,
        "expert_id": record.expert_id,
        "user_id": record.user_id,
        "owned_by_me": record.user_id == viewer_id,
        "title": record.title,
        "created_at": record.created_at,
    }


async def _frames(request: Request, events: AsyncIterator[StreamEvent]) -> AsyncIterator[str]:
    async for event in events:
        if event.event == "tool_call" and isinstance(event.data, dict):
            name = event.data.get("name")
            tool_name = name if isinstance(name, str) and name else "unknown"
            await record_audit(request, f"tool.{tool_name}", dict(event.data), "已转发")
        payload = json.dumps(event.data, ensure_ascii=False)
        yield f"event: {event.event}\ndata: {payload}\n\n"
