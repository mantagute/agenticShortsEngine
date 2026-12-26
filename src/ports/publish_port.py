"""Porta abstrata (`Protocol`) e contratos imutáveis de publicação multi-plataforma.

Permite plugar YouTube Shorts, Instagram Reels, TikTok (e futuras redes como
Pinterest) sob uma única interface sem acoplar o `PublishController` às APIs.
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, Protocol

PlatformId = Literal["youtube", "instagram", "tiktok", "facebook"]

@dataclass(frozen=True)
class PublishVideoRequest:
    """Metadados normalizados para publicar um vídeo vertical 9:16 em uma rede."""

    episode_key: str
    locale: str
    title: str
    description: str
    video_path: Path
    tags: tuple[str, ...] = field(default_factory=tuple)
    public_video_url: str | None = None
    privacy_status: Literal["private", "unlisted", "public"] = "private"

@dataclass(frozen=True)
class PublishedVideoResult:
    """Comprovante padronizado retornado após upload bem-sucedido na plataforma."""

    platform: PlatformId
    provider_name: str
    external_video_id: str
    external_url: str
    quota_units: int = 1
    cost_micros: int = 0

class VideoPublisher(Protocol):
    """Contrato que todo conector de rede social precisa cumprir."""

    platform: PlatformId
    provider_name: str

    def publish_video(self, request: PublishVideoRequest) -> PublishedVideoResult:
        """Executa o upload do vídeo e retorna o ID e URL externos publicados."""
        ...


class PublicMediaUploader(Protocol):
    """Contrato mínimo para hospedar `.mp4` em URL HTTPS pública (ex.: Supabase/R2)."""

    def upload_episode_video(self, episode_key: str, video_path: Path) -> str:
        """Sobe o vídeo e retorna a URL HTTPS pública."""
        ...