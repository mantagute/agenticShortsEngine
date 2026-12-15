"""Exporta as portas abstratas (`Protocol`) da camada de inversão de dependência."""

from src.ports.asr_port import AlignedWord, ASRProvider, TurnAlignment
from src.ports.embedding_port import EmbeddingProvider
from src.ports.hitl_port import EpisodeControlPlane, HITLMessenger
from src.ports.llm_port import LLMProvider, LLMResponse
from src.ports.tts_port import SynthesizedTurnAudio, TTSProvider

__all__ = [
    "AlignedWord",
    "ASRProvider",
    "EmbeddingProvider",
    "EpisodeControlPlane",
    "HITLMessenger",
    "LLMProvider",
    "LLMResponse",
    "SynthesizedTurnAudio",
    "TTSProvider",
    "TurnAlignment",
]