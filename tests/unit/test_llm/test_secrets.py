"""密钥只落盘且接口不回显明文。"""

from __future__ import annotations

import os
import subprocess
from collections.abc import AsyncIterator, Sequence
from pathlib import Path

import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient

from waimaoban.cli import main
from waimaoban.llm import FakeProvider, LLMAuthError, LLMMessage, StreamEvent, ToolSpec, Usage
from waimaoban.server import create_app


class _AuthFail(FakeProvider):
    async def stream(
        self,
        messages: Sequence[LLMMessage],
        tools: Sequence[ToolSpec],
        model: str,
        *,
        max_tokens: int | None = None,
    ) -> AsyncIterator[StreamEvent]:
        raise LLMAuthError("模型 API 密钥无效，请在设置→模型中检查", provider="openai_compatible")
        yield StreamEvent.token("")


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


def _login(client: TestClient) -> None:
    response = client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "Admin1234", "profile": "trade"},
    )
    assert response.status_code == 200, response.text
    token = response.json()["access_token"]
    assert isinstance(token, str)
    client.headers["Authorization"] = f"Bearer {token}"


def test_secret_file_is_private_and_hidden_from_api(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("WAIMAOBAN_DATA_DIR", str(tmp_path))
    created = CliRunner().invoke(main, ["init", "--username", "admin", "--password", "Admin1234"])
    assert created.exit_code == 0, created.output

    secret = "sk-test-secret"
    app = create_app()
    with TestClient(app) as client:
        _login(client)
        jwt_path = tmp_path / "secrets" / "jwt.key"
        assert jwt_path.is_file()
        assert jwt_path.read_text(encoding="utf-8").strip()
        _assert_private(jwt_path)
        response = client.post(
            "/api/models",
            json={
                "provider": "openai_compatible",
                "base_url": "https://example.com/v1",
                "api_key": secret,
                "model_name": "demo",
            },
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert secret not in response.text
        assert body["has_api_key"] is True
        assert "api_key" not in body

        listed = client.get("/api/models")
        assert listed.status_code == 200
        assert secret not in listed.text

        secret_dir = tmp_path / "secrets" / "models"
        files = list(secret_dir.iterdir())
        assert len(files) == 1
        assert files[0].read_text(encoding="utf-8") == secret
        _assert_private(files[0])

        app.state.llm_runner.use_provider(
            "openai_compatible",
            FakeProvider(
                [
                    StreamEvent.token("好"),
                    StreamEvent.done(Usage(input_tokens=1, output_tokens=1)),
                ]
            ),
        )
        tested = client.post(f"/api/models/{body['id']}/test")
        assert tested.status_code == 200, tested.text
        assert tested.json()["text"] == "好"
        assert secret not in tested.text

        usage = client.get("/api/models/usage")
        assert usage.status_code == 200
        payload = usage.json()
        assert payload["input_tokens"] == 1
        assert payload["output_tokens"] == 1
        assert secret not in usage.text


def test_auth_failure_returns_chinese_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("WAIMAOBAN_DATA_DIR", str(tmp_path))
    created = CliRunner().invoke(main, ["init", "--username", "admin", "--password", "Admin1234"])
    assert created.exit_code == 0, created.output

    app = create_app()
    with TestClient(app) as client:
        _login(client)
        response = client.post(
            "/api/models",
            json={
                "provider": "ollama",
                "model_name": "qwen",
            },
        )
        assert response.status_code == 200, response.text
        model_id = response.json()["id"]
        app.state.llm_runner.use_provider("ollama", _AuthFail([]))
        tested = client.post(f"/api/models/{model_id}/test")
        assert tested.status_code == 400
        assert tested.json()["code"] == "llm_auth"
        assert "密钥" in tested.json()["message"]
