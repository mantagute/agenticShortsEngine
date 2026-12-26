"""Repositório de persistência e leitura de snapshots de métricas (`metrics_snapshot`)."""

from decimal import Decimal
from typing import Any
from uuid import uuid4

from sqlalchemy import select

from src.database import Context
from src.models.metrics import (
    ChannelAudienceSnapshot,
    MetricsSnapshot,
    PlatformMetricsSnapshot,
)


class MetricsRepository:
    """Persiste capturas de desempenho e consulta histórico recente de episódios."""

    def __init__(self, request_context: Context) -> None:
        """Extrai a sessão SQLAlchemy ativa a partir do contexto."""
        if request_context.db_session is None:
            raise RuntimeError("Database session is not initialized in request context.")
        self.session = request_context.db_session

    def create_snapshot(
        self,
        episode_id: int,
        youtube_video_id: str,
        views: int,
        comment_count: int,
        average_view_percentage: Decimal = Decimal("0.00"),
    ) -> MetricsSnapshot:
        """Grava um novo snapshot append-only para análise de evolução semanal."""
        snapshot = MetricsSnapshot(
            snapshot_key=str(uuid4()),
            episode_id=episode_id,
            youtube_video_id=youtube_video_id,
            views=max(0, views),
            average_view_percentage=average_view_percentage,
            comment_count=max(0, comment_count),
        )
        self.session.add(snapshot)
        self.session.flush()
        return snapshot

    def list_recent(self, limit: int = 20) -> list[MetricsSnapshot]:
        """Lista os snapshots mais recentes em ordem cronológica decrescente."""
        statement = (
            select(MetricsSnapshot)
            .order_by(MetricsSnapshot.captured_at.desc())
            .limit(limit)
        )
        return list(self.session.execute(statement).scalars().all())

    def create_platform_snapshot(
        self,
        episode_id: int,
        platform: str,
        external_video_id: str,
        views: int = 0,
        reach: int = 0,
        likes: int = 0,
        comments: int = 0,
        shares: int = 0,
        saves: int = 0,
        avg_watch_ms: int = 0,
        avg_view_pct: Decimal = Decimal("0.00"),
        subs_gained: int = 0,
        retention_curve: list[dict[str, Any]] | None = None,
        traffic_sources: dict[str, Any] | None = None,
        top_comments: list[str] | None = None,
    ) -> PlatformMetricsSnapshot:
        """Persiste um snapshot multi-plataforma completo (incluindo curva de retenção)."""
        snapshot = PlatformMetricsSnapshot(
            snapshot_key=str(uuid4()),
            episode_id=episode_id,
            platform=platform,
            external_video_id=external_video_id,
            views=max(0, views),
            reach=max(0, reach),
            likes=max(0, likes),
            comments=max(0, comments),
            shares=max(0, shares),
            saves=max(0, saves),
            avg_watch_ms=max(0, avg_watch_ms),
            avg_view_pct=avg_view_pct,
            subs_gained=subs_gained,
            retention_curve_json=retention_curve or [],
            traffic_sources_json=traffic_sources or {},
            top_comments_json=top_comments or [],
        )
        self.session.add(snapshot)
        self.session.flush()
        return snapshot

    def list_recent_platform_snapshots(
        self,
        episode_id: int | None = None,
        platform: str | None = None,
        limit: int = 50,
    ) -> list[PlatformMetricsSnapshot]:
        """Lista snapshots multi-plataforma mais recentes com filtros opcionais."""
        statement = select(PlatformMetricsSnapshot)
        if episode_id is not None:
            statement = statement.where(PlatformMetricsSnapshot.episode_id == episode_id)
        if platform is not None:
            statement = statement.where(PlatformMetricsSnapshot.platform == platform)
        statement = statement.order_by(PlatformMetricsSnapshot.captured_at.desc()).limit(limit)
        return list(self.session.execute(statement).scalars().all())

    def create_audience_snapshot(
        self,
        locale: str,
        platform: str,
        followers_count: int = 0,
        country_breakdown: dict[str, Any] | None = None,
        age_gender_breakdown: dict[str, Any] | None = None,
    ) -> ChannelAudienceSnapshot:
        """Persiste um snapshot de demografia de público (país, idade/gênero)."""
        snapshot = ChannelAudienceSnapshot(
            snapshot_key=str(uuid4()),
            locale=locale,
            platform=platform,
            followers_count=max(0, followers_count),
            country_json=country_breakdown or {},
            age_gender_json=age_gender_breakdown or {},
        )
        self.session.add(snapshot)
        self.session.flush()
        return snapshot

    def list_recent_audience_snapshots(
        self,
        locale: str | None = None,
        platform: str | None = None,
        limit: int = 20,
    ) -> list[ChannelAudienceSnapshot]:
        """Lista snapshots de audiência mais recentes filtrados por idioma/rede."""
        statement = select(ChannelAudienceSnapshot)
        if locale is not None:
            statement = statement.where(ChannelAudienceSnapshot.locale == locale)
        if platform is not None:
            statement = statement.where(ChannelAudienceSnapshot.platform == platform)
        statement = statement.order_by(ChannelAudienceSnapshot.captured_at.desc()).limit(limit)
        return list(self.session.execute(statement).scalars().all())