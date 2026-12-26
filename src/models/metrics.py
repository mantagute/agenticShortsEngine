"""Model da tabela `metrics_snapshot` para retroalimentação semanal de audiência."""

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import CHAR, BigInteger, DateTime, ForeignKey, Integer, Numeric, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from src.database import Base
from src.models.episode import Episode


class MetricsSnapshot(Base):
    """Espelho coluna-a-coluna de `metrics_snapshot` (views, retenção e comentários)."""

    __tablename__ = "metrics_snapshot"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    snapshot_key: Mapped[str] = mapped_column(CHAR(36), nullable=False, unique=True)
    episode_id: Mapped[int] = mapped_column(BigInteger, ForeignKey(Episode.id), nullable=False)
    youtube_video_id: Mapped[str] = mapped_column(String(32), nullable=False)
    captured_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    views: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    average_view_percentage: Mapped[Decimal] = mapped_column(
        Numeric(5, 2),
        nullable=False,
        default=Decimal("0.00"),
    )
    comment_count: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)

class PlatformMetricsSnapshot(Base):
    """Snapshot multi-plataforma por episódio (métricas, curva de retenção e comentários)."""

    __tablename__ = "platform_metrics_snapshot"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    snapshot_key: Mapped[str] = mapped_column(CHAR(36), nullable=False, unique=True)
    episode_id: Mapped[int] = mapped_column(BigInteger, ForeignKey(Episode.id), nullable=False)
    platform: Mapped[str] = mapped_column(String(32), nullable=False)
    external_video_id: Mapped[str] = mapped_column(String(128), nullable=False)
    captured_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    views: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    reach: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    likes: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    comments: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    shares: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    saves: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    avg_watch_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    avg_view_pct: Mapped[Decimal] = mapped_column(
        Numeric(6, 2),
        nullable=False,
        default=Decimal("0.00"),
    )
    subs_gained: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    retention_curve_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
    )
    traffic_sources_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
    )
    top_comments_json: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
    )

class ChannelAudienceSnapshot(Base):
    """Snapshot de demografia e seguidores por idioma e rede social."""

    __tablename__ = "channel_audience_snapshot"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    snapshot_key: Mapped[str] = mapped_column(CHAR(36), nullable=False, unique=True)
    locale: Mapped[str] = mapped_column(String(10), nullable=False)
    platform: Mapped[str] = mapped_column(String(32), nullable=False)
    captured_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    followers_count: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    country_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    age_gender_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)