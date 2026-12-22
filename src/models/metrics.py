"""Model da tabela `metrics_snapshot` para retroalimentação semanal de audiência."""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import CHAR, BigInteger, DateTime, ForeignKey, Numeric, String, func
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