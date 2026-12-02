"""上下文窗口与人设渲染。"""

from __future__ import annotations

import pytest

from waimaoban.agent import (
    ContextAssembler,
    HistoryTurn,
    MemorySnippet,
    NullSources,
    compose_soul,
    persona_catalog,
)
from waimaoban.errors import ConfigError


class _MemoryOnly:
    async def search_memory(
        self,
        expert_id: str,
        query: str,
        top_k: int,
    ) -> list[MemorySnippet]:
        return [MemorySnippet(content="客户偏好海运整箱", source="长期记忆")]

    async def search_kb(self, expert_id: str, query: str, top_k: int) -> list[object]:
        return []

    async def skill_section(self, expert_id: str) -> str:
        return ""


def test_persona_catalog_lists_templates() -> None:
    catalog = persona_catalog()
    personas = catalog["personas"]
    assert isinstance(personas, list)
    names = [item["name"] for item in personas if isinstance(item, dict)]
    assert names[:6] == ["通用助手", "周报秘书", "运维工程师", "育儿管家", "阅读笔记", "程序员"]
    assert "单证审核员" in names
    assert "爆款分析师" in names
    mbti = catalog["mbti"]
    assert isinstance(mbti, list)
    assert len(mbti) == 16


def test_compose_soul_appends_mbti() -> None:
    soul = compose_soul("weekly", mbti="intj", with_mbti=True)
    assert "周报秘书" in soul
    assert "人格倾向" in soul
    assert "INTJ" in soul


def test_compose_soul_rejects_unknown_mbti() -> None:
    with pytest.raises(ConfigError, match="MBTI 类型无效"):
        compose_soul("general", mbti="ABCD", with_mbti=True)


async def test_window_keeps_latest_turns() -> None:
    history = [HistoryTurn(role="user", content=f"第{index}条") for index in range(25)]
    messages = (
        await ContextAssembler(NullSources()).build(
            "expert",
            "你是助手",
            history,
            "新的问题",
            window=20,
        )
    ).messages
    assert messages[0].role == "system"
    assert "长期记忆" not in messages[0].content
    dialogue = [item.content for item in messages if item.role != "system"]
    assert len(dialogue) == 20
    assert dialogue[0] == "第6条"
    assert dialogue[-1] == "新的问题"


async def test_memory_section_is_labeled() -> None:
    messages = (
        await ContextAssembler(_MemoryOnly()).build(
            "expert",
            "你是助手",
            [],
            "海运整箱怎么安排",
        )
    ).messages
    assert messages[0].role == "system"
    assert "## 长期记忆" in messages[0].content
    assert "客户偏好海运整箱" in messages[0].content
    assert "知识库" not in messages[0].content
