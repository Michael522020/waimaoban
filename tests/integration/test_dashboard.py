"""控制台构建产物由 FastAPI 托管，前端路由回退到首页。"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from waimaoban.server import create_app


def test_dashboard_spa_and_api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WAIMAOBAN_DATA_DIR", str(tmp_path / "data"))
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text(
        "<!doctype html><title>外贸伴控制台</title>",
        encoding="utf-8",
    )
    (dist / "assets" / "app.js").write_text("console.log('ok')", encoding="utf-8")
    monkeypatch.setenv("WAIMAOBAN_DASHBOARD_DIST", str(dist))

    with TestClient(create_app()) as client:
        home = client.get("/")
        assert home.status_code == 200
        assert "外贸伴控制台" in home.text

        page = client.get("/experts")
        assert page.status_code == 200
        assert "外贸伴控制台" in page.text

        script = client.get("/assets/app.js")
        assert script.status_code == 200
        assert "console.log" in script.text

        missing = client.get("/assets/missing.js")
        assert missing.status_code == 404
        assert missing.text == "未找到文件"

        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["status"] == "ok"
