"""Testes de orquestração, retry/FAILED, cadência diária e retenção do pipeline."""

from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from typing import Any
from uuid import uuid4

from sqlalchemy import update

from src.controllers.pipeline_orchestrator import (
    PipelineOrchestrator,
    is_publish_window_open,
)
from src.database import Context, SessionLocal, request_context_var
from src.models.episode import Episode
from src.models.episode_status import EpisodeStatus
from src.models.publication import EpisodePublication
from src.models.topic_status import TopicStatus
from src.repositories.episode_repository import EpisodeRepository
from src.repositories.topic_repository import TopicRepository
from src.utils.config_loader import LocaleConfig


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


def _make_locale_config(
    locale: str,
    timezone: str,
    publish_hours_local: list[int],
) -> LocaleConfig:
    """Cria `LocaleConfig` mínima para testes de janelas de publicação."""
    return LocaleConfig(
        locale=locale,  # type: ignore[arg-type]
        language_name="Test Lang",
        timezone=timezone,
        publish_hours_local=publish_hours_local,
        cultural_context="Contexto de teste para validacao de janelas.",
    )


def test_is_publish_window_open_timezone_and_jitter() -> None:
    """Valida fuso horário (`America/New_York` / `America/Sao_Paulo`) e jitter determinístico."""
    br_cfg = _make_locale_config("pt-BR", "America/Sao_Paulo", [12, 19])
    us_cfg = _make_locale_config("en-US", "America/New_York", [11, 18])

    # 15:00 UTC == 12:00 BRT (aberta para BR) e 10:00 EST no inverno (fechada para US)
    now_15_utc = datetime(2026, 12, 26, 15, 30, tzinfo=UTC)
    assert is_publish_window_open(br_cfg, now_15_utc, "ep-1", jitter_minutes=15) is True
    assert is_publish_window_open(us_cfg, now_15_utc, "ep-1", jitter_minutes=15) is False

    # 16:20 UTC == 11:20 EST (aberta para US) e 13:20 BRT (fechada para BR)
    now_16_utc = datetime(2026, 12, 26, 16, 20, tzinfo=UTC)
    assert is_publish_window_open(us_cfg, now_16_utc, "ep-1", jitter_minutes=15) is True
    assert is_publish_window_open(br_cfg, now_16_utc, "ep-1", jitter_minutes=15) is False

    # Encontrar um episode_key com offset > 0 para testar bloqueio antes do minuto de jitter.
    blocked_found = False
    for idx in range(50):
        candidate_key = f"ep-jitter-{idx}"
        at_min_0 = datetime(2026, 12, 26, 15, 0, tzinfo=UTC)
        at_min_15 = datetime(2026, 12, 26, 15, 15, tzinfo=UTC)
        if not is_publish_window_open(br_cfg, at_min_0, candidate_key, jitter_minutes=15):
            assert is_publish_window_open(br_cfg, at_min_15, candidate_key, jitter_minutes=15)
            blocked_found = True
            break
    assert blocked_found is True


def test_process_pending_publications_respects_windows_fifo_and_partial_retries(
    tmp_path: Path,
) -> None:
    """Fora da janela segura novos posts; na janela sai 1 FIFO por idioma; retry parcial passa."""

    class _FakePublisher:
        def __init__(self, platform: str) -> None:
            self.platform = platform

    class _RecordingPublishController:
        def __init__(self) -> None:
            self.published_keys: list[str] = []
            self.publishers_by_locale = {
                "pt-BR": [_FakePublisher("youtube"), _FakePublisher("instagram")],
                "en-US": [_FakePublisher("youtube")],
            }

        def publish_episode(self, episode_key: str) -> dict[str, Any]:
            self.published_keys.append(episode_key)
            return {"episode_key": episode_key, "publications": []}

    class _FakeEpisode:
        def __init__(self, ep_id: int, ep_key: str, locale: str) -> None:
            self.id = ep_id
            self.episode_key = ep_key
            self.locale = locale

    class _FakePub:
        def __init__(self, platform: str, status: str, published_at: datetime | None) -> None:
            self.platform = platform
            self.status = status
            self.published_at = published_at

    class _FakeEpisodeRepo:
        def __init__(self, items: list[_FakeEpisode]) -> None:
            self._items = items

        def list_paginated(self, **kwargs: Any) -> list[_FakeEpisode]:
            del kwargs
            return self._items

    class _FakePubRepo:
        def __init__(self, mapping: dict[int, list[_FakePub]]) -> None:
            self._mapping = mapping

        def list_by_episode(self, episode_id: int) -> list[_FakePub]:
            return self._mapping.get(episode_id, [])

    # list_paginated vem do mais novo para o mais antigo; FIFO deve escolher `ep-br-old`.
    ep_br_new = _FakeEpisode(3, "ep-br-new", "pt-BR")
    ep_br_old = _FakeEpisode(2, "ep-br-old", "pt-BR")
    ep_br_partial = _FakeEpisode(1, "ep-br-partial", "pt-BR")

    br_cfg = _make_locale_config("pt-BR", "America/Sao_Paulo", [12, 19])
    locales = {"pt-BR": br_cfg}

    # Fora da janela (10:00 BRT = 13:00 UTC): só retry parcial deve rodar.
    pub_ctrl = _RecordingPublishController()
    orch = PipelineOrchestrator.__new__(PipelineOrchestrator)
    orch.publish_controller = pub_ctrl  # type: ignore[assignment]
    orch.episode_repository = _FakeEpisodeRepo([ep_br_new, ep_br_old, ep_br_partial])  # type: ignore[assignment]
    orch.publication_repository = _FakePubRepo(  # type: ignore[assignment]
        {
            1: [
                _FakePub(
                    "youtube",
                    EpisodePublication.STATUS_PUBLISHED,
                    datetime(2026, 12, 26, 1, 0, tzinfo=UTC),
                )
            ],
            2: [],
            3: [],
        }
    )

    outside_results = orch.process_pending_publications(
        respect_publish_windows=True,
        locale_configs=locales,
        jitter_minutes=0,
        now_utc=datetime(2026, 12, 26, 13, 30, tzinfo=UTC),
    )
    assert len(outside_results) == 1
    assert pub_ctrl.published_keys == ["ep-br-partial"]

    # Dentro da janela (12:30 BRT = 15:30 UTC): apenas 1 novo episódio (FIFO: ep-br-old).
    pub_ctrl_open = _RecordingPublishController()
    orch.publish_controller = pub_ctrl_open  # type: ignore[assignment]
    orch.episode_repository = _FakeEpisodeRepo([ep_br_new, ep_br_old])  # type: ignore[assignment]
    orch.publication_repository = _FakePubRepo({2: [], 3: []})  # type: ignore[assignment]

    open_results = orch.process_pending_publications(
        respect_publish_windows=True,
        locale_configs=locales,
        jitter_minutes=0,
        now_utc=datetime(2026, 12, 26, 15, 30, tzinfo=UTC),
    )
    assert len(open_results) == 1
    assert pub_ctrl_open.published_keys == ["ep-br-old"]

    # Se já saiu 1 episódio na janela atual (12:05 BRT), bloqueia o segundo.
    pub_ctrl_cap = _RecordingPublishController()
    orch.publish_controller = pub_ctrl_cap  # type: ignore[assignment]
    ep_br_already = _FakeEpisode(4, "ep-br-already", "pt-BR")
    orch.episode_repository = _FakeEpisodeRepo([ep_br_new, ep_br_already])  # type: ignore[assignment]
    orch.publication_repository = _FakePubRepo(  # type: ignore[assignment]
        {
            3: [],
            4: [
                _FakePub(
                    "youtube",
                    EpisodePublication.STATUS_PUBLISHED,
                    datetime(2026, 12, 26, 15, 5, tzinfo=UTC),
                ),
                _FakePub(
                    "instagram",
                    EpisodePublication.STATUS_PUBLISHED,
                    datetime(2026, 12, 26, 15, 6, tzinfo=UTC),
                ),
            ],
        }
    )
    capped_results = orch.process_pending_publications(
        respect_publish_windows=True,
        locale_configs=locales,
        jitter_minutes=0,
        now_utc=datetime(2026, 12, 26, 15, 30, tzinfo=UTC),
    )
    assert capped_results == []
    assert pub_ctrl_cap.published_keys == []


def test_orchestrator_skips_veo_manual_episodes_in_script_approved(tmp_path: Path) -> None:
    """Episódios `SCRIPT_APPROVED` em `veo_manual` não são enviados ao worker TTS/2D."""
    audio_stub = _FailingAudioPipeline()
    database_session = SessionLocal()
    context = Context(request_id="test-orch-veo-skip", db_session=database_session)
    reset_token = request_context_var.set(context)
    try:
        veo_ep = _seed_episode(
            context=context,
            status=EpisodeStatus.SCRIPT_APPROVED,
            created_at_override=datetime(2019, 1, 1, tzinfo=UTC),
        )
        veo_ep.visual_renderer = "veo_manual"
        database_session.commit()

        auto_ep = _seed_episode(
            context=context,
            status=EpisodeStatus.SCRIPT_APPROVED,
            created_at_override=datetime(2019, 1, 2, tzinfo=UTC),
        )
        auto_ep.visual_renderer = "remotion_2d"
        database_session.commit()

        orchestrator = _build_orchestrator(tmp_path, audio_pipeline=audio_stub)
        result = orchestrator.process_next_work_item()

        assert result is not None
        assert result["episode_key"] == auto_ep.episode_key
        assert result["episode_key"] != veo_ep.episode_key
        database_session.refresh(veo_ep)
        assert veo_ep.status.enumerator == EpisodeStatus.SCRIPT_APPROVED
        assert veo_ep.lease_until is None
    finally:
        request_context_var.reset(reset_token)
        database_session.close()
