"""询盘看板只按已有记录汇总。"""

from __future__ import annotations

import pytest

from waimaoban.errors import ConfigError
from waimaoban.trade.board import funnel, require_company, require_status


def test_funnel_counts_five_stages_and_groups() -> None:
    rows = [
        {"status": "待处理", "salesperson": "李敏", "source": "展会", "country": "德国"},
        {"status": "已报价", "salesperson": "李敏", "source": "", "country": "德国"},
        {"status": "已流失", "salesperson": "", "source": "网站", "country": ""},
    ]
    result = funnel(rows)
    columns = result["columns"]
    assert isinstance(columns, list)
    counts = {item["status"]: item["count"] for item in columns}
    assert counts == {"待处理": 1, "处理中": 0, "已报价": 1, "已成交": 0, "已流失": 1}
    salespeople = result["by_salesperson"]
    assert isinstance(salespeople, list)
    sales = {item["name"]: item["total"] for item in salespeople}
    assert sales == {"李敏": 2, "未填写": 1}
    sources = result["by_source"]
    assert isinstance(sources, list)
    blank = [item for item in sources if item["name"] == "未填写"]
    assert blank[0]["total"] == 1


def test_status_and_company_are_checked() -> None:
    assert require_status("已成交") == "已成交"
    assert require_company("  Acme  ") == "Acme"
    with pytest.raises(ConfigError, match="询盘状态只能是"):
        require_status("已发货")
    with pytest.raises(ConfigError, match="请填写客户名称"):
        require_company("  ")
