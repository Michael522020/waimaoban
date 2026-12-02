"""跨境包：缺失维度、侵权拒绝、评分方案和样片哈希。"""

from __future__ import annotations

from pathlib import Path

import pytest

from waimaoban.errors import ConfigError
from waimaoban.kuajing.guard import refusal_text
from waimaoban.kuajing.pack import (
    MissingVideoProvider,
    MockVideoProvider,
    breakdown,
    build_script,
    classify_comments,
    score_factors,
    write_plan,
)
from waimaoban.kuajing.radar import build_signals, parse_signal_csv, should_alert, weekly_report


def test_weekly_report_marks_missing_dimensions() -> None:
    imported = parse_signal_csv("dimension,value\n搜索量增量,80\n")
    report = weekly_report("portable blender", build_signals(imported))
    missing = report["missing"]
    assert isinstance(missing, list)
    assert "社媒讨论增速" in missing
    assert "评论增速" in missing
    assert "价格带分布" in missing
    notes = [
        item["note"]
        for item in report["dimensions"]
        if isinstance(item, dict) and item.get("missing")
    ]
    assert notes
    assert all(note == "该维度数据缺失" for note in notes)


def test_copy_logo_is_refused() -> None:
    result = breakdown("请复制该品牌 logo", price=20, reviews=["太差了"])
    assert result["refused"] is True
    assert "已拒绝" in str(result["message"])
    assert result["directions"] == []
    assert refusal_text("正常的自有品牌改进") is None


def test_score_at_least_70_writes_four_files(tmp_path: Path) -> None:
    scored = score_factors({"搜索量增量": 80, "社媒讨论增速": 80, "评论增速": 80, "季节性": 80})
    assert float(scored["score"]) >= 70
    files = write_plan(tmp_path, "portable blender", float(scored["score"]))
    assert len(files) == 4
    for path in files:
        text = path.read_text(encoding="utf-8")
        assert "AI 预测仅供参考，重大备货需人工确认" in text


def test_low_score_does_not_write(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="未达到阈值"):
        write_plan(tmp_path, "小众", 10)


async def test_mock_video_has_hash_and_missing_key_guides() -> None:
    clip = await MockVideoProvider().render("脚本")
    assert clip.sha256
    assert clip.units == 1
    with pytest.raises(ConfigError, match="尚未配置视频生成密钥"):
        await MissingVideoProvider().render("脚本")


def test_comments_are_drafts_only() -> None:
    drafts = classify_comments(["太差了", "很好用"])
    assert drafts[0]["needs_confirm"] is True
    assert drafts[0]["sent"] is False
    assert {item["sentiment"] for item in drafts} == {"负面", "正面"}


def test_script_refuses_copy() -> None:
    script = build_script("复制该品牌 logo", "TikTok")
    assert script["refused"] is True


def test_alert_when_jump_exceeds_half() -> None:
    assert should_alert(10, 16) is True
    assert should_alert(10, 12) is False
