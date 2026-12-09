"""工作台（行业包）能力测试。

覆盖 PRD AC-14~AC-16 与实施计划 v2.1 红线：
- 登录必须带工作台，缺失且无历史偏好 → PROFILE_REQUIRED（不静默兜底）；
- 工作台切换**不构成权限边界**：切换前后资源可见性一致；
- 管理员指定的是"默认"不是"锁定"。
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient

from waimaoban.cli import main
from waimaoban.profiles import load_builtin_registry
from waimaoban.server import create_app


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    """初始化一个临时实例并返回已登录的测试客户端。"""
    monkeypatch.setenv("WAIMAOBAN_DATA_DIR", str(tmp_path))
    result = CliRunner().invoke(
        main, ["init", "--username", "admin", "--password", "Admin1234"]
    )
    assert result.exit_code == 0, result.output
    with TestClient(create_app()) as test_client:
        yield test_client


def _login(client: TestClient, profile: str | None = "trade") -> str:
    payload: dict[str, str] = {"username": "admin", "password": "Admin1234"}
    if profile is not None:
        payload["profile"] = profile
    response = client.post("/api/auth/login", json=payload)
    assert response.status_code == 200, response.text
    return str(response.json()["access_token"])


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


# ---------- 清单 ----------

def test_profiles_list_is_public_and_has_two_workspaces(client: TestClient) -> None:
    """工作台清单免鉴权可读，包含外贸与跨境电商两个工作台。"""
    response = client.get("/api/profiles")
    assert response.status_code == 200
    items = response.json()["items"]
    ids = {item["id"] for item in items}
    assert {"trade", "kuajing"} <= ids
    for item in items:
        assert item["name"]
        assert item["description"]
        assert item["capabilities"], "每个工作台至少要有一项能力"


def test_builtin_registry_loads_two_profiles() -> None:
    """内置清单可加载且 ID 唯一。"""
    registry = load_builtin_registry()
    assert registry.get("trade") is not None
    assert registry.get("kuajing") is not None
    assert registry.is_installed("trade")
    assert not registry.is_installed("unknown-profile")


# ---------- 登录时选择 ----------

def test_login_without_profile_fails_when_no_saved_preference(client: TestClient) -> None:
    """未提供工作台且无历史偏好 → PROFILE_REQUIRED，不静默兜底。"""
    response = client.post(
        "/api/auth/login", json={"username": "admin", "password": "Admin1234"}
    )
    assert response.status_code == 400
    assert response.json()["code"] == "profile_required"


def test_login_with_profile_returns_it(client: TestClient) -> None:
    """带工作台登录成功，响应回显工作台。"""
    response = client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "Admin1234", "profile": "kuajing"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["profile"] == "kuajing"
    assert body["user"]["username"] == "admin"


def test_login_with_unknown_profile_is_rejected(client: TestClient) -> None:
    """工作台取值不存在 → PROFILE_INVALID。"""
    response = client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "Admin1234", "profile": "nope"},
    )
    assert response.status_code == 400
    assert response.json()["code"] == "profile_invalid"


def test_saved_profile_is_reused_on_next_login(client: TestClient) -> None:
    """已保存偏好时，不带 profile 也能登录并沿用偏好。"""
    first = client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "Admin1234", "profile": "kuajing"},
    )
    assert first.status_code == 200
    second = client.post(
        "/api/auth/login", json={"username": "admin", "password": "Admin1234"}
    )
    assert second.status_code == 200
    assert second.json()["profile"] == "kuajing"


# ---------- 切换 ----------

def test_switch_profile_keeps_resources_visible(client: TestClient) -> None:
    """切换工作台后，专家可见数量不变——工作台不是权限边界。"""
    token = _login(client)
    headers = _auth(token)

    model = client.post(
        "/api/models",
        headers=headers,
        json={
            "provider": "ollama",
            "model_name": "fake",
            "base_url": "http://127.0.0.1:1",
        },
    )
    assert model.status_code == 200, model.text
    created = client.post(
        "/api/experts",
        headers=headers,
        json={
            "name": "单证审核员",
            "persona": "doc_checker",
            "model_id": model.json()["id"],
        },
    )
    assert created.status_code == 200, created.text

    def _count() -> int:
        listed = client.get("/api/experts", headers=headers)
        assert listed.status_code == 200, listed.text
        body = listed.json()
        items = body["items"] if isinstance(body, dict) and "items" in body else body
        return len(items)

    before = _count()
    switched = client.put(
        "/api/auth/profile", headers=headers, json={"profile": "kuajing"}
    )
    assert switched.status_code == 200
    assert switched.json()["profile"] == "kuajing"
    assert _count() == before, "切换工作台不得改变可见资源数量"


def test_switch_profile_without_remember_does_not_persist(client: TestClient) -> None:
    """remember=false 只在本次会话生效，不写偏好。"""
    token = _login(client)
    headers = _auth(token)
    response = client.put(
        "/api/auth/profile", headers=headers, json={"profile": "kuajing", "remember": False}
    )
    assert response.status_code == 200
    again = client.post(
        "/api/auth/login", json={"username": "admin", "password": "Admin1234"}
    )
    assert again.json()["profile"] == "trade", "未勾选记住时不应改写偏好"


def test_switch_profile_with_invalid_id_is_rejected(client: TestClient) -> None:
    """切换到不存在的工作台 → PROFILE_INVALID。"""
    token = _login(client)
    response = client.put("/api/auth/profile", headers=_auth(token), json={"profile": "nope"})
    assert response.status_code == 400
    assert response.json()["code"] == "profile_invalid"


# ---------- 管理员指定 ----------

def test_admin_assign_profile_for_user(client: TestClient) -> None:
    """管理员可指定用户默认工作台。"""
    token = _login(client)
    headers = _auth(token)

    created = client.post(
        "/api/users",
        headers=headers,
        json={"username": "sales01", "password": "Sales1234", "role": "user"},
    )
    assert created.status_code in (200, 201), created.text
    user_id = created.json()["id"]

    assigned = client.put(
        f"/api/admin/users/{user_id}/profile", headers=headers, json={"profile": "kuajing"}
    )
    assert assigned.status_code == 200
    assert assigned.json()["profile"] == "kuajing"


@pytest.mark.slow
def test_admin_assign_profile_does_not_lock_user_choice(client: TestClient) -> None:
    """管理员指定的是"默认"，用户登录页仍可改选。"""
    token = _login(client)
    headers = _auth(token)
    created = client.post(
        "/api/users",
        headers=headers,
        json={"username": "sales02", "password": "Sales1234", "role": "user"},
    )
    user_id = created.json()["id"]
    client.put(
        f"/api/admin/users/{user_id}/profile", headers=headers, json={"profile": "kuajing"}
    )
    login = client.post(
        "/api/auth/login",
        json={"username": "sales02", "password": "Sales1234", "profile": "trade"},
    )
    assert login.status_code == 200
    assert login.json()["profile"] == "trade"


# ---------- /auth/me ----------

def test_auth_me_includes_current_profile(client: TestClient) -> None:
    """/auth/me 返回当前工作台。"""
    token = _login(client, "kuajing")
    response = client.get("/api/auth/me", headers=_auth(token))
    assert response.status_code == 200
    assert response.json()["profile"] == "kuajing"
