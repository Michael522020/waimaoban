"""跟单清单和商务邮件草稿。草稿不自动外发。"""

from __future__ import annotations

from waimaoban.errors import ConfigError
from waimaoban.trade.check import DISCLAIMER

_MAIL_KINDS = ("开发信", "催款函", "索赔函")
_DOCUMENTS = ("信用证", "商业发票", "装箱单", "提单", "产地证", "保险单")


def follow_sheet(
    order_no: str,
    buyer: str,
    ship_date: str,
    payment: str,
    documents: list[str],
) -> dict[str, object]:
    order = order_no.strip()
    name = buyer.strip()
    if not order or not name:
        raise ConfigError("请填写订单号和客户名称")
    held = {item.strip() for item in documents if item.strip()}
    unknown = held - set(_DOCUMENTS)
    if unknown:
        raise ConfigError("单证名称请使用信用证、商业发票、装箱单、提单、产地证或保险单")
    steps = [
        _step("确认订单", bool(order and name), f"订单 {order}，客户 {name}"),
        _step("收款", bool(payment.strip()), payment.strip() or "还没有填写收款进度"),
        _step("装运", bool(ship_date.strip()), ship_date.strip() or "还没有填写装运日"),
        _step(
            "交单",
            {"商业发票", "装箱单", "提单"} <= held,
            "、".join(sorted(held)) or "还没有勾选已备单证",
        ),
    ]
    pending = [str(item["name"]) for item in steps if not item["done"]]
    return {
        "order_no": order,
        "buyer": name,
        "steps": steps,
        "pending": pending,
        "disclaimer": DISCLAIMER,
        "boundary": "这里只做跟单提醒，不做报关申报、退税核算和物流订舱。",
    }


def draft_mail(kind: str, buyer: str, facts: str) -> dict[str, str]:
    letter = kind.strip()
    name = buyer.strip()
    detail = facts.strip()
    if letter not in _MAIL_KINDS:
        raise ConfigError("邮件类型请选择开发信、催款函或索赔函")
    if not name or not detail:
        raise ConfigError("请填写客户名称和要写进邮件的事实")
    subject, body = _letter(letter, name, detail)
    return {
        "kind": letter,
        "subject": subject,
        "body": body,
        "disclaimer": DISCLAIMER,
        "boundary": "这是草稿，不会自动发送。对外发出前请人工复核。",
    }


def _step(name: str, done: bool, note: str) -> dict[str, object]:
    return {"name": name, "done": done, "note": note}


def _letter(kind: str, buyer: str, facts: str) -> tuple[str, str]:
    if kind == "开发信":
        return (
            f"向 {buyer} 介绍合作可能",
            f"{buyer} 您好，\n\n{facts}\n\n如果方便，我们可以按您的规格提供报价和样品安排。"
            "具体价格与交期以书面确认为准。\n",
        )
    if kind == "催款函":
        return (
            f"请 {buyer} 核对未结款项",
            f"{buyer} 您好，\n\n{facts}\n\n"
            "请核对上述款项和发票。如已付款，请告知水单日期，我们据此销账。\n",
        )
    return (
        f"关于 {buyer} 的货损索赔",
        f"{buyer} 您好，\n\n{facts}\n\n"
        "请提供照片、提单和商检记录。索赔金额和责任划分以双方书面确认为准，"
        "本函不构成最终法律意见。\n",
    )
