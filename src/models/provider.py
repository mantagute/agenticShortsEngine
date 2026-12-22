"""Models de governança de provedores: capacidades, circuit breaker e FinOps."""

from datetime import datetime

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
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.database import Base
from src.models.episode import Episode


class ProviderCapability(Base):
    """Espelho da tabela enumeradora `provider_capability`."""

    __tablename__ = "provider_capability"

    LLM = "LLM"
    EMBEDDING = "EMBEDDING"
    INGESTION = "INGESTION"
    TTS = "TTS"
    ASR = "ASR"
    VISUAL = "VISUAL"
    PUBLISH = "PUBLISH"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    enumerator: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)

class ProviderHealth(Base):
    """Estado persistido do circuit breaker para o par `(provider_name, capability)`."""

    __tablename__ = "provider_health"
    __table_args__ = (
        UniqueConstraint("provider_name", "capability_id", name="provider_cap_unico"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    provider_name: Mapped[str] = mapped_column(String(64), nullable=False)
    capability_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey(ProviderCapability.id),
        nullable=False,
    )
    consecutive_failures: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cooldown_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    daily_calls: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    capability: Mapped[ProviderCapability] = relationship(
        "ProviderCapability",
        foreign_keys=[capability_id],
        lazy="selectin",
    )

class BudgetLedger(Base):
    """Livro-razão FinOps contabilizando consumo e custo (`cost_micros` BIGINT)."""

    __tablename__ = "budget_ledger"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    ledger_key: Mapped[str] = mapped_column(CHAR(36), nullable=False, unique=True)
    episode_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey(Episode.id),
        nullable=True,
    )
    provider_name: Mapped[str] = mapped_column(String(64), nullable=False)
    capability_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey(ProviderCapability.id),
        nullable=False,
    )
    units_consumed: Mapped[int] = mapped_column(BigInteger, nullable=False)
    unit_type: Mapped[str] = mapped_column(String(32), nullable=False)
    cost_micros: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    capability: Mapped[ProviderCapability] = relationship(
        "ProviderCapability",
        foreign_keys=[capability_id],
        lazy="selectin",
    )

    