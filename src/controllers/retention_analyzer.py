"""Analisador de retenção por turno e agregador multi-plataforma de analytics."""

from decimal import Decimal
from typing import Any

from src.controllers.base_controller import BaseController
from src.controllers.metrics_controller import compute_effective_avg_view_pct
from src.engines.tiktok_csv_parser import (
    EpisodeMatchCandidate,
    match_csv_row_to_episodes,
    parse_tiktok_studio_csv,
)
from src.errors import EpisodeNotFound, InvalidRequestSchema
from src.models.episode_status import EpisodeStatus
from src.models.metrics import ChannelAudienceSnapshot, PlatformMetricsSnapshot
from src.models.publication import EpisodePublication
from src.repositories.episode_repository import EpisodeRepository
from src.repositories.metrics_repository import MetricsRepository
from src.repositories.publication_repository import PublicationRepository
from src.repositories.turn_asset_repository import TurnAssetRepository
from src.schemas.analytics_schema import (
    PostAnalyticsBatchImportSchema,
    PostAnalyticsImportSchema,
)

VALID_LOCALES = {"pt-BR", "en-US"}
VALID_PLATFORMS = {"tiktok", "instagram", "facebook", "youtube"}

def _closest_point(
    curve: list[dict[str, Any]],
    target_ratio: float,
) -> dict[str, Any] | None:
    """Retorna o ponto da curva de retenção com `ratio` mais próximo do alvo."""
    if not curve:
        return None
    return min(curve, key=lambda pt: abs(float(pt.get("ratio", 0.0)) - target_ratio))


def _watch_pct_at(
    curve: list[dict[str, Any]],
    target_ratio: float,
) -> float | None:
    """Retorna a porcentagem de retenção (`watch_ratio * 100`) no ponto mais próximo."""
    point = _closest_point(curve, target_ratio)
    if point is None:
        return None
    return round(float(point.get("watch_ratio", 0.0)) * 100.0, 2)

def analyze_retention_curve(
    retention_curve: list[dict[str, Any]],
    turns: list[dict[str, Any]],
    total_duration_ms: int | None = None,
) -> dict[str, Any]:
    """Cruza a curva de retenção (1%→100%) com a linha do tempo de turnos do roteiro.

    Devolve `hook_hold_3s_pct`, checkpoints (25/50/75/fim), retenção turno a turno,
    o turno de maior queda (`biggest_dropoff_turn`) e um diagnóstico objetivo.
    """
    sorted_curve = sorted(retention_curve, key=lambda pt: float(pt.get("ratio", 0.0)))
    computed_total_ms = (
        total_duration_ms
        if total_duration_ms and total_duration_ms > 0
        else sum(int(t.get("duration_ms") or 0) for t in turns)
    )

    if not sorted_curve:
        return {
            "has_curve": False,
            "total_duration_ms": computed_total_ms,
            "hook_hold_3s_pct": None,
            "retention_25_pct": None,
            "retention_50_pct": None,
            "retention_75_pct": None,
            "retention_end_pct": None,
            "biggest_dropoff_turn": None,
            "turn_retention": [],
            "diagnosis": "pending_data",
        }

    hook_ratio = min(3000.0 / computed_total_ms, 1.0) if computed_total_ms > 0 else 0.06
    hook_hold_3s = _watch_pct_at(sorted_curve, hook_ratio)
    ret_25 = _watch_pct_at(sorted_curve, 0.25)
    ret_50 = _watch_pct_at(sorted_curve, 0.50)
    ret_75 = _watch_pct_at(sorted_curve, 0.75)
    ret_end = _watch_pct_at(sorted_curve, 0.98)

    turn_retention: list[dict[str, Any]] = []
    cursor_ms = 0
    for turn in turns:
        dur_ms = int(turn.get("duration_ms") or 0)
        start_ms = cursor_ms
        end_ms = cursor_ms + dur_ms
        cursor_ms = end_ms

        if computed_total_ms <= 0 or dur_ms <= 0:
            continue

        start_ratio = start_ms / computed_total_ms
        end_ratio = min(end_ms / computed_total_ms, 1.0)
        start_watch = _watch_pct_at(sorted_curve, start_ratio) or 0.0
        end_watch = _watch_pct_at(sorted_curve, end_ratio) or 0.0
        drop_pct = round(start_watch - end_watch, 2)

        window_points = [
            pt
            for pt in sorted_curve
            if start_ratio <= float(pt.get("ratio", 0.0)) <= end_ratio
        ]
        if window_points:
            rel_avg = round(
                sum(float(pt.get("relative", 0.0)) for pt in window_points)
                / len(window_points),
                3,
            )
        else:
            mid_pt = _closest_point(sorted_curve, (start_ratio + end_ratio) / 2.0)
            rel_avg = round(float(mid_pt.get("relative", 0.0)), 3) if mid_pt else 0.0

        turn_retention.append(
            {
                "turn_index": int(turn.get("turn_index", len(turn_retention))),
                "speaker": str(turn.get("speaker", "")),
                "emotion": str(turn.get("emotion", "")),
                "text": str(turn.get("text", "")),
                "start_s": round(start_ms / 1000.0, 2),
                "end_s": round(end_ms / 1000.0, 2),
                "start_watch_pct": start_watch,
                "end_watch_pct": end_watch,
                "drop_pct": drop_pct,
                "relative_performance": rel_avg,
            }
        )

    biggest_dropoff: dict[str, Any] | None = None
    positive_drops = [t for t in turn_retention if t["drop_pct"] > 0]
    if positive_drops:
        biggest_dropoff = max(positive_drops, key=lambda t: t["drop_pct"])

    if hook_hold_3s is not None and hook_hold_3s < 65.0:
        diagnosis = "hook_weak"
    elif biggest_dropoff is not None and biggest_dropoff["drop_pct"] >= 15.0:
        diagnosis = "sharp_turn_dropoff"
    elif ret_50 is not None and ret_50 >= 55.0:
        diagnosis = "strong_retention"
    else:
        diagnosis = "moderate_retention"

    return {
        "has_curve": True,
        "total_duration_ms": computed_total_ms,
        "hook_hold_3s_pct": hook_hold_3s,
        "retention_25_pct": ret_25,
        "retention_50_pct": ret_50,
        "retention_75_pct": ret_75,
        "retention_end_pct": ret_end,
        "biggest_dropoff_turn": biggest_dropoff,
        "turn_retention": turn_retention,
        "diagnosis": diagnosis,
    }

class AnalyticsController(BaseController):
    """Fornece visões consolidadas de desempenho e diagnóstico de retenção na API."""

    def __init__(self) -> None:
        """Inicializa sessão, logger e repositórios de episódios, turnos, métricas e pubs."""
        super().__init__(__name__)
        self.episode_repository = EpisodeRepository(self.context)
        self.metrics_repository = MetricsRepository(self.context)
        self.publication_repository = PublicationRepository(self.context)
        self.turn_asset_repository = TurnAssetRepository(self.context)

    def _latest_snapshots_by_platform(
        self,
        episode_id: int,
    ) -> dict[str, PlatformMetricsSnapshot]:
        """Retorna apenas o snapshot mais recente por plataforma para o episódio."""
        rows = self.metrics_repository.list_recent_platform_snapshots(
            episode_id=episode_id,
            limit=30,
        )
        latest: dict[str, PlatformMetricsSnapshot] = {}
        for row in rows:
            if row.platform not in latest:
                latest[row.platform] = row
        return latest

    def _latest_audience_by_channel(
        self,
        locale: str | None = None,
    ) -> list[dict[str, Any]]:
        """Retorna o snapshot de audiência mais recente por par `(locale, platform)`."""
        rows = self.metrics_repository.list_recent_audience_snapshots(
            locale=locale,
            limit=40,
        )
        seen: set[tuple[str, str]] = set()
        result: list[dict[str, Any]] = []
        for row in rows:
            key = (row.locale, row.platform)
            if key in seen:
                continue
            seen.add(key)
            result.append(self._serialize_audience(row))
        return result

    @staticmethod
    def _serialize_audience(row: ChannelAudienceSnapshot) -> dict[str, Any]:
        return {
            "locale": row.locale,
            "platform": row.platform,
            "followers_count": row.followers_count,
            "country_breakdown": row.country_json,
            "age_gender_breakdown": row.age_gender_json,
            "captured_at": row.captured_at.isoformat(),
        }

    @staticmethod
    def _serialize_platform_snapshot(row: PlatformMetricsSnapshot) -> dict[str, Any]:
        return {
            "platform": row.platform,
            "external_video_id": row.external_video_id,
            "views": row.views,
            "reach": row.reach,
            "likes": row.likes,
            "comments": row.comments,
            "shares": row.shares,
            "saves": row.saves,
            "avg_watch_ms": row.avg_watch_ms,
            "avg_view_pct": float(row.avg_view_pct),
            "subs_gained": row.subs_gained,
            "curve_points": len(row.retention_curve_json or []),
            "traffic_sources": row.traffic_sources_json or {},
            "top_comments": row.top_comments_json or [],
            "captured_at": row.captured_at.isoformat(),
        }

    def get_overview(
        self,
        locale: str | None = None,
        limit: int = 20,
    ) -> dict[str, Any]:
        """Consolida métricas por idioma/plataforma, audiência e top episódios."""
        if locale is not None and locale not in VALID_LOCALES:
            raise InvalidRequestSchema(
                description=f"Invalid locale filter: '{locale}'.",
                translation=f"Filtro de idioma inválido: '{locale}'.",
            )

        episodes = self.episode_repository.list_paginated(
            locale=locale,
            status_enumerator=EpisodeStatus.PUBLISHED,
            limit=limit,
            page=1,
        )

        by_locale_platform: dict[str, dict[str, dict[str, Any]]] = {}
        episode_rankings: list[dict[str, Any]] = []

        for episode in episodes:
            latest_map = self._latest_snapshots_by_platform(episode.id)
            ep_by_platform: dict[str, dict[str, Any]] = {}
            ep_total_views = 0

            for platform, snap in latest_map.items():
                ep_total_views += snap.views
                ep_by_platform[platform] = {
                    "views": snap.views,
                    "likes": snap.likes,
                    "comments": snap.comments,
                    "shares": snap.shares,
                    "saves": snap.saves,
                    "avg_view_pct": float(snap.avg_view_pct),
                }

                loc_bucket = by_locale_platform.setdefault(episode.locale, {})
                plat_bucket = loc_bucket.setdefault(
                    platform,
                    {
                        "episodes_tracked": 0,
                        "views": 0,
                        "reach": 0,
                        "likes": 0,
                        "comments": 0,
                        "shares": 0,
                        "saves": 0,
                        "subs_gained": 0,
                        "_pct_sum": 0.0,
                        "_pct_count": 0,
                    },
                )
                plat_bucket["episodes_tracked"] += 1
                plat_bucket["views"] += snap.views
                plat_bucket["reach"] += snap.reach
                plat_bucket["likes"] += snap.likes
                plat_bucket["comments"] += snap.comments
                plat_bucket["shares"] += snap.shares
                plat_bucket["saves"] += snap.saves
                plat_bucket["subs_gained"] += snap.subs_gained
                if float(snap.avg_view_pct) > 0:
                    plat_bucket["_pct_sum"] += float(snap.avg_view_pct)
                    plat_bucket["_pct_count"] += 1

            episode_rankings.append(
                {
                    "episode_key": episode.episode_key,
                    "locale": episode.locale,
                    "headline_card": episode.headline_card,
                    "total_views": ep_total_views,
                    "by_platform": ep_by_platform,
                }
            )

        for loc_bucket in by_locale_platform.values():
            for plat_bucket in loc_bucket.values():
                pct_count = plat_bucket.pop("_pct_count")
                pct_sum = plat_bucket.pop("_pct_sum")
                plat_bucket["avg_view_pct"] = (
                    round(pct_sum / pct_count, 2) if pct_count > 0 else 0.0
                )

        episode_rankings.sort(key=lambda item: item["total_views"], reverse=True)

        return {
            "locale_filter": locale,
            "published_episodes_analyzed": len(episodes),
            "by_locale_platform": by_locale_platform,
            "audience": self._latest_audience_by_channel(locale=locale),
            "top_episodes": episode_rankings[:10],
        }

    def get_episode_analytics(self, episode_key: str) -> dict[str, Any]:
        """Retorna métricas multi-plataforma e análise de retenção turno a turno."""
        episode = self.episode_repository.get_by_key(episode_key)
        if episode is None:
            raise EpisodeNotFound(
                description=f"Episode '{episode_key}' was not found.",
                translation=f"O episódio '{episode_key}' não foi encontrado.",
            )

        assets = self.turn_asset_repository.list_by_episode(episode.id)
        script_turns = list((episode.script_json or {}).get("turns", []))
        duration_by_idx = {a.turn_index: int(a.duration_ms or 0) for a in assets}

        turns_timeline: list[dict[str, Any]] = []
        for idx, raw_turn in enumerate(script_turns):
            turns_timeline.append(
                {
                    "turn_index": idx,
                    "speaker": str(raw_turn.get("speaker", "")),
                    "emotion": str(raw_turn.get("emotion", "")),
                    "text": str(raw_turn.get("text", "")),
                    "duration_ms": duration_by_idx.get(idx, 0),
                }
            )

        latest_map = self._latest_snapshots_by_platform(episode.id)
        platforms = {
            platform: self._serialize_platform_snapshot(snap)
            for platform, snap in latest_map.items()
        }

        primary_curve: list[dict[str, Any]] = []
        curve_source_platform: str | None = None
        if "youtube" in latest_map and latest_map["youtube"].retention_curve_json:
            primary_curve = list(latest_map["youtube"].retention_curve_json)
            curve_source_platform = "youtube"
        else:
            for platform, snap in latest_map.items():
                if snap.retention_curve_json:
                    primary_curve = list(snap.retention_curve_json)
                    curve_source_platform = platform
                    break

        retention_analysis = analyze_retention_curve(
            retention_curve=primary_curve,
            turns=turns_timeline,
        )
        retention_analysis["source_platform"] = curve_source_platform

        youtube_title = (episode.script_json or {}).get("youtube_title")

        return {
            "episode_key": episode.episode_key,
            "locale": episode.locale,
            "headline_card": episode.headline_card,
            "youtube_title": youtube_title,
            "platforms": platforms,
            "retention_analysis": retention_analysis,
        }

    def build_llm_feedback_context(
        self,
        locale: str | None = None,
        min_views: int = 30,
        limit: int = 10,
    ) -> dict[str, Any]:
        """Extrai sinais de retenção e comentários reais para calibrar a LLM.

        Ignora curvas de vídeos abaixo de `min_views` para evitar ruído estatístico
        (overfitting em 2-3 views), mas preserva comentários reais imediatamente.
        """
        episodes = self.episode_repository.list_paginated(
            locale=locale,
            status_enumerator=EpisodeStatus.PUBLISHED,
            limit=limit,
            page=1,
        )

        audience_comments: list[str] = []
        seen_comments: set[str] = set()
        winning_hooks: list[dict[str, Any]] = []
        dropoff_warnings: list[dict[str, Any]] = []
        topic_scores: list[tuple[int, str]] = []

        for episode in episodes:
            latest_map = self._latest_snapshots_by_platform(episode.id)
            if not latest_map:
                continue

            total_views = 0
            primary_curve: list[dict[str, Any]] = []
            for platform, snap in latest_map.items():
                total_views += snap.views
                for raw_comment in snap.top_comments_json or []:
                    cleaned = str(raw_comment).strip()
                    if cleaned and cleaned not in seen_comments:
                        seen_comments.add(cleaned)
                        audience_comments.append(cleaned[:180])
                if platform == "youtube" and snap.retention_curve_json:
                    primary_curve = list(snap.retention_curve_json)
                elif not primary_curve and snap.retention_curve_json:
                    primary_curve = list(snap.retention_curve_json)

            if total_views >= min_views and episode.headline_card:
                topic_scores.append((total_views, episode.headline_card))

            if total_views < min_views or not primary_curve:
                continue

            assets = self.turn_asset_repository.list_by_episode(episode.id)
            script_turns = list((episode.script_json or {}).get("turns", []))
            duration_by_idx = {a.turn_index: int(a.duration_ms or 0) for a in assets}
            turns_timeline = [
                {
                    "turn_index": idx,
                    "speaker": str(t.get("speaker", "")),
                    "emotion": str(t.get("emotion", "")),
                    "text": str(t.get("text", "")),
                    "duration_ms": duration_by_idx.get(idx, 0),
                }
                for idx, t in enumerate(script_turns)
            ]

            analysis = analyze_retention_curve(
                retention_curve=primary_curve,
                turns=turns_timeline,
            )
            hook_pct = analysis.get("hook_hold_3s_pct")
            if hook_pct is not None and hook_pct >= 70.0 and turns_timeline:
                first_turn = turns_timeline[0]
                winning_hooks.append(
                    {
                        "hook_hold_3s_pct": hook_pct,
                        "speaker": first_turn["speaker"],
                        "emotion": first_turn["emotion"],
                        "text": first_turn["text"],
                        "headline_card": episode.headline_card,
                    }
                )

            dropoff = analysis.get("biggest_dropoff_turn")
            if dropoff and float(dropoff.get("drop_pct", 0.0)) >= 12.0:
                dropoff_warnings.append(
                    {
                        "turn_index": dropoff["turn_index"],
                        "speaker": dropoff["speaker"],
                        "emotion": dropoff["emotion"],
                        "drop_pct": dropoff["drop_pct"],
                        "duration_s": round(
                            float(dropoff["end_s"]) - float(dropoff["start_s"]),
                            2,
                        ),
                        "text": dropoff["text"],
                    }
                )

        winning_hooks.sort(key=lambda item: item["hook_hold_3s_pct"], reverse=True)
        dropoff_warnings.sort(key=lambda item: item["drop_pct"], reverse=True)
        topic_scores.sort(key=lambda item: item[0], reverse=True)

        return {
            "winning_hooks": winning_hooks[:3],
            "dropoff_warnings": dropoff_warnings[:3],
            "top_performing_topics": [title for _, title in topic_scores[:3]],
            "audience_comments": audience_comments[:10],
        }

    def _persist_single_import(self, payload: PostAnalyticsImportSchema) -> dict[str, Any]:
        """Grava snapshot sem commit e vincula `external_video_id` em `episode_publication`."""
        episode = self.episode_repository.get_by_key(payload.episode_key)
        if episode is None:
            raise EpisodeNotFound(
                description=f"Episode '{payload.episode_key}' was not found.",
                translation=f"O episódio '{payload.episode_key}' não foi encontrado.",
            )

        turn_assets = self.turn_asset_repository.list_by_episode(episode.id)
        total_duration_ms = sum(int(asset.duration_ms or 0) for asset in turn_assets)
        avg_watch_ms = round(payload.avg_watch_seconds * 1000)
        effective_avg_pct = (
            Decimal(str(round(min(200.0, payload.avg_view_pct), 2)))
            if payload.avg_view_pct is not None
            else compute_effective_avg_view_pct(
                reported_pct=0.0,
                avg_watch_ms=avg_watch_ms,
                total_duration_ms=total_duration_ms,
            )
        )
        cleaned_comments = [
            comment.strip()[:180] for comment in payload.top_comments if comment.strip()
        ]
        ext_id = payload.external_video_id.strip()

        saved = self.metrics_repository.create_platform_snapshot(
            episode_id=episode.id,
            platform=payload.platform,
            external_video_id=ext_id,
            views=payload.views,
            reach=payload.reach,
            likes=payload.likes,
            comments=payload.comments,
            shares=payload.shares,
            saves=payload.saves,
            avg_watch_ms=avg_watch_ms,
            avg_view_pct=effective_avg_pct,
            subs_gained=payload.subs_gained,
            retention_curve=payload.retention_curve,
            top_comments=cleaned_comments,
        )

        # Vincula o ID externo real para que próximos uploads do CSV deem match exato (100%).
        if ext_id and ext_id != "manual" and not ext_id.startswith("csv_"):
            existing_pub = self.publication_repository.get_by_episode_and_platform(
                episode.id,
                payload.platform,
            )
            if (
                existing_pub is None
                or existing_pub.status != EpisodePublication.STATUS_PUBLISHED
                or not existing_pub.external_video_id
            ):
                pub = existing_pub or self.publication_repository.get_or_create(
                    episode.id,
                    payload.platform,
                )
                self.publication_repository.mark_published(
                    pub,
                    external_video_id=ext_id,
                    external_url=(payload.external_url or pub.external_url or "").strip(),
                )

        serialized = self._serialize_platform_snapshot(saved)
        serialized["snapshot_key"] = saved.snapshot_key
        serialized["episode_key"] = episode.episode_key
        serialized["locale"] = episode.locale
        return serialized

    def import_platform_snapshot(self, payload: PostAnalyticsImportSchema) -> dict[str, Any]:
        """Persiste snapshot importado manualmente ou via CSV (ex.: TikTok Studio)."""
        serialized = self._persist_single_import(payload)
        self.session.commit()
        return serialized

    def import_platform_snapshots_batch(
        self,
        payload: PostAnalyticsBatchImportSchema,
    ) -> dict[str, Any]:
        """Importa múltiplos snapshots de CSV em uma única transação atômica."""
        saved = [self._persist_single_import(item) for item in payload.items]
        self.session.commit()
        return {"imported_count": len(saved), "snapshots": saved}

    def preview_platform_csv(
        self,
        raw_csv: str,
        filename: str,
        platform: str = "tiktok",
    ) -> dict[str, Any]:
        """Faz parse por vídeo de CSV do TikTok Studio e sugere associação aos episódios."""
        normalized_platform = platform.strip().lower()
        if normalized_platform not in VALID_PLATFORMS:
            raise InvalidRequestSchema(
                description=f"Invalid platform: '{platform}'.",
                translation=f"Plataforma inválida: '{platform}'.",
            )

        parsed = parse_tiktok_studio_csv(raw_csv)
        if not parsed.rows:
            return {
                "filename": filename,
                "platform": normalized_platform,
                "is_channel_overview": parsed.is_channel_overview,
                "warning": parsed.warning,
                "total_rows": 0,
                "matched_rows": 0,
                "unmatched_rows": 0,
                "rows": [],
            }

        episodes = self.episode_repository.list_paginated(
            locale=None,
            status_enumerator=EpisodeStatus.PUBLISHED,
            limit=100,
            page=1,
        )
        if not episodes:
            episodes = self.episode_repository.list_paginated(
                locale=None,
                status_enumerator=None,
                limit=100,
                page=1,
            )

        candidates: list[EpisodeMatchCandidate] = []
        episode_key_by_id: dict[int, str] = {}
        known_by_ext_id: dict[str, str] = {}
        for episode in episodes:
            episode_key_by_id[episode.id] = episode.episode_key
            script_json = episode.script_json or {}
            turns_text = " ".join(
                str(turn.get("text", "")) for turn in (script_json.get("turns") or [])
            )
            candidates.append(
                EpisodeMatchCandidate(
                    episode_key=episode.episode_key,
                    locale=episode.locale,
                    headline_card=episode.headline_card or "",
                    youtube_title=str(script_json.get("youtube_title") or ""),
                    engagement_cta=str(script_json.get("engagement_cta") or ""),
                    topic_title=episode.topic.title if episode.topic else "",
                    script_text=turns_text,
                )
            )
            for pub in episode.publications:
                if pub.platform == normalized_platform and pub.external_video_id:
                    known_by_ext_id[pub.external_video_id.strip()] = episode.episode_key

        recent_snaps = self.metrics_repository.list_recent_platform_snapshots(
            platform=normalized_platform,
            limit=200,
        )
        for snap in recent_snaps:
            ext_id = (snap.external_video_id or "").strip()
            ep_key = episode_key_by_id.get(snap.episode_id)
            if (
                ext_id
                and ext_id != "manual"
                and not ext_id.startswith("csv_")
                and ep_key
                and ext_id not in known_by_ext_id
            ):
                known_by_ext_id[ext_id] = ep_key

        preview_rows: list[dict[str, Any]] = []
        matched_count = 0
        for row in parsed.rows:
            match = match_csv_row_to_episodes(row, candidates, known_by_ext_id)
            if match.episode_key is not None:
                matched_count += 1
            preview_rows.append(
                {
                    "row_index": row.row_index,
                    "video_title": row.video_title,
                    "video_link": row.video_link,
                    "external_video_id": row.external_video_id,
                    "post_time": row.post_time,
                    "views": row.views,
                    "reach": row.reach,
                    "likes": row.likes,
                    "comments": row.comments,
                    "shares": row.shares,
                    "saves": row.saves,
                    "avg_watch_seconds": row.avg_watch_seconds,
                    "avg_view_pct": row.avg_view_pct,
                    "matched_episode_key": match.episode_key,
                    "matched_episode_headline": match.episode_headline,
                    "matched_episode_locale": match.episode_locale,
                    "match_reason": match.reason,
                    "match_confidence": match.confidence,
                }
            )

        return {
            "filename": filename,
            "platform": normalized_platform,
            "is_channel_overview": False,
            "warning": parsed.warning,
            "total_rows": len(preview_rows),
            "matched_rows": matched_count,
            "unmatched_rows": len(preview_rows) - matched_count,
            "rows": preview_rows,
        }