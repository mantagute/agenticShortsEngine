"""Exporta as portas abstratas (`Protocol`) da camada de inversão de dependência."""

from src.ports.asr_port import AlignedWord, ASRProvider, TurnAlignment
from src.ports.embedding_port import EmbeddingProvider
from src.ports.hitl_port import EpisodeControlPlane, HITLMessenger
from src.ports.llm_port import LLMProvider, LLMResponse
from src.ports.publish_port import (
    PlatformId,
    PublishedVideoResult,
    PublishVideoRequest,
    VideoPublisher,
)
from src.ports.tts_port import SynthesizedTurnAudio, TTSProvider
from src.ports.visual_port import (
    MouthKeyframe,
    MouthState,
    RenderedVideoResult,
    RenderEpisodeRequest,
    VisualRenderer,
    VisualTurnInput,
)

__all__ = [
    "AlignedWord",
    "ASRProvider",
    "EmbeddingProvider",
    "EpisodeControlPlane",
    "HITLMessenger",
    "LLMProvider",
    "LLMResponse",
    "MouthKeyframe",
    "MouthState",
    "RenderedVideoResult",
    "RenderEpisodeRequest",
    "SynthesizedTurnAudio",
    "TTSProvider",
    "TurnAlignment",
    "VisualRenderer",
    "VisualTurnInput",
    "PlatformId",
    "PublishedVideoResult",
    "PublishVideoRequest",
    "VideoPublisher"
]