"""Model da tabela `episode_turn_asset` (cache de mídia endereçado por SHA-256)."""

from datetime import datetime
from typing import Any

from sqlalchemy import (
    CHAR,
    BigInteger,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from src.database import Base
from src.models.episode import Episode


class EpisodeTurnAsset(Base):
    """Armazena caminhos e metadados de áudio, alinhamento e visual de 1 turno.

    Quando uma fala é editada no HITL, apenas o turno cujo `content_hash` mudou
    tem seus artefatos limpos e re-processados, preservando os demais turnos.
    """

    __tablename__ = "episode_turn_asset"
    __table_args__ = (
        UniqueConstraint("episode_id", "turn_index", name="turn_episode_index_unico"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    turn_asset_key: Mapped[str] = mapped_column(CHAR(36), nullable=False, unique=True)
    episode_id: Mapped[int] = mapped_column(BigInteger, ForeignKey(Episode.id), nullable=False)
    turn_index: Mapped[int] = mapped_column(Integer, nullable=False)
    speaker: Mapped[str] = mapped_column(String(32), nullable=False)
    emotion: Mapped[str] = mapped_column(String(32), nullable=False)
    content_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    audio_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    alignment_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    visual_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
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