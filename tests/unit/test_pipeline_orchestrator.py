"""Testes de orquestração, retry/FAILED, cadência diária e retenção do pipeline."""

from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from typing import Any
from uuid import uuid4

from sqlalchemy import update

from src.controllers.pipeline_orchestrator import PipelineOrchestrator
from src.database import Context, SessionLocal, request_context_var
from src.models.episode import Episode
from src.models.episode_status import EpisodeStatus
from src.models.topic_status import TopicStatus
from src.repositories.episode_repository import EpisodeRepository
from src.repositories.topic_repository import TopicRepository


class _StubCurator:
    """Dublê de `CuratorController` contabilizando acionamentos de curadoria."""

    def __init__(self) -> None:
        self.calls = 0

    def collect_from_feeds(self, feeds: list[tuple[str, str]]) -> list[Any]:
        """Registra chamada sem realizar acesso HTTP."""
        del feeds
        self.calls += 1
        return []

    def curate_and_spawn_episodes(self, candidates: list[Any]) -> dict[str, Any]:
        """Retorna pauta fictícia para o teste."""
        del candidates
        return {"topic": {"topic_key": "stub-topic"}, "episodes": []}


class _StubWritersRoom:
    """Dublê mínimo de `WritersRoomController`."""

    def generate_for_episode(self, episode_key: str) -> dict[str, Any]:
        """Retorna confirmação sintética de roteiro gerado."""
        return {"episode_key": episode_key}


class _FailingAudioPipeline:
    """Dublê de `AudioPipelineController` que sempre falha para testar `attempts`."""

    def __init__(self) -> None:
        self.calls = 0

    def synthesize_episode(self, episode_key: str) -> dict[str, Any]:
        """Incrementa contador e simula falha de provedor externo."""
        del episode_key
        self.calls += 1
        raise RuntimeError("TTS upstream unavailable")


class _StubRenderController:
    """Dublê mínimo de `RenderController`."""

    def render_episode(self, episode_key: str, submit_for_approval: bool = True) -> dict[str, Any]:
        """Retorna confirmação sintética de render."""
        return {"episode_key": episode_key, "submit_for_approval": submit_for_approval}


class _StubPublishController:
    """Dublê mínimo de `PublishController` sem provedores externos."""

    def __init__(self) -> None:
        self.publishers_by_locale: dict[str, list[Any]] = {"pt-BR": [], "en-US": []}

    def publish_episode(self, episode_key: str) -> dict[str, Any]:
        """Retorna publicação sintética vazia."""
        return {"episode_key": episode_key, "publications": []}


def _seed_episode(
    context: Context,
    status: str,
    max_attempts: int = 3,
    created_at_override: datetime | None = None,
) -> Episode:
    """Cria `Topic` e `Episode` isolados para exercitar o `PipelineOrchestrator`."""
    suffix = uuid4().hex[:8]
    topic = TopicRepository(context).create(
        topic_data={
            "title": f"Pauta worker {suffix}",
            "summary": "Teste de orquestracao autonoma e limpeza de disco.",
            "source_urls": [f"https://exemplo.com/worker-{suffix}"],
            "verified_facts": ["Fato verificado para teste."],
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
    episode.max_attempts = max_attempts
    episode_repo.update_status(episode, status, "Test setup", "pytest")
    context.db_session.commit()

    if created_at_override is not None:
        context.db_session.execute(
            update(Episode)
            .where(Episode.id == episode.id)
            .values(created_at=created_at_override)
        )
        context.db_session.commit()
        context.db_session.refresh(episode)
    return episode


def _build_orchestrator(
    storage_root: Path,
    curator: _StubCurator | None = None,
    audio_pipeline: _FailingAudioPipeline | None = None,
) -> PipelineOrchestrator:
    """Monta `PipelineOrchestrator` com dublês leves em memória."""
    return PipelineOrchestrator(
        curator=curator or _StubCurator(),  # type: ignore[arg-type]
        writers_room=_StubWritersRoom(),  # type: ignore[arg-type]
        audio_pipeline=audio_pipeline or _FailingAudioPipeline(),  # type: ignore[arg-type]
        render_controller=_StubRenderController(),  # type: ignore[arg-type]
        publish_controller=_StubPublishController(),  # type: ignore[arg-type]
        storage_root=storage_root,
    )


def test_orchestrator_dispatches_stage_and_escalates_to_failed_after_max_attempts(
    tmp_path: Path,
) -> None:
    """Falhas repetidas liberam o lease e promovem para `FAILED` em `max_attempts`."""
    audio_stub = _FailingAudioPipeline()
    database_session = SessionLocal()
    context = Context(request_id="test-orch-retry", db_session=database_session)
    reset_token = request_context_var.set(context)
    try:
        episode = _seed_episode(
            context=context,
            status=EpisodeStatus.SCRIPT_APPROVED,
            max_attempts=2,
            created_at_override=datetime(2020, 1, 1, tzinfo=UTC),
        )
        orchestrator = _build_orchestrator(tmp_path, audio_pipeline=audio_stub)

        first_tick = orchestrator.process_next_work_item()
        assert first_tick is not None
        assert first_tick["episode_key"] == episode.episode_key
        assert first_tick["outcome"] == "error"
        database_session.refresh(episode)
        assert episode.attempts == 1
        assert episode.lease_until is None
        assert episode.status.enumerator == EpisodeStatus.SCRIPT_APPROVED

        second_tick = orchestrator.process_next_work_item()
        assert second_tick is not None
        assert second_tick["episode_key"] == episode.episode_key
        assert second_tick["outcome"] == "error"
        database_session.refresh(episode)
        assert episode.attempts == 2
        assert episode.status.enumerator == EpisodeStatus.FAILED
        assert audio_stub.calls == 2
    finally:
        request_context_var.reset(reset_token)
        database_session.close()


def test_orchestrator_skips_daily_curation_when_quota_already_met(tmp_path: Path) -> None:
    """Não dispara nova coleta RSS quando a cota diária `pt-BR` já foi atingida."""
    curator_stub = _StubCurator()
    database_session = SessionLocal()
    context = Context(request_id="test-orch-cadence", db_session=database_session)
    reset_token = request_context_var.set(context)
    try:
        _seed_episode(context=context, status=EpisodeStatus.SCRIPTED)
        orchestrator = _build_orchestrator(tmp_path, curator=curator_stub)

        result = orchestrator.run_daily_curation_if_due(
            feeds=[("hn", "https://hnrss.org/frontpage")],
            episodes_per_locale_day=1,
        )
        assert result is None
        assert curator_stub.calls == 0
    finally:
        request_context_var.reset(reset_token)
        database_session.close()


def test_orchestrator_cleans_storage_for_old_finalized_episodes(tmp_path: Path) -> None:
    """Remove pastas em disco apenas de episódios finalizados anteriores à retenção."""
    database_session = SessionLocal()
    context = Context(request_id="test-orch-cleanup", db_session=database_session)
    reset_token = request_context_var.set(context)
    try:
        episode = _seed_episode(context=context, status=EpisodeStatus.PUBLISHED)
        old_ts = datetime.now(UTC) - timedelta(days=10)
        database_session.execute(
            update(Episode).where(Episode.id == episode.id).values(updated_at=old_ts)
        )
        database_session.commit()

        episode_dir = tmp_path / "episodes" / episode.episode_key
        episode_dir.mkdir(parents=True)
        (episode_dir / "final.mp4").write_bytes(b"old-mp4")

        orchestrator = _build_orchestrator(tmp_path)
        cleaned = orchestrator.run_storage_cleanup(retention_days=7)

        assert episode.episode_key in cleaned
        assert not episode_dir.exists()
    finally:
        request_context_var.reset(reset_token)
        database_session.close()
