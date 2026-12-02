"""外贸包和跨境包的接口闭环。"""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient

from waimaoban.cli import main
from waimaoban.kuajing.pack import MockVideoProvider
from waimaoban.server import create_app

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "trade_docs"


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


def _expert(client: TestClient) -> str:
    model = client.post(
        "/api/models",
        json={"provider": "ollama", "model_name": "fake", "base_url": "http://127.0.0.1:1"},
    )
    assert model.status_code == 200, model.text
    expert = client.post(
        "/api/experts",
        json={"name": "方案专家", "persona": "trend_analyst", "model_id": model.json()["id"]},
    )
    assert expert.status_code == 200, expert.text
    return str(expert.json()["id"])


def test_doc_check_and_quote_gate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _init(tmp_path, monkeypatch)
    documents = [
        {"kind": path.stem, "name": path.name, "text": path.read_text(encoding="utf-8")}
        for path in sorted(FIXTURES.glob("*.txt"))
    ]
    with TestClient(create_app()) as client:
        _login(client)
        checked = client.post("/api/trade/doc-check", json={"documents": documents})
        assert checked.status_code == 200, checked.text
        codes = {item["code"] for item in checked.json()["findings"]}
        assert {"amount_math", "weight_logic", "date_bl_invoice"} <= codes
        assert "人工复核" in checked.json()["disclaimer"]
        quote = client.post("/api/trade/quote", json={"price": 8, "floor": 12})
        assert quote.status_code == 200, quote.text
        assert quote.json()["allowed"] is False
        denied = client.post(f"/api/approvals/{quote.json()['approval_id']}/deny")
        assert denied.status_code == 200, denied.text
        audit = client.get("/api/audit", params={"tool": "quote_issue", "page_size": 20})
        assert audit.status_code == 200, audit.text
        results = [item["result"] for item in audit.json()["entries"]]
        assert results
        assert all("低于底线" not in item for item in results)
        assert any("已拒绝" in item for item in results)
        notice = client.post("/api/trade/fx/notify", json={})
        assert notice.status_code == 200, notice.text
        assert notice.json()["delivered"] is False
        assert "样例" in notice.json()["text"]
        notes = client.get("/api/notifications")
        assert any("汇率" in item["title"] for item in notes.json()["notifications"])


def test_radar_plan_and_mock_video(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _init(tmp_path, monkeypatch)
    with TestClient(create_app()) as client:
        _login(client)
        expert_id = _expert(client)
        card = client.post("/api/kuajing/radar/cards", json={"keyword": "portable blender"})
        assert card.status_code == 200, card.text
        imported = client.post(
            f"/api/kuajing/radar/cards/{card.json()['id']}/import",
            json={"csv": "dimension,value\n搜索量增量,80\n"},
        )
        assert imported.status_code == 200, imported.text
        missing = imported.json()["report"]["missing"]
        assert "社媒讨论增速" in missing
        refused = client.post("/api/kuajing/follow", json={"text": "复制该品牌 logo", "price": 30})
        assert refused.json()["refused"] is True
        plan = client.post(
            "/api/kuajing/plans",
            json={
                "expert_id": expert_id,
                "keyword": "搅拌杯",
                "values": {"搜索量增量": 90, "社媒讨论增速": 90, "评论增速": 90, "季节性": 90},
            },
        )
        assert plan.status_code == 200, plan.text
        assert plan.json()["created"] is True
        assert len(plan.json()["files"]) == 4
        jobs = client.get("/api/cron")
        assert len(jobs.json()["jobs"]) == 4
        guided = client.post(
            "/api/kuajing/media",
            json={"topic": "搅拌杯", "platform": "TikTok", "expert_id": expert_id},
        )
        assert guided.status_code == 400
        assert "密钥" in guided.json()["message"]
        client.app.state.kuajing.use_video(MockVideoProvider())
        stored = client.post(
            "/api/kuajing/media",
            json={"topic": "搅拌杯", "platform": "TikTok", "expert_id": expert_id},
        )
        assert stored.status_code == 200, stored.text
        assert stored.json()["sha256"]
        usage = client.get("/api/kuajing/usage")
        assert usage.json()["total"] == 1
        client.app.state.kuajing.probe = _probe
        inspected = client.post(
            "/api/kuajing/inspect", json={"url": "https://shop.example", "expert_id": expert_id}
        )
        assert inspected.status_code == 200, inspected.text
        assert "证书已过期" in inspected.json()["alerts"]
        notes = client.get("/api/notifications")
        assert any("证书已过期" in item["body"] for item in notes.json()["notifications"])


def test_upload_image_mail_and_radar_list(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _init(tmp_path, monkeypatch)
    monkeypatch.setattr(
        "waimaoban.api.trade.recognize_image",
        lambda _path: "金额：900\n单价：10\n数量：100\n",
    )
    with TestClient(create_app()) as client:
        _login(client)
        checked = client.post(
            "/api/trade/doc-check",
            data={"text": "金额：1000\n", "text_kind": "lc", "text_name": "信用证"},
            files={"file": ("invoice-test.png", b"png", "image/png")},
        )
        assert checked.status_code == 200, checked.text
        body = checked.json()
        assert any(item["kind"] == "invoice" for item in body["sources"]), body
        assert body["findings"]
        mail = client.post(
            "/api/trade/mail",
            json={"kind": "开发信", "buyer": "Acme", "facts": "产品是搅拌机"},
        )
        assert mail.status_code == 200, mail.text
        assert "不会自动发送" in mail.json()["boundary"]
        created = client.post(
            "/api/kuajing/radar/cards",
            json={"keyword": "blender", "category": "厨房"},
        )
        assert created.status_code == 200, created.text
        listed = client.get("/api/kuajing/radar/cards")
        assert listed.status_code == 200, listed.text
        assert created.json()["id"] in {item["id"] for item in listed.json()["cards"]}


async def _probe(_url: str) -> dict[str, object]:
    return {"reachable": True, "ssl_days": -1, "broken": 1}
