"""Testes do `RetentionAnalyzer` e `AnalyticsController` (retenção por turno e rotas)."""

from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256
from uuid import uuid4

import pytest

from src.app import app
from src.controllers.metrics_controller import compute_effective_avg_view_pct
from src.controllers.retention_analyzer import AnalyticsController, analyze_retention_curve
from src.database import Context, SessionLocal, request_context_var
from src.errors import EpisodeNotFound, InvalidRequestSchema
from src.models.episode_status import EpisodeStatus
from src.models.topic_status import TopicStatus
from src.repositories.episode_repository import EpisodeRepository
from src.repositories.metrics_repository import MetricsRepository
from src.repositories.topic_repository import TopicRepository
from src.repositories.turn_asset_repository import TurnAssetRepository


def test_analyze_retention_curve_identifies_hook_and_biggest_dropoff() -> None:
    """Identifica retenção nos primeiros 3s e o turno com maior queda (>= 15%)."""
    turns = [
        {
            "turn_index": 0,
            "speaker": "carlao",
            "emotion": "shocked",
            "text": "Hook",
            "duration_ms": 4000,
        },
        {
            "turn_index": 1,
            "speaker": "enzo",
            "emotion": "smug",
            "text": "Contexto",
            "duration_ms": 6000,
        },
        {
            "turn_index": 2,
            "speaker": "carlao",
            "emotion": "bored",
            "text": "Bloco lento",
            "duration_ms": 5000,
        },
        {
            "turn_index": 3,
            "speaker": "enzo",
            "emotion": "excited",
            "text": "Fechamento",
            "duration_ms": 5000,
        },
    ]
    curve = [
        {"ratio": 0.0, "watch_ratio": 1.0, "relative": 0.55},
        {"ratio": 0.15, "watch_ratio": 0.85, "relative": 0.60},
        {"ratio": 0.20, "watch_ratio": 0.82, "relative": 0.58},
        {"ratio": 0.25, "watch_ratio": 0.80, "relative": 0.57},
        {"ratio": 0.50, "watch_ratio": 0.76, "relative": 0.55},
        {"ratio": 0.75, "watch_ratio": 0.46, "relative": 0.30},
        {"ratio": 0.98, "watch_ratio": 0.42, "relative": 0.40},
        {"ratio": 1.0, "watch_ratio": 0.40, "relative": 0.42},
    ]

    result = analyze_retention_curve(retention_curve=curve, turns=turns)

    assert result["has_curve"] is True
    assert result["total_duration_ms"] == 20000
    assert result["hook_hold_3s_pct"] is not None
    assert result["hook_hold_3s_pct"] >= 65.0
    assert result["biggest_dropoff_turn"] is not None
    assert result["biggest_dropoff_turn"]["turn_index"] == 2
    assert result["biggest_dropoff_turn"]["drop_pct"] >= 15.0
    assert result["diagnosis"] == "sharp_turn_dropoff"
    assert len(result["turn_retention"]) == 4


def test_analyze_retention_curve_empty_returns_pending_data() -> None:
    """Sem pontos na curva, retorna diagnóstico `pending_data` e lista vazia."""
    turns = [
        {
            "turn_index": 0,
            "speaker": "carlao",
            "emotion": "neutral",
            "text": "Oi",
            "duration_ms": 3000,
        },
    ]

    result = analyze_retention_curve(retention_curve=[], turns=turns)

    assert result["has_curve"] is False
    assert result["diagnosis"] == "pending_data"
    assert result["biggest_dropoff_turn"] is None
    assert result["turn_retention"] == []
    assert result["total_duration_ms"] == 3000


def test_analyze_retention_curve_flags_weak_hook() -> None:
    """Queda abaixo de 65% até os 3s classifica o episódio como `hook_weak`."""
    turns = [
        {
            "turn_index": 0,
            "speaker": "carlao",
            "emotion": "neutral",
            "text": "Oi",
            "duration_ms": 5000,
        },
        {
            "turn_index": 1,
            "speaker": "enzo",
            "emotion": "smug",
            "text": "Tchau",
            "duration_ms": 5000,
        },
    ]
    curve = [
        {"ratio": 0.0, "watch_ratio": 1.0, "relative": 0.5},
        {"ratio": 0.30, "watch_ratio": 0.50, "relative": 0.25},
        {"ratio": 0.50, "watch_ratio": 0.45, "relative": 0.30},
        {"ratio": 0.98, "watch_ratio": 0.40, "relative": 0.35},
    ]

    result = analyze_retention_curve(retention_curve=curve, turns=turns)

    assert result["has_curve"] is True
    assert result["hook_hold_3s_pct"] == 50.0
    assert result["diagnosis"] == "hook_weak"


def test_analytics_controller_episode_and_overview() -> None:
    """Consolida snapshots multi-plataforma, retenção por turno e audiência."""
    suffix = uuid4().hex[:8]
    database_session = SessionLocal()
    context = Context(request_id="test-analytics-ctrl", db_session=database_session)
    reset_token = request_context_var.set(context)
    try:
        topic = TopicRepository(context).create(
            topic_data={
                "title": f"Pauta analytics {suffix}",
                "summary": "Teste de consolidacao de analytics e retencao.",
                "source_urls": [f"https://exemplo.com/analytics-{suffix}"],
                "verified_facts": ["Fato verificado."],
                "published_at": datetime.now(UTC),
                "max_age_hours": 36,
                "brand_safety_score": 0.95,
                "friction_score": 0.9,
                "global_appeal": True,
                "dedup_fingerprint": sha256(suffix.encode()).hexdigest(),
            },
            status_enumerator=TopicStatus.QUALIFIED,
        )
        episode_repo = EpisodeRepository(context)
        episode = episode_repo.create(topic.id, "pt-BR", "pytest")
        episode.headline_card = f"Headline {suffix}"
        turns = [
            {"speaker": "intelectual", "emotion": "falando", "text": "Fala inicial"},
            {"speaker": "ira", "emotion": "indignado", "text": "Resposta rapida"},
            {"speaker": "intelectual", "emotion": "indignado", "text": "Fechamento forte"},
        ]
        yt_title = f"Titulo YT {suffix}"
        episode.script_json = {"youtube_title": yt_title, "turns": turns}
        episode_repo.update_status(episode, EpisodeStatus.PUBLISHED, "Test setup", "pytest")

        turn_repo = TurnAssetRepository(context)
        for idx, turn in enumerate(turns):
            asset = turn_repo.sync_turn_metadata(
                episode_id=episode.id,
                turn_index=idx,
                speaker=turn["speaker"],
                emotion=turn["emotion"],
                text=turn["text"],
            )
            turn_repo.save_audio_and_alignment(
                asset=asset,
                audio_path=f"/tmp/test_{suffix}_{idx}.wav",
                duration_ms=4000,
                alignment_json={"words": []},
            )

        metrics_repo = MetricsRepository(context)
        metrics_repo.create_platform_snapshot(
            episode_id=episode.id,
            platform="youtube",
            external_video_id=f"yt-{suffix}",
            views=1200,
            likes=80,
            comments=12,
            shares=5,
            avg_watch_ms=7500,
            avg_view_pct=Decimal("62.50"),
            subs_gained=4,
            retention_curve=[
                {"ratio": 0.0, "watch_ratio": 1.0, "relative": 0.55},
                {"ratio": 0.25, "watch_ratio": 0.80, "relative": 0.60},
                {"ratio": 0.50, "watch_ratio": 0.68, "relative": 0.58},
                {"ratio": 0.75, "watch_ratio": 0.60, "relative": 0.56},
                {"ratio": 0.98, "watch_ratio": 0.55, "relative": 0.54},
            ],
            traffic_sources={"SHORTS": 1000, "YT_SEARCH": 200},
            top_comments=["Otimo video!"],
        )
        metrics_repo.create_platform_snapshot(
            episode_id=episode.id,
            platform="instagram",
            external_video_id=f"ig-{suffix}",
            views=800,
            reach=750,
            likes=65,
            comments=9,
            shares=14,
            saves=22,
            avg_view_pct=Decimal("58.00"),
        )
        metrics_repo.create_audience_snapshot(
            locale="pt-BR",
            platform="youtube",
            followers_count=150,
            country_breakdown={"BR": 0.92, "PT": 0.08},
            age_gender_breakdown={"25-34_M": 0.55},
        )
        database_session.flush()

        controller = AnalyticsController()
        ep_analytics = controller.get_episode_analytics(episode.episode_key)

        assert ep_analytics["youtube_title"] == yt_title
        assert set(ep_analytics["platforms"].keys()) == {"youtube", "instagram"}
        retention = ep_analytics["retention_analysis"]
        assert retention["has_curve"] is True
        assert retention["source_platform"] == "youtube"
        assert retention["total_duration_ms"] == 12000
        assert len(retention["turn_retention"]) == 3

        overview = controller.get_overview(locale="pt-BR", limit=5)
        assert overview["locale_filter"] == "pt-BR"
        assert "pt-BR" in overview["by_locale_platform"]
        assert "youtube" in overview["by_locale_platform"]["pt-BR"]
        assert "instagram" in overview["by_locale_platform"]["pt-BR"]
        assert any(
            item["locale"] == "pt-BR" and item["platform"] == "youtube"
            for item in overview["audience"]
        )
        assert any(
            ep["episode_key"] == episode.episode_key and ep["total_views"] == 2000
            for ep in overview["top_episodes"]
        )
    finally:
        database_session.rollback()
        request_context_var.reset(reset_token)
        database_session.close()


def test_analytics_controller_raises_on_invalid_locale_and_missing_episode() -> None:
    """Valida erros explícitos para idioma inválido e episódio inexistente."""
    database_session = SessionLocal()
    context = Context(request_id="test-analytics-errors", db_session=database_session)
    reset_token = request_context_var.set(context)
    try:
        controller = AnalyticsController()
        with pytest.raises(InvalidRequestSchema):
            controller.get_overview(locale="es-ES")
        with pytest.raises(EpisodeNotFound):
            controller.get_episode_analytics(str(uuid4()))
    finally:
        request_context_var.reset(reset_token)
        database_session.close()


def test_analytics_routes_registered_on_app() -> None:
    """Garante que as rotas HTTP de analytics estão registradas no FastAPI."""
    paths = {route.path for route in app.routes}
    assert "/analytics/overview" in paths
    assert "/analytics/episode/{episode_key}" in paths
    assert "/analytics/import" in paths
    assert "/analytics/import/csv/preview" in paths
    assert "/analytics/import/batch" in paths


def test_compute_effective_avg_view_pct_falls_back_to_duration() -> None:
    """Usa o valor da API quando > 0 ou calcula `avg_watch_ms / total_duration_ms`."""
    assert compute_effective_avg_view_pct(68.4, 15000, 30000) == Decimal("68.4")
    assert compute_effective_avg_view_pct(0.0, 15000, 30000) == Decimal("50.0")
    assert compute_effective_avg_view_pct(0.0, 60000, 20000) == Decimal("200.0")
    assert compute_effective_avg_view_pct(0.0, 0, 30000) == Decimal("0.00")


def test_post_analytics_import_schema_validates_payload() -> None:
    """Valida contrato Pydantic de importação manual/CSV (TikTok)."""
    from pydantic import ValidationError

    from src.schemas.analytics_schema import PostAnalyticsImportSchema

    valid = PostAnalyticsImportSchema(
        episode_key=str(uuid4()),
        platform="tiktok",
        views=420,
        likes=38,
        shares=5,
        saves=9,
        avg_watch_seconds=14.5,
        top_comments=["Parte 2!"],
    )
    assert valid.platform == "tiktok"
    assert valid.avg_view_pct is None

    with pytest.raises(ValidationError):
        PostAnalyticsImportSchema(
            episode_key="not-a-uuid",
            platform="tiktok",
            views=10,
        )


def test_build_llm_feedback_context_extracts_hooks_dropoffs_and_comments() -> None:
    """Extrai hooks vencedores, quedas e comentários respeitando o corte `min_views`."""
    suffix = uuid4().hex[:8]
    database_session = SessionLocal()
    context = Context(request_id="test-llm-feedback", db_session=database_session)
    reset_token = request_context_var.set(context)
    try:
        topic = TopicRepository(context).create(
            topic_data={
                "title": f"Pauta feedback {suffix}",
                "summary": "Teste de extracao de feedback para calibrar LLM.",
                "source_urls": [f"https://exemplo.com/feedback-{suffix}"],
                "verified_facts": ["Fato verificado."],
                "published_at": datetime.now(UTC),
                "max_age_hours": 36,
                "brand_safety_score": 0.95,
                "friction_score": 0.9,
                "global_appeal": True,
                "dedup_fingerprint": sha256(suffix.encode()).hexdigest(),
            },
            status_enumerator=TopicStatus.QUALIFIED,
        )
        episode_repo = EpisodeRepository(context)
        episode = episode_repo.create(topic.id, "pt-BR", "pytest")
        headline = f"Cafe Taxado {suffix}"
        episode.headline_card = headline
        turns = [
            {"speaker": "ira", "emotion": "indignado", "text": "Taxa de vinte reais no cafe!"},
            {"speaker": "intelectual", "emotion": "falando", "text": "Margem operacional."},
            {"speaker": "ira", "emotion": "indignado", "text": "Absurdo total."},
        ]
        episode.script_json = {"turns": turns}
        episode_repo.update_status(episode, EpisodeStatus.PUBLISHED, "Test setup", "pytest")

        turn_repo = TurnAssetRepository(context)
        for idx, turn in enumerate(turns):
            asset = turn_repo.sync_turn_metadata(
                episode_id=episode.id,
                turn_index=idx,
                speaker=turn["speaker"],
                emotion=turn["emotion"],
                text=turn["text"],
            )
            turn_repo.save_audio_and_alignment(
                asset=asset,
                audio_path=f"/tmp/fb_{suffix}_{idx}.wav",
                duration_ms=5000,
                alignment_json={"words": []},
            )

        MetricsRepository(context).create_platform_snapshot(
            episode_id=episode.id,
            platform="youtube",
            external_video_id=f"yt-fb-{suffix}",
            views=100000,
            avg_view_pct=Decimal("64.00"),
            retention_curve=[
                {"ratio": 0.0, "watch_ratio": 1.0, "relative": 0.55},
                {"ratio": 0.20, "watch_ratio": 0.84, "relative": 0.62},
                {"ratio": 0.33, "watch_ratio": 0.80, "relative": 0.60},
                {"ratio": 0.66, "watch_ratio": 0.55, "relative": 0.30},
                {"ratio": 0.98, "watch_ratio": 0.50, "relative": 0.42},
            ],
            top_comments=["Quero parte 2!"],
        )
        database_session.flush()

        controller = AnalyticsController()
        feedback = controller.build_llm_feedback_context(
            locale="pt-BR",
            min_views=30,
            limit=5,
        )
        assert any(h["headline_card"] == headline for h in feedback["winning_hooks"])
        assert any(
            d["turn_index"] == 1 and d["drop_pct"] >= 12.0
            for d in feedback["dropoff_warnings"]
        )
        assert headline in feedback["top_performing_topics"]
        assert "Quero parte 2!" in feedback["audience_comments"]

        strict_feedback = controller.build_llm_feedback_context(
            locale="pt-BR",
            min_views=150000,
            limit=5,
        )
        assert not any(h["headline_card"] == headline for h in strict_feedback["winning_hooks"])
        assert not any(
            d["text"] == "Margem operacional."
            for d in strict_feedback["dropoff_warnings"]
        )
        assert "Quero parte 2!" in strict_feedback["audience_comments"]
    finally:
        database_session.rollback()
        request_context_var.reset(reset_token)
        database_session.close()


def test_csv_preview_batch_import_links_external_id_for_exact_rematch() -> None:
    """Preview casa por texto/CTA, batch vincula `episode_publication`, e 2º preview dá 100%."""
    from fastapi.testclient import TestClient

    from src.config import get_settings
    from src.constants import INTERNAL_TOKEN_HEADER

    suffix = uuid4().hex[:8]
    unique_phrase = f"aluguel na geladeira {suffix}"
    database_session = SessionLocal()
    context = Context(request_id="test-csv-roundtrip", db_session=database_session)
    reset_token = request_context_var.set(context)
    try:
        topic = TopicRepository(context).create(
            topic_data={
                "title": f"Economia {unique_phrase}",
                "summary": "Teste completo de importacao CSV plug-and-play.",
                "source_urls": [f"https://exemplo.com/csv-{suffix}"],
                "verified_facts": ["Fato verificado."],
                "published_at": datetime.now(UTC),
                "max_age_hours": 36,
                "brand_safety_score": 0.95,
                "friction_score": 0.9,
                "global_appeal": True,
                "dedup_fingerprint": sha256(suffix.encode()).hexdigest(),
            },
            status_enumerator=TopicStatus.QUALIFIED,
        )
        ep_repo = EpisodeRepository(context)
        episode = ep_repo.create(topic.id, "pt-BR", "pytest")
        episode.headline_card = f"Aluguel {suffix}"
        episode.script_json = {
            "engagement_cta": f"Quem mais alocou {unique_phrase}?",
            "turns": [],
        }
        ep_repo.update_status(episode, EpisodeStatus.PUBLISHED, "Test setup", "pytest")
        database_session.commit()

        api_client = TestClient(app)
        headers = {INTERNAL_TOKEN_HEADER: get_settings().internal_token}
        ext_id = f"772408098{int(suffix[:4], 16) % 9000 + 1000}"
        csv_body = (
            '\ufeff"Time","Video title","Video link","Post time",'
            '"Total likes","Total comments","Total shares","Total views"\n'
            f'"29 December","#financetok #brasil Quem mais alocou {unique_phrase}? '
            f'Comenta abaixo","https://www.tiktok.com/@mesadocaos3d/video/{ext_id}",'
            '"27 December","3","1","2","155"\n'
        ).encode()

        # 1º preview: match automático por texto/CTA.
        preview_1 = api_client.post(
            "/analytics/import/csv/preview",
            files={"file": ("Content.csv", csv_body, "text/csv")},
            data={"platform": "tiktok"},
            headers=headers,
        )
        assert preview_1.status_code == 200
        row_1 = preview_1.json()["rows"][0]
        assert row_1["external_video_id"] == ext_id
        assert row_1["matched_episode_key"] == episode.episode_key
        assert row_1["match_reason"] == "text_match"

        # Batch import: persiste snapshot e vincula `external_video_id` na publicação.
        batch = api_client.post(
            "/analytics/import/batch",
            json={
                "items": [
                    {
                        "episode_key": episode.episode_key,
                        "platform": "tiktok",
                        "external_video_id": ext_id,
                        "external_url": row_1["video_link"],
                        "views": 155,
                        "likes": 3,
                        "comments": 1,
                        "shares": 2,
                        "saves": 0,
                        "avg_watch_seconds": 0.0,
                    }
                ]
            },
            headers=headers,
        )
        assert batch.status_code == 201
        assert batch.json()["imported_count"] == 1

        # 2º preview (mesmo com legenda alterada): match exato 100% por `external_id`.
        csv_changed_caption = (
            '"Video title","Video link","Total views"\n'
            f'"Nova legenda completamente diferente","https://www.tiktok.com/@mesadocaos3d/video/{ext_id}","299"\n'
        ).encode()
        preview_2 = api_client.post(
            "/analytics/import/csv/preview",
            files={"file": ("Content.csv", csv_changed_caption, "text/csv")},
            data={"platform": "tiktok"},
            headers=headers,
        )
        assert preview_2.status_code == 200
        row_2 = preview_2.json()["rows"][0]
        assert row_2["matched_episode_key"] == episode.episode_key
        assert row_2["match_reason"] == "external_id"
        assert row_2["match_confidence"] == 1.0
    finally:
        request_context_var.reset(reset_token)
        database_session.close()
