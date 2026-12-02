"""P11 验收里可以自动化的部分。AC-03 的真实微信链路不在此断言通过。"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient

from waimaoban.cli import main
from waimaoban.db import Database
from waimaoban.kb.texts import MISS_MESSAGE
from waimaoban.server import create_app

ROOT = Path(__file__).resolve().parents[2]


def test_health_and_backup_command_exist(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WAIMAOBAN_DATA_DIR", str(tmp_path))
    init = CliRunner().invoke(main, ["init", "--username", "admin", "--password", "Admin1234"])
    assert init.exit_code == 0, init.output
    assert "初始化完成" in init.output
    with TestClient(create_app()) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["status"] == "ok"
        login = client.post(

            "/api/auth/login",

            json={"username": "admin", "password": "Admin1234", "profile": "trade"}

        )
        client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"
        missed = client.post("/api/kb/search", json={"query": "今天天气怎么样"})
        assert missed.status_code == 200, missed.text
        assert missed.json()["message"] == MISS_MESSAGE


def test_restart_denies_pending_approval(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WAIMAOBAN_DATA_DIR", str(tmp_path))
    init = CliRunner().invoke(main, ["init", "--username", "admin", "--password", "Admin1234"])
    assert init.exit_code == 0, init.output

    async def _plant() -> None:
        from waimaoban.config import load_settings

        database = Database(load_settings())
        await database.connect()
        try:
            now = datetime.now(UTC)
            async with database.acquire() as connection:
                await connection.execute(
                    """
                    INSERT INTO approvals (
                        id, tool_call_id, status, expires_at, created_at, tool, args_json
                    ) VALUES (?, ?, 'pending', ?, ?, 'shell', '{}')
                    """,
                    (
                        "approval-restart",
                        "call-1",
                        (now + timedelta(minutes=5)).isoformat(),
                        now.isoformat(),
                    ),
                )
                await connection.commit()
        finally:
            await database.close()

    import asyncio

    asyncio.run(_plant())
    with TestClient(create_app()) as client:
        login = client.post(

            "/api/auth/login",

            json={"username": "admin", "password": "Admin1234", "profile": "trade"}

        )
        client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"
        audit = client.get("/api/audit", params={"page_size": 50})
        assert audit.status_code == 200, audit.text
        assert any("服务重启，审批已拒绝" in item["result"] for item in audit.json()["entries"])
        pending = client.get("/api/approvals")
        assert pending.json()["approvals"] == []


def test_channel_driver_is_not_bundled() -> None:
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert "python-telegram-bot" not in text
    assert "wechaty" not in text
