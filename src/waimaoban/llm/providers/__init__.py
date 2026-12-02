"""模型提供方实现。"""

from waimaoban.llm.providers.ollama import OllamaProvider
from waimaoban.llm.providers.openai_compatible import OpenAICompatibleProvider

__all__ = ["OllamaProvider", "OpenAICompatibleProvider"]
