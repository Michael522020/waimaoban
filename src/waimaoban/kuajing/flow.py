"""跨境电商全流程业务逻辑。

对应 FR-K07~FR-K12〔PRD〕。四条硬约束：
1. **Listing 命中合规问题不得自动上架**；
2. **防关联只给自查清单与提醒**，不实现规避平台检测的技术手段；
3. **不刷单、不刷评、不诱导好评**；
4. **数据源不可用时标注"该维度数据缺失"**，禁止编造。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# ---------- FR-K07 开店与合规 ----------

#: 常见产品认证要求（按公开规则整理，仅作提示，实际以目标市场法规为准）。
CERTIFICATION_HINTS: tuple[tuple[str, str], ...] = (
    ("欧盟", "CE 指令（机械/电子/安全）、RoHS（电子类）"),
    ("美国", "FCC（无线与电子）、FDA（接触食品/医疗类）"),
    ("日本", "PSC（电气与儿童用品）"),
    ("英国", "UKCA 标识"),
    ("通用", "产品责任险与运输鉴定（部分平台强制）"),
)

#: 平台资料一致性自查项。
CONSISTENCY_CHECKS: tuple[str, ...] = (
    "公司名称与营业执照完全一致",
    "地址与营业执照一致（门牌号与房间号都要写）",
    "法人姓名与身份证一致",
    "联系电话可接通且为企业号码",
    "邮箱为全新未注册过该平台的企业邮箱",
    "收款账户户名与公司主体一致",
)

#: 防关联自查项（只做提醒，不提供任何规避手段）。
ANTI_LINK_CHECKS: tuple[str, ...] = (
    "同一台电脑不要注册多个同平台店铺",
    "同一手机号与邮箱不要用于多个店铺",
    "网络环境保持稳定，避免频繁切换地区",
    "店铺资料（名称、地址、联系方式）不要高度雷同",
    "法人、股东、收款信息之间不要形成交叉关联",
    "不要使用他人代办或代运营的店铺资料",
)

#: 商标风险提示（不代查，只给自查指引）。
TRADEMARK_CHECKS: tuple[str, ...] = (
    "在目标市场的官方商标数据库检索品牌名是否已被注册",
    "检索拟用图形的相似商标（图形商标也要查）",
    "确认产品通用描述词不能被注册为商标（如「便携式搅拌机」）",
    "核对供货方出具的授权链条是否完整",
)


def build_compliance_report(
    *,
    platform: str,
    region: str,
    category: str = "",
    available_dimensions: set[str] | None = None,
) -> dict[str, object]:
    """生成开店合规体检报告。

    ``available_dimensions`` 为空表示没有可用的数据源——此时所有自动检查维度都标注缺失，
    只输出静态清单，不做任何推测。
    """
    available = available_dimensions if available_dimensions is not None else set()
    missing: list[str] = []

    certifications = [
        {"market": market, "requirement": requirement}
        for market, requirement in CERTIFICATION_HINTS
        if region and market in region or market == "通用"
    ]
    if not region:
        missing.append("目标市场")

    sections: list[dict[str, object]] = [
        {
            "key": "certification",
            "label": "产品认证要求",
            "items": certifications,
            "note": "以上为公开规则整理，实际要求以目标市场现行法规与平台类目规则为准",
        },
        {
            "key": "consistency",
            "label": "平台资料一致性自查",
            "items": list(CONSISTENCY_CHECKS),
            "note": "资料不一致是驳回与关联判定的常见原因",
        },
        {
            "key": "anti_link",
            "label": "账号关联风险自查",
            "items": list(ANTI_LINK_CHECKS),
            "note": "本项仅提供自查清单，不提供任何规避平台检测的技术手段",
        },
        {
            "key": "trademark",
            "label": "商标与品牌风险自查",
            "items": list(TRADEMARK_CHECKS),
            "note": "请自行在官方商标库检索或咨询专业人士",
        },
        {
            "key": "tax",
            "label": "税务与登记",
            "items": [
                "确认销售地 VAT / GST / 销售税的注册与申报义务",
                "确认是否需要提供税号证明",
                "核对平台代扣代缴规则与本地申报口径",
            ],
            "note": "税务口径请咨询专业会计或税务顾问",
        },
    ]

    if not available:
        missing.append("平台规则与店铺实际状态数据")

    return {
        "platform": platform,
        "region": region,
        "category": category,
        "sections": sections,
        "missing": missing,
        "note": (
            "缺失维度未做任何推测；本报告为自查清单，不构成法律或税务意见"
            if missing
            else "本报告为自查清单，不构成法律或税务意见"
        ),
    }


# ---------- FR-K08 选品与测款 ----------

#: 选品四维权重（合计 1.0）。
SELECTION_WEIGHTS: dict[str, float] = {
    "market": 0.30,
    "competition": 0.25,
    "profit": 0.30,
    "risk": 0.15,
}


@dataclass(frozen=True)
class SelectionScore:
    """选品四维评估结果。"""

    market: float
    competition: float
    profit: float
    risk: float
    total: float
    reasons: tuple[str, ...] = ()
    missing: tuple[str, ...] = field(default=())


def score_selection(
    *,
    search_trend: float | None = None,
    head_concentration: float | None = None,
    review_count: float | None = None,
    gross_margin: float | None = None,
    certification_barrier: float | None = None,
) -> SelectionScore:
    """选品四维评估。

    缺失的维度不参与打分，并在 ``missing`` 中列出——**不按默认值补齐**，
    避免"看起来有数据、其实是猜的"。
    """
    reasons: list[str] = []
    missing: list[str] = []

    def _value(raw: float | None, key: str, label: str) -> float | None:
        if raw is None:
            missing.append(label)
            return None
        reasons.append(f"{label} {raw:g}")
        return raw

    market = _value(search_trend, "market", "搜索趋势")
    competition = _value(head_concentration, "competition", "头部集中度")
    profit = _value(gross_margin, "profit", "毛利率")
    risk = _value(certification_barrier, "risk", "认证门槛")

    parts: list[tuple[str, float, float | None]] = []
    if market is not None:
        parts.append(("market", SELECTION_WEIGHTS["market"], market))
    if competition is not None:
        parts.append(("competition", SELECTION_WEIGHTS["competition"], competition))
    if profit is not None:
        parts.append(("profit", SELECTION_WEIGHTS["profit"], profit))
    if risk is not None:
        parts.append(("risk", SELECTION_WEIGHTS["risk"], risk))

    if parts:
        weight_sum = sum(weight for _, weight, _ in parts)
        total = sum(weight * (value or 0.0) for _, weight, value in parts) / weight_sum
    else:
        total = 0.0

    return SelectionScore(
        market=market or 0.0,
        competition=competition or 0.0,
        profit=profit or 0.0,
        risk=risk or 0.0,
        total=round(total, 1),
        reasons=tuple(reasons),
        missing=tuple(missing),
    )


def suggest_mix(scores: list[tuple[str, float]]) -> dict[str, object]:
    """按 721 模型给出选品组合建议（成熟 70% / 趋势 20% / 创新 10%）。"""
    if not scores:
        return {"mature": [], "trending": [], "innovative": [], "note": "暂无候选品"}
    ordered = sorted(scores, key=lambda item: item[1], reverse=True)
    total = len(ordered)
    mature_count = max(1, round(total * 0.7))
    trending_count = max(1, round(total * 0.2)) if total >= 3 else 0
    return {
        "mature": [name for name, _ in ordered[:mature_count]],
        "trending": [name for name, _ in ordered[mature_count : mature_count + trending_count]],
        "innovative": [name for name, _ in ordered[mature_count + trending_count :]],
        "note": "成熟品走量、趋势品抢位、创新品试水，避免全部压在单一品类上",
    }


def build_test_plan(
    *,
    keyword: str,
    unit_cost: str = "",
    retail_price: str = "",
    budget: str = "",
    daily_sales_estimate: float | None = None,
) -> dict[str, object]:
    """生成测款方案（数量、预算、观察指标、止损线与放量线）。"""
    metrics = [
        "动销率：上架 14 天内出单数 / 上架数",
        "退货率：退货单数 / 出单数",
        "单件毛利：（售价 − 采购 − 头程 − 平台佣金 − 广告）/ 售价",
        "广告占比：广告花费 / 销售额",
    ]
    stop_loss = "上架 14 天动销率低于 30%，或退货率高于 20% → 停止补货并评估清仓"
    scale_up = (
        "上架 14 天动销率高于 60%、退货率低于 10%、毛利率高于目标值 → 按 1.5 倍订单量补货"
    )
    missing: list[str] = []
    if not unit_cost:
        missing.append("采购成本")
    if not retail_price:
        missing.append("零售价")
    if daily_sales_estimate is None:
        missing.append("日均销量预估")

    notes = [
        f"测款品类：{keyword}",
        f"建议首批数量：按预算除以单件成本估算（{budget or '预算未填'}）",
        "分 2–3 批上架，间隔不要超过一周，避免错过流量窗口",
        "测款期间不要同时改动价格、主图与文案，否则无法归因",
    ]
    return {
        "keyword": keyword,
        "metrics": metrics,
        "stop_loss": stop_loss,
        "scale_up": scale_up,
        "notes": notes,
        "missing": missing,
        "note": "止损线与放量线是通用建议，请结合自身现金流与类目实际调整",
    }


# ---------- FR-K09 Listing 运营 ----------

#: 平台禁止的绝对化用语。
BANNED_PHRASES: tuple[str, ...] = (
    "best",
    "no.1",
    "no1",
    "100%",
    "cheapest",
    "lowest price",
    "top rated",
    "guaranteed",
    "risk-free",
)

#: Listing 标题建议结构。
TITLE_FORMULA: tuple[str, ...] = (
    "品牌",
    "核心关键词",
    "关键属性（材质/尺寸/适配）",
    "核心特性",
    "适用场景",
    "变体信息",
)


@dataclass(frozen=True)
class ListingCheck:
    """Listing 检查结果。"""

    violations: tuple[str, ...] = ()
    keyword_warnings: tuple[str, ...] = ()
    score: int = 0

    @property
    def passed(self) -> bool:
        """有违规项即不通过——**不得自动上架**。"""
        return not self.violations


def check_listing(
    *,
    title: str,
    bullets: list[str] | None = None,
    description: str = "",
    core_keywords: list[str] | None = None,
) -> ListingCheck:
    """检查 Listing 合规与埋词。

    命中绝对化用语 → 违规（阻断上架）；核心词未进标题 → 埋词提醒。
    """
    violations: list[str] = []
    warnings: list[str] = []
    lowered_title = title.lower()

    for phrase in BANNED_PHRASES:
        if phrase in lowered_title:
            violations.append(f"标题含平台禁止的绝对化用语「{phrase}」，请改写")
    for index, bullet in enumerate(bullets or [], start=1):
        bullet_low = bullet.lower()
        for phrase in BANNED_PHRASES:
            if phrase in bullet_low:
                violations.append(f"第 {index} 条要点含绝对化用语「{phrase}」，请改写")

    if core_keywords:
        missing = [word for word in core_keywords if word.lower() not in lowered_title]
        if missing:
            warnings.append("核心关键词未出现在标题中：" + "、".join(missing))
        words = title.split()
        if len(words) > 5 and core_keywords:
            covered = any(word.lower() in lowered_title for word in core_keywords)
            if not covered:
                warnings.append("核心关键词未进入标题前 5 个词，搜索权重会受影响")

    total_text = f"{title}\n{'\n'.join(bullets or [])}\n{description}"
    if len(title) > 200:
        warnings.append("标题超过 200 字符，部分平台会截断")
    if not title.strip():
        violations.append("标题不能为空")
    if len(bullets or []) < 3:
        warnings.append("五点描述不足 3 条，信息完整度偏低")
    if len(total_text.strip()) < 50:
        warnings.append("整体文案偏短，转化信息不足")

    score = max(0, 100 - len(violations) * 30 - len(warnings) * 10)
    return ListingCheck(
        violations=tuple(violations),
        keyword_warnings=tuple(warnings),
        score=score,
    )


def build_bullets_skeleton() -> list[str]:
    """五点描述黄金结构骨架。"""
    return [
        "第 1 点：核心卖点——先说最打动买家的一件事，用具体结果而不是形容词",
        "第 2 点：关键参数——尺寸、材质、容量、适配范围，数字要具体",
        "第 3 点：使用场景——在什么情况下用，解决什么麻烦",
        "第 4 点：品质与信任——工艺、认证、质保、售后承诺",
        "第 5 点：购买引导——规格选择、发货时效、适用人群",
    ]


def build_title_template(keyword: str, brand: str = "") -> str:
    """按标题公式生成标题模板。"""
    parts = [brand, keyword, "核心属性", "核心特性", "适用场景"]
    return " - ".join(part for part in parts if part)


# ---------- FR-K10 客服与评价 ----------

#: 差评维度。
REVIEW_CATEGORIES: tuple[str, ...] = ("品质", "物流", "描述不符", "使用问题", "其他")

#: 售前常见问题框架。
PRE_SALE_QUESTIONS: tuple[str, ...] = (
    "尺寸与适配范围是什么？",
    "材质与成分是怎样的？",
    "发货地与时效是多久？",
    "退换货政策与运费由谁承担？",
    "是否含配件与说明书？",
)


@dataclass(frozen=True)
class ReviewInsight:
    """评价洞察结果。"""

    top_painpoints: tuple[str, ...]
    improvements: tuple[str, ...]
    counts: dict[str, int]
    sample_count: int


def analyze_reviews(reviews: list[dict[str, object]]) -> ReviewInsight:
    """评价维度归类与高频痛点提炼。

    只做基于原话的统计归纳，**不做刷评、不诱导好评**。
    """
    counts = {category: 0 for category in REVIEW_CATEGORIES}
    quotes: dict[str, list[str]] = {category: [] for category in REVIEW_CATEGORIES}

    for item in reviews:
        content = str(item.get("content", "")).lower()
        raw_rating = item.get("rating", 5)
        rating = raw_rating if isinstance(raw_rating, int) else 5
        category = str(item.get("category", "")) or _guess_category(content, rating)
        if category not in counts:
            category = "其他"
        counts[category] += 1
        if len(quotes[category]) < 3:
            quotes[category].append(str(item.get("content", ""))[:60])

    painpoints: list[str] = []
    improvements: list[str] = []
    ranked = sorted(counts.items(), key=lambda pair: pair[1], reverse=True)
    for category, count in ranked:
        if count == 0:
            continue
        painpoints.append(f"{category}（{count} 条）")
        if category == "品质":
            improvements.append("加强出厂质检与包装防护，针对高频缺陷补强工艺")
        elif category == "物流":
            improvements.append("复核包装与时效承诺，必要时调整备货地以缩短时效")
        elif category == "描述不符":
            improvements.append("按买家实际反馈校准 Listing 文案与图片，减少预期落差")
        elif category == "使用问题":
            improvements.append("补充使用说明与常见问题指引，降低误用")
        else:
            improvements.append("逐条人工复核该类问题，提取共性后纳入产品改进清单")

    return ReviewInsight(
        top_painpoints=tuple(painpoints),
        improvements=tuple(improvements),
        counts=counts,
        sample_count=len(reviews),
    )


def _guess_category(content: str, rating: int) -> str:
    """按关键词粗判差评维度。"""
    quality_words = ("broken", "damaged", "defective", "quality", "破损", "质量")
    if any(word in content for word in quality_words):
        return "品质"
    if any(word in content for word in ("shipping", "delivery", "late", "物流", "发货")):
        return "物流"
    if any(word in content for word in ("different", "not as", "描述", "不符")):
        return "描述不符"
    if any(word in content for word in ("confusing", "instructions", "使用", "说明")):
        return "使用问题"
    return "其他" if rating <= 3 else "其他"


def build_pre_sale_reply(
    *,
    platform: str,
    language: str = "en",
    question: str = "",
) -> dict[str, object]:
    """生成售前咨询应答草稿。"""
    return {
        "platform": platform,
        "language": language,
        "questions": list(PRE_SALE_QUESTIONS),
        "answer_draft": (
            "您好，感谢咨询！关于您提到的产品，我们的产品详情页已列出完整尺寸与材质信息。"
            "发货时效与退换政策也写在说明里；如果您方便告知具体使用场景，我再帮您确认哪一款更合适。"
        ),
        "next_step": "先解决买家的具体疑问，再引导下单",
        "note": "本回复为草稿，发送前请人工确认",
    }


def build_solicit_plan(*, platform: str, delivered_days: int = 0) -> dict[str, object]:
    """索评时机建议（**不实现刷评或诱导好评**）。"""
    return {
        "platform": platform,
        "suggest_timing": (
            "物流妥投后 3–7 天再邀请评价，此时买家已收到并初步使用过产品"
            if delivered_days == 0
            else f"该订单已妥投 {delivered_days} 天，可以邀请评价"
        ),
        "guidance": [
            "使用平台官方的评价邀请功能，不要在包装里塞返现卡要求好评",
            "邀请语保持中性，不要暗示「给好评返现」",
            "负面评价同样要正面回应并解决问题",
        ],
        "note": "本产品只做时机建议，不提供刷评、诱导好评或评价操纵功能",
    }


# ---------- FR-K11 库存与补货 ----------

#: 断货预警阈值（可售天数）。
STOCKOUT_DAYS_THRESHOLD = 14

#: 积压预警阈值（库龄天数）。
OVERSTOCK_AGE_THRESHOLD = 90


@dataclass(frozen=True)
class StockAlert:
    """库存预警。"""

    sku: str
    kind: str
    message: str
    value: float

    def to_dict(self) -> dict[str, object]:
        return {
            "sku": self.sku,
            "kind": self.kind,
            "message": self.message,
            "value": self.value,
        }


def days_left(stock: int, in_transit: int, daily_sales: float) -> float:
    """可售天数（含在途）。"""
    if daily_sales <= 0:
        return 999.0 if stock + in_transit > 0 else 0.0
    return round((stock + in_transit) / daily_sales, 1)


def check_stock_alerts(
    skus: list[dict[str, object]],
    *,
    stockout_days: int = STOCKOUT_DAYS_THRESHOLD,
    overstock_age: int = OVERSTOCK_AGE_THRESHOLD,
) -> list[StockAlert]:
    """库存双预警：断货与积压。

    两个方向都要有，**不得只做其一**〔实施计划 v2.3 红线〕。
    """
    alerts: list[StockAlert] = []
    for item in skus:
        sku = str(item.get("sku", ""))
        raw_stock = item.get("stock", 0)
        raw_in_transit = item.get("in_transit", 0)
        raw_daily = item.get("daily_sales", 0)
        raw_age = item.get("age_days", 0)
        stock = raw_stock if isinstance(raw_stock, int) else 0
        in_transit = raw_in_transit if isinstance(raw_in_transit, int) else 0
        daily = float(raw_daily) if isinstance(raw_daily, (int, float)) else 0.0
        age = raw_age if isinstance(raw_age, int) else 0

        left = days_left(stock, in_transit, daily)
        if left < stockout_days:
            alerts.append(
                StockAlert(
                    sku=sku,
                    kind="stockout",
                    message=f"可售天数仅 {left} 天，低于 {stockout_days} 天阈值，请尽快补货",
                    value=left,
                )
            )
        if age >= overstock_age:
            alerts.append(
                StockAlert(
                    sku=sku,
                    kind="overstock",
                    message=f"库龄已达 {age} 天（阈值 {overstock_age} 天），建议降价或清仓处理",
                    value=float(age),
                )
            )
    return alerts


def build_restock_plan(
    *,
    sku: str,
    stock: int,
    in_transit: int,
    daily_sales: float,
    lead_time_days: int,
    target_days: int = 30,
) -> dict[str, object]:
    """生成补货建议。"""
    left = days_left(stock, in_transit, daily_sales)
    if daily_sales <= 0:
        return {
            "sku": sku,
            "suggestion": 0,
            "days_left": left,
            "reason": "缺少日均销量数据，无法给出补货建议（未按默认值估算）",
            "missing": ["日均销量"],
        }
    need = max(0.0, daily_sales * (target_days + lead_time_days) - stock - in_transit)
    suggestion = int(round(need))
    return {
        "sku": sku,
        "suggestion": suggestion,
        "days_left": left,
        "suggest_at": (
            f"预计 {max(0, int(left - lead_time_days))} 天后需要到货"
            if left > lead_time_days
            else "建议立即下单，备货周期已超过可售天数"
        ),
        "reason": (
            f"按日均 {daily_sales:g} 件、备货周期 {lead_time_days} 天、"
            f"目标备货 {target_days} 天测算"
        ),
        "missing": [],
    }


def build_return_disposition(
    *,
    reason: str,
    condition: str = "",
    quantity: int = 1,
) -> dict[str, object]:
    """退货质检处置建议。"""
    text = f"{reason} {condition}".lower()
    if any(word in text for word in ("broken", "damaged", "破损", "损坏")):
        disposition = "报废"
        advice = "外箱与内件拍照留存，按平台流程申报并向供货方索赔"
    elif any(word in text for word in ("opened", "used", "拆封", "使用")):
        disposition = "降级处理"
        advice = "按二手或清仓渠道处理，不要按新品重新入库"
    elif not condition:
        disposition = "待判定"
        advice = "缺少商品状态描述，需质检后再判定处置方式"
    else:
        disposition = "可二次销售"
        advice = "外包装完好且配件齐全，可重新入库并在 Listing 中标注状态"
    return {
        "disposition": disposition,
        "advice": advice,
        "quantity": quantity,
    }


# ---------- FR-K12 财务与复盘 ----------

#: 利润核算的成本项。
PROFIT_COST_ITEMS: tuple[str, ...] = (
    "采购成本",
    "头程物流",
    "平台佣金",
    "广告费用",
    "退货折损",
)


@dataclass(frozen=True)
class ProfitResult:
    """利润核算结果。"""

    revenue: float
    costs: dict[str, float]
    missing: tuple[str, ...]
    currency: str
    rate_note: str

    @property
    def complete(self) -> bool:
        return not self.missing

    @property
    def profit(self) -> float | None:
        """缺成本项时**不给结论**，避免"看起来盈利"的误导。"""
        if not self.complete:
            return None
        return round(self.revenue - sum(self.costs.values()), 2)

    @property
    def margin(self) -> float | None:
        value = self.profit
        if value is None or self.revenue <= 0:
            return None
        return round(value / self.revenue * 100, 1)


def compute_profit(
    *,
    revenue: float,
    purchase: float | None = None,
    freight: float | None = None,
    commission: float | None = None,
    ad: float | None = None,
    return_loss: float | None = None,
    currency: str = "USD",
    rate_note: str = "",
) -> ProfitResult:
    """单 SKU 利润核算。

    缺任何成本项时 ``profit`` 返回 None——**不给"利润为正"的结论**。
    """
    costs: dict[str, float] = {}
    missing: list[str] = []
    mapping = {
        "采购成本": purchase,
        "头程物流": freight,
        "平台佣金": commission,
        "广告费用": ad,
        "退货折损": return_loss,
    }
    for label, value in mapping.items():
        if value is None:
            missing.append(label)
        else:
            costs[label] = float(value)
    return ProfitResult(
        revenue=revenue,
        costs=costs,
        missing=tuple(missing),
        currency=currency,
        rate_note=rate_note,
    )


def build_settlement_check(
    *,
    gross: float,
    refund: float,
    commission: float,
    storage_fee: float,
    ad_cost: float,
    logistics: float,
    expected_net: float | None = None,
    tolerance: float = 0.01,
) -> dict[str, object]:
    """结算对账：核对明细与净额是否对得上。"""
    net = gross - refund - commission - storage_fee - ad_cost - logistics
    result: dict[str, object] = {
        "net": round(net, 2),
        "items": {
            "订单收入": gross,
            "退款": refund,
            "平台佣金": commission,
            "仓储费": storage_fee,
            "广告费": ad_cost,
            "物流成本": logistics,
        },
    }
    if expected_net is None:
        result["matched"] = None
        result["note"] = "未提供平台结算净额，暂不做对平判断"
    else:
        matched = abs(net - expected_net) <= tolerance
        result["matched"] = matched
        result["difference"] = round(net - expected_net, 2)
        result["note"] = "对平" if matched else "与平台结算金额不一致，请核对费用项"
    return result


def build_weekly_review(
    *,
    traffic: float,
    conversion: float,
    profit_margin: float,
    stockout_skus: int,
    overstock_skus: int,
) -> dict[str, object]:
    """周复盘四象限（流量 / 转化 / 利润 / 库存）。"""
    findings: list[str] = []
    actions: list[str] = []

    if conversion < 5:
        findings.append("转化率偏低")
        actions.append("优先改 Listing 首图与价格呈现，并复核差评集中的问题点")
    if profit_margin < 15:
        findings.append("利润率偏低")
        actions.append("复核广告结构与采购成本，压缩低效广告位")
    if traffic <= 0:
        findings.append("本期无流量数据")
        actions.append("确认数据是否接入，缺失期间不要基于流量做判断")
    if stockout_skus > 0:
        findings.append(f"{stockout_skus} 个 SKU 面临断货")
        actions.append("按补货建议下单，断货期间优先保住高毛利 SKU")
    if overstock_skus > 0:
        findings.append(f"{overstock_skus} 个 SKU 库存积压")
        actions.append("安排降价或清仓，避免仓储费持续吃利润")

    return {
        "metrics": {
            "流量": traffic,
            "转化率": conversion,
            "利润率": profit_margin,
            "断货SKU": stockout_skus,
            "积压SKU": overstock_skus,
        },
        "findings": findings or ["各项指标平稳"],
        "actions": actions or ["按现有节奏推进"],
    }


def build_daily_summary(
    *,
    orders: int,
    revenue: float,
    ad_spend: float,
    pending_messages: int,
    pending_reviews: int,
) -> dict[str, object]:
    """日巡店摘要。"""
    items: list[str] = []
    if ad_spend > 0 and revenue > 0:
        ratio = round(ad_spend / revenue * 100, 1)
        items.append(f"广告占销售额 {ratio}%，超过 25% 需要检查投放结构")
    if pending_messages > 0:
        items.append(f"有 {pending_messages} 条买家消息待回复，影响平台响应指标")
    if pending_reviews > 0:
        items.append(f"有 {pending_reviews} 条新评价待处理")
    if not items:
        items.append("今日无异常项")
    return {
        "orders": orders,
        "revenue": revenue,
        "ad_spend": ad_spend,
        "items": items,
    }


def extract_numbers(text: str) -> list[float]:
    """从文本里抽取数字（用于利润核对等）。"""
    return [float(item) for item in re.findall(r"-?\d+(?:\.\d+)?", text)]
