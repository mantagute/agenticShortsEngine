"""Controller de publicação multi-plataforma (YouTube Shorts, Instagram Reels, TikTok).

Executa fan-out idempotente sobre os conectores configurados para o `locale` do
episódio: se uma rede falhar, registra o erro isolado em `episode_publication`,
abre o circuit breaker correspondente e continua publicando nas demais redes.
"""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from src.controllers.base_controller import BaseController
from src.dtos.episode_dto import EpisodeDTO
from src.errors import (
    EpisodeNotFound,
    InvalidEpisodeTransition,
    ProviderCallError,
)
from src.models.episode import Episode
from src.models.episode_status import EpisodeStatus
from src.models.provider import ProviderCapability
from src.models.publication import EpisodePublication
from src.ports.publish_port import PublishVideoRequest, VideoPublisher
from src.repositories.episode_repository import EpisodeRepository
from src.repositories.provider_repository import ProviderRepository
from src.repositories.publication_repository import PublicationRepository
from src.utils.config_loader import CircuitBreakerConfig, load_engine_settings

PUBLISHABLE_STATUSES = {EpisodeStatus.PUBLISHED}

class PublishController(BaseController):
    """Orquestra cross-post idempotente, circuit breaker `PUBLISH` e FinOps."""

    def __init__(
        self,
        publishers_by_locale: dict[str, list[VideoPublisher]],
        public_media_base_url: str | None = None,
        default_privacy: Literal["private", "unlisted", "public"] = "private",
        circuit_breaker_config: CircuitBreakerConfig | None = None,
    ) -> None:
        """Injeta publicadores por idioma, URL pública opcional (Meta) e disjuntor."""
        super().__init__(__name__)
        self.publishers_by_locale = publishers_by_locale
        self.public_media_base_url = (
            public_media_base_url.rstrip("/") if public_media_base_url else None
        )
        self.default_privacy = default_privacy
        self.cb_config = circuit_breaker_config or load_engine_settings().circuit_breaker
        self.episode_repository = EpisodeRepository(self.context)
        self.publication_repository = PublicationRepository(self.context)
        self.provider_repository = ProviderRepository(self.context)

    def publish_episode(self, episode_key: str) -> dict[str, Any]:
        """Publica o `.mp4` aprovado em todas as redes configuradas para o idioma."""
        episode = self.episode_repository.get_by_key(episode_key)
        if episode is None:
            raise EpisodeNotFound(
                description=f"Episode '{episode_key}' was not found.",
                translation=f"O episódio '{episode_key}' não foi encontrado.",
            )
        if episode.status.enumerator not in PUBLISHABLE_STATUSES:
            raise InvalidEpisodeTransition(
                description=(
                    f"Publishing requires PUBLISHED (approved in HITL Stage 2); "
                    f"got '{episode.status.enumerator}'."
                ),
                translation=(
                    f"Publicação exige aprovação final no Telegram (PUBLISHED); "
                    f"estado atual é '{episode.status.enumerator}'."
                ),
            )
        if not episode.render_path or not Path(episode.render_path).exists():
            raise InvalidEpisodeTransition(
                description=f"Rendered MP4 missing for episode '{episode_key}'.",
                translation="O arquivo final.mp4 não foi encontrado em disco para publicação.",
            )

        publishers = self.publishers_by_locale.get(episode.locale, [])
        if not publishers:
            return {
                "episode": EpisodeDTO.obj_to_dict(episode),
                "publications": [],
                "skipped_reason": f"No publishers configured for locale '{episode.locale}'.",
            }

        publish_request = self._build_publish_request(episode)
        results_summary: list[dict[str, Any]] = []
        now_utc = datetime.now(UTC)

        for publisher in publishers:
            record = self.publication_repository.get_or_create(episode.id, publisher.platform)
            if record.status == EpisodePublication.STATUS_PUBLISHED:
                results_summary.append(
                    {
                        "platform": publisher.platform,
                        "status": "ALREADY_PUBLISHED",
                        "external_video_id": record.external_video_id,
                        "external_url": record.external_url,
                    }
                )
                continue

            health = self.provider_repository.get_or_create_health(
                provider_name=publisher.provider_name,
                capability_enumerator=ProviderCapability.PUBLISH,
            )
            if health.cooldown_until is not None and health.cooldown_until > now_utc:
                self.publication_repository.mark_failed(record, "Provider in cooldown")
                results_summary.append(
                    {
                        "platform": publisher.platform,
                        "status": "SKIPPED_COOLDOWN",
                        "error": "Provider in cooldown",
                    }
                )
                continue

            try:
                published = publisher.publish_video(publish_request)
            except ProviderCallError as publish_error:
                self.logger.warning(
                    "Publish failed on '%s' for episode '%s': %s",
                    publisher.platform,
                    episode.episode_key,
                    publish_error,
                )
                self.publication_repository.mark_failed(record, str(publish_error))
                self.provider_repository.record_failure(
                    provider_name=publisher.provider_name,
                    capability_enumerator=ProviderCapability.PUBLISH,
                    error_message=str(publish_error),
                    max_consecutive_failures=self.cb_config.max_consecutive_failures,
                    cooldown_minutes=self.cb_config.cooldown_minutes,
                    force_cooldown=publish_error.is_rate_limit,
                )
                self.session.commit()
                results_summary.append(
                    {
                        "platform": publisher.platform,
                        "status": "FAILED",
                        "error": str(publish_error),
                    }
                )
                continue

            self.publication_repository.mark_published(
                publication=record,
                external_video_id=published.external_video_id,
                external_url=published.external_url,
            )
            if publisher.platform == "youtube":
                episode.youtube_video_id = published.external_video_id
            episode.total_cost_micros += published.cost_micros

            self.provider_repository.record_success(
                provider_name=publisher.provider_name,
                capability_enumerator=ProviderCapability.PUBLISH,
            )
            self.provider_repository.record_budget_usage(
                provider_name=published.provider_name,
                capability_enumerator=ProviderCapability.PUBLISH,
                units_consumed=published.quota_units,
                unit_type="quota_units",
                cost_micros=published.cost_micros,
                episode_id=episode.id,
            )
            self.session.commit()
            results_summary.append(
                {
                    "platform": publisher.platform,
                    "status": "PUBLISHED",
                    "external_video_id": published.external_video_id,
                    "external_url": published.external_url,
                }
            )

        return {
            "episode": EpisodeDTO.obj_to_dict(episode),
            "publications": results_summary,
        }

    def _build_publish_request(self, episode: Episode) -> PublishVideoRequest:
        """Monta título, descrição, tags e URL pública opcional a partir do episódio."""
        title = episode.headline_card or (episode.topic.title if episode.topic else "Debate")
        source_line = ""
        if episode.topic and episode.topic.source_urls:
            source_line = f"\nFonte: {episode.topic.source_urls[0]}"

        hashtags = (
            "#Shorts #Comedia #Satira #Debate"
            if episode.locale == "pt-BR"
            else "#Shorts #Satire #Comedy #Debate"
        )
        description = f"{title}{source_line}\n\n{hashtags}"
        tags = (
            ("Shorts", "Comedia", "Satira", "Debate")
            if episode.locale == "pt-BR"
            else ("Shorts", "Satire", "Comedy", "Debate")
        )
        public_video_url = (
            f"{self.public_media_base_url}/episodes/{episode.episode_key}/final.mp4"
            if self.public_media_base_url
            else None
        )

        return PublishVideoRequest(
            episode_key=episode.episode_key,
            locale=episode.locale,
            title=title,
            description=description,
            video_path=Path(str(episode.render_path)),
            tags=tags,
            public_video_url=public_video_url,
            privacy_status=self.default_privacy,
        )