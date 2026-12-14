"""Exporta as portas abstratas (`Protocol`) da camada de inversão de dependência."""

from src.ports.embedding_port import EmbeddingProvider
from src.ports.llm_port import LLMProvider, LLMResponse

__all__ = [
    "EmbeddingProvider",
    "LLMProvider",
    "LLMResponse",
]