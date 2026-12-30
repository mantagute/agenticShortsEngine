"""Controller de publicação multi-plataforma (YouTube Shorts, Instagram Reels, TikTok).

Executa fan-out idempotente sobre os conectores configurados para o `locale` do
episódio: se uma rede falhar, registra o erro isolado em `episode_publication`,
abre o circuit breaker correspondente e continua publicando nas demais redes.
"""

from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

from src.connectors.news_preview_connector import KNOWN_SITE_NAMES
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
from src.ports.publish_port import PublicMediaUploader, PublishVideoRequest, VideoPublisher
from src.repositories.episode_repository import EpisodeRepository
from src.repositories.provider_repository import ProviderRepository
from src.repositories.publication_repository import PublicationRepository
from src.utils.config_loader import CircuitBreakerConfig, load_engine_settings

PUBLISHABLE_STATUSES = {EpisodeStatus.PUBLISHED}
BASE_TAGS_BY_LOCALE: dict[str, tuple[str, ...]] = {
    "pt-BR": ("Shorts", "Economia", "Financas", "Satira", "Comedia", "Debate"),
    "en-US": ("Shorts", "Economy", "Finance", "Satire", "Comedy", "Debate"),
}
CTA_BY_LOCALE: dict[str, str] = {
    "pt-BR": "Quem tem razão nessa discussão? Comenta aí! 👇",
    "en-US": "Who's right here? Drop your take below! 👇",
}
PART_2_HOOK_BY_LOCALE: dict[str, str] = {
    "pt-BR": '💬 Quer a PARTE 2? Comenta "PARTE 2" aí embaixo! 👇',
    "en-US": '💬 Want PART 2? Drop "PART 2" in the comments! 👇',
}

class PublishController(BaseController):
    """Orquestra cross-post idempotente, circuit breaker `PUBLISH` e FinOps."""

    def __init__(
        self,
        publishers_by_locale: dict[str, list[VideoPublisher]],
        public_media_base_url: str | None = None,
        default_privacy: Literal["private", "unlisted", "public"] = "private",
        circuit_breaker_config: CircuitBreakerConfig | None = None,
        media_uploader: PublicMediaUploader | None = None,
    ) -> None:
        """Injeta publicadores por idioma, URL pública/uploader R2 e disjuntor."""
        super().__init__(__name__)
        self.publishers_by_locale = publishers_by_locale
        self.public_media_base_url = (
            public_media_base_url.rstrip("/") if public_media_base_url else None
        )
        self.default_privacy = default_privacy
        self.cb_config = circuit_breaker_config or load_engine_settings().circuit_breaker
        self.media_uploader = media_uploader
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
                effective_request = publish_request
                if publisher.platform == "instagram" and self.media_uploader is not None:
                    uploaded_url = self.media_uploader.upload_episode_video(
                        episode.episode_key,
                        publish_request.video_path,
                    )
                    effective_request = replace(
                        publish_request,
                        public_video_url=uploaded_url,
                    )
                published = publisher.publish_video(effective_request)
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
            if publisher.platform == "instagram" and self.media_uploader is not None:
                delete_fn = getattr(self.media_uploader, "delete_episode_video", None)
                if callable(delete_fn):
                    try:
                        delete_fn(episode.episode_key)
                    except Exception as cleanup_error:  # noqa: BLE001
                        self.logger.warning(
                            "Remote media cleanup failed for episode '%s': %s",
                            episode.episode_key,
                            cleanup_error,
                        )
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
        """Monta título, descrição com CTA, crédito limpo e tags dinâmicas."""
        script = episode.script_json or {}
        headline = episode.headline_card or (episode.topic.title if episode.topic else "Debate")
        raw_yt_title = script.get("youtube_title")
        title = (
            raw_yt_title.strip()
            if isinstance(raw_yt_title, str) and raw_yt_title.strip()
            else headline
        )

        raw_cta = script.get("engagement_cta")
        cta = (
            raw_cta.strip()
            if isinstance(raw_cta, str) and raw_cta.strip()
            else CTA_BY_LOCALE.get(episode.locale, CTA_BY_LOCALE["en-US"])
        )
        if script.get("part_number") == 1:
            cta_lower = cta.lower()
            if "parte 2" not in cta_lower and "part 2" not in cta_lower:
                part2_hook = PART_2_HOOK_BY_LOCALE.get(
                    episode.locale,
                    PART_2_HOOK_BY_LOCALE["en-US"],
                )
                cta = f"{cta}\n{part2_hook}"

        source_name = self._extract_source_name(
            episode.topic.source_urls if episode.topic else None
        )
        source_label = "Fonte" if episode.locale == "pt-BR" else "Source"
        source_line = f"\n\n{source_label}: {source_name}" if source_name else ""

        base_tags = BASE_TAGS_BY_LOCALE.get(episode.locale, BASE_TAGS_BY_LOCALE["en-US"])
        tags = self._extract_dynamic_tags(episode, base_tags)
        hashtags = " ".join(f"#{tag}" for tag in base_tags[:5])
        description = f"{cta}{source_line}\n\n{hashtags}"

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

    @staticmethod
    def _extract_source_name(source_urls: list[str] | None) -> str | None:
        """Extrai o nome limpo do portal a partir da URL (evitando link cru no Short)."""
        if not source_urls:
            return None
        host = urlparse(source_urls[0]).netloc.lower().removeprefix("www.")
        if not host:
            return None
        for domain, site_name in KNOWN_SITE_NAMES.items():
            if host == domain or host.endswith(f".{domain}"):
                return site_name
        return host.split(".")[0].capitalize()

    @staticmethod
    def _extract_dynamic_tags(
        episode: Episode,
        base_tags: tuple[str, ...],
    ) -> tuple[str, ...]:
        """Combina tags base de alto CPM com expressões do `script_json` (máx. 10)."""
        tags: list[str] = list(base_tags)
        seen = {tag.lower() for tag in tags}
        script = episode.script_json or {}

        candidates: list[str] = []
        raw_catchphrases = script.get("catchphrases_used")
        if isinstance(raw_catchphrases, list):
            candidates.extend(str(item).strip() for item in raw_catchphrases)
        callback_ref = script.get("callback_ref")
        if isinstance(callback_ref, str) and callback_ref.strip():
            candidates.append(callback_ref.strip())

        for candidate in candidates:
            if not candidate or len(candidate) > 40:
                continue
            key = candidate.lower()
            if key not in seen:
                seen.add(key)
                tags.append(candidate)
            if len(tags) >= 10:
                break

        return tuple(tags)