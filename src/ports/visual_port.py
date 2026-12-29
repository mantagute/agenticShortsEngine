"""Porta abstrata (`Protocol`) e contratos imutáveis do motor visual.

Permite trocar ou encadear implementações de renderização (ex.: Remotion em
React/TS, Sprite 3D Reativo em CPU ou Lip-Sync neural) sem alterar a
orquestração de estados em `RenderController`.
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, Protocol

from src.ports.asr_port import AlignedWord
from src.schemas.script_schema import EmotionId, ReactionCutawaySchema, SfxId, SpeakerId

MouthState = Literal["closed", "half", "open"]

@dataclass(frozen=True)
class MouthKeyframe:
    """Estado de boca e piscada calculado para uma janela de tempo de um turno."""

    start_ms: int
    end_ms: int
    mouth_state: MouthState
    is_blinking: bool = False

@dataclass(frozen=True)
class VisualTurnInput:
    """Dados sincronizados de um turno necessários para compor sua janela visual."""

    turn_index: int
    speaker: SpeakerId
    emotion: EmotionId
    text: str
    audio_path: Path
    start_ms: int
    end_ms: int
    duration_ms: int
    camera_shot: Literal["closeup", "medium", "split"]
    reaction_cutaway: ReactionCutawaySchema | None = None
    sfx: SfxId | None = None
    words: list[AlignedWord] = field(default_factory=list)

@dataclass(frozen=True)
class RenderEpisodeRequest:
    """Entrada completa e determinística para renderizar um episódio 9:16."""

    episode_key: str
    locale: str
    headline_card: str
    master_wav_path: Path
    subtitles_ass_path: Path
    master_duration_ms: int
    turns: list[VisualTurnInput]
    output_mp4_path: Path
    news_source_name: str | None = None
    news_source_domain: str | None = None
    news_original_title: str | None = None
    news_published_label: str | None = None
    news_preview_image_path: Path | None = None
    speaker_display_names: dict[str, str] | None = None
    full_video_path: Path | None = None
    part_number: Literal[1, 2] | None = None
    show_headline_card: bool = True
    show_subtitles: bool = True

@dataclass(frozen=True)
class RenderedVideoResult:
    """Saída padronizada de um renderizador visual para auditoria e FinOps."""

    video_path: Path
    renderer_name: str
    duration_ms: int
    width: int
    height: int
    fps: int
    cost_micros: int = 0

class VisualRenderer(Protocol):
    """Contrato que todo motor de vídeo (Remotion, CPU ou GPU) precisa cumprir."""

    renderer_name: str

    def render_episode(self, request: RenderEpisodeRequest) -> RenderedVideoResult:
        """Renderiza o vídeo vertical 1080x1920 completo em `request.output_mp4_path`."""
        ...