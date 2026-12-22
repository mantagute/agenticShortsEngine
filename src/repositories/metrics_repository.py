"""Repositório de persistência e leitura de snapshots de métricas (`metrics_snapshot`)."""

from decimal import Decimal
from uuid import uuid4

from sqlalchemy import select

from src.database import Context
from src.models.metrics import MetricsSnapshot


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