"""Testes do `MetricsController` (persistência de snapshots e tolerância a falhas)."""

from datetime import UTC, datetime
from hashlib import sha256
from uuid import uuid4

from src.controllers.metrics_controller import MetricsController
from src.database import Context, SessionLocal, request_context_var
from src.errors import ProviderCallError
from src.models.episode_status import EpisodeStatus
from src.models.topic_status import TopicStatus
from src.ports.metrics_port import ChannelAudienceData, VideoAnalyticsSnapshot
from src.repositories.episode_repository import EpisodeRepository
from src.repositories.metrics_repository import MetricsRepository
from src.repositories.publication_repository import PublicationRepository
from src.repositories.topic_repository import TopicRepository


class _HealthyMetricsReader:
    """Stub saudável devolvendo estatísticas e comentários reais simulados."""

    def fetch_video_statistics(self, video_id: str) -> dict[str, int]:
        """Retorna métricas sintéticas determinísticas."""
        del video_id
        return {"views": 1500, "likes": 120, "comment_count": 18}

    def fetch_top_comments(self, video_id: str, max_results: int = 10) -> list[str]:
        """Retorna comentários simulados da audiência."""
        del video_id, max_results
        return ["O Carlão sou eu!", "Enzo pagando 30 reais no café"]


class _FailingMetricsReader:
    """Stub que falha com `ProviderCallError` para validar resiliência do lote."""

    def fetch_video_statistics(self, video_id: str) -> dict[str, int]:
        """Simula indisponibilidade da API de métricas."""
        del video_id
        raise ProviderCallError("youtube_v3:br", "HTTP 503", 503)

    def fetch_top_comments(self, video_id: str, max_results: int = 10) -> list[str]:
        """Nunca deveria ser chamado após falha nas estatísticas."""
        del video_id, max_results
        return []


def _seed_published_episode(context: Context, youtube_video_id: str) -> str:
    """Cria `Topic` e `Episode` em `PUBLISHED` com `youtube_video_id` preenchido."""
    suffix = uuid4().hex[:8]
    topic = TopicRepository(context).create(
        topic_data={
            "title": f"Pauta metrics {suffix}",
            "summary": "Teste de captura de metricas e comentarios reais.",
            "source_urls": [f"https://exemplo.com/metrics-{suffix}"],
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
    episode.youtube_video_id = youtube_video_id
    episode_repo.update_status(episode, EpisodeStatus.PUBLISHED, "Test setup", "pytest")
    context.db_session.commit()
    return episode.episode_key


def test_metrics_controller_persists_snapshot_and_collects_comments() -> None:
    """Persiste `metrics_snapshot` e retorna comentários anônimos da audiência."""
    video_id = f"yt-{uuid4().hex[:8]}"
    database_session = SessionLocal()
    context = Context(request_id="test-metrics-ok", db_session=database_session)
    reset_token = request_context_var.set(context)
    try:
        _seed_published_episode(context, video_id)
        controller = MetricsController(readers_by_locale={"pt-BR": _HealthyMetricsReader()})

        result = controller.capture_published_metrics(limit=10)

        assert result["snapshots_created"] >= 1
        assert "O Carlão sou eu!" in result["audience_comments"]
        assert "Enzo pagando 30 reais no café" in result["audience_comments"]
        recent = MetricsRepository(context).list_recent(limit=10)
        assert any(snap.youtube_video_id == video_id and snap.views == 1500 for snap in recent)
    finally:
        request_context_var.reset(reset_token)
        database_session.close()


def test_metrics_controller_skips_provider_errors_gracefully() -> None:
    """Falha externa em um vídeo é logada sem abortar o job semanal de métricas."""
    video_id = f"yt-{uuid4().hex[:8]}"
    database_session = SessionLocal()
    context = Context(request_id="test-metrics-err", db_session=database_session)
    reset_token = request_context_var.set(context)
    try:
        _seed_published_episode(context, video_id)
        controller = MetricsController(readers_by_locale={"pt-BR": _FailingMetricsReader()})

        result = controller.capture_published_metrics(limit=10)

        assert isinstance(result["snapshots_created"], int)
        assert result["snapshots"] == []
        assert result["audience_comments"] == []
    finally:
        request_context_var.reset(reset_token)
        database_session.close()


def test_metrics_controller_captures_multi_platform_and_audience() -> None:
    """Coleta snapshots detalhados de YouTube + Instagram e demografia por canal."""

    class _FakePlatformReader:
        def __init__(self, platform: str) -> None:
            self.platform = platform
            self.provider_name = f"fake_{platform}"

        def fetch_video_analytics(
            self,
            external_video_id: str,
            max_comments: int = 10,
        ) -> VideoAnalyticsSnapshot:
            del max_comments
            if self.platform == "youtube":
                return VideoAnalyticsSnapshot(
                    platform="youtube",
                    external_video_id=external_video_id,
                    views=2100,
                    likes=160,
                    comments=21,
                    shares=15,
                    avg_watch_ms=32000,
                    avg_view_pct=65.5,
                    subs_gained=9,
                    retention_curve=[{"ratio": 0.05, "watch_ratio": 0.91, "relative": 1.1}],
                    traffic_sources={"SHORTS": 1900},
                    top_comments=["Gancho inicial absurdo!"],
                )
            return VideoAnalyticsSnapshot(
                platform="instagram",
                external_video_id=external_video_id,
                views=3400,
                reach=2800,
                likes=220,
                comments=17,
                shares=29,
                saves=44,
                avg_watch_ms=19500,
                top_comments=["Mandei pro grupo!"],
            )

        def fetch_channel_audience(self) -> ChannelAudienceData:
            return ChannelAudienceData(
                platform=self.platform,  # type: ignore[arg-type]
                followers_count=500 if self.platform == "youtube" else 350,
                country_breakdown={"BR": 90.0, "PT": 10.0},
                age_gender_breakdown={"age25-34_male": 45.0},
            )

    video_id = f"yt-{uuid4().hex[:8]}"
    ig_id = f"ig-{uuid4().hex[:8]}"
    database_session = SessionLocal()
    context = Context(request_id="test-metrics-multi", db_session=database_session)
    reset_token = request_context_var.set(context)
    try:
        episode_key = _seed_published_episode(context, video_id)
        episode = EpisodeRepository(context).get_by_key(episode_key)
        assert episode is not None

        pub_repo = PublicationRepository(context)
        yt_pub = pub_repo.get_or_create(episode.id, "youtube")
        pub_repo.mark_published(yt_pub, video_id, f"https://www.youtube.com/shorts/{video_id}")
        ig_pub = pub_repo.get_or_create(episode.id, "instagram")
        pub_repo.mark_published(ig_pub, ig_id, f"https://www.instagram.com/reel/{ig_id}/")
        database_session.commit()

        controller = MetricsController(
            platform_readers_by_locale={
                "pt-BR": {
                    "youtube": _FakePlatformReader("youtube"),
                    "instagram": _FakePlatformReader("instagram"),
                }
            }
        )
        result = controller.capture_multi_platform_metrics(limit=10)

        assert result["video_snapshots_created"] >= 2
        assert result["audience_snapshots_created"] == 2
        assert "Gancho inicial absurdo!" in result["audience_comments"]
        assert "Mandei pro grupo!" in result["audience_comments"]

        metrics_repo = MetricsRepository(context)
        ep_snaps = {
            snap.platform: snap
            for snap in metrics_repo.list_recent_platform_snapshots(episode_id=episode.id)
        }
        assert ep_snaps["youtube"].retention_curve_json == [
            {"ratio": 0.05, "watch_ratio": 0.91, "relative": 1.1}
        ]
        assert ep_snaps["instagram"].saves == 44
        assert ep_snaps["instagram"].avg_watch_ms == 19500

        aud_platforms = {
            snap.platform
            for snap in metrics_repo.list_recent_audience_snapshots(locale="pt-BR", limit=10)
        }
        assert {"youtube", "instagram"}.issubset(aud_platforms)
    finally:
        request_context_var.reset(reset_token)
        database_session.close()
