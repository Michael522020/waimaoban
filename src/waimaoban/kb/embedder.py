"""测试用的确定性向量。真实调用走 LLMRunner.embed。"""

from __future__ import annotations

from collections.abc import Sequence

from waimaoban.llm.vectors import cosine, deterministic_embed, fit_vector

__all__ = ["FakeEmbedder", "cosine", "deterministic_embed", "fit_vector"]


class FakeEmbedder:
    """同一段文字始终得到同一向量，供摄取和检索测试使用。"""

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [deterministic_embed(text) for text in texts]
