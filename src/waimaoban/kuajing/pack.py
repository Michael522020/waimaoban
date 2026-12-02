"""合规跟款、预测评分、脚本和巡检。生成内容不自动发布。"""

from __future__ import annotations

import hashlib
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path

from waimaoban.errors import ConfigError
from waimaoban.kuajing.guard import refusal_text
from waimaoban.kuajing.radar import DIMENSIONS

PREDICT_THRESHOLD = 70
PREDICT_DISCLAIMER = "AI 预测仅供参考，重大备货需人工确认"
WEIGHTS = {
    "搜索量增量": 0.3,
    "社媒讨论增速": 0.25,
    "评论增速": 0.25,
    "季节性": 0.2,
}
_PLATFORMS = frozenset({"TikTok", "Reels", "Shorts"})
Probe = Callable[[str], Awaitable[dict[str, object]]]


def breakdown(text: str, *, price: float, reviews: list[str]) -> dict[str, object]:
    refused = refusal_text(text)
    if refused is not None:
        return {"refused": True, "message": refused, "directions": []}
    pains = [item.strip() for item in reviews if item.strip()][:10]
    directions = [
        {
            "name": "功能微创新",
            "audience": "看重耐用和易清洁的家庭用户",
            "price_band": f"{max(price * 0.9, 0):.0f}-{max(price * 1.1, 0):.0f}",
            "check": "先做小批量，确认差评点是否消失",
        },
        {
            "name": "场景迁移",
            "audience": "户外或小户型用户",
            "price_band": f"{max(price * 0.8, 0):.0f}-{price:.0f}",
            "check": "用一条短视频验证新场景是否被理解",
        },
    ]
    return {
        "refused": False,
        "message": "",
        "selling_points": ["把主要用途说清楚", "标明和常见差评相对的改进"],
        "price": price,
        "pains": pains,
        "traffic": "自然、广告和达人的比例需要用户导入数据后才能计算，当前没有流量数据。",
        "directions": directions,
        "risk_notice": "以下为风险提示，不是法律意见。请自行核查商标、外观和专利。",
    }


def score_factors(values: dict[str, float]) -> dict[str, object]:
    factors: list[dict[str, object]] = []
    total = 0.0
    for name, weight in WEIGHTS.items():
        raw = values.get(name)
        if raw is None:
            factors.append(
                {"name": name, "weight": weight, "value": None, "note": "该维度数据缺失"}
            )
            continue
        bounded = min(max(raw, 0), 100)
        total += bounded * weight
        factors.append({"name": name, "weight": weight, "value": bounded, "note": ""})
    return {"score": round(total, 2), "factors": factors, "threshold": PREDICT_THRESHOLD}


def _three_scripts(keyword: str) -> str:
    lines = [f"{PREDICT_DISCLAIMER}", ""]
    for index in range(1, 4):
        lines.append(f"脚本{index}：前 3 秒说明{keyword}的用途，口播不出现他人商标。")
    return "\n".join(lines) + "\n"


def write_plan(folder: Path, keyword: str, score: float) -> list[Path]:
    if score < PREDICT_THRESHOLD:
        raise ConfigError("评分未达到阈值，尚未生成作战方案")
    folder.mkdir(parents=True, exist_ok=True)
    header = f"{PREDICT_DISCLAIMER}\n\n关键词：{keyword}\n评分：{score}\n"
    files = {
        "产品方案.md": header + "方向：功能微创新。先确定规格和目标成本，再决定是否备货。\n",
        "Listing草稿.md": header
        + "标题：自有品牌 + 核心用途。五点只写可验证的规格，不借用他人商标。\n",
        "视频脚本.md": header + _three_scripts(keyword),
        "投放建议.md": header
        + "先用小预算验证一条素材。达人合作话术只介绍自有品牌，不承诺仿冒。\n",
    }
    written: list[Path] = []
    for name, body in files.items():
        path = folder / name
        path.write_text(body, encoding="utf-8")
        written.append(path)
    return written


def timeline_jobs(keyword: str) -> list[dict[str, str]]:
    return [
        {"name": f"{keyword}备货提醒", "expr": "0 9 * * 1", "prompt": f"检查{keyword}是否需要备货"},
        {"name": f"{keyword}发货提醒", "expr": "0 9 * * 2", "prompt": f"检查{keyword}发货安排"},
        {"name": f"{keyword}上架提醒", "expr": "0 9 * * 3", "prompt": f"检查{keyword}上架资料"},
        {
            "name": f"{keyword}投放提醒",
            "expr": "0 9 * * 4",
            "prompt": f"检查{keyword}投放是否需要人工确认",
        },
    ]


def build_script(topic: str, platform: str) -> dict[str, object]:
    refused = refusal_text(topic)
    if refused is not None:
        return {"refused": True, "message": refused}
    if platform not in _PLATFORMS:
        raise ConfigError("规格只支持 TikTok、Reels 和 Shorts")
    return {
        "refused": False,
        "platform": platform,
        "hook": f"前 3 秒说明{topic}解决什么问题",
        "shots": ["特写产品", "演示使用", "展示结果"],
        "voice": f"用口语介绍{topic}，不要出现他人商标。",
        "captions": f"{topic}，细节看完再决定",
        "bgm": "轻快、无歌词的背景音乐",
        "disclaimer": PREDICT_DISCLAIMER,
    }


@dataclass(frozen=True)
class RenderedClip:
    content: bytes
    provider: str
    units: float

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.content).hexdigest()


class MissingVideoProvider:
    name = "未配置"

    async def render(self, script: str) -> RenderedClip:
        _ = script
        raise ConfigError(
            "尚未配置视频生成密钥。请把密钥放到 secrets/media/video.credential 后再试"
        )


class MockVideoProvider:
    name = "mock"

    async def render(self, script: str) -> RenderedClip:
        payload = f"样片:{script}".encode()
        return RenderedClip(content=payload, provider=self.name, units=1)


def classify_comments(comments: list[str]) -> list[dict[str, object]]:
    drafts: list[dict[str, object]] = []
    for text in comments:
        content = text.strip()
        if not content:
            continue
        if any(word in content for word in ("差", "坏", "退")):
            sentiment = "负面"
        elif any(word in content for word in ("好", "赞", "喜欢")):
            sentiment = "正面"
        else:
            sentiment = "中性"
        drafts.append(
            {
                "comment": content,
                "sentiment": sentiment,
                "draft": f"感谢留言。关于「{content[:40]}」，我们会人工确认后再回复。",
                "needs_confirm": True,
                "sent": False,
            }
        )
    return drafts


def seo_drafts(keyword: str, count: int) -> list[dict[str, str]]:
    if count < 1 or count > 12:
        raise ConfigError("文章草稿数量请设在 1 到 12 之间")
    drafts: list[dict[str, str]] = []
    for index in range(count):
        drafts.append(
            {
                "title": f"{keyword}选购说明（{index + 1}）",
                "body": f"围绕{keyword}说明用途、规格和保养。发布前需要人工确认。",
                "status": "草稿",
            }
        )
    return drafts


async def inspect_site(url: str, probe: Probe) -> dict[str, object]:
    if not url.startswith(("http://", "https://")):
        raise ConfigError("请填写以 http:// 或 https:// 开头的站点地址")
    result = await probe(url)
    days = result.get("ssl_days")
    reachable = bool(result.get("reachable"))
    broken = result.get("broken")
    broken_count = int(broken) if isinstance(broken, int) else 0
    alerts: list[str] = []
    if not reachable:
        alerts.append("站点无法访问")
    if isinstance(days, int) and days < 0:
        alerts.append("证书已过期")
    elif isinstance(days, int) and days <= 14:
        alerts.append("证书即将过期")
    if broken_count:
        alerts.append(f"发现 {broken_count} 个断链")
    return {
        "url": url,
        "reachable": reachable,
        "ssl_days": days,
        "broken": broken_count,
        "alerts": alerts,
    }


def report_text(keyword: str, signals: list[dict[str, object]]) -> str:
    lines = [keyword]
    for item in signals:
        dimension = str(item.get("dimension") or "")
        if dimension not in DIMENSIONS and dimension not in WEIGHTS:
            continue
        if item.get("missing"):
            lines.append(f"{dimension}：该维度数据缺失")
        else:
            lines.append(f"{dimension}：{item.get('value')}")
    return "\n".join(lines)
