"""记忆排序与检索式。"""

from __future__ import annotations

from datetime import UTC, datetime

from waimaoban.memory import build_fts_query, combine_score


def test_newer_memory_ranks_higher_when_relevance_matches() -> None:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    older = combine_score(-2.0, "2020-01-01T00:00:00+00:00", now)
    newer = combine_score(-2.0, "2025-12-31T00:00:00+00:00", now)
    assert newer > older


def test_fts_query_splits_chinese_trigrams() -> None:
    query = build_fts_query("海运整箱怎么安排")
    assert query is not None
    assert '"海运整"' in query
    assert " OR " in query


def test_short_query_skips_fts() -> None:
    assert build_fts_query("海运") is None
    assert build_fts_query("  ") is None
