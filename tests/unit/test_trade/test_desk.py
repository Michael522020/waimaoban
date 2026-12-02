"""跟单清单和邮件草稿。"""

from waimaoban.trade.desk import draft_mail, follow_sheet


def test_follow_sheet_marks_missing_documents() -> None:
    result = follow_sheet("PO-1", "Acme", "", "", ["商业发票"])
    assert result["pending"] == ["收款", "装运", "交单"]


def test_mail_draft_is_not_sent() -> None:
    result = draft_mail("催款函", "Acme", "发票 1000 美元尚未结清")
    assert "不会自动发送" in result["boundary"]
    assert "1000" in result["body"]
