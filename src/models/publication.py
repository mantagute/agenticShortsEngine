"""Model da tabela `episode_publication` para cross-post multi-plataforma."""

from datetime import datetime

from sqlalchemy import CHAR, BigInteger, DateTime, ForeignKey, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from src.database import Base
from src.models.episode import Episode


class EpisodePublication(Base):
    """Rastreia o estado de publicação de um episódio em cada rede social.

    A constraint única `(episode_id, platform)` garante idempotência: se o
    YouTube concluir e o TikTok falhar, o retry reenvia apenas o TikTok.
    """

    __tablename__ = "episode_publication"
    __table_args__ = (
        UniqueConstraint("episode_id", "platform", name="episode_platform_unico"),
    )

    STATUS_PENDING = "PENDING"
    STATUS_PUBLISHED = "PUBLISHED"
    STATUS_FAILED = "FAILED"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    publication_key: Mapped[str] = mapped_column(CHAR(36), nullable=False, unique=True)
    episode_id: Mapped[int] = mapped_column(BigInteger, ForeignKey(Episode.id), nullable=False)
    platform: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=STATUS_PENDING)
    external_video_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    external_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )