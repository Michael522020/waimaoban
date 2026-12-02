"""两个用户互相看不到对方的专家和会话。"""

from __future__ import annotations

import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient

from waimaoban.cli import main
from waimaoban.db import list_kb_docs, list_skills
from waimaoban.db.audit import redact
from waimaoban.server import create_app


def _init(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WAIMAOBAN_DATA_DIR", str(tmp_path))
    result = CliRunner().invoke(
        main,
        ["init", "--username", "admin", "--password", "Admin1234"],
    )
    assert result.exit_code == 0, result.output


def _token(client: TestClient, username: str, password: str) -> str:
    response = client.post(
        "/api/auth/login",
        json={"username": username, "password": password, "profile": "trade"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    token = body["access_token"]
    assert isinstance(token, str)
    assert body["expires_in"] == 86400
    return token


def _use(client: TestClient, token: str) -> None:
    client.headers["Authorization"] = f"Bearer {token}"


def _assert_private(path: Path) -> None:
    if os.name != "nt":
        assert path.stat().st_mode & 0o777 == 0o600
        return
    completed = subprocess.run(["icacls", str(path)], check=False, capture_output=True)
    text = completed.stdout.decode("mbcs", errors="replace")
    assert completed.returncode == 0
    assert os.environ["USERNAME"] in text
    assert "Everyone" not in text
    assert "BUILTIN\\Users" not in text


def test_users_are_isolated_and_audited(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _init(tmp_path, monkeypatch)
    with TestClient(create_app()) as client:
        jwt_path = tmp_path / "secrets" / "jwt.key"
        assert jwt_path.is_file()
        _assert_private(jwt_path)

        missing = client.get("/api/auth/me")
        assert missing.status_code == 401
        assert missing.json()["code"] == "unauthorized"

        wrong = client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "Wrong9999", "profile": "trade"},
        )
        assert wrong.status_code == 401
        assert wrong.json()["message"] == "用户名或密码错误"
        unknown = client.post(
            "/api/auth/login",
            json={"username": "nobody", "password": "Wrong9999", "profile": "trade"},
        )
        assert unknown.json()["message"] == "用户名或密码错误"

        admin_token = _token(client, "admin", "Admin1234")
        _use(client, admin_token)
        me = client.get("/api/auth/me")
        assert me.status_code == 200
        assert me.json()["role"] == "admin"
        assert me.json()["username"] == "admin"

        weak = client.post(
            "/api/users",
            json={"username": "weakuser", "password": "short", "role": "user", "profile": "trade"},
        )
        assert weak.status_code == 400
        assert "密码至少 8 位" in weak.json()["message"]

        created = client.post(
            "/api/users",
            json={"username": "userb", "password": "Userb1234", "role": "user", "profile": "trade"},
        )
        assert created.status_code == 200, created.text
        user_b = created.json()
        assert user_b["role"] == "user"

        model = client.post(
            "/api/models",
            json={
                "provider": "openai_compatible",
                "base_url": "https://example.com/v1",
                "api_key": "sk-local-test",
                "model_name": "demo",
            },
        )
        assert model.status_code == 200, model.text
        model_id = model.json()["id"]

        expert = client.post(
            "/api/experts",
            json={"name": "管理员专家", "persona": "weekly", "model_id": model_id},
        )
        assert expert.status_code == 200, expert.text
        expert_id = str(expert.json()["id"])
        assert expert.json()["owned_by_me"] is True
        session = client.post("/api/sessions", json={"expert_id": expert_id, "title": "甲的会话"})
        assert session.status_code == 200, session.text
        session_id = str(session.json()["id"])

        user_token = _token(client, "userb", "Userb1234")
        _use(client, user_token)
        assert client.get("/api/users").status_code == 403
        assert client.get("/api/audit").status_code == 403
        assert client.post(
            "/api/models",
            json={"provider": "ollama", "model_name": "nope"},
        ).status_code == 403

        hidden_expert = client.get(f"/api/experts/{expert_id}")
        assert hidden_expert.status_code == 404
        assert hidden_expert.json()["code"] == "not_found"
        hidden_session = client.get(f"/api/sessions/{session_id}/messages")
        assert hidden_session.status_code == 404
        chat = client.post(f"/api/sessions/{session_id}/chat", json={"content": "你好"})
        assert chat.status_code == 404
        assert chat.json()["code"] == "not_found"
        listed = client.get("/api/experts")
        assert listed.status_code == 200
        assert listed.json()["experts"] == []
        sessions = client.get("/api/sessions")
        assert sessions.json()["sessions"] == []

        own = client.post(
            "/api/experts",
            json={"name": "用户专家", "persona": "reading", "model_id": model_id},
        )
        assert own.status_code == 200, own.text
        own_id = str(own.json()["id"])
        own_session = client.post("/api/sessions", json={"expert_id": own_id})
        assert own_session.status_code == 200, own_session.text
        own_session_id = str(own_session.json()["id"])

        async def _scope_rows() -> None:
            async with client.app.state.db.acquire() as connection:
                await connection.execute(
                    """
                    INSERT INTO skills (id, name, path, enabled, created_at, owner_id)
                    VALUES ('skill-a', '甲', 'a.md', 1, ?, ?)
                    """,
                    (datetime.now(UTC).isoformat(), me.json()["id"]),
                )
                await connection.execute(
                    """
                    INSERT INTO skills (id, name, path, enabled, created_at, owner_id)
                    VALUES ('skill-b', '乙', 'b.md', 1, ?, ?)
                    """,
                    (datetime.now(UTC).isoformat(), user_b["id"]),
                )
                await connection.execute(
                    """
                    INSERT INTO kb_docs (id, kb_id, file, hash, created_at, owner_id)
                    VALUES ('doc-b', 'kb', 'b.txt', 'hash', ?, ?)
                    """,
                    (datetime.now(UTC).isoformat(), user_b["id"]),
                )
                await connection.execute(
                    "INSERT INTO kb_chunks (doc_id, seq, text) VALUES ('doc-b', 0, '片段')",
                )
                await connection.execute("UPDATE experts SET shared = 1 WHERE id = ?", (expert_id,))
                await connection.commit()
                visible = await list_skills(connection, user_b["id"])
                everything = await list_skills(connection, None)
                docs = await list_kb_docs(connection, user_b["id"])
            assert [item.id for item in visible] == ["skill-b"]
            assert {"skill-a", "skill-b"} <= {item.id for item in everything}
            assert [item.id for item in docs] == ["doc-b"]

        client.portal.call(_scope_rows)

        shared = client.get(f"/api/experts/{expert_id}")
        assert shared.status_code == 200
        assert shared.json()["owned_by_me"] is False
        denied = client.patch(f"/api/experts/{expert_id}", json={"name": "改名"})
        assert denied.status_code == 403
        assert denied.json()["message"] == "无权修改该专家"
        still_hidden = client.get("/api/sessions")
        assert all(item["id"] != session_id for item in still_hidden.json()["sessions"])

        _use(client, admin_token)
        both = client.get("/api/experts").json()["experts"]
        owners = {item["id"]: item["owner_id"] for item in both}
        assert owners[expert_id] != owners[own_id]
        stolen = client.post(f"/api/sessions/{own_session_id}/chat", json={"content": "代发"})
        assert stolen.status_code == 403
        assert stolen.json()["message"] == "只能在自己的会话里发消息"

        audit = client.get("/api/audit", params={"tool": "models.create"})
        assert audit.status_code == 200
        assert audit.json()["total"] >= 1
        assert "sk-local-test" not in audit.text
        assert "Userb1234" not in audit.text
        assert "Wrong9999" not in audit.text
        assert redact({"api_key": "sk-local-test", "name": "demo"}) == {
            "api_key": "***",
            "name": "demo",
        }

        removed = client.delete(f"/api/users/{user_b['id']}", params={"confirm": "true"})
        assert removed.status_code == 200, removed.text
        assert client.get(f"/api/experts/{own_id}").status_code == 404
        assert client.app.state.processor.has_expert(own_id) is False
        last = client.delete(f"/api/users/{me.json()['id']}", params={"confirm": "true"})
        assert last.status_code == 400
        assert "最后一个管理员" in last.json()["message"]

        _use(client, user_token)
        gone = client.get("/api/auth/me")
        assert gone.status_code == 401
        assert gone.json()["message"] == "登录已失效，请重新登录"
