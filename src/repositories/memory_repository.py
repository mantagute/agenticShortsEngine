"""Repositório responsável por gravar e consultar a memória episódica."""

from uuid import uuid4

from sqlalchemy import select

from src.database import Context
from src.models.memory import EpisodeMemory


class MemoryRepository:
    """Porta de acesso ao banco para `episode_memory` (bloco 'Não Repetir')."""

    def __init__(self, request_context: Context) -> None:
        """Extrai a sessão SQLAlchemy ativa a partir do contexto."""
        if request_context.db_session is None:
            raise RuntimeError("Database session is not initialized in request context.")
        self.session = request_context.db_session

    def get_recent_by_locale(self, locale: str, limit: int = 15) -> list[EpisodeMemory]:
        """Retorna os últimos `limit` registros de memória do idioma solicitado."""
        statement = (
            select(EpisodeMemory)
            .where(EpisodeMemory.locale == locale)
            .order_by(EpisodeMemory.created_at.desc())
            .limit(limit)
        )
        return list(self.session.execute(statement).scalars().all())

    def create(
        self,
        episode_id: int,
        locale: str,
        hook_text: str,
        catchphrases_used: list[str],
        callback_ref: str | None = None,
    ) -> EpisodeMemory:
        """Persiste na sessão a memória consolidada de um episódio roteirizado."""
        memory = EpisodeMemory(
            memory_key=str(uuid4()),
            episode_id=episode_id,
            locale=locale,
            hook_text=hook_text,
            catchphrases_used=catchphrases_used,
            callback_ref=callback_ref,
        )
        self.session.add(memory)
        self.session.flush()
        return memory