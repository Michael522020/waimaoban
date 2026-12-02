"""把记忆检索、知识库和已安装技能接到上下文签名上。"""

from __future__ import annotations

from collections.abc import Callable

from waimaoban.agent.context import KBSnippet, MemorySnippet
from waimaoban.kb import KnowledgeService
from waimaoban.memory import MemoryService
from waimaoban.skills import SkillService


class MemoryContextSource:
    def __init__(
        self,
        factory: Callable[[str], MemoryService],
        skills: SkillService | None = None,
        knowledge: KnowledgeService | None = None,
    ) -> None:
        self._factory = factory
        self._skills = skills
        self._knowledge = knowledge

    async def search_memory(
        self,
        expert_id: str,
        query: str,
        top_k: int,
    ) -> list[MemorySnippet]:
        hits = await self._factory(expert_id).search(query, top_k=top_k)
        return [MemorySnippet(content=hit.content, source="长期记忆") for hit in hits]

    async def search_kb(
        self,
        expert_id: str,
        query: str,
        top_k: int,
    ) -> list[KBSnippet]:
        if self._knowledge is None:
            return []
        owner_id = await self._knowledge.owner_of_expert(expert_id)
        if owner_id is None:
            return []
        hits, _reason = await self._knowledge.search(owner_id, query, top_k=top_k)
        return [
            KBSnippet(doc=item.doc, chunk=item.chunk, quote=item.quote)
            for item in hits
        ]

    async def has_ready_kb(self, expert_id: str) -> bool:
        if self._knowledge is None:
            return False
        owner_id = await self._knowledge.owner_of_expert(expert_id)
        if owner_id is None:
            return False
        return await self._knowledge.has_ready_for_owner(owner_id)

    async def skill_section(self, expert_id: str) -> str:
        if self._skills is None:
            return ""
        return await self._skills.prompt_for(expert_id)
