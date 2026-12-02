"""请求里共用的当前用户、分页与审计。"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import Depends, Header, Request
from fastapi.responses import JSONResponse

from waimaoban.agent import Processor
from waimaoban.api.jwt_tokens import decode_user_id
from waimaoban.config import Settings
from waimaoban.db import Database, UserRecord, get_user, insert_audit
from waimaoban.errors import AuthError, ConfigError


def database_of(request: Request) -> Database:
    database = getattr(request.app.state, "db", None)
    if not isinstance(database, Database):
        raise ConfigError("数据库尚未就绪")
    return database


def processor_of(request: Request) -> Processor:
    processor = getattr(request.app.state, "processor", None)
    if not isinstance(processor, Processor):
        raise ConfigError("专家服务尚未就绪")
    return processor


def settings_of(request: Request) -> Settings:
    settings = getattr(request.app.state, "settings", None)
    if not isinstance(settings, Settings):
        raise ConfigError("配置尚未就绪")
    return settings


def viewer_of(user: UserRecord) -> str | None:
    """管理员不过滤所属用户；普通用户只看自己的资源。"""
    if user.role == "admin":
        return None
    return user.id


async def get_current_user(
    request: Request,
    authorization: Annotated[str | None, Header()] = None,
) -> UserRecord:
    secret = getattr(request.app.state, "jwt_secret", None)
    if not isinstance(secret, str) or not secret:
        raise AuthError("登录服务尚未就绪")
    token = _bearer(authorization)
    user_id = decode_user_id(token, secret)
    async with database_of(request).acquire() as connection:
        user = await get_user(connection, user_id)
    if user is None:
        raise AuthError("登录已失效，请重新登录")
    request.state.user = user
    return user


CurrentUser = Annotated[UserRecord, Depends(get_current_user)]


def require_admin(user: CurrentUser) -> UserRecord:
    if user.role != "admin":
        raise AuthError("需要管理员权限", status_code=403)
    return user


AdminUser = Annotated[UserRecord, Depends(require_admin)]


async def record_audit(
    request: Request,
    tool: str,
    args: dict[str, Any],
    result: str,
) -> None:
    user = getattr(request.state, "user", None)
    user_id = user.id if isinstance(user, UserRecord) else None
    async with database_of(request).acquire() as connection:
        await insert_audit(
            connection,
            user_id=user_id,
            tool=tool,
            args=args,
            result=result,
        )


def page_window(page: int, page_size: int, *, max_size: int) -> tuple[int, int]:
    if page < 1 or page_size < 1 or page_size > max_size:
        raise ConfigError("分页参数无效")
    return page_size, (page - 1) * page_size


def not_found(message: str) -> JSONResponse:
    return JSONResponse(status_code=404, content={"code": "not_found", "message": message})


def _bearer(authorization: str | None) -> str:
    if not authorization:
        raise AuthError("未登录或登录已过期")
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise AuthError("未登录或登录已过期")
    return token.strip()
