"""Models das tabelas enumeradoras `episode_status` e `review_stage`.

Mantêm no PostgreSQL as listas fechadas de estados do pipeline e estágios HITL,
garantindo integridade via chave estrangeira sem depender de validações soltas.
"""

from sqlalchemy import Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from src.database import Base


class EpisodeStatus(Base):
    """Espelho da tabela enumeradora `episode_status` (10 estados da RFC-0001)."""

    __tablename__ = "episode_status"

    IDEA_FETCHED = "IDEA_FETCHED"
    SCRIPTED = "SCRIPTED"
    SCRIPT_APPROVED = "SCRIPT_APPROVED"
    AUDIO_READY = "AUDIO_READY"
    VISUALS_READY = "VISUALS_READY"
    RENDERED = "RENDERED"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    PUBLISHED = "PUBLISHED"
    REJECTED = "REJECTED"
    FAILED = "FAILED"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    enumerator: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)


class ReviewStage(Base):
    """Espelho da tabela enumeradora `review_stage` (estágios HITL 1 e 2)."""

    __tablename__ = "review_stage"

    SCRIPT = "SCRIPT"
    VIDEO = "VIDEO"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    enumerator: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)