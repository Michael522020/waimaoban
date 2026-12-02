"""识别结果整理。"""

from waimaoban.trade.ocr import normalize_ocr


def test_normalize_ocr_joins_spaced_chinese() -> None:
    assert normalize_ocr("金 额 ： 128000 ． 00") == "金额：128000.00"
