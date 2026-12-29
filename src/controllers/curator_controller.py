"""Agente Curador: filtragem pré-LLM, seleção satírica e criação de episódios."""

import json
from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256
from typing import Any

from src.connectors.rss_connector import RawFeedItem, RSSFeedConnector
from src.controllers.base_controller import BaseController
from src.controllers.provider_chain import LLMProviderChain
from src.controllers.retention_analyzer import AnalyticsController
from src.dtos.episode_dto import EpisodeDTO
from src.dtos.topic_dto import TopicDTO
from src.engines.semantic_dedup import (
    HashedNgramEmbeddingEngine,
    is_semantically_duplicate,
)
from src.errors import ProviderCallError, TopicExpiredOrUnsafe
from src.models.topic_status import TopicStatus
from src.ports import EmbeddingProvider
from src.repositories.episode_repository import EpisodeRepository
from src.repositories.topic_repository import TopicRepository
from src.schemas.topic_schema import PostTopicSchema

MAX_CURATOR_CANDIDATES = 18
MAX_TOPIC_AGE_HOURS = 36
MINIMUM_BRAND_SAFETY = Decimal("0.70")

class CuratorController(BaseController):
    """Seleciona a pauta mais promissora e abre branches `pt-BR` e `en-US`."""

    def __init__(
        self,
        llm_chain: LLMProviderChain,
        rss_connector: RSSFeedConnector | None = None,
        embedding_provider: EmbeddingProvider | None = None,
    ) -> None:
        """Injeta cadeia de LLM, conector RSS e motor local de embeddings."""
        super().__init__(__name__)
        self.llm_chain = llm_chain
        self.rss_connector = rss_connector or RSSFeedConnector()
        self.embedding_provider = embedding_provider or HashedNgramEmbeddingEngine()
        self.topic_repository = TopicRepository(self.context)
        self.episode_repository = EpisodeRepository(self.context)

    def collect_from_feeds(self, feeds: list[tuple[str, str]]) -> list[RawFeedItem]:
        """Coleta múltiplos feeds RSS aplicando degradação parcial por fonte."""
        collected: list[RawFeedItem] = []
        for source_name, feed_url in feeds:
            try:
                items = self.rss_connector.fetch_feed(source_name, feed_url, max_items=6)
                collected.extend(items)
            except ProviderCallError as feed_error:
                self.logger.warning("RSS source '%s' degraded: %s", source_name, feed_error)
        return collected

    def curate_and_spawn_episodes(
        self,
        candidates: list[RawFeedItem],
        target_locales: tuple[str, ...] = ("pt-BR", "en-US"),
    ) -> dict[str, Any]:
        """Filtra inéditos, elege a melhor pauta via LLM e cria os episódios."""
        fresh_unique = self._filter_fresh_and_unique(candidates)
        if not fresh_unique:
            raise TopicExpiredOrUnsafe(
                description="No fresh, non-duplicate candidates survived pre-filtering.",
                translation="Nenhuma pauta fresca e inédita restou após a pré-filtragem.",
            )

        shortlist = self._interleave_by_source(fresh_unique)[:MAX_CURATOR_CANDIDATES]
        recent_topic_titles = [
            topic.title
            for topic in self.topic_repository.list_paginated(
                status_enumerator=None,
                limit=5,
                page=1,
            )
        ]
        feedback = AnalyticsController().build_llm_feedback_context(limit=10)
        audience_signals = {
            "top_performing_topics": feedback["top_performing_topics"],
            "audience_comments": feedback["audience_comments"],
        }
        selected_schema = self._select_best_topic_via_llm(
            shortlist,
            recent_topic_titles,
            audience_signals=audience_signals,
        )

        if selected_schema.brand_safety_score < MINIMUM_BRAND_SAFETY:
            raise TopicExpiredOrUnsafe(
                description="Selected topic did not meet minimum brand_safety_score.",
                translation="A pauta escolhida não atingiu o score mínimo de segurança.",
            )

        topic = self.topic_repository.create(
            topic_data=selected_schema.model_dump(),
            status_enumerator=TopicStatus.QUALIFIED,
        )
        spawned_episodes = [
            self.episode_repository.create(
                topic_id=topic.id,
                locale=locale,
                actor="curator_agent",
            )
            for locale in target_locales
        ]

        result = {
            "topic": TopicDTO.obj_to_dict(topic),
            "episodes": [EpisodeDTO.only_obj_key(ep) for ep in spawned_episodes],
        }
        self.session.commit()
        return result

    def _filter_fresh_and_unique(self, candidates: list[RawFeedItem]) -> list[RawFeedItem]:
        """Descarta notícias antigas (>36h) ou semanticamente repetidas na CPU."""
        recent_topics = self.topic_repository.list_paginated(
            status_enumerator=None,
            limit=50,
            page=1,
        )
        known_titles = [topic.title for topic in recent_topics]
        known_fingerprints = {topic.dedup_fingerprint for topic in recent_topics}

        now_utc = datetime.now(UTC)
        accepted: list[RawFeedItem] = []
        for item in candidates:
            age_hours = (now_utc - item.published_at).total_seconds() / 3600
            fingerprint = sha256(item.url.encode("utf-8")).hexdigest()
            if age_hours > MAX_TOPIC_AGE_HOURS or fingerprint in known_fingerprints:
                continue
            if is_semantically_duplicate(item.title, known_titles, self.embedding_provider):
                continue

            accepted.append(item)
            known_titles.append(item.title)
            known_fingerprints.add(fingerprint)
        return accepted

    @staticmethod
    def _interleave_by_source(items: list[RawFeedItem]) -> list[RawFeedItem]:
        """Alterna itens por fonte (round-robin) para equilibrar negócios, finanças e tech."""
        buckets: dict[str, list[RawFeedItem]] = {}
        for item in items:
            buckets.setdefault(item.source_name, []).append(item)

        interleaved: list[RawFeedItem] = []
        source_lists = list(buckets.values())
        depth = 0
        while True:
            added_in_round = False
            for bucket in source_lists:
                if depth < len(bucket):
                    interleaved.append(bucket[depth])
                    added_in_round = True
            if not added_in_round:
                break
            depth += 1
        return interleaved

    def _select_best_topic_via_llm(
        self,
        shortlist: list[RawFeedItem],
        recent_topic_titles: list[str] | None = None,
        audience_signals: dict[str, Any] | None = None,
    ) -> PostTopicSchema:
        """Pede ao LLM para ranquear o melhor conflito satírico e valida o contrato."""
        numbered = [
            {
                "candidate_index": idx,
                "source": item.source_name,
                "title": item.title,
                "summary": item.summary,
                "url": item.url,
            }
            for idx, item in enumerate(shortlist)
        ]
        system_prompt = (
            "You are the Editorial Curator of a satirical debate show covering Business, "
            "Personal Finance, Economy, Corporate/Work Culture, Consumer Trends, and Tech — "
            "starring a smug Finance/Tech Bro, a sharp Cost-of-Living Sarcastic Critic, and "
            "a pragmatic everyday survivor. Pick ONE candidate_index with highest debate "
            "friction and strong brand safety (avoid tragedies/violence/hate). "
            "GEO & MASS-APPEAL RULE: target audiences are United States (en-US) and Brazil "
            "(pt-BR) on Reels/TikTok/Shorts. Strictly reject hyper-local UK/European stories "
            "(HMRC, UK Boxing Day, British high streets, local UK council/rail/tax news) "
            "unless a globally recognized mega-brand (Apple, Netflix, Amazon, Tesla, Uber, "
            "McDonald's, etc.) is directly affected. Prioritize relatable everyday money, "
            "jobs/layoffs, Big Tech, streaming/subscriptions, consumer rip-offs, and viral "
            "work-culture stories. "
            "DIVERSITY RULE: "
            "check `recent_topics_avoid_repeating_theme`; if recent topics already covered AI, "
            "strongly prefer a compelling non-AI Business, Finance, Economy, Consumer, or "
            "Workplace story instead. "
            "AUDIENCE GROUNDING: if `audience_grounding_signals` is provided, use real "
            "audience comments and top performing topics as inspiration for angles that spark "
            "stronger debate without repeating the exact same story. "
            "Return JSON with keys: candidate_index, title, summary "
            "(min 25 chars), verified_facts (list of 1-4 factual strings from the item), "
            "brand_safety_score (0.75-1.0), friction_score (0.0-1.0), global_appeal (bool)."
        )
        user_payload = {
            "recent_topics_avoid_repeating_theme": recent_topic_titles or [],
            "candidates": numbered,
        }
        if audience_signals and (
            audience_signals.get("audience_comments")
            or audience_signals.get("top_performing_topics")
        ):
            user_payload["audience_grounding_signals"] = audience_signals
        llm_response = self.llm_chain.generate_json(
            system_prompt=system_prompt,
            user_prompt=json.dumps(user_payload, ensure_ascii=False),
            temperature=0.3,
        )
        parsed = json.loads(llm_response.content)
        chosen_idx = int(parsed.get("candidate_index", 0))
        chosen_idx = max(0, min(chosen_idx, len(shortlist) - 1))
        chosen_item = shortlist[chosen_idx]

        return PostTopicSchema.model_validate(
            {
                "title": parsed.get("title") or chosen_item.title,
                "summary": parsed.get("summary") or chosen_item.summary,
                "source_urls": [chosen_item.url],
                "verified_facts": parsed["verified_facts"],
                "published_at": chosen_item.published_at,
                "max_age_hours": MAX_TOPIC_AGE_HOURS,
                "brand_safety_score": parsed["brand_safety_score"],
                "friction_score": parsed["friction_score"],
                "global_appeal": bool(parsed.get("global_appeal", True)),
                "dedup_fingerprint": sha256(chosen_item.url.encode("utf-8")).hexdigest(),
            }
        )