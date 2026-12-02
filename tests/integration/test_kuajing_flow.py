"""跨境电商全流程能力测试。

覆盖 FR-K07~FR-K12 与实施计划 v2.3 红线：
- Listing 命中合规**不自动提交**；
- 买家回复**人工确认后发送**；
- **不实现**代采代发/刷单刷评/防关联技术手段；
- 数据缺失**不编造**；
- **断货与积压双预警都要有**；
- 缺成本项时**不给"利润为正"的结论**。
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient

from waimaoban.cli import main
from waimaoban.server import create_app


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    """初始化临时实例并返回已登录客户端。"""
    monkeypatch.setenv("WAIMAOBAN_DATA_DIR", str(tmp_path))
    result = CliRunner().invoke(
        main, ["init", "--username", "admin", "--password", "Admin1234"]
    )
    assert result.exit_code == 0, result.output
    with TestClient(create_app()) as test_client:
        login = test_client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "Admin1234", "profile": "kuajing"},
        )
        assert login.status_code == 200, login.text
        test_client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"
        yield test_client


# ---------- FR-K07 开店合规 ----------

def test_compliance_report_lists_checks_and_missing(client: TestClient) -> None:
    """合规报告给出清单，且无数据源时标注缺失。"""
    response = client.post(
            "/api/kuajing/flow/compliance",
        json={
            "platform": "Amazon",
            "site": "US",
            "region": "美国",
            "category": "厨房小电",
            "available_dimensions": [],
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    keys = {item["key"] for item in body["sections"]}
    assert {"certification", "consistency", "anti_link", "trademark", "tax"} <= keys
    assert body["missing"], "没有数据源时应标注缺失维度"
    anti_link = next(item for item in body["sections"] if item["key"] == "anti_link")
    assert "不提供任何规避平台检测的技术手段" in anti_link["note"]


# ---------- FR-K08 选品与测款 ----------

def test_selection_marks_missing_dimensions(client: TestClient) -> None:
    """缺失的选品维度要列出，不按默认值补齐。"""
    response = client.post(
            "/api/kuajing/flow/selection",
        json={"keyword": "portable blender", "search_trend": 70, "gross_margin": 40},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert "头部集中度" in body["missing"]
    assert "认证门槛" in body["missing"]
    assert "缺失维度未参与打分" in body["note"]


def test_test_plan_has_stop_loss_and_scale_up(client: TestClient) -> None:
    """测款方案含止损线与放量线。"""
    response = client.post(
            "/api/kuajing/flow/test-plan",
        json={"keyword": "portable blender", "budget": "3000", "unit_cost": "20"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["stop_loss"]
    assert body["scale_up"]
    assert len(body["metrics"]) >= 3


# ---------- FR-K09 Listing ----------

def test_listing_check_flags_banned_phrases(client: TestClient) -> None:
    """绝对化用语被标为违规，检查不通过。"""
    response = client.post(
            "/api/kuajing/flow/listing/check",
        json={
            "sku": "BL-001",
            "title": "Best Portable Blender No.1 Kitchen Machine",
            "bullets": [
                "100% guaranteed quality",
                "Second point",
                "Third point",
            ],
            "core_keywords": ["portable blender"],
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["passed"] is False
    assert body["violations"]
    assert any("best" in item.lower() for item in body["violations"])


def test_listing_check_warns_missing_keyword(client: TestClient) -> None:
    """核心词没进标题要给埋词提醒。"""
    response = client.post(
            "/api/kuajing/flow/listing/check",
        json={
            "sku": "BL-002",
            "title": "Kitchen Machine for Home Use",
            "bullets": [
                "第一点：核心卖点",
                "第二点：参数",
                "第三点：场景",
                "第四点：品质",
                "第五点：购买引导",
            ],
            "core_keywords": ["portable blender"],
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["keyword_warnings"]
    assert any("核心关键词" in item for item in body["keyword_warnings"])


def test_listing_submit_requires_confirmation(client: TestClient) -> None:
    """未人工确认不得提交上架。"""
    response = client.post(
            "/api/kuajing/flow/listing/submit",
        json={"confirmed": False},
    )
    assert response.status_code == 422
    assert response.json()["code"] == "listing_not_confirmed"


# ---------- FR-K10 客服与评价 ----------

def test_buyer_reply_requires_confirmation(client: TestClient) -> None:
    """买家回复未确认不得发送。"""
    blocked = client.post(
            "/api/kuajing/flow/buyer-messages/send",
        json={"reply": "Thanks for your question", "confirmed": False},
    )
    assert blocked.status_code == 422
    assert blocked.json()["code"] == "buyer_reply_not_confirmed"

    ok = client.post(
            "/api/kuajing/flow/buyer-messages/send",
        json={"reply": "Thanks for your question", "confirmed": True},
    )
    assert ok.status_code == 200, ok.text


def test_review_analysis_groups_and_improves(client: TestClient) -> None:
    """评价按维度归类并给出改进清单。"""
    response = client.post(
            "/api/kuajing/flow/reviews/analyze",
        json=[
            {"content": "the blender is broken after two days", "rating": 2},
            {"content": "damaged on arrival, packaging broken", "rating": 1},
            {"content": "shipping was very late", "rating": 2},
        ],
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["counts"]["品质"] == 2
    assert body["counts"]["物流"] == 1
    assert body["improvements"]
    assert "不做刷评" in body["note"]


def test_solicit_plan_refuses_black_hat(client: TestClient) -> None:
    """索评建议明确不做刷评与诱导好评。"""
    response = client.post(
            "/api/kuajing/flow/solicit-plan", json={"platform": "Amazon"}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert "不提供刷评" in body["note"]
    assert any("返现" in item for item in body["guidance"])


# ---------- FR-K11 库存 ----------

def test_stock_check_reports_both_alert_kinds(client: TestClient) -> None:
    """断货与积压双预警都要有。"""
    response = client.post(
            "/api/kuajing/flow/stock/check",
        json=[
            {"sku": "SKU-A", "stock": 5, "in_transit": 0, "daily_sales": 2, "age_days": 10},
            {"sku": "SKU-B", "stock": 800, "in_transit": 0, "daily_sales": 1, "age_days": 120},
        ],
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["stockout"], "应有断货预警"
    assert body["overstock"], "应有积压预警"
    assert {item["sku"] for item in body["stockout"]} == {"SKU-A"}
    assert {item["sku"] for item in body["overstock"]} == {"SKU-B"}


def test_restock_plan_requires_sales_data(client: TestClient) -> None:
    """缺少日均销量时不给补货建议。"""
    response = client.post(
            "/api/kuajing/flow/restock",
        json={"sku": "SKU-A", "stock": 10, "in_transit": 0, "daily_sales": 0},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["suggestion"] == 0
    assert "日均销量" in body["missing"]


def test_return_disposition_by_condition(client: TestClient) -> None:
    """退货按状态给出处置建议。"""
    broken = client.post(
            "/api/kuajing/flow/returns/disposition",
        json={"sku": "SKU-A", "reason": "damaged on arrival", "condition": "破损"},
    )
    assert broken.json()["disposition"] == "报废"

    intact = client.post(
            "/api/kuajing/flow/returns/disposition",
        json={"sku": "SKU-A", "reason": "customer changed mind", "condition": "外包装完好"},
    )
    assert intact.json()["disposition"] == "可二次销售"


# ---------- FR-K12 财务 ----------

def test_profit_without_costs_gives_no_conclusion(client: TestClient) -> None:
    """缺成本项时不给利润结论。"""
    response = client.post(
            "/api/kuajing/flow/profit",
        json={"sku": "SKU-A", "revenue": 100},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["profit"] is None
    assert body["margin"] is None
    assert body["complete"] is False
    assert body["missing_costs"]
    assert "未给出利润结论" in body["note"]


def test_profit_with_all_costs(client: TestClient) -> None:
    """成本齐全时给出利润与毛利率。"""
    response = client.post(
            "/api/kuajing/flow/profit",
        json={
            "sku": "SKU-A",
            "revenue": 100,
            "purchase": 30,
            "freight": 5,
            "commission": 15,
            "ad": 10,
            "return_loss": 2,
            "rate_note": "汇率 7.1，佣金率 15%",
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["complete"] is True
    assert body["profit"] == 38
    assert body["margin"] == 38.0
    assert body["rate_note"]


def test_settlement_mismatch_detected(client: TestClient) -> None:
    """结算金额对不平要报出来。"""
    response = client.post(
            "/api/kuajing/flow/settlement",
        json={
            "gross": 1000,
            "refund": 50,
            "commission": 150,
            "storage_fee": 20,
            "ad_cost": 200,
            "logistics": 80,
            "expected_net": 600,
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["matched"] is False
    assert body["difference"] != 0
    assert "不一致" in body["note"]


def test_weekly_review_gives_actions(client: TestClient) -> None:
    """周复盘给出结论与动作。"""
    response = client.post(
            "/api/kuajing/flow/review/weekly",
        json={
            "traffic": 5000,
            "conversion": 2.5,
            "profit_margin": 10,
            "stockout_skus": 2,
            "overstock_skus": 1,
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["findings"]
    assert body["actions"]
    assert any("断货" in item for item in body["findings"])
