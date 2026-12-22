"""Repositório de persistência idempotente de publicações (`episode_publication`)."""

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import select

from src.database import Context
from src.models.publication import EpisodePublication


class PublicationRepository:
    """Gerencia leitura e gravação do estado de publicação por plataforma."""

    def __init__(self, request_context: Context) -> None:
        """Extrai a sessão SQLAlchemy ativa a partir do contexto da execução."""
        if request_context.db_session is None:
            raise RuntimeError("Database session is not initialized in request context.")
        self.session = request_context.db_session

    def list_by_episode(self, episode_id: int) -> list[EpisodePublication]:
        """Retorna todas as tentativas/publicações registradas para um episódio."""
        statement = (
            select(EpisodePublication)
            .where(EpisodePublication.episode_id == episode_id)
            .order_by(EpisodePublication.platform.asc())
        )
        return list(self.session.execute(statement).scalars().all())

    def get_by_episode_and_platform(
        self,
        episode_id: int,
        platform: str,
    ) -> EpisodePublication | None:
        """Busca o registro único do par `(episode_id, platform)`."""
        statement = select(EpisodePublication).where(
            EpisodePublication.episode_id == episode_id,
            EpisodePublication.platform == platform,
        )
        return self.session.execute(statement).scalar_one_or_none()

    def get_or_create(self, episode_id: int, platform: str) -> EpisodePublication:
        """Obtém ou cria em estado `PENDING` a entrada da plataforma para o episódio."""
        existing = self.get_by_episode_and_platform(episode_id, platform)
        if existing is not None:
            return existing

        record = EpisodePublication(
            publication_key=str(uuid4()),
            episode_id=episode_id,
            platform=platform,
            status=EpisodePublication.STATUS_PENDING,
        )
        self.session.add(record)
        self.session.flush()
        return record

    def mark_published(
        self,
        publication: EpisodePublication,
        external_video_id: str,
        external_url: str,
    ) -> EpisodePublication:
        """Marca a publicação como `PUBLISHED` gravando ID, URL e timestamp UTC."""
        publication.status = EpisodePublication.STATUS_PUBLISHED
        publication.external_video_id = external_video_id
        publication.external_url = external_url
        publication.last_error = None
        publication.published_at = datetime.now(UTC)
        self.session.flush()
        return publication

    def mark_failed(
        self,
        publication: EpisodePublication,
        error_message: str,
    ) -> EpisodePublication:
        """Registra falha na plataforma preservando a entrada para retry isolado."""
        publication.status = EpisodePublication.STATUS_FAILED
        publication.last_error = error_message[:1000]
        self.session.flush()
        return publication