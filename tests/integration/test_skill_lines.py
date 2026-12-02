"""随包技能按产品线安装，列表带回 line。"""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient

from waimaoban.cli import main
from waimaoban.server import create_app


def test_installed_skills_carry_product_line(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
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
        response = client.get("/api/skills")
        assert response.status_code == 200, response.text
        lines = {item["name"]: item["line"] for item in response.json()["skills"]}
    assert lines["单证勾稽"] == "trade"
    assert lines["汇率监控"] == "trade"
    assert lines["HS编码查询"] == "trade"
    assert lines["贸易术语速查"] == "trade"
    assert lines["爆款雷达"] == "kuajing"
    assert lines["合规跟款"] == "kuajing"
    assert lines["爆款预测"] == "kuajing"
    assert lines["短视频脚本"] == "kuajing"
    assert lines["评论回复"] == "kuajing"
    assert lines["独立站运营"] == "kuajing"
