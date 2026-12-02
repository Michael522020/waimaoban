"""待处理的工具审批。拒绝和超时都不会执行工具。"""

from __future__ import annotations

from fastapi import APIRouter, Request

from waimaoban.api.deps import CurrentUser, record_audit
from waimaoban.errors import ConfigError
from waimaoban.tools import ToolBus

router = APIRouter()


def _bus(request: Request) -> ToolBus:
    bus = getattr(request.app.state, "tool_bus", None)
    if not isinstance(bus, ToolBus):
        raise ConfigError("工具服务尚未就绪")
    return bus


@router.get("/approvals")
async def list_approvals(request: Request, user: CurrentUser) -> dict[str, object]:
    records = await _bus(request).pending_for(user.id)
    return {
        "approvals": [
            {
                "id": item.id,
                "tool": item.tool,
                "args": item.args,
                "status": item.status,
                "expires_at": item.expires_at,
                "created_at": item.created_at,
            }
            for item in records
        ]
    }


@router.post("/approvals/{approval_id}/approve")
async def approve(request: Request, approval_id: str, user: CurrentUser) -> dict[str, str]:
    message = await _bus(request).decide(approval_id, user.id, approved=True)
    await record_audit(request, "approvals.approve", {"approval_id": approval_id}, message)
    return {"status": "approved", "message": message}


@router.post("/approvals/{approval_id}/deny")
async def deny(request: Request, approval_id: str, user: CurrentUser) -> dict[str, str]:
    message = await _bus(request).decide(approval_id, user.id, approved=False)
    await record_audit(request, "approvals.deny", {"approval_id": approval_id}, message)
    return {"status": "denied", "message": message}
