"""询盘分类、客户背调与分级。

对应 FR-21〔PRD〕。两条硬约束：
1. **数据源不可用时明确标注"该维度数据缺失"，禁止编造**；
2. **回复必须人工确认后发送**，本模块只产出草稿与判定，不代发。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

#: 询盘类型枚举。
INQUIRY_TYPES: tuple[str, ...] = (
    "real_purchase",
    "price_compare",
    "sample_seeker",
    "spam",
    "unknown",
)

#: 类型的中文名（前端展示用）。
TYPE_LABELS: dict[str, str] = {
    "real_purchase": "真实采购",
    "price_compare": "比价询价",
    "sample_seeker": "套样",
    "spam": "垃圾询盘",
    "unknown": "待判断",
}

#: 判定为「垃圾」的典型措辞。
SPAM_MARKERS = (
    "viagra",
    "casino",
    "crypto giveaway",
    "SEO service",
    "backlink",
    "click here to win",
    "limited time offer!!!",
)

#: 判定为「套样」的典型措辞。
SAMPLE_MARKERS = (
    "free sample",
    "free sample?",
    "can you send a sample",
    "just want to test",
    "courier account to pay",
)

#: 判定为「比价」的典型措辞。
PRICE_MARKERS = (
    "your price",
    "best price",
    "lowest price",
    "price list",
    "how much per unit",
    "compare price",
)

#: 判定为「真实采购」的信号。
REAL_MARKERS = (
    "quantity",
    "moq",
    "lead time",
    "shipment to",
    "incoterm",
    "sample order",
    "purchase order",
    "customization",
)

#: 背调维度（缺失时逐项标注）。
BACKGROUND_DIMENSIONS: tuple[str, ...] = (
    "公司基本信息",
    "官网与社媒线索",
    "采购历史线索",
    "目标市场特征",
    "风险提示",
)


@dataclass(frozen=True)
class Classification:
    """分类判定结果。"""

    inquiry_type: str
    reason: str
    confidence: float


@dataclass(frozen=True)
class BackgroundBrief:
    """客户背调简报。"""

    summary: str
    missing: tuple[str, ...] = field(default=())

    @property
    def has_missing(self) -> bool:
        return bool(self.missing)


def classify_inquiry(subject: str, body: str) -> Classification:
    """判定询盘类型。

    规则化判定（不依赖模型）：按 垃圾 > 套样 > 比价 > 真实 的优先级匹配关键词。
    置信度按命中关键词数量与长度加权，全部命中不了时给出 ``unknown``。
    """
    text = f"{subject}\n{body}".lower()

    spam_hits = [marker for marker in SPAM_MARKERS if marker in text]
    if spam_hits:
        return Classification(
            inquiry_type="spam",
            reason=f"命中垃圾特征词：{'、'.join(spam_hits[:3])}",
            confidence=0.9,
        )

    sample_hits = [marker for marker in SAMPLE_MARKERS if marker in text]
    real_hits = [marker for marker in REAL_MARKERS if marker in text]
    # 套样词与真实采购词同时出现时，以真实采购为准（对方可能确实要买，只是先要样品）。
    if sample_hits and not real_hits:
        return Classification(
            inquiry_type="sample_seeker",
            reason=f"仅提及样品需求：{'、'.join(sample_hits[:3])}，未见采购量与交期信息",
            confidence=0.75,
        )

    price_hits = [marker for marker in PRICE_MARKERS if marker in text]
    if price_hits and not real_hits:
        return Classification(
            inquiry_type="price_compare",
            reason=f"只问价格未问规格与交期：{'、'.join(price_hits[:3])}",
            confidence=0.7,
        )

    if real_hits:
        return Classification(
            inquiry_type="real_purchase",
            reason=f"出现采购要素：{'、'.join(real_hits[:4])}",
            confidence=min(0.95, 0.6 + 0.08 * len(real_hits)),
        )

    return Classification(
        inquiry_type="unknown",
        reason="未匹配到明确的采购或套价特征，需要人工判断",
        confidence=0.3,
    )


def build_background_brief(
    *,
    company: str,
    country: str,
    source: str,
    known_facts: dict[str, str] | None = None,
    available_dimensions: set[str] | None = None,
) -> BackgroundBrief:
    """生成客户背调简报。

    ``available_dimensions`` 为空表示没有任何数据源可用——此时**所有维度都标注缺失**，
    不编造任何客户信息〔PRD FR-21；NFR-K3 同源红线〕。
    """
    facts = known_facts or {}
    available = available_dimensions if available_dimensions is not None else set()
    lines: list[str] = []
    missing: list[str] = []

    if "公司基本信息" in available:
        detail = facts.get("公司基本信息", "")
        if detail:
            lines.append(f"公司基本信息：{detail}")
        else:
            missing.append("公司基本信息")
    else:
        missing.append("公司基本信息")

    if "官网与社媒线索" in available:
        detail = facts.get("官网与社媒线索", "")
        if detail:
            lines.append(f"官网与社媒线索：{detail}")
        else:
            missing.append("官网与社媒线索")
    else:
        missing.append("官网与社媒线索")

    if "采购历史线索" in available:
        detail = facts.get("采购历史线索", "")
        if detail:
            lines.append(f"采购历史线索：{detail}")
        else:
            missing.append("采购历史线索")
    else:
        missing.append("采购历史线索")

    if "目标市场特征" in available:
        detail = facts.get("目标市场特征", "")
        if detail:
            lines.append(f"目标市场特征：{detail}")
        else:
            missing.append("目标市场特征")
    else:
        missing.append("目标市场特征")

    if "风险提示" in available:
        detail = facts.get("风险提示", "")
        if detail:
            lines.append(f"风险提示：{detail}")
        else:
            missing.append("风险提示")
    else:
        missing.append("风险提示")

    if not lines:
        summary = f"暂无可用的背调数据来源，无法生成 {company or '该客户'} 的背景简报。"
    else:
        summary = "\n".join(lines)

    if country:
        summary += f"\n客户国家：{country}"
    if source:
        summary += f"\n询盘来源：{source}"

    if missing:
        summary += "\n\n以下维度数据缺失（未做推测）：" + "、".join(missing)

    return BackgroundBrief(summary=summary, missing=tuple(missing))


def grade_customer(
    *,
    country: str,
    inquiry_type: str,
    has_quantity: bool,
    response_intent: str = "",
) -> tuple[str, str]:
    """客户分级（默认 A/B/C/D）并给出理由。"""
    score = 0
    reasons: list[str] = []

    if inquiry_type == "real_purchase":
        score += 3
        reasons.append("真实采购")
    elif inquiry_type == "price_compare":
        score += 1
        reasons.append("比价")
    elif inquiry_type == "sample_seeker":
        score += 1
        reasons.append("索样")

    if has_quantity:
        score += 2
        reasons.append("已给数量")

    if country:
        score += 1
        reasons.append(f"目标市场 {country}")

    if response_intent in ("高", "较高"):
        score += 1
        reasons.append("响应意愿高")

    if score >= 6:
        grade = "A"
    elif score >= 4:
        grade = "B"
    elif score >= 2:
        grade = "C"
    else:
        grade = "D"
    return grade, "、".join(reasons) or "信息不足"


def build_reply_frame(
    *,
    inquiry_type: str,
    company: str,
    questions: list[str] | None = None,
) -> dict[str, object]:
    """生成应答框架（澄清问题 → 报价 → 样品 → 下一步）。"""
    default_questions = {
        "real_purchase": [
            "请问需要的产品规格与数量是多少？",
            "目标交付国家与期望交期是？",
            "是否需要打样？样品费与运费由哪方承担？",
        ],
        "price_compare": [
            "方便告知具体规格与数量吗？这样报价更准确",
            "需要哪个贸易术语与目的港？",
            "是否长期采购？我们可以按量给阶梯价",
        ],
        "sample_seeker": [
            "样品费与快递费我们这边是否可以到付？",
            "方便留下收货地址吗？",
            "样品确认后的大致采购量与交期预期是？",
        ],
        "spam": [],
        "unknown": [
            "方便补充一下需求的产品与数量吗？",
            "您的采购计划大概是怎样的？",
        ],
    }
    picked = questions or default_questions.get(inquiry_type, default_questions["unknown"])
    return {
        "company": company,
        "inquiry_type": inquiry_type,
        "type_label": TYPE_LABELS.get(inquiry_type, inquiry_type),
        "questions": picked,
        "next_step": (
            "给出报价单并附上样品方案"
            if inquiry_type == "real_purchase"
            else "先澄清需求，再决定是否报价"
        ),
        "note": "本回复为草稿，发送前请人工确认",
    }


def mentions_quantity(body: str) -> bool:
    """判断正文里是否给出了数量。"""
    if re.search(r"\b\d{2,}\s*(pcs|pieces|units|set|sets|ctns|cartons)\b", body, re.I):
        return True
    return bool(re.search(r"(数量|台|个|件|箱)\s*[：:]?\s*\d+", body))
