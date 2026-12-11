"""Model da entidade `topic` (pauta curada com ancoragem factual)."""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CHAR,
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.database import Base
from src.models.topic_status import TopicStatus


class Topic(Base):
    """Espelho coluna-a-coluna da tabela `topic` no PostgreSQL 16.

    `id` é a chave interna usada em relacionamentos (nunca exposta na API);
    `topic_key` (UUIDv4) é o único identificador público retornado nos DTOs.
    """

    __tablename__ = "topic"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    topic_key: Mapped[str] = mapped_column(CHAR(36), nullable=False, unique=True)
    title: Mapped[str] = mapped_column(String(280), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    source_urls: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    verified_facts: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    max_age_hours: Mapped[int] = mapped_column(Integer, nullable=False, default=36)
    brand_safety_score: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    friction_score: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    global_appeal: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    dedup_fingerprint: Mapped[str] = mapped_column(CHAR(64), nullable=False, unique=True)
    status_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey(TopicStatus.id),
        nullable=False,
    )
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

    status: Mapped[TopicStatus] = relationship(
        "TopicStatus",
        foreign_keys=[status_id],
        lazy="selectin",
    )