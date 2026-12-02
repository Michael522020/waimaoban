"""cron 表达式按下一次给定时刻计算。"""

from __future__ import annotations

from datetime import datetime

import pytest

from waimaoban.cron import RUN_TIMEOUT_SECONDS, next_run_at
from waimaoban.cron.parse import SHANGHAI, ensure_expr
from waimaoban.errors import ConfigError


def test_next_run_uses_the_given_clock() -> None:
    now = datetime(2026, 1, 1, 7, 0, tzinfo=SHANGHAI)
    assert next_run_at("0 8 * * *", now).startswith("2026-01-01T08:00:00")


def test_invalid_expr_is_chinese() -> None:
    with pytest.raises(ConfigError, match="cron 表达式无效"):
        ensure_expr("每天")


def test_run_timeout_is_five_minutes() -> None:
    assert RUN_TIMEOUT_SECONDS == 300
