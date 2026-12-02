"""备份可恢复，通道接口不回显密钥。"""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient

from waimaoban.cli import main
from waimaoban.server import create_app


def _init(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WAIMAOBAN_DATA_DIR", str(tmp_path))
    result = CliRunner().invoke(main, ["init", "--username", "admin", "--password", "Admin1234"])
    assert result.exit_code == 0, result.output


def _login(client: TestClient) -> None:
    response = client.post(

        "/api/auth/login",

        json={"username": "admin", "password": "Admin1234", "profile": "trade"}

    )
    assert response.status_code == 200, response.text
    client.headers["Authorization"] = f"Bearer {response.json()['access_token']}"


def test_backup_and_restore_roundtrip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _init(tmp_path, monkeypatch)
    note = tmp_path / "agents" / "note.txt"
    note.parent.mkdir(parents=True, exist_ok=True)
    note.write_text("跟单备忘", encoding="utf-8")
    backed = CliRunner().invoke(main, ["backup", "--output", str(tmp_path / "out")])
    assert backed.exit_code == 0, backed.output
    assert "已生成备份" in backed.output
    note.unlink()
    archive = next((tmp_path / "out").glob("*.zip"))
    restored = CliRunner().invoke(main, ["restore", str(archive)])
    assert restored.exit_code == 0, restored.output
    assert note.read_text(encoding="utf-8") == "跟单备忘"
    bad = CliRunner().invoke(main, ["restore", str(note)])
    assert bad.exit_code != 0
    assert "无法读取" in bad.output or "版本" in bad.output


def test_channel_api_keeps_secret(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _init(tmp_path, monkeypatch)
    with TestClient(create_app()) as client:
        _login(client)
        model = client.post(
            "/api/models",
            json={"provider": "ollama", "model_name": "fake", "base_url": "http://127.0.0.1:1"},
        )
        expert = client.post(
            "/api/experts",
            json={"name": "通道专家", "persona": "general", "model_id": model.json()["id"]},
        )
        created = client.post(
            "/api/channels",
            json={
                "type": "telegram",
                "expert_id": expert.json()["id"],
                "credential": "tg-secret-token",
            },
        )
        assert created.status_code == 200, created.text
        assert "tg-secret-token" not in created.text
        assert created.json()["has_credential"] is True
        assert "尚未接入" in created.json()["notice"]
        tested = client.post(f"/api/channels/{created.json()['id']}/test", json={"text": "你好"})
        assert tested.status_code == 200, tested.text
        assert tested.json()["delivered"] is False
        assert "尚未接入" in tested.json()["message"]
