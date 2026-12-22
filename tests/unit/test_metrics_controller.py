"""Testes do `MetricsController` (persistência de snapshots e tolerância a falhas)."""

from datetime import UTC, datetime
from hashlib import sha256
from uuid import uuid4

from src.controllers.metrics_controller import MetricsController
from src.database import Context, SessionLocal, request_context_var
from src.errors import ProviderCallError
from src.models.episode_status import EpisodeStatus
from src.models.topic_status import TopicStatus
from src.repositories.episode_repository import EpisodeRepository
from src.repositories.metrics_repository import MetricsRepository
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
