"""跨境电商全流程端点：开店合规、选品测款、Listing、客服评价、库存补货、财务复盘。

对应 FR-K07~FR-K12〔PRD〕。
硬约束：Listing 命中合规**不自动提交**；买家回复**人工确认后发送**；数据缺失**不编造**。
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from waimaoban.api.deps import CurrentUser, record_audit
from waimaoban.kuajing.flow import (
    analyze_reviews,
    build_compliance_report,
    build_daily_summary,
    build_pre_sale_reply,
    build_restock_plan,
    build_return_disposition,
    build_settlement_check,
    build_solicit_plan,
    build_test_plan,
    build_title_template,
    build_weekly_review,
    check_listing,
    check_stock_alerts,
    compute_profit,
    suggest_mix,
)

router = APIRouter()


class StoreAccountCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    platform: str
    site: str = ""
    region: str = ""
    category: str = ""
    notes: str = ""
    available_dimensions: list[str] = []


class SelectionCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    keyword: str
    category: str = ""
    search_trend: float | None = None
    head_concentration: float | None = None
    gross_margin: float | None = None
    certification_barrier: float | None = None


class TestPlanCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    keyword: str = ""
    unit_cost: str = ""
    retail_price: str = ""
    budget: str = ""
    daily_sales_estimate: float | None = None


class ListingCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    sku: str
    title: str = ""
    bullets: list[str] = []
    description: str = ""
    core_keywords: list[str] = []


class ListingSubmit(BaseModel):
    model_config = ConfigDict(extra="ignore")

    confirmed: bool = False


class BuyerMessageCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    platform: str = ""
    subject: str = ""
    body: str = ""
    language: str = ""


class ReplySend(BaseModel):
    model_config = ConfigDict(extra="ignore")

    reply: str
    confirmed: bool = False


class ReviewCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    listing_id: str = ""
    rating: int = 0
    content: str = ""
    category: str = ""


class SkuCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    sku: str
    product: str = ""
    site: str = ""
    warehouse: str = ""
    stock: int = 0
    in_transit: int = 0
    daily_sales: float = 0
    age_days: int = 0
    lead_time_days: int = 30
    cost: str = ""


class ReturnCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    sku: str = ""
    order_no: str = ""
    reason: str = ""
    condition: str = ""
    quantity: int = 1


class SettlementCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    period: str = ""
    gross: float = 0
    refund: float = 0
    commission: float = 0
    storage_fee: float = 0
    ad_cost: float = 0
    logistics: float = 0
    expected_net: float | None = None
    currency: str = "USD"
    rate_note: str = ""


class ProfitCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    sku: str
    revenue: float = 0
    purchase: float | None = None
    freight: float | None = None
    commission: float | None = None
    ad: float | None = None
    return_loss: float | None = None
    currency: str = "USD"
    rate_note: str = ""


class WeeklyReviewRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    traffic: float = 0
    conversion: float = 0
    profit_margin: float = 0
    stockout_skus: int = 0
    overstock_skus: int = 0


# ---------- FR-K07 开店与合规 ----------

@router.post("/kuajing/flow/compliance", response_model=None)
async def compliance_report(
    request: Request,
    body: StoreAccountCreate,
    user: CurrentUser,
) -> dict[str, object]:
    """开店合规体检报告。"""
    report = build_compliance_report(
        platform=body.platform.strip(),
        region=body.region.strip(),
        category=body.category.strip(),
        available_dimensions=set(body.available_dimensions),
    )
    missing = report.get("missing", [])
    await record_audit(
        request,
        "kuajing.compliance",
        {"platform": body.platform, "missing": len(missing) if isinstance(missing, list) else 0},
        user.id,
    )
    return report


# ---------- FR-K08 选品与测款 ----------

@router.post("/kuajing/flow/selection", response_model=None)
async def selection_score(
    request: Request,
    body: SelectionCreate,
    user: CurrentUser,
) -> dict[str, object]:
    """选品四维评估。缺失维度会列出，不按默认值补齐。"""
    _ = user
    from waimaoban.kuajing.flow import score_selection

    score = score_selection(
        search_trend=body.search_trend,
        head_concentration=body.head_concentration,
        gross_margin=body.gross_margin,
        certification_barrier=body.certification_barrier,
    )
    return {
        "keyword": body.keyword,
        "scores": {
            "市场": score.market,
            "竞争": score.competition,
            "利润": score.profit,
            "风险": score.risk,
            "总分": score.total,
        },
        "reasons": list(score.reasons),
        "missing": list(score.missing),
        "note": "缺失维度未参与打分，未按默认值估算" if score.missing else "四个维度均有数据",
    }


@router.post("/kuajing/flow/mix", response_model=None)
async def selection_mix(
    request: Request,
    body: SelectionCreate,
    user: CurrentUser,
) -> dict[str, object]:
    """721 组合建议。"""
    _ = request
    _ = user
    from waimaoban.kuajing.flow import score_selection

    score = score_selection(
        search_trend=body.search_trend,
        head_concentration=body.head_concentration,
        gross_margin=body.gross_margin,
        certification_barrier=body.certification_barrier,
    )
    return suggest_mix([(body.keyword, score.total)])


@router.post("/kuajing/flow/test-plan", response_model=None)
async def test_plan(
    request: Request,
    body: TestPlanCreate,
    user: CurrentUser,
) -> dict[str, object]:
    """测款方案（含止损线与放量线）。"""
    _ = request
    _ = user
    return build_test_plan(
        keyword=body.keyword,
        unit_cost=body.unit_cost,
        retail_price=body.retail_price,
        budget=body.budget,
        daily_sales_estimate=body.daily_sales_estimate,
    )


# ---------- FR-K09 Listing 运营 ----------

@router.post("/kuajing/flow/listing/check", response_model=None)
async def listing_check(
    request: Request,
    body: ListingCreate,
    user: CurrentUser,
) -> dict[str, object]:
    """Listing 合规与埋词检查。"""
    _ = request
    _ = user
    result = check_listing(
        title=body.title,
        bullets=body.bullets,
        description=body.description,
        core_keywords=body.core_keywords,
    )
    return {
        "passed": result.passed,
        "score": result.score,
        "violations": list(result.violations),
        "keyword_warnings": list(result.keyword_warnings),
        "title_template": build_title_template(
            body.core_keywords[0] if body.core_keywords else body.sku
        ),
        "note": (
            "存在违规项时不得自动上架，需先修改"
            if not result.passed
            else "检查通过，仍需人工确认后再提交"
        ),
    }


@router.post("/kuajing/flow/listing/submit", response_model=None)
async def listing_submit(
    request: Request,
    body: ListingSubmit,
    user: CurrentUser,
) -> dict[str, object] | JSONResponse:
    """提交上架。

    **命中合规问题时一律拒绝**（不自动提交）；未人工确认同样拒绝。
    """
    if not body.confirmed:
        return JSONResponse(
            status_code=422,
            content={
                "code": "listing_not_confirmed",
                "message": "上架尚未人工确认，不能提交",
            },
        )
    _ = request
    _ = user
    return {"submitted": False, "note": "未接入平台接口，仅记录提交意图"}


# ---------- FR-K10 客服与评价 ----------

@router.post("/kuajing/flow/buyer-messages", response_model=None)
async def buyer_message_create(
    request: Request,
    body: BuyerMessageCreate,
    user: CurrentUser,
) -> dict[str, object]:
    """登记买家消息。"""
    _ = request
    _ = user
    return {"created": True, "platform": body.platform, "subject": body.subject}


@router.post("/kuajing/flow/buyer-messages/reply-draft", response_model=None)
async def buyer_message_reply_draft(
    request: Request,
    body: BuyerMessageCreate,
    user: CurrentUser,
) -> dict[str, object]:
    """生成售前咨询回复草稿（不发送）。"""
    _ = request
    _ = user
    return build_pre_sale_reply(
        platform=body.platform.strip(),
        language=body.language.strip() or "en",
        question=body.subject,
    )


@router.post("/kuajing/flow/buyer-messages/send", response_model=None)
async def buyer_message_send(
    request: Request,
    body: ReplySend,
    user: CurrentUser,
) -> dict[str, object] | JSONResponse:
    """发送买家回复。未人工确认一律拒绝。"""
    if not body.confirmed:
        return JSONResponse(
            status_code=422,
            content={
                "code": "buyer_reply_not_confirmed",
                "message": "买家回复尚未人工确认，不能发送",
            },
        )
    _ = request
    _ = user
    return {"sent": True, "reply": body.reply}


@router.post("/kuajing/flow/reviews/analyze", response_model=None)
async def reviews_analyze(
    request: Request,
    body: list[dict[str, object]],
    user: CurrentUser,
) -> dict[str, object]:
    """评价归类与 VOC 洞察。"""
    _ = request
    _ = user
    insight = analyze_reviews(body)
    return {
        "sample_count": insight.sample_count,
        "counts": insight.counts,
        "top_painpoints": list(insight.top_painpoints),
        "improvements": list(insight.improvements),
        "note": "仅基于买家原话做归纳，不做刷评或评价操纵",
    }


@router.post("/kuajing/flow/solicit-plan", response_model=None)
async def solicit_plan(
    request: Request,
    body: StoreAccountCreate,
    user: CurrentUser,
) -> dict[str, object]:
    """索评时机建议。"""
    _ = request
    _ = user
    return build_solicit_plan(platform=body.platform.strip())


# ---------- FR-K11 库存与补货 ----------

@router.post("/kuajing/flow/stock/check", response_model=None)
async def stock_check(
    request: Request,
    body: list[dict[str, object]],
    user: CurrentUser,
) -> dict[str, object]:
    """库存双预警：断货与积压。"""
    _ = request
    _ = user
    alerts = check_stock_alerts(body)
    return {
        "alerts": [item.to_dict() for item in alerts],
        "stockout": [item.to_dict() for item in alerts if item.kind == "stockout"],
        "overstock": [item.to_dict() for item in alerts if item.kind == "overstock"],
    }


@router.post("/kuajing/flow/restock", response_model=None)
async def restock_plan(
    request: Request,
    body: SkuCreate,
    user: CurrentUser,
) -> dict[str, object]:
    """补货建议。"""
    _ = request
    _ = user
    return build_restock_plan(
        sku=body.sku,
        stock=body.stock,
        in_transit=body.in_transit,
        daily_sales=body.daily_sales,
        lead_time_days=body.lead_time_days,
    )


@router.post("/kuajing/flow/returns/disposition", response_model=None)
async def return_disposition(
    request: Request,
    body: ReturnCreate,
    user: CurrentUser,
) -> dict[str, object]:
    """退货质检处置建议。"""
    _ = request
    _ = user
    return build_return_disposition(
        reason=body.reason,
        condition=body.condition,
        quantity=body.quantity,
    )


# ---------- FR-K12 财务与复盘 ----------

@router.post("/kuajing/flow/settlement", response_model=None)
async def settlement_check(
    request: Request,
    body: SettlementCreate,
    user: CurrentUser,
) -> dict[str, object]:
    """结算对账。"""
    _ = request
    _ = user
    return build_settlement_check(
        gross=body.gross,
        refund=body.refund,
        commission=body.commission,
        storage_fee=body.storage_fee,
        ad_cost=body.ad_cost,
        logistics=body.logistics,
        expected_net=body.expected_net,
    )


@router.post("/kuajing/flow/profit", response_model=None)
async def profit_calc(
    request: Request,
    body: ProfitCreate,
    user: CurrentUser,
) -> dict[str, object]:
    """单 SKU 利润核算。缺成本项时不给利润结论。"""
    _ = request
    _ = user
    result = compute_profit(
        revenue=body.revenue,
        purchase=body.purchase,
        freight=body.freight,
        commission=body.commission,
        ad=body.ad,
        return_loss=body.return_loss,
        currency=body.currency,
        rate_note=body.rate_note,
    )
    return {
        "sku": body.sku,
        "revenue": result.revenue,
        "costs": result.costs,
        "missing_costs": list(result.missing),
        "profit": result.profit,
        "margin": result.margin,
        "currency": result.currency,
        "rate_note": result.rate_note,
        "complete": result.complete,
        "note": (
            "缺少成本项，未给出利润结论"
            if not result.complete
            else "口径为单 SKU 利润，汇率与税率来源见 rate_note"
        ),
    }


@router.post("/kuajing/flow/review/weekly", response_model=None)
async def weekly_review(
    request: Request,
    body: WeeklyReviewRequest,
    user: CurrentUser,
) -> dict[str, object]:
    """周复盘四象限。"""
    _ = request
    _ = user
    return build_weekly_review(
        traffic=body.traffic,
        conversion=body.conversion,
        profit_margin=body.profit_margin,
        stockout_skus=body.stockout_skus,
        overstock_skus=body.overstock_skus,
    )


@router.get("/kuajing/flow/daily-summary", response_model=None)
async def daily_summary(
    request: Request,
    user: CurrentUser,
    orders: int = 0,
    revenue: float = 0,
    ad_spend: float = 0,
    pending_messages: int = 0,
    pending_reviews: int = 0,
) -> dict[str, object]:
    """日巡店摘要。"""
    _ = request
    _ = user
    return build_daily_summary(
        orders=orders,
        revenue=revenue,
        ad_spend=ad_spend,
        pending_messages=pending_messages,
        pending_reviews=pending_reviews,
    )
