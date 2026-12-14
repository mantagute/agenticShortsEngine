"""Model da tabela `episode_memory` (Memória Episódica anti-fadiga CoALA)."""

from datetime import datetime

from sqlalchemy import CHAR, BigInteger, DateTime, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from src.database import Base
from src.models.episode import Episode


class EpisodeMemory(Base):
    """Espelho 1:1 da tabela `episode_memory` no PostgreSQL 16.

    Armazena gancho, bordões usados e referência de callback de cada episódio
    roteirizado para evitar repetição cômica nos 10–15 episódios seguintes.
    """

    __tablename__ = "episode_memory"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    memory_key: Mapped[str] = mapped_column(CHAR(36), nullable=False, unique=True)
    episode_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(Episode.id),
        nullable=False,
        unique=True,
    )
    locale: Mapped[str] = mapped_column(String(10), nullable=False)
    hook_text: Mapped[str] = mapped_column(Text, nullable=False)
    catchphrases_used: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    callback_ref: Mapped[str | None] = mapped_column(String(160), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )