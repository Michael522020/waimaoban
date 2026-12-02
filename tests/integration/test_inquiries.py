"""询盘记入看板后可以改状态，并按五态汇总。"""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient

from waimaoban.cli import main
from waimaoban.server import create_app


def test_inquiry_board_moves_and_counts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WAIMAOBAN_DATA_DIR", str(tmp_path))
    result = CliRunner().invoke(main, ["init", "--username", "admin", "--password", "Admin1234"])
    assert result.exit_code == 0, result.output
    with TestClient(create_app()) as client:
        login = client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "Admin1234", "profile": "trade"},
        )
        assert login.status_code == 200, login.text
        client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"
        created = client.post(
            "/api/trade/inquiries",
            json={
                "company": "Acme",
                "country": "德国",
                "source": "展会",
                "salesperson": "李敏",
                "summary": "询问搅拌机报价",
            },
        )
        assert created.status_code == 200, created.text
        inquiry_id = created.json()["id"]
        assert created.json()["status"] == "待处理"
        moved = client.patch(f"/api/trade/inquiries/{inquiry_id}", json={"status": "已报价"})
        assert moved.status_code == 200, moved.text
        assert moved.json()["status"] == "已报价"
        listed = client.get("/api/trade/inquiries", params={"salesperson": "李敏"})
        assert listed.status_code == 200, listed.text
        assert [item["company"] for item in listed.json()["inquiries"]] == ["Acme"]
        funnel = client.get("/api/trade/inquiries/funnel", params={"country": "德国"})
        assert funnel.status_code == 200, funnel.text
        counts = {item["status"]: item["count"] for item in funnel.json()["columns"]}
        assert counts["已报价"] == 1
        assert counts["待处理"] == 0
        rejected = client.patch(f"/api/trade/inquiries/{inquiry_id}", json={"status": "已发货"})
        assert rejected.status_code == 400
        assert "询盘状态" in rejected.json()["message"]
        missing = client.patch("/api/trade/inquiries/missing", json={"status": "已成交"})
        assert missing.status_code == 404
        assert missing.json()["message"] == "询盘不存在"
