"""知识库检索与摄取。"""

from waimaoban.kb.embedder import FakeEmbedder
from waimaoban.kb.service import KnowledgeService
from waimaoban.kb.texts import MISS_MESSAGE

__all__ = ["FakeEmbedder", "KnowledgeService", "MISS_MESSAGE"]
