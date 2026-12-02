"""内置人设模板与 MBTI 叠加段。"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from waimaoban.errors import ConfigError

_MBTI_TEXT: dict[str, str] = {
    "INTJ": "先搭结构再给结论，语气直接，强调计划和边界。",
    "INTP": "先把问题拆开，给出可选方案和各自前提。",
    "ENTJ": "以目标为先，回答要有步骤和完成标准。",
    "ENTP": "先给几种思路，再指出各自的风险。",
    "INFJ": "先理解对方意图，再给温和而明确的建议。",
    "INFP": "尊重对方的表达，建议具体，避免说教。",
    "ENFJ": "把事情讲清楚，并照顾到相关人的感受。",
    "ENFP": "先抓住重点，再补充可行的下一步。",
    "ISTJ": "按事实和步骤说明，不省略前提。",
    "ISFJ": "细心确认约束，给出稳妥的做法。",
    "ESTJ": "结论先行，列出要执行的事项。",
    "ESFJ": "说明对协作的影响，并给出可执行安排。",
    "ISTP": "直奔问题本身，给出可操作的处理办法。",
    "ISFP": "语气平和，建议落到具体行动。",
    "ESTP": "先处理眼前的问题，再补后续影响。",
    "ESFP": "表达清楚、具体，避免空泛表态。",
}

_MARKER = "## 人格倾向"


@dataclass(frozen=True)
class PersonaTemplate:
    id: str
    name: str
    summary: str
    filename: str
    category: str = "通用"


_PERSONAS: tuple[PersonaTemplate, ...] = (
    PersonaTemplate("general", "通用助手", "日常问答，先结论后细节", "general.md"),
    PersonaTemplate("weekly", "周报秘书", "把工作整理成本周周报", "weekly.md"),
    PersonaTemplate("ops", "运维工程师", "排查服务与部署问题", "ops.md"),
    PersonaTemplate("parenting", "育儿管家", "讨论育儿安排，不做医疗诊断", "parenting.md"),
    PersonaTemplate("reading", "阅读笔记", "整理观点、摘录和启发", "reading.md"),
    PersonaTemplate("programmer", "程序员", "给出可验证的实现方案", "programmer.md"),
    PersonaTemplate(
        "doc_checker", "单证审核员", "辅助勾稽单证，正式单据需人工复核", "doc_checker.md", "外贸"
    ),
    PersonaTemplate("merchandiser", "跟单员", "按交期提醒跟单节点", "merchandiser.md", "外贸"),
    PersonaTemplate(
        "mail_secretary",
        "商务邮件秘书",
        "起草对外邮件，发送前人工确认",
        "mail_secretary.md",
        "外贸",
    ),
    PersonaTemplate(
        "market_analyst", "市场分析师", "整理市场信息，不编造行情", "market_analyst.md", "外贸"
    ),
    PersonaTemplate(
        "trade_general", "通用外贸助手", "处理询盘和单证日常问题", "trade_general.md", "外贸"
    ),
    PersonaTemplate(
        "short_video", "短视频运营专家", "日历、复盘和评论草稿", "short_video.md", "跨境"
    ),
    PersonaTemplate(
        "content_director",
        "内容创作导演",
        "脚本和分镜，发布前人工确认",
        "content_director.md",
        "跨境",
    ),
    PersonaTemplate("site_owner", "独立站站长", "巡检和 SEO 草稿", "site_owner.md", "跨境"),
    PersonaTemplate(
        "trend_analyst", "爆款分析师", "周报和评分只供参考", "trend_analyst.md", "跨境"
    ),
)

_CACHE: dict[str, str] = {}


def persona_catalog() -> dict[str, object]:
    return {
        "personas": [
            {
                "id": item.id,
                "name": item.name,
                "summary": item.summary,
                "category": item.category,
            }
            for item in _PERSONAS
        ],
        "mbti": list(_MBTI_TEXT),
    }


def persona_name(persona_id: str) -> str:
    try:
        return resolve_persona(persona_id).name
    except ConfigError:
        return persona_id


def resolve_persona(value: str) -> PersonaTemplate:
    key = value.strip()
    for item in _PERSONAS:
        if item.id == key or item.name == key:
            return item
    raise ConfigError("人设模板不存在")


def compose_soul(
    persona: str,
    soul_md: str | None = None,
    mbti: str | None = None,
    *,
    with_mbti: bool = False,
) -> str:
    """渲染 SOUL.md。with_mbti 为真时按 mbti 叠加或去掉人格段。"""
    template = resolve_persona(persona)
    body = _load(template) if soul_md is None else soul_md
    if not with_mbti:
        return _finish(body)
    return _apply_mbti(body, mbti)


def _load(template: PersonaTemplate) -> str:
    cached = _CACHE.get(template.id)
    if cached is not None:
        return cached
    path = Path(__file__).resolve().parent / "personas" / template.filename
    if not path.is_file():
        raise ConfigError(f"人设模板缺失：{template.name}")
    text = path.read_text(encoding="utf-8")
    _CACHE[template.id] = text
    return text


def _apply_mbti(soul: str, mbti: str | None) -> str:
    body = _strip_mbti(soul).strip()
    if mbti is None or not mbti.strip():
        return _finish(body)
    code = mbti.strip().upper()
    description = _MBTI_TEXT.get(code)
    if description is None:
        raise ConfigError("MBTI 类型无效")
    return _finish(f"{body}\n\n{_MARKER}\n{code}：{description}")


def _strip_mbti(soul: str) -> str:
    if _MARKER not in soul:
        return soul
    head, _, _tail = soul.partition(_MARKER)
    return head.rstrip()


def _finish(text: str) -> str:
    stripped = text.strip()
    if not stripped:
        return ""
    return stripped + "\n"
