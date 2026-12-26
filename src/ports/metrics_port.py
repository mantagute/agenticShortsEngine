"""Porta hexagonal (`Protocol`) e contratos imutáveis de coleta de analytics multi-rede."""

from dataclasses import dataclass, field
from typing import Any, Protocol

from src.ports.publish_port import PlatformId


@dataclass(frozen=True)
class VideoAnalyticsSnapshot:
    """Métricas normalizadas de um episódio em uma rede social."""

    platform: PlatformId
    external_video_id: str
    views: int = 0
    reach: int = 0
    likes: int = 0
    comments: int = 0
    shares: int = 0
    saves: int = 0
    avg_watch_ms: int = 0
    avg_view_pct: float = 0.0
    subs_gained: int = 0
    retention_curve: list[dict[str, Any]] = field(default_factory=list)
    traffic_sources: dict[str, int] = field(default_factory=dict)
    top_comments: list[str] = field(default_factory=list)

@dataclass(frozen=True)
class ChannelAudienceData:
    """Demografia e seguidores de um canal/conta em uma rede social."""

    platform: PlatformId
    followers_count: int = 0
    country_breakdown: dict[str, float] = field(default_factory=dict)
    age_gender_breakdown: dict[str, float] = field(default_factory=dict)

class PlatformMetricsReader(Protocol):
    """Contrato único para leitores de analytics de YouTube, Instagram, Facebook e TikTok."""

    platform: PlatformId
    provider_name: str

    def fetch_video_analytics(
        self,
        external_video_id: str,
        max_comments: int = 10,
    ) -> VideoAnalyticsSnapshot:
        """Coleta métricas, retenção (quando disponível) e comentários de um vídeo."""
        ...

    def fetch_channel_audience(self) -> ChannelAudienceData | None:
        """Coleta seguidores e demografia (país, idade/gênero) do canal."""
        ...