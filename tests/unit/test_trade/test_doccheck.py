"""固定单证集里的三处错误都要出现在勾稽清单。"""

from __future__ import annotations

from pathlib import Path

from waimaoban.trade import DISCLAIMER, TradeDocument, check_documents
from waimaoban.trade.reference import assess_quote, lookup_hs, lookup_incoterms

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "fixtures" / "trade_docs"


def test_planted_discrepancies_are_all_found() -> None:
    folder = FIXTURES
    documents = [
        TradeDocument("lc", "信用证", (folder / "lc.txt").read_text(encoding="utf-8")),
        TradeDocument("invoice", "商业发票", (folder / "invoice.txt").read_text(encoding="utf-8")),
        TradeDocument("packing", "装箱单", (folder / "packing.txt").read_text(encoding="utf-8")),
        TradeDocument("bl", "提单", (folder / "bl.txt").read_text(encoding="utf-8")),
    ]
    result = check_documents(documents)
    codes = {item["code"] for item in result["findings"] if isinstance(item, dict)}
    assert {"amount_math", "weight_logic", "date_bl_invoice"} <= codes
    assert result["disclaimer"] == DISCLAIMER


def test_quote_below_floor_needs_confirmation() -> None:
    decision = assess_quote(8, 12.5)
    assert decision["over"] is True
    assert decision["warning"] == "已越线，需人工确认"


def test_hs_and_incoterms_are_offline() -> None:
    found = lookup_hs("搅拌机")
    assert found and found[0]["code"] == "8509.40"
    term = lookup_incoterms("fob")
    assert term["term"] == "FOB"
    assert "船上交货" in term["summary"]
