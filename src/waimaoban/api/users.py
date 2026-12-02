"""管理员维护用户。"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from waimaoban.api.deps import AdminUser, database_of, not_found, processor_of, record_audit
from waimaoban.db import (
    UserRecord,
    count_admins,
    delete_user_cascade,
    get_user,
    insert_user,
    list_users,
    update_user,
)
from waimaoban.errors import ConfigError
from waimaoban.passwords import validate_password

router = APIRouter()


class UserCreateRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    username: str
    password: str
    role: str = "user"


class UserPatchRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    role: str | None = None
    password: str | None = None


@router.get("/users")
async def list_accounts(
    request: Request,
    admin: AdminUser,
) -> dict[str, object]:
    _ = admin
    async with database_of(request).acquire() as connection:
        records = await list_users(connection)
    return {"users": [_public_user(item) for item in records]}


@router.post("/users")
async def create_account(
    request: Request,
    body: UserCreateRequest,
    admin: AdminUser,
) -> dict[str, object]:
    _ = admin
    try:
        validate_password(body.password)
    except ValueError as exc:
        raise ConfigError(str(exc)) from exc
    role = body.role.strip() or "user"
    async with database_of(request).acquire() as connection:
        user_id = await insert_user(connection, body.username, body.password, role)
        created = await get_user(connection, user_id)
    if created is None:
        raise ConfigError("用户保存失败")
    await record_audit(
        request,
        "users.create",
        {"username": created.username, "role": created.role},
        created.id,
    )
    return _public_user(created)


@router.patch("/users/{user_id}", response_model=None)
async def patch_account(
    request: Request,
    user_id: str,
    body: UserPatchRequest,
    admin: AdminUser,
) -> dict[str, object] | JSONResponse:
    _ = admin
    changed = body.model_fields_set.intersection({"role", "password"})
    if not changed:
        raise ConfigError("没有需要更新的内容")
    database = database_of(request)
    async with database.acquire() as connection:
        current = await get_user(connection, user_id)
        if current is None:
            return not_found("用户不存在")
        role = body.role.strip() if body.role is not None else None
        if role == "user" and current.role == "admin" and await count_admins(connection) <= 1:
            raise ConfigError("不能取消最后一个管理员")
        password = body.password if "password" in changed else None
        if password is not None:
            try:
                validate_password(password)
            except ValueError as exc:
                raise ConfigError(str(exc)) from exc
        await update_user(
            connection,
            user_id,
            role=role if "role" in changed else None,
            password=password,
        )
        updated = await get_user(connection, user_id)
    if updated is None:
        return not_found("用户不存在")
    await record_audit(
        request,
        "users.update",
        {"user_id": user_id, "role": role, "reset_password": password is not None},
        "成功",
    )
    return _public_user(updated)


@router.delete("/users/{user_id}", response_model=None)
async def delete_account(
    request: Request,
    user_id: str,
    admin: AdminUser,
    confirm: bool = False,
) -> dict[str, object] | JSONResponse:
    _ = admin
    if not confirm:
        raise ConfigError("删除用户需要确认")
    database = database_of(request)
    async with database.acquire() as connection:
        current = await get_user(connection, user_id)
        if current is None:
            return not_found("用户不存在")
        expert_ids = await delete_user_cascade(connection, user_id)
    processor = processor_of(request)
    for expert_id in expert_ids:
        processor.drop(expert_id)
    await record_audit(request, "users.delete", {"user_id": user_id}, "成功")
    return {"message": "用户已删除"}


def _public_user(user: UserRecord) -> dict[str, object]:
    return {
        "id": user.id,
        "username": user.username,
        "role": user.role,
        "created_at": user.created_at,
    }
