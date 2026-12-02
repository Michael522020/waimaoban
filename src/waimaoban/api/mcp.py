"""MCP 服务的登记、测试和专家绑定。"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from waimaoban.api.deps import CurrentUser, not_found, record_audit, viewer_of
from waimaoban.db.mcp import McpServerRecord
from waimaoban.errors import ConfigError
from waimaoban.mcp import McpDraft, McpService, McpToolView

router = APIRouter()


class McpWriteRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str = ""
    transport: str = "stdio"
    command: str = ""
    args: list[str] = Field(default_factory=list)
    url: str = ""
    credential: str = ""
    require_approval: bool | None = None
    expert_ids: list[str] = Field(default_factory=list)
    enabled: bool | None = None


class McpBindRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    expert_ids: list[str] = Field(default_factory=list)


def _service(request: Request) -> McpService:
    service = getattr(request.app.state, "mcp", None)
    if not isinstance(service, McpService):
        raise ConfigError("MCP 服务尚未就绪")
    return service


@router.get("/mcp")
async def list_mcp(request: Request, user: CurrentUser) -> dict[str, object]:
    service = _service(request)
    records = await service.list_servers(viewer_of(user))
    return {"servers": [_public(service, item) for item in records]}


@router.post("/mcp")
async def create_mcp(
    request: Request,
    body: McpWriteRequest,
    user: CurrentUser,
) -> dict[str, object]:
    record = await _service(request).create(user.id, _draft(body))
    await record_audit(request, "mcp.create", {"mcp_id": record.id, "name": record.name}, "已登记")
    return _public(_service(request), record)


@router.post("/mcp/{server_id}/test", response_model=None)
async def test_mcp(
    request: Request,
    server_id: str,
    user: CurrentUser,
) -> dict[str, object] | JSONResponse:
    service = _service(request)
    if await service.get_server(server_id, viewer_of(user)) is None:
        return not_found("MCP 服务不存在")
    tools = await service.test(server_id, viewer_of(user))
    await record_audit(request, "mcp.test", {"mcp_id": server_id}, "已测试")
    return {"ok": True, "tools": [_tool(item) for item in tools]}


@router.put("/mcp/{server_id}/experts", response_model=None)
async def bind_mcp(
    request: Request,
    server_id: str,
    body: McpBindRequest,
    user: CurrentUser,
) -> dict[str, object] | JSONResponse:
    service = _service(request)
    if await service.get_server(server_id, viewer_of(user)) is None:
        return not_found("MCP 服务不存在")
    await service.bind(server_id, viewer_of(user), body.expert_ids)
    await record_audit(request, "mcp.bind", {"mcp_id": server_id}, "已绑定")
    record = await service.get_server(server_id, viewer_of(user))
    if record is None:
        return not_found("MCP 服务不存在")
    return _public(service, record)


@router.patch("/mcp/{server_id}", response_model=None)
async def update_mcp(
    request: Request,
    server_id: str,
    body: McpWriteRequest,
    user: CurrentUser,
) -> dict[str, object] | JSONResponse:
    service = _service(request)
    current = await service.get_server(server_id, viewer_of(user))
    if current is None:
        return not_found("MCP 服务不存在")
    if not body.name.strip():
        record = current
        if body.enabled is not None:
            record = await service.set_enabled(server_id, viewer_of(user), body.enabled)
        if body.require_approval is not None:
            record = await service.set_approval(
                server_id,
                viewer_of(user),
                body.require_approval,
            )
        await record_audit(request, "mcp.update", {"mcp_id": server_id}, "已更新")
        return _public(service, record)
    record = await service.update(server_id, viewer_of(user), _draft(body, current))
    await record_audit(request, "mcp.update", {"mcp_id": server_id}, "已更新")
    return _public(service, record)


@router.delete("/mcp/{server_id}", response_model=None)
async def delete_mcp(
    request: Request,
    server_id: str,
    user: CurrentUser,
) -> dict[str, object] | JSONResponse:
    service = _service(request)
    if await service.get_server(server_id, viewer_of(user)) is None:
        return not_found("MCP 服务不存在")
    await service.remove(server_id, viewer_of(user))
    await record_audit(request, "mcp.delete", {"mcp_id": server_id}, "已删除")
    return {"deleted": True}


def _draft(body: McpWriteRequest, current: McpServerRecord | None = None) -> McpDraft:
    name = body.name.strip() or (current.name if current is not None else "")
    transport = body.transport.strip() or (current.transport if current is not None else "stdio")
    command = body.command.strip() or (current.command if current is not None else "")
    url = body.url.strip() or (current.url if current is not None else "")
    args = tuple(body.args) if body.args else (current.args if current is not None else ())
    approval = current.require_approval if body.require_approval is None and current else False
    if body.require_approval is not None:
        approval = body.require_approval
    return McpDraft(
        name=name,
        transport=transport,
        command=command,
        args=args,
        url=url,
        credential=body.credential,
        require_approval=approval,
        expert_ids=tuple(body.expert_ids),
    )


def _public(service: McpService, record: McpServerRecord) -> dict[str, object]:
    return {
        "id": record.id,
        "name": record.name,
        "transport": record.transport,
        "command": record.command,
        "args": list(record.args),
        "url": record.url,
        "enabled": record.enabled,
        "require_approval": record.require_approval,
        "status": record.status,
        "last_error": record.last_error,
        "has_credential": bool(record.credential_ref),
        "expert_ids": list(service.expert_ids(record.id)),
        "tools": [_tool(item) for item in service.tool_views(record.id)],
        "created_at": record.created_at,
    }


def _tool(view: McpToolView) -> dict[str, object]:
    return {
        "name": view.remote_name,
        "public_name": view.name,
        "description": view.description,
    }
