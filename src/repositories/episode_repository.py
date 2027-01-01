"""Repositório responsável pela persistência de `Episode`, eventos e revisões."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import func, or_, select

from src.database import Context
from src.models.episode import Episode, EpisodeReview, EpisodeStatusEvent
from src.models.episode_status import EpisodeStatus, ReviewStage


class EpisodeRepository:
    """Porta única de acesso ao banco para episódios, eventos de estado e HITL.

    Não decide transições permitidas nem bloqueios de estado final — apenas
    executa consultas, gera UUIDs externos (`episode_key`, `review_key`) e
    registra mudanças na sessão sem efetuar `commit()`.
    """

    def __init__(self, request_context: Context) -> None:
        """Extrai a sessão SQLAlchemy ativa a partir do contexto da requisição."""
        if request_context.db_session is None:
            raise RuntimeError("Database session is not initialized in request context.")
        self.session = request_context.db_session

    def get_status_by_enumerator(self, status_enumerator: str) -> EpisodeStatus:
        """Busca uma linha da tabela enumeradora `episode_status` pelo nome."""
        statement = select(EpisodeStatus).where(EpisodeStatus.enumerator == status_enumerator)
        return self.session.execute(statement).scalar_one()

    def get_review_stage_by_enumerator(self, stage_enumerator: str) -> ReviewStage:
        """Busca uma linha da tabela enumeradora `review_stage` pelo nome."""
        statement = select(ReviewStage).where(ReviewStage.enumerator == stage_enumerator)
        return self.session.execute(statement).scalar_one()

    def create(
        self,
        topic_id: int,
        locale: str,
        actor: str,
        reason: str = "Episode created from qualified topic",
        part_number: int = 1,
        parent_episode_id: int | None = None,
        continuation_direction: str | None = None,
    ) -> Episode:
        """Cria um episódio em `IDEA_FETCHED` já gravando o evento inicial.

        O evento inicial nasce com `from_status_id = None` para manter trilha
        auditável completa desde a criação (Decisão 3 da RFC-0001).
        """
        initial_status = self.get_status_by_enumerator(EpisodeStatus.IDEA_FETCHED)
        episode = Episode(
            episode_key=str(uuid4()),
            topic_id=topic_id,
            locale=locale,
            part_number=part_number,
            parent_episode_id=parent_episode_id,
            continuation_direction=continuation_direction,
            status=initial_status,
        )
        initial_event = EpisodeStatusEvent(
            from_status=None,
            to_status=initial_status,
            reason=reason,
            actor=actor,
        )
        episode.status_events.append(initial_event)

        self.session.add(episode)
        self.session.flush()
        return episode

    def get_by_key(self, episode_key: str) -> Episode | None:
        """Busca um episódio pela chave externa UUID (`episode_key`)."""
        statement = select(Episode).where(Episode.episode_key == episode_key)
        return self.session.execute(statement).scalar_one_or_none()

    def get_by_topic_and_locale(
        self,
        topic_id: int,
        locale: str,
        part_number: int = 1,
    ) -> Episode | None:
        """Busca episódio pela tripla única `(topic_id, locale, part_number)`."""
        statement = select(Episode).where(
            Episode.topic_id == topic_id,
            Episode.locale == locale,
            Episode.part_number == part_number,
        )
        return self.session.execute(statement).scalar_one_or_none()

    def get_child_part2(self, parent_episode_id: int) -> Episode | None:
        """Busca a continuação Parte 2 vinculada a um episódio Parte 1."""
        statement = select(Episode).where(
            Episode.parent_episode_id == parent_episode_id,
            Episode.part_number == 2,
        )
        return self.session.execute(statement).scalar_one_or_none()

    def list_paginated(
        self,
        locale: str | None,
        status_enumerator: str | None,
        limit: int,
        page: int,
    ) -> list[Episode]:
        """Lista episódios paginados com filtros opcionais por idioma e estado."""
        statement = select(Episode)
        if locale is not None:
            statement = statement.where(Episode.locale == locale)
        if status_enumerator is not None:
            statement = statement.join(Episode.status).where(
                EpisodeStatus.enumerator == status_enumerator
            )

        offset = (page - 1) * limit
        statement = statement.order_by(Episode.created_at.desc()).offset(offset).limit(limit)
        return list(self.session.execute(statement).scalars().all())

    def update_status(
        self,
        episode: Episode,
        new_status_enumerator: str,
        reason: str,
        actor: str,
    ) -> EpisodeStatusEvent:
        """Atualiza o status atual do episódio e anexa o evento de transição."""
        previous_status = episode.status
        target_status = self.get_status_by_enumerator(new_status_enumerator)

        episode.status = target_status
        status_event = EpisodeStatusEvent(
            episode=episode,
            from_status=previous_status,
            to_status=target_status,
            reason=reason,
            actor=actor,
        )
        self.session.add(status_event)
        self.session.flush()
        return status_event

    def create_review(
        self,
        episode: Episode,
        stage_enumerator: str,
        decision: str,
        reviewer: str,
        notes: str | None,
    ) -> EpisodeReview:
        """Registra uma decisão HITL (`SCRIPT` ou `VIDEO`) com `review_key` UUIDv4."""
        review_stage = self.get_review_stage_by_enumerator(stage_enumerator)
        review = EpisodeReview(
            review_key=str(uuid4()),
            episode=episode,
            stage=review_stage,
            decision=decision,
            reviewer=reviewer,
            notes=notes,
        )
        self.session.add(review)
        self.session.flush()
        return review

    def acquire_next_lease(
        self,
        eligible_statuses: tuple[str, ...],
        lease_minutes: int = 10,
        excluded_visual_renderers: tuple[str, ...] = (),
    ) -> Episode | None:
        """Trava atomicamente o próximo episódio elegível para o Pipeline Worker.

        Usa `FOR UPDATE OF episode SKIP LOCKED` para impedir que dois workers
        concorrentes capturem o mesmo episódio sem bloquear a tabela de status.
        Episódios com `visual_renderer` em `excluded_visual_renderers` (como
        `veo_manual`) são preservados fora da fila automática de TTS/2D.
        """
        current_utc = datetime.now(UTC)
        filters = [
            EpisodeStatus.enumerator.in_(eligible_statuses),
            or_(Episode.lease_until.is_(None), Episode.lease_until < current_utc),
            Episode.attempts < Episode.max_attempts,
        ]
        if excluded_visual_renderers:
            filters.append(
                or_(
                    Episode.visual_renderer.is_(None),
                    Episode.visual_renderer.notin_(excluded_visual_renderers),
                )
            )
        statement = (
            select(Episode)
            .join(Episode.status)
            .where(*filters)
            .order_by(Episode.created_at.asc())
            .with_for_update(of=Episode, skip_locked=True)
            .limit(1)
        )
        episode = self.session.execute(statement).scalar_one_or_none()
        if episode is None:
            return None

        episode.lease_until = current_utc + timedelta(minutes=lease_minutes)
        self.session.flush()
        return episode

    def count_created_since(self, locale: str, since_utc: datetime) -> int:
        """Conta quantos episódios de `locale` foram criados desde `since_utc`."""
        statement = select(func.count(Episode.id)).where(
            Episode.locale == locale,
            Episode.created_at >= since_utc,
        )
        return int(self.session.execute(statement).scalar_one())

    def list_finalized_older_than(
        self,
        cutoff_utc: datetime,
        limit: int = 50,
    ) -> list[Episode]:
        """Lista episódios em estado final (`PUBLISHED`/`REJECTED`) anteriores a `cutoff_utc`."""
        statement = (
            select(Episode)
            .join(Episode.status)
            .where(
                EpisodeStatus.enumerator.in_(
                    (EpisodeStatus.PUBLISHED, EpisodeStatus.REJECTED)
                ),
                Episode.updated_at < cutoff_utc,
            )
            .order_by(Episode.updated_at.asc())
            .limit(limit)
        )
        return list(self.session.execute(statement).scalars().all())