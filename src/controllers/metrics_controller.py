"""Controller semanal de métricas e Grounding Social (`metrics_snapshot`).

Coleta views e comentários reais dos episódios publicados no YouTube, persiste
snapshots para auditoria de retenção e sintetiza comentários anônimos da audiência
para inspirar novas pautas na Curadoria.
"""

from typing import Any, Protocol

from src.controllers.base_controller import BaseController
from src.errors import ProviderCallError
from src.models.episode_status import EpisodeStatus
from src.repositories.episode_repository import EpisodeRepository
from src.repositories.metrics_repository import MetricsRepository


class VideoMetricsReader(Protocol):
    """Contrato mínimo de leitura de estatísticas e comentários de um vídeo."""

    def fetch_video_statistics(self, video_id: str) -> dict[str, int]:
        """Retorna `views`, `likes` e `comment_count` de um vídeo publicado."""
        ...

    def fetch_top_comments(self, video_id: str, max_results: int = 10) -> list[str]:
        """Retorna os comentários mais relevantes para Grounding Social."""
        ...

class MetricsController(BaseController):
    """Orquestra captura de `metrics_snapshot` e extração de sinais da audiência."""

    def __init__(self, readers_by_locale: dict[str, VideoMetricsReader]) -> None:
        """Injeta leitores de métricas por idioma (`pt-BR` e `en-US`)."""
        super().__init__(__name__)
        self.readers_by_locale = readers_by_locale
        self.episode_repository = EpisodeRepository(self.context)
        self.metrics_repository = MetricsRepository(self.context)

    def capture_published_metrics(
        self,
        limit: int = 10,
        comments_per_video: int = 5,
    ) -> dict[str, Any]:
        """Persiste snapshots dos vídeos publicados e devolve comentários reais."""
        published_episodes = self.episode_repository.list_paginated(
            locale=None,
            status_enumerator=EpisodeStatus.PUBLISHED,
            limit=limit,
            page=1,
        )
        captured: list[dict[str, Any]] = []
        audience_comments: list[str] = []

        for episode in published_episodes:
            if not episode.youtube_video_id:
                continue
            reader = self.readers_by_locale.get(episode.locale)
            if reader is None:
                continue

            try:
                stats = reader.fetch_video_statistics(episode.youtube_video_id)
                top_comments = reader.fetch_top_comments(
                    episode.youtube_video_id,
                    max_results=comments_per_video,
                )
            except ProviderCallError as metrics_error:
                self.logger.warning(
                    "Metrics fetch failed for episode '%s': %s",
                    episode.episode_key,
                    metrics_error,
                )
                continue

            snapshot = self.metrics_repository.create_snapshot(
                episode_id=episode.id,
                youtube_video_id=episode.youtube_video_id,
                views=stats.get("views", 0),
                comment_count=stats.get("comment_count", 0),
            )
            captured.append(
                {
                    "snapshot_key": snapshot.snapshot_key,
                    "episode_key": episode.episode_key,
                    "youtube_video_id": episode.youtube_video_id,
                    "views": snapshot.views,
                    "comment_count": snapshot.comment_count,
                }
            )
            audience_comments.extend(top_comments)

        self.session.commit()
        return {
            "snapshots_created": len(captured),
            "snapshots": captured,
            "audience_comments": audience_comments,
        }