"""Models centrais do ciclo de vida de um episódio (`Episode`, eventos e HITL)."""

from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    CHAR,
    BigInteger,
    DateTime,
    ForeignKey,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.database import Base
from src.models.episode_status import EpisodeStatus, ReviewStage
from src.models.topic import Topic

if TYPE_CHECKING:
    from src.models.publication import EpisodePublication


class Episode(Base):
    """Espelho coluna-a-coluna da tabela `episode` no PostgreSQL 16.

    `id` carrega relacionamentos internos (nunca exposto na API);
    `episode_key` (UUIDv4) é o único identificador público em rotas e DTOs.
    Valores de custo FinOps vivem em `total_cost_micros` (1 USD = 1_000_000).
    """

    __tablename__ = "episode"
    __table_args__ = (
        UniqueConstraint(
            "topic_id",
            "locale",
            "part_number",
            name="episode_topic_locale_part_unico",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    episode_key: Mapped[str] = mapped_column(CHAR(36), nullable=False, unique=True)
    topic_id: Mapped[int] = mapped_column(BigInteger, ForeignKey(Topic.id), nullable=False)
    locale: Mapped[str] = mapped_column(String(10), nullable=False)
    part_number: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1)
    parent_episode_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("episode.id"),
        nullable=True,
    )
    continuation_direction: Mapped[str | None] = mapped_column(Text, nullable=True)
    status_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey(EpisodeStatus.id),
        nullable=False,
    )
    headline_card: Mapped[str | None] = mapped_column(String(160), nullable=True)
    bgm_mood: Mapped[str | None] = mapped_column(String(64), nullable=True)
    script_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    prompt_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    persona_hash: Mapped[str | None] = mapped_column(CHAR(64), nullable=True)
    llm_model_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    tts_provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    visual_renderer: Mapped[str | None] = mapped_column(String(64), nullable=True)
    render_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    youtube_video_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    total_cost_micros: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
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

    topic: Mapped[Topic] = relationship("Topic", foreign_keys=[topic_id], lazy="selectin")
    parent_episode: Mapped["Episode | None"] = relationship(
        "Episode",
        remote_side="Episode.id",
        foreign_keys=[parent_episode_id],
        join_depth=1,
        lazy="selectin",
    )
    child_episodes: Mapped[list["Episode"]] = relationship(
        "Episode",
        foreign_keys="Episode.parent_episode_id",
        join_depth=1,
        lazy="selectin",
        viewonly=True,
    )
    status: Mapped[EpisodeStatus] = relationship(
        "EpisodeStatus",
        foreign_keys=[status_id],
        lazy="selectin",
    )
    status_events: Mapped[list["EpisodeStatusEvent"]] = relationship(
        "EpisodeStatusEvent",
        back_populates="episode",
        order_by="EpisodeStatusEvent.created_at.asc()",
        lazy="selectin",
    )
    reviews: Mapped[list["EpisodeReview"]] = relationship(
        "EpisodeReview",
        back_populates="episode",
        order_by="EpisodeReview.created_at.asc()",
        lazy="selectin",
    )
    publications: Mapped[list["EpisodePublication"]] = relationship(
        "EpisodePublication",
        foreign_keys="EpisodePublication.episode_id",
        order_by="EpisodePublication.platform.asc()",
        lazy="selectin",
        viewonly=True,
    )


class EpisodeStatusEvent(Base):
    """Trilha append-only de todas as transições de estado de um episódio.

    `from_status_id` é nulo apenas no evento inicial (`IDEA_FETCHED`).
    """

    __tablename__ = "episode_status_event"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    episode_id: Mapped[int] = mapped_column(BigInteger, ForeignKey(Episode.id), nullable=False)
    from_status_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey(EpisodeStatus.id),
        nullable=True,
    )
    to_status_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey(EpisodeStatus.id),
        nullable=False,
    )
    reason: Mapped[str] = mapped_column(String(255), nullable=False)
    actor: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    episode: Mapped[Episode] = relationship("Episode", back_populates="status_events")
    from_status: Mapped[EpisodeStatus | None] = relationship(
        "EpisodeStatus",
        foreign_keys=[from_status_id],
        lazy="selectin",
    )
    to_status: Mapped[EpisodeStatus] = relationship(
        "EpisodeStatus",
        foreign_keys=[to_status_id],
        lazy="selectin",
    )


class EpisodeReview(Base):
    """Decisão HITL (Estágio 1 `SCRIPT` ou Estágio 2 `VIDEO`) sobre um episódio."""

    __tablename__ = "episode_review"

    APPROVED = "APPROVED"
    REJECTED = "REJECTED"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    review_key: Mapped[str] = mapped_column(CHAR(36), nullable=False, unique=True)
    episode_id: Mapped[int] = mapped_column(BigInteger, ForeignKey(Episode.id), nullable=False)
    stage_id: Mapped[int] = mapped_column(Integer, ForeignKey(ReviewStage.id), nullable=False)
    decision: Mapped[str] = mapped_column(String(16), nullable=False)
    reviewer: Mapped[str] = mapped_column(String(64), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    episode: Mapped[Episode] = relationship("Episode", back_populates="reviews")
    stage: Mapped[ReviewStage] = relationship(
        "ReviewStage",
        foreign_keys=[stage_id],
        lazy="selectin",
    )