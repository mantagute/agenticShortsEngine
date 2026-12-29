"""Controller semanal de métricas e Grounding Social (`metrics_snapshot`).

Coleta views e comentários reais dos episódios publicados no YouTube, persiste
snapshots para auditoria de retenção e sintetiza comentários anônimos da audiência
para inspirar novas pautas na Curadoria.
"""

from decimal import Decimal
from typing import Any, Protocol

from src.controllers.base_controller import BaseController
from src.errors import ProviderCallError
from src.models.episode_status import EpisodeStatus
from src.models.publication import EpisodePublication
from src.ports.metrics_port import PlatformMetricsReader
from src.repositories.episode_repository import EpisodeRepository
from src.repositories.metrics_repository import MetricsRepository
from src.repositories.turn_asset_repository import TurnAssetRepository


def compute_effective_avg_view_pct(
    reported_pct: float,
    avg_watch_ms: int,
    total_duration_ms: int,
) -> Decimal:
    """Usa `avg_view_pct` da API ou calcula `avg_watch_ms / total_duration_ms`."""
    if reported_pct > 0:
        return Decimal(str(round(min(200.0, reported_pct), 2)))
    if avg_watch_ms > 0 and total_duration_ms > 0:
        computed = (avg_watch_ms / total_duration_ms) * 100.0
        return Decimal(str(round(min(200.0, computed), 2)))
    return Decimal("0.00")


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

    def __init__(
        self,
        readers_by_locale: dict[str, VideoMetricsReader] | None = None,
        platform_readers_by_locale: dict[str, dict[str, PlatformMetricsReader]] | None = None,
    ) -> None:
        """Injeta leitores legados (YouTube) e leitores multi-plataforma por idioma."""
        super().__init__(__name__)
        self.readers_by_locale = readers_by_locale or {}
        self.platform_readers_by_locale = platform_readers_by_locale or {}
        self.episode_repository = EpisodeRepository(self.context)
        self.metrics_repository = MetricsRepository(self.context)
        self.turn_asset_repository = TurnAssetRepository(self.context)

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

    def capture_multi_platform_metrics(
        self,
        limit: int = 15,
        comments_per_video: int = 10,
    ) -> dict[str, Any]:
        """Coleta métricas, curva de retenção, comentários e demografia de todas as redes."""
        published_episodes = self.episode_repository.list_paginated(
            locale=None,
            status_enumerator=EpisodeStatus.PUBLISHED,
            limit=limit,
            page=1,
        )
        video_snapshots: list[dict[str, Any]] = []
        audience_snapshots: list[dict[str, Any]] = []
        audience_comments: list[str] = []

        for episode in published_episodes:
            locale_readers = self.platform_readers_by_locale.get(episode.locale, {})
            turn_assets = self.turn_asset_repository.list_by_episode(episode.id)
            total_duration_ms = sum(int(asset.duration_ms or 0) for asset in turn_assets)
            for pub in episode.publications:
                if (
                    pub.status != EpisodePublication.STATUS_PUBLISHED
                    or not pub.external_video_id
                ):
                    continue
                reader = locale_readers.get(pub.platform)
                if reader is None:
                    continue
                try:
                    snap = reader.fetch_video_analytics(
                        pub.external_video_id,
                        max_comments=comments_per_video,
                    )
                except ProviderCallError as fetch_error:
                    self.logger.warning(
                        "Platform metrics failed (%s/%s): %s",
                        pub.platform,
                        episode.episode_key,
                        fetch_error,
                    )
                    continue

                effective_avg_pct = compute_effective_avg_view_pct(
                    reported_pct=snap.avg_view_pct,
                    avg_watch_ms=snap.avg_watch_ms,
                    total_duration_ms=total_duration_ms,
                )
                saved = self.metrics_repository.create_platform_snapshot(
                    episode_id=episode.id,
                    platform=pub.platform,
                    external_video_id=pub.external_video_id,
                    views=snap.views,
                    reach=snap.reach,
                    likes=snap.likes,
                    comments=snap.comments,
                    shares=snap.shares,
                    saves=snap.saves,
                    avg_watch_ms=snap.avg_watch_ms,
                    avg_view_pct=effective_avg_pct,
                    subs_gained=snap.subs_gained,
                    retention_curve=snap.retention_curve,
                    traffic_sources=snap.traffic_sources,
                    top_comments=snap.top_comments,
                )
                video_snapshots.append(
                    {
                        "snapshot_key": saved.snapshot_key,
                        "episode_key": episode.episode_key,
                        "locale": episode.locale,
                        "platform": pub.platform,
                        "views": saved.views,
                        "avg_view_pct": float(saved.avg_view_pct),
                        "curve_points": len(snap.retention_curve),
                    }
                )
                audience_comments.extend(snap.top_comments)

        for locale, locale_readers in self.platform_readers_by_locale.items():
            for platform, reader in locale_readers.items():
                try:
                    audience = reader.fetch_channel_audience()
                except ProviderCallError as aud_error:
                    self.logger.warning(
                        "Audience fetch failed (%s/%s): %s",
                        locale,
                        platform,
                        aud_error,
                    )
                    continue
                if audience is None:
                    continue
                saved_aud = self.metrics_repository.create_audience_snapshot(
                    locale=locale,
                    platform=platform,
                    followers_count=audience.followers_count,
                    country_breakdown=audience.country_breakdown,
                    age_gender_breakdown=audience.age_gender_breakdown,
                )
                audience_snapshots.append(
                    {
                        "snapshot_key": saved_aud.snapshot_key,
                        "locale": locale,
                        "platform": platform,
                        "followers_count": saved_aud.followers_count,
                    }
                )

        self.session.commit()
        return {
            "video_snapshots_created": len(video_snapshots),
            "audience_snapshots_created": len(audience_snapshots),
            "video_snapshots": video_snapshots,
            "audience_snapshots": audience_snapshots,
            "audience_comments": audience_comments,
        }