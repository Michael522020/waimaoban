"""模型登记的更新与删除（引用拦截 fail-closed）。"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient

from waimaoban.cli import main
from waimaoban.server import create_app


def _init(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WAIMAOBAN_DATA_DIR", str(tmp_path))
    result = CliRunner().invoke(
        main,
        ["init", "--username", "admin", "--password", "Admin1234"],
    )
    assert result.exit_code == 0, result.output


def _login(client: TestClient) -> None:
    response = client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "Admin1234", "profile": "trade"},
    )
    assert response.status_code == 200, response.text
    token = response.json()["access_token"]
    assert isinstance(token, str)
    client.headers["Authorization"] = f"Bearer {token}"


@contextmanager
def _client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    _init(tmp_path, monkeypatch)
    with TestClient(create_app()) as client:
        _login(client)
        yield client


def _register(client: TestClient, name: str = "fake-model") -> str:
    response = client.post(
        "/api/models",
        json={
            "provider": "ollama",
            "model_name": name,
            "base_url": "http://127.0.0.1:11434",
        },
    )
    assert response.status_code == 200, response.text
    model_id = response.json()["id"]
    assert isinstance(model_id, str)
    return model_id


def _expert(client: TestClient, model_id: str) -> str:
    created = client.post(
        "/api/experts",
        json={"name": "单证审核员", "persona": "doc_checker", "model_id": model_id},
    )
    assert created.status_code == 200, created.text
    expert_id = created.json()["id"]
    assert isinstance(expert_id, str)
    return expert_id


def test_update_model_changes_fields(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with _client(tmp_path, monkeypatch) as client:
        model_id = _register(client, "old-model")
        updated = client.put(
            f"/api/models/{model_id}",
            json={
                "provider": "ollama",
                "model_name": "new-model",
                "base_url": "http://127.0.0.1:11435",
            },
        )
        assert updated.status_code == 200, updated.text
        body = updated.json()
        assert body["model_name"] == "new-model"
        assert body["base_url"] == "http://127.0.0.1:11435"
        listing = client.get("/api/models").json()["models"]
        assert [item["model_name"] for item in listing] == ["new-model"]


def test_update_missing_model_returns_404(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _client(tmp_path, monkeypatch) as client:
        updated = client.put(
            "/api/models/no-such-id",
            json={"provider": "ollama", "model_name": "x"},
        )
        assert updated.status_code == 404
        assert updated.json()["message"] == "模型不存在"


def test_delete_unused_model_succeeds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _client(tmp_path, monkeypatch) as client:
        model_id = _register(client)
        removed = client.delete(f"/api/models/{model_id}")
        assert removed.status_code == 200, removed.text
        assert removed.json()["ok"] is True
        listing = client.get("/api/models").json()["models"]
        assert listing == []


def test_delete_referenced_model_is_blocked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _client(tmp_path, monkeypatch) as client:
        model_id = _register(client)
        _expert(client, model_id)
        blocked = client.delete(f"/api/models/{model_id}")
        assert blocked.status_code == 409, blocked.text
        body = blocked.json()
        assert body["code"] == "model_in_use"
        assert "专家" in body["message"]
        # 拦截后模型仍在列表中
        listing = client.get("/api/models").json()["models"]
        assert len(listing) == 1


def test_delete_missing_model_returns_404(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _client(tmp_path, monkeypatch) as client:
        removed = client.delete("/api/models/no-such-id")
        assert removed.status_code == 404


def test_non_admin_cannot_update_or_delete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _client(tmp_path, monkeypatch) as client:
        model_id = _register(client)
        created = client.post(
            "/api/users",
            json={"username": "sales1", "password": "Sales1234"},
        )
        assert created.status_code == 200, created.text
        member_login = client.post(
            "/api/auth/login",
            json={"username": "sales1", "password": "Sales1234", "profile": "trade"},
        )
        assert member_login.status_code == 200, member_login.text
        member_token = member_login.json()["access_token"]
        headers = {"Authorization": f"Bearer {member_token}"}
        assert (
            client.put(
                f"/api/models/{model_id}",
                json={"provider": "ollama", "model_name": "x"},
                headers=headers,
            ).status_code
            == 403
        )
        assert client.delete(f"/api/models/{model_id}", headers=headers).status_code == 403
