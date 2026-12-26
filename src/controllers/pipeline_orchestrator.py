"""Controller orquestrador do Pipeline Worker autônomo 24/7.

Coordena a cadência diária de curadoria, captura atômica com `FOR UPDATE SKIP LOCKED`,
avanço de estágios (`IDEA_FETCHED -> SCRIPTED`, `SCRIPT_APPROVED -> AUDIO_READY`,
`AUDIO_READY -> AWAITING_APPROVAL`), cross-post multi-plataforma e limpeza de disco.
"""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from src.controllers.audio_pipeline_controller import AudioPipelineController
from src.controllers.base_controller import BaseController
from src.controllers.curator_controller import CuratorController
from src.controllers.publish_controller import PublishController
from src.controllers.render_controller import RenderController
from src.controllers.writers_room import WritersRoomController
from src.engines.storage_cleanup import cleanup_expired_episode_dirs
from src.models.episode_status import EpisodeStatus
from src.models.publication import EpisodePublication
from src.repositories.episode_repository import EpisodeRepository
from src.repositories.publication_repository import PublicationRepository

WORKER_ELIGIBLE_STATUSES: tuple[str, ...] = (
    EpisodeStatus.IDEA_FETCHED,
    EpisodeStatus.SCRIPT_APPROVED,
    EpisodeStatus.AUDIO_READY,
    EpisodeStatus.VISUALS_READY,
)
CURATION_TIMEZONE = ZoneInfo("America/Sao_Paulo")

class PipelineOrchestrator(BaseController):
    """Executa ticks idempotentes do pipeline completo sem duplicar trabalho."""

    def __init__(
        self,
        curator: CuratorController,
        writers_room: WritersRoomController,
        audio_pipeline: AudioPipelineController,
        render_controller: RenderController,
        publish_controller: PublishController,
        storage_root: Path = Path("storage"),
        lease_minutes: int = 15,
        retry_backoff_seconds: int = 0,
    ) -> None:
        """Injeta todos os controllers de estágio para manter testes 100% determinísticos."""
        super().__init__(__name__)
        self.curator = curator
        self.writers_room = writers_room
        self.audio_pipeline = audio_pipeline
        self.render_controller = render_controller
        self.publish_controller = publish_controller
        self.storage_root = storage_root
        self.lease_minutes = lease_minutes
        self.retry_backoff_seconds = retry_backoff_seconds
        self.episode_repository = EpisodeRepository(self.context)
        self.publication_repository = PublicationRepository(self.context)

    def run_daily_curation_if_due(
        self,
        feeds: list[tuple[str, str]],
        episodes_per_locale_day: int,
    ) -> dict[str, Any] | None:
        """Dispara curadoria RSS caso a cota diária (`pt-BR`) ainda não tenha sido batida."""
        start_of_day_brt = datetime.now(CURATION_TIMEZONE).replace(
            hour=0,
            minute=0,
            second=0,
            microsecond=0,
        )
        start_of_day_utc = start_of_day_brt.astimezone(UTC)
        created_today = self.episode_repository.count_created_since("pt-BR", start_of_day_utc)
        if created_today >= episodes_per_locale_day:
            return None

        candidates = self.curator.collect_from_feeds(feeds)
        return self.curator.curate_and_spawn_episodes(candidates)

    def process_next_work_item(self) -> dict[str, Any] | None:
        """Captura 1 episódio via lease atômico e executa o próximo estágio pendente."""
        episode = self.episode_repository.acquire_next_lease(
            eligible_statuses=WORKER_ELIGIBLE_STATUSES,
            lease_minutes=self.lease_minutes,
        )
        if episode is None:
            return None

        episode_key = episode.episode_key
        current_status = episode.status.enumerator
        self.session.commit()

        try:
            if current_status == EpisodeStatus.IDEA_FETCHED:
                self.writers_room.generate_for_episode(episode_key)
                return {"episode_key": episode_key, "stage": "writers_room", "outcome": "ok"}

            if current_status == EpisodeStatus.SCRIPT_APPROVED:
                self.audio_pipeline.synthesize_episode(episode_key)
                return {"episode_key": episode_key, "stage": "audio_pipeline", "outcome": "ok"}

            if current_status in {EpisodeStatus.AUDIO_READY, EpisodeStatus.VISUALS_READY}:
                self.render_controller.render_episode(episode_key, submit_for_approval=True)
                return {"episode_key": episode_key, "stage": "render_pipeline", "outcome": "ok"}
        except Exception as stage_error:  # noqa: BLE001
            self.logger.warning(
                "Pipeline stage '%s' failed for episode '%s': %s",
                current_status,
                episode_key,
                stage_error,
            )
            self._record_episode_failure(episode_key, str(stage_error))
            return {
                "episode_key": episode_key,
                "stage": current_status,
                "outcome": "error",
                "error": str(stage_error),
            }

        return None

    def process_pending_publications(self, limit: int = 5) -> list[dict[str, Any]]:
        """Publica episódios aprovados (`PUBLISHED`) que ainda tenham redes pendentes."""
        approved_episodes = self.episode_repository.list_paginated(
            locale=None,
            status_enumerator=EpisodeStatus.PUBLISHED,
            limit=limit,
            page=1,
        )
        results: list[dict[str, Any]] = []
        for episode in approved_episodes:
            configured = self.publish_controller.publishers_by_locale.get(episode.locale, [])
            if not configured:
                continue

            existing = self.publication_repository.list_by_episode(episode.id)
            done_platforms = {
                pub.platform
                for pub in existing
                if pub.status == EpisodePublication.STATUS_PUBLISHED
            }
            target_platforms = {pub.platform for pub in configured}
            if target_platforms.issubset(done_platforms):
                continue

            summary = self.publish_controller.publish_episode(episode.episode_key)
            results.append(summary)

        return results

    def run_storage_cleanup(self, retention_days: int = 7) -> list[str]:
        """Apaga mídias locais de episódios finalizados há mais de `retention_days` dias."""
        cutoff_utc = datetime.now(UTC) - timedelta(days=retention_days)
        expired = self.episode_repository.list_finalized_older_than(cutoff_utc)
        expired_keys = [episode.episode_key for episode in expired]
        return cleanup_expired_episode_dirs(expired_keys, storage_root=self.storage_root)

    def _record_episode_failure(self, episode_key: str, error_message: str) -> None:
        """Incrementa `attempts`, aplica backoff ou libera lease e move para `FAILED` no limite."""
        self.session.rollback()
        episode = self.episode_repository.get_by_key(episode_key)
        if episode is None:
            return

        episode.attempts += 1
        episode.last_error = error_message[:1000]
        if episode.attempts >= episode.max_attempts:
            episode.lease_until = None
            self.episode_repository.update_status(
                episode=episode,
                new_status_enumerator=EpisodeStatus.FAILED,
                reason=f"Max attempts ({episode.max_attempts}) reached: {error_message[:180]}",
                actor="pipeline_worker",
            )
        elif self.retry_backoff_seconds > 0:
            delay_seconds = self.retry_backoff_seconds * episode.attempts
            episode.lease_until = datetime.now(UTC) + timedelta(seconds=delay_seconds)
        else:
            episode.lease_until = None
        self.session.commit()