"""登录、当前用户与管理员开户。"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict

from waimaoban.api.deps import AdminUser, CurrentUser, database_of, record_audit
from waimaoban.api.jwt_tokens import TOKEN_TTL_SECONDS, encode_token
from waimaoban.api.profiles import resolve_login_profile
from waimaoban.db import Database, UserRecord, get_user_with_password, insert_user
from waimaoban.db.users import read_preferences
from waimaoban.errors import AuthError, ConfigError
from waimaoban.passwords import dummy_hash, validate_password, validate_username, verify_password

router = APIRouter()


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    username: str
    password: str
    profile: str | None = None


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    username: str
    password: str
    role: str = "user"


@router.post("/auth/login", response_model=None)
async def login(request: Request, body: LoginRequest) -> dict[str, object]:
    database = database_of(request)
    try:
        username = validate_username(body.username)
    except ValueError as exc:
        raise ConfigError(str(exc)) from exc
    async with database.acquire() as connection:
        found = await get_user_with_password(connection, username)
    stored = found[1] if found is not None else None
    matched = await asyncio.to_thread(_password_matches, body.password, stored)
    if found is None or not matched:
        await record_audit(request, "auth.login", {"username": username}, "失败")
        raise AuthError("用户名或密码错误")
    user = found[0]
    request.state.user = user
    profile_id = await resolve_login_profile(request, user.id, body.profile)
    secret = _secret(request)
    token = encode_token(user, secret)
    await record_audit(
        request,
        "auth.login",
        {"username": user.username, "profile": profile_id},
        "成功",
    )
    return {
        "access_token": token,
        "expires_in": TOKEN_TTL_SECONDS,
        "token_type": "bearer",
        "profile": profile_id,
        "user": _public_user(user),
    }


@router.post("/auth/register")
async def register(
    request: Request,
    body: RegisterRequest,
    admin: AdminUser,
) -> dict[str, object]:
    _ = admin
    user_id = await _create_user(database_of(request), body)
    await record_audit(
        request,
        "auth.register",
        {"username": body.username.strip(), "role": body.role},
        user_id,
    )
    return {"id": user_id, "username": body.username.strip(), "role": body.role}


@router.get("/auth/me")
async def me(request: Request, user: CurrentUser) -> dict[str, object]:
    payload = _public_user(user)
    payload["profile"] = await current_profile(request, user.id)
    return payload


async def _create_user(database: Database, body: RegisterRequest) -> str:
    try:
        validate_password(body.password)
    except ValueError as exc:
        raise ConfigError(str(exc)) from exc
    role = body.role.strip() or "user"
    async with database.acquire() as connection:
        return await insert_user(connection, body.username, body.password, role)


def _public_user(user: UserRecord) -> dict[str, object]:
    return {
        "id": user.id,
        "username": user.username,
        "role": user.role,
        "created_at": user.created_at,
    }


async def current_profile(request: Request, user_id: str) -> str:
    """取用户的当前工作台偏好；没有偏好时返回空串。"""
    database = database_of(request)
    async with database.acquire() as connection:
        preferences = await read_preferences(connection, user_id)
    saved = preferences.get("profile")
    return saved if isinstance(saved, str) else ""


def _password_matches(password: str, stored: str | None) -> bool:
    target = stored if stored is not None else dummy_hash()
    return verify_password(password, target)


def _secret(request: Request) -> str:
    secret = getattr(request.app.state, "jwt_secret", None)
    if not isinstance(secret, str) or not secret:
        raise AuthError("登录服务尚未就绪")
    return secret
