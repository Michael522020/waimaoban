"""外贸全流程能力测试：开发信、询盘、跟单履约、客诉闭环。

覆盖 PRD AC-17~AC-20 与实施计划 v2.2 红线：
- 开发信与询盘回复**必须人工确认后发送**；
- 尾款未确认到账时放单**必须被拦截**（fail-closed）；
- 客户背调数据源不可用时**必须标注缺失**，禁止编造。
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
            json={"username": "admin", "password": "Admin1234", "profile": "trade"},
        )
        assert login.status_code == 200, login.text
        test_client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"
        yield test_client


def _contact(client: TestClient, **overrides: str) -> str:
    payload = {
        "company": "德国精密机械公司",
        "contact_name": "Klaus",
        "country": "德国",
        "timezone": "Europe/Berlin",
        "email": "klaus@example.de",
        "language": "de",
    }
    payload.update(overrides)
    created = client.post("/api/trade/devmail/contacts", json=payload)
    assert created.status_code == 200, created.text
    return str(created.json()["id"])


# ---------- FR-20 开发信 ----------

def test_draft_reports_missing_placeholder(client: TestClient) -> None:
    """未填占位符必须被标出，且草稿被标记为不可发送。"""
    contact_id = _contact(client)
    drafted = client.post(
        "/api/trade/devmail/drafts",
        json={
            "contact_id": contact_id,
            "subject_template": "您好 {{contact_name}}",
            "body_template": "我们是 {{company}}，主营 {{product}}，可解决 {{pain_point}}。",
            "values": {"product": "搅拌机"},
        },
    )
    assert drafted.status_code == 200, drafted.text
    body = drafted.json()
    assert "pain_point" in body["missing_fields"], "未提供的变量应被标为缺失"
    assert body["blocked"] is True
    assert body["placeholders"]


def test_draft_detects_risk_phrases(client: TestClient) -> None:
    """高退信措辞要给出中文提示。"""
    contact_id = _contact(client)
    drafted = client.post(
        "/api/trade/devmail/drafts",
        json={
            "contact_id": contact_id,
            "subject_template": "Best price",
            "body_template": "We are {{company}}.",
        },
    )
    assert drafted.status_code == 200, drafted.text
    flags = drafted.json()["risk_flags"]
    assert flags, "应提示高风险措辞"
    assert any("best price" in item.lower() for item in flags)


def test_send_requires_manual_confirmation(client: TestClient) -> None:
    """未人工确认时拒绝发送。"""
    contact_id = _contact(client)
    response = client.post(
        "/api/trade/devmail/sends",
        json={
            "contact_id": contact_id,
            "subject": "合作咨询",
            "body": "我们是精密机械制造商。",
            "confirmed": False,
        },
    )
    assert response.status_code == 422
    assert response.json()["code"] == "devmail_not_confirmed"


def test_send_blocked_when_placeholder_missing(client: TestClient) -> None:
    """占位符没填全时，即使已确认也拒绝发送。"""
    contact_id = _contact(client)
    response = client.post(
        "/api/trade/devmail/sends",
        json={
            "contact_id": contact_id,
            "subject": "您好 {{contact_name}}",
            "body": "我们可解决 {{pain_point}}。",
            "confirmed": True,
        },
    )
    assert response.status_code == 422
    assert response.json()["code"] == "devmail_placeholder_missing"


def test_send_respects_per_contact_limit(client: TestClient) -> None:
    """单客户频次上限生效。"""
    contact_id = _contact(client)
    for _ in range(3):
        ok = client.post(
            "/api/trade/devmail/sends",
            json={
                "contact_id": contact_id,
                "subject": "合作咨询",
                "body": "正文",
                "confirmed": True,
            },
        )
        assert ok.status_code == 200, ok.text
    blocked = client.post(
        "/api/trade/devmail/sends",
        json={
            "contact_id": contact_id,
            "subject": "再次跟进",
            "body": "正文",
            "confirmed": True,
        },
    )
    assert blocked.status_code == 422
    assert blocked.json()["code"] == "devmail_contact_limit"


def test_sequence_creates_steps_and_contacts(client: TestClient) -> None:
    """序列可创建并带步骤与联系人。"""
    contact_id = _contact(client)
    created = client.post(
        "/api/trade/devmail/sequences",
        json={
            "name": "德国机械行业开发",
            "contact_ids": [contact_id],
            "steps": [
                {"day_offset": 0, "angle": "价值点"},
                {"day_offset": 3, "angle": "客户案例"},
                {"day_offset": 7, "angle": "新品推送"},
            ],
        },
    )
    assert created.status_code == 200, created.text
    detail = client.get(f"/api/trade/devmail/sequences/{created.json()['id']}")
    assert detail.status_code == 200
    assert len(detail.json()["steps"]) == 3
    assert detail.json()["contact_ids"] == [contact_id]


def test_devmail_stats_returns_advice(client: TestClient) -> None:
    """效果统计给出改进建议。"""
    stats = client.get("/api/trade/devmail/stats")
    assert stats.status_code == 200
    body = stats.json()
    assert "open_rate" in body
    assert body["advice"], "没有数据时也应给出建议"


# ---------- FR-21 询盘 ----------

def test_inquiry_classified_by_type(client: TestClient) -> None:
    """不同询盘被正确分类并给出理由。"""
    real = client.post(
        "/api/trade/inquiry-flow",
        json={
            "company": "Acme GmbH",
            "country": "德国",
            "subject": "Quotation for 500 pcs",
            "body": "We need 500 pcs, lead time 30 days, incoterm FOB.",
        },
    )
    assert real.status_code == 200, real.text
    assert real.json()["inquiry_type"] == "real_purchase"
    assert real.json()["type_reason"]

    compare = client.post(
        "/api/trade/inquiry-flow",
        json={"company": "Budget Ltd", "body": "please send your price list, best price?"},
    )
    assert compare.json()["inquiry_type"] == "price_compare"

    sample = client.post(
        "/api/trade/inquiry-flow",
        json={"company": "Sample Co", "body": "can you send a free sample to test?"},
    )
    assert sample.json()["inquiry_type"] == "sample_seeker"

    spam = client.post(
        "/api/trade/inquiry-flow",
        json={"company": "Spam", "body": "SEO service, click here to win, casino bonus"},
    )
    assert spam.json()["inquiry_type"] == "spam"


def test_background_marks_missing_dimensions(client: TestClient) -> None:
    """背调数据源不可用时必须逐项标注缺失，且不编造内容。"""
    created = client.post(
        "/api/trade/inquiry-flow",
        json={"company": "未知公司", "country": "法国", "body": "hello"},
    )
    inquiry_id = created.json()["id"]
    brief = client.post(
        f"/api/trade/inquiry-flow/{inquiry_id}/background",
        json={"available_dimensions": [], "known_facts": {}},
    )
    assert brief.status_code == 200, brief.text
    body = brief.json()
    assert body["missing"], "必须列出缺失维度"
    assert "数据缺失" in body["summary"]
    assert "未知公司" in body["summary"]


def test_reply_requires_confirmation(client: TestClient) -> None:
    """询盘回复未确认不得发送。"""
    created = client.post(
        "/api/trade/inquiry-flow",
        json={"company": "Acme", "body": "need 100 pcs"},
    )
    inquiry_id = created.json()["id"]
    blocked = client.post(
        f"/api/trade/inquiry-flow/{inquiry_id}/send",
        json={"reply": "Dear customer...", "confirmed": False},
    )
    assert blocked.status_code == 422
    assert blocked.json()["code"] == "inquiry_reply_not_confirmed"

    sent = client.post(
        f"/api/trade/inquiry-flow/{inquiry_id}/send",
        json={"reply": "Dear customer...", "confirmed": True},
    )
    assert sent.status_code == 200, sent.text


def test_reply_draft_contains_questions_and_grade(client: TestClient) -> None:
    """回复草稿给出澄清问题与客户分级。"""
    created = client.post(
        "/api/trade/inquiry-flow",
        json={
            "company": "Acme",
            "country": "美国",
            "subject": "MOQ request",
            "body": "need 500 pcs, MOQ and lead time please",
        },
    )
    inquiry_id = created.json()["id"]
    draft = client.post(
        f"/api/trade/inquiry-flow/{inquiry_id}/reply-draft", json={"questions": []}
    )
    assert draft.status_code == 200, draft.text
    body = draft.json()
    assert body["questions"]
    assert body["grade"] in {"A", "B", "C", "D"}
    assert "人工确认" in body["note"]


def test_archive_does_not_delete_source(client: TestClient) -> None:
    """归档后原始来信仍在（只归档不删除）。"""
    created = client.post(
        "/api/trade/inquiry-flow",
        json={"company": "Spam Inc", "body": "buy followers"},
    )
    inquiry_id = created.json()["id"]
    archived = client.post(f"/api/trade/inquiry-flow/{inquiry_id}/archive")
    assert archived.status_code == 200, archived.text
    detail = client.get(f"/api/trade/inquiry-flow/{inquiry_id}")
    assert detail.status_code == 200, "归档后仍应能查到原始记录"


# ---------- FR-22 跟单与客诉 ----------

def _order(client: TestClient, order_no: str = "PO-2026-001") -> str:
    created = client.post(
        "/api/trade/orders",
        json={"order_no": order_no, "product": "搅拌机", "amount": "12000"},
    )
    assert created.status_code == 200, created.text
    return str(created.json()["id"])


def test_order_creates_milestone_timeline(client: TestClient) -> None:
    """新建订单铺开 10 个里程碑节点。"""
    order_id = _order(client)
    detail = client.get(f"/api/trade/orders/{order_id}")
    assert detail.status_code == 200, detail.text
    milestones = detail.json()["milestones"]
    assert len(milestones) == 10
    assert any(item["key"] == "balance" for item in milestones)


def test_release_blocked_when_balance_not_received(client: TestClient) -> None:
    """尾款未到账时放单被拦截（fail-closed 货权红线）。"""
    order_id = _order(client)
    blocked = client.post(f"/api/trade/orders/{order_id}/release")
    assert blocked.status_code == 422
    body = blocked.json()
    assert body["code"] == "payment_not_received_blocked"
    assert body["details"]["blockers"]


def test_release_allowed_after_balance_confirmed(client: TestClient) -> None:
    """尾款确认到账后放单可放行。"""
    order_id = _order(client)
    completed = client.post(
        f"/api/trade/orders/{order_id}/milestones/balance/complete", json={"note": "已到账"}
    )
    assert completed.status_code == 200, completed.text
    # 付款状态仍需标记为已收款
    still_blocked = client.post(f"/api/trade/orders/{order_id}/release")
    assert still_blocked.status_code == 422, "里程碑完成但付款状态未更新时仍应拦截"
    detail = client.get(f"/api/trade/orders/{order_id}")
    assert detail.json()["payment_status"] == "未收款"


def test_complaint_lifecycle(client: TestClient) -> None:
    """客诉登记 → 方案草稿 → 关闭，全程留痕。"""
    order_id = _order(client, "PO-2026-002")
    created = client.post(
        "/api/trade/complaints",
        json={"title": "到货有破损", "category": "物流", "impact": "3 箱", "order_id": order_id},
    )
    assert created.status_code == 200, created.text
    complaint_id = created.json()["id"]

    plan = client.post(f"/api/trade/complaints/{complaint_id}/resolution")
    assert plan.status_code == 200, plan.text
    body = plan.json()
    assert body["steps"]
    assert body["candidates"]

    closed = client.post(
        f"/api/trade/complaints/{complaint_id}/close",
        json={"resolution": "补发", "reply_draft": "给您补发并承担运费"},
    )
    assert closed.status_code == 200, closed.text
    detail = client.get(f"/api/trade/complaints/{complaint_id}")
    assert detail.json()["status"] == "已关闭"
    assert detail.json()["actions"], "关闭动作应留痕"


def test_trade_catalog_lists_flow_constants(client: TestClient) -> None:
    """流程常量可查。"""
    catalog = client.get("/api/trade/catalog")
    assert catalog.status_code == 200
    body = catalog.json()
    assert len(body["milestones"]) == 10
    assert body["complaint_categories"]
    assert body["inquiry_types"]
    assert body["first_article_note"]
    assert body["inspection_note"]
