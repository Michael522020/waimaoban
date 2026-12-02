"""管理员查看审计。"""

from __future__ import annotations

from fastapi import APIRouter, Request

from waimaoban.api.deps import AdminUser, database_of, page_window
from waimaoban.db import list_audit

router = APIRouter()


@router.get("/audit")
async def list_audit_entries(
    request: Request,
    admin: AdminUser,
    user_id: str | None = None,
    tool: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict[str, object]:
    _ = admin
    limit, offset = page_window(page, page_size, max_size=100)
    async with database_of(request).acquire() as connection:
        records, total = await list_audit(
            connection,
            user_id=user_id,
            tool=tool,
            limit=limit,
            offset=offset,
        )
    return {
        "entries": [
            {
                "id": item.id,
                "user_id": item.user_id,
                "tool": item.tool,
                "args": item.args,
                "result": item.result,
                "created_at": item.created_at,
            }
            for item in records
        ],
        "page": page,
        "page_size": page_size,
        "total": total,
    }
