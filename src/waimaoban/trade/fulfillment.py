"""订单履约、里程碑与客诉闭环。

对应 FR-22〔PRD〕。最重要的一条：**尾款未确认到账时，放单动作必须被拦截**（fail-closed），
这是外贸最常见的货权损失场景。
"""

from __future__ import annotations

from dataclasses import dataclass

#: 订单里程碑节点（按顺序）。
MILESTONE_FLOW: tuple[tuple[str, str], ...] = (
    ("deposit", "定金到账"),
    ("production", "生产开始"),
    ("first_article", "首件确认"),
    ("mid_check", "中期巡检"),
    ("final_check", "尾检"),
    ("inspection", "验货"),
    ("loading", "装柜"),
    ("shipment", "出运"),
    ("balance", "尾款到账"),
    ("release", "放单"),
)

#: 放单前必须完成的关键节点。
RELEASE_REQUIRED_KEYS: tuple[str, ...] = ("balance",)

#: 客诉分类。
COMPLAINT_CATEGORIES: tuple[str, ...] = ("品质", "物流", "错发漏发", "描述不符", "其他")

#: 客诉闭环状态。
COMPLAINT_FLOW: tuple[str, ...] = ("已登记", "已评估", "已判定", "方案待确认", "已关闭")

#: 客诉处理方案。
COMPLAINT_RESOLUTIONS: tuple[tuple[str, str], ...] = (
    ("补发", "重新生产并发运，运费由我方承担"),
    ("换货", "安排换货并承担来回运费"),
    ("退款", "退还对应货款"),
    ("部分退款", "按损失比例部分退款并留档"),
    ("折让", "下单给予价格折让并书面确认"),
)


class PaymentNotReceivedError(Exception):
    """尾款未确认到账——放单动作必须被拦截。"""

    def __init__(self, message: str = "尾款尚未确认到账，不能放单或电放") -> None:
        super().__init__(message)
        self.message = message


@dataclass(frozen=True)
class ReleaseCheck:
    """放单前置检查结果。"""

    allowed: bool
    blockers: tuple[str, ...]
    checked: tuple[str, ...]

    @property
    def message(self) -> str:
        if self.allowed:
            return "尾款已确认到账，可以放单或电放"
        return "尾款尚未确认到账，不能放单或电放"


def check_release(
    *,
    payment_status: str,
    milestones: dict[str, str],
) -> ReleaseCheck:
    """放单前置检查（fail-closed）。

    只有在 ``payment_status`` 明确为「已收款」且尾款里程碑完成时才放行；
    任何不确定情形一律拒绝。
    """
    checked = tuple(key for key, _ in MILESTONE_FLOW)
    blockers: list[str] = []

    if payment_status.strip() != "已收款":
        blockers.append(f"付款状态为「{payment_status or '未标记'}」，未确认到账")

    for key in RELEASE_REQUIRED_KEYS:
        if milestones.get(key, "pending") != "done":
            label = dict(MILESTONE_FLOW).get(key, key)
            blockers.append(f"里程碑「{label}」尚未完成")

    return ReleaseCheck(
        allowed=not blockers,
        blockers=tuple(blockers),
        checked=checked,
    )


def build_milestone_plan() -> list[tuple[str, str]]:
    """返回默认的里程碑计划。"""
    return list(MILESTONE_FLOW)


def build_first_article_note(product: str = "") -> str:
    """生成首件确认单要点。"""
    subject = f"{product} 首件确认" if product else "首件确认"
    return (
        f"{subject}\n"
        "1. 首批产品完成后拍摄照片与视频（正面、背面、细节、包装）并留存记录；\n"
        "2. 核对规格、尺寸、材质、颜色与合同或确认样的一致性；\n"
        "3. 存在差异时先修正再进入批量生产，避免整批返工；\n"
        "4. 客户确认后再启动批量生产，并留存确认记录。"
    )


def build_inspection_note(inspection_type: str = "第三方验货") -> str:
    """生成验货通知要点。"""
    return (
        f"{inspection_type}通知\n"
        "1. 提前预约验货时间与人数，并提供工厂地址与联系人；\n"
        "2. 备齐验货所需的合同、确认样、包装资料与工艺文件；\n"
        "3. 验货中按数量、规格、外观、功能、包装逐项核对并拍照留证；\n"
        "4. 即使客户不要求，也建议自行拍照、录视频并留存验货报告，纠纷时作为证据。"
    )


def build_complaint_plan(
    *,
    title: str,
    category: str,
    impact: str,
    order_amount: str = "",
) -> dict[str, object]:
    """生成客诉处理方案草稿。"""
    steps = [
        "登记客诉并记录订单号、客户与具体问题",
        "评估影响：是否批量、是否影响交期、涉及金额多少",
        "判定责任归属：我方生产 / 物流运输 / 客户使用 / 描述不符",
        "拟定处理方案并与客户沟通确认",
        "执行方案并留存凭证",
        "关闭客诉并复盘，必要时反哺产品与文案",
    ]
    candidates = [
        {"resolution": name, "description": detail} for name, detail in COMPLAINT_RESOLUTIONS
    ]
    summary = f"客诉「{title}」｜分类：{category}"
    if impact:
        summary += f"｜影响：{impact}"
    if order_amount:
        summary += f"｜订单金额：{order_amount}"
    return {
        "summary": summary,
        "steps": steps,
        "candidates": candidates,
        "note": "本方案为草稿，对外沟通前请人工确认",
    }


def build_complaint_reply(
    *,
    title: str,
    resolution: str,
    customer: str = "",
) -> str:
    """生成客诉沟通草稿（人工确认后发送）。"""
    target = customer or "客户"
    return (
        f"{target}您好，\n\n"
        f"关于「{title}」的问题我们已经收到并核实。现给出处理方案：{resolution}。\n"
        "具体细节我们会书面确认后同步给您。若有疑问欢迎随时联系。\n\n"
        "此致\n外贸伴 · 业务团队"
    )


def build_archive_index(
    *,
    customer: str,
    items: dict[str, list[str]],
) -> dict[str, object]:
    """生成业务归档索引（本地可检索，不外传）。"""
    lines = [f"客户：{customer}"]
    total = 0
    for label, names in items.items():
        lines.append(f"{label}：")
        if not names:
            lines.append("  （暂无）")
            continue
        for name in names:
            lines.append(f"  - {name}")
            total += 1
    return {"customer": customer, "index": "\n".join(lines), "file_count": total}
