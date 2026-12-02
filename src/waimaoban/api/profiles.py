"""工作台（行业包）清单与切换。

工作台是"呈现与默认资源"的维度，**不是数据权限边界**〔PRD FR-19 / 技术方案 §22〕：
切换工作台只改偏好标识，不删除、不迁移、不隐藏任何已有资源。
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict

from waimaoban.api.deps import AdminUser, CurrentUser, database_of, record_audit
from waimaoban.db.users import read_preferences, set_profile_preference
from waimaoban.errors import ProfileInvalidError, ProfileNotInstalledError, ProfileRequiredError
from waimaoban.profiles import ProfileManifest, ProfileRegistry

router = APIRouter()


class ProfileSwitch(BaseModel):
    model_config = ConfigDict(extra="ignore")

    profile: str
    remember: bool = True


class AdminProfileAssign(BaseModel):
    model_config = ConfigDict(extra="ignore")

    profile: str


@router.get("/profiles")
async def list_profiles(request: Request) -> dict[str, object]:
    """工作台清单。登录页也需要读取，因此不要求登录。"""
    registry = _registry(request)
    return {"items": [item.to_dict() for item in registry.list_profiles()]}


@router.put("/auth/profile")
async def switch_profile(
    request: Request,
    body: ProfileSwitch,
    user: CurrentUser,
) -> dict[str, object]:
    """切换当前用户的工作台。"""
    registry = _registry(request)
    manifest = _require_profile(registry, body.profile)
    database = database_of(request)
    if body.remember:
        async with database.acquire() as connection:
            await set_profile_preference(connection, user.id, manifest.id)
    await record_audit(
        request,
        "profile.switch",
        {"profile": manifest.id, "remember": body.remember},
        user.id,
    )
    return {
        "profile": manifest.id,
        "name": manifest.name,
        "remember": body.remember,
    }


@router.put("/admin/users/{user_id}/profile")
async def assign_profile(
    request: Request,
    user_id: str,
    body: AdminProfileAssign,
    admin: AdminUser,
) -> dict[str, object]:
    """管理员为指定用户设置默认工作台。

    设置的是"默认"，**不是"锁定"**：用户登录页仍可改选〔技术方案 §22.5〕。
    """
    _ = admin
    registry = _registry(request)
    manifest = _require_profile(registry, body.profile)
    database = database_of(request)
    async with database.acquire() as connection:
        await set_profile_preference(connection, user_id, manifest.id)
    await record_audit(
        request,
        "profile.assign",
        {"user_id": user_id, "profile": manifest.id},
        user_id,
    )
    return {"user_id": user_id, "profile": manifest.id}


async def resolve_login_profile(
    request: Request,
    user_id: str,
    requested: str | None,
) -> str:
    """确定登录时的工作台，并记住本次选择。

    顺序：本次请求携带（写入偏好）→ 用户历史偏好 → 报错 ``PROFILE_REQUIRED``。
    **不静默选择默认工作台**〔实施计划 v2.1 红线 1〕。
    """
    registry = _registry(request)
    database = database_of(request)
    if requested:
        manifest = _require_profile(registry, requested)
        async with database.acquire() as connection:
            await set_profile_preference(connection, user_id, manifest.id)
        return manifest.id
    async with database.acquire() as connection:
        preferences = await read_preferences(connection, user_id)
    saved = preferences.get("profile")
    if isinstance(saved, str) and saved:
        return _require_profile(registry, saved).id
    raise ProfileRequiredError()


def _require_profile(registry: ProfileRegistry, profile_id: str) -> ProfileManifest:
    """校验工作台取值：不存在 → PROFILE_INVALID；未安装 → PROFILE_NOT_INSTALLED。"""
    manifest = registry.get(profile_id)
    if manifest is None:
        raise ProfileInvalidError()
    if not manifest.installed:
        raise ProfileNotInstalledError()
    return manifest


def _registry(request: Request) -> ProfileRegistry:
    """取应用状态里的工作台注册表；缺失时回退到内置清单。"""
    registry = getattr(request.app.state, "profiles", None)
    if isinstance(registry, ProfileRegistry):
        return registry
    from waimaoban.profiles import load_builtin_registry

    return load_builtin_registry()
