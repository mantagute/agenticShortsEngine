"""Testes de máquina de estados e fallback visual do `RenderController` (Bloco 7C)."""

import math
import struct
import wave
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest

from src.controllers.render_controller import RenderController
from src.database import Context, SessionLocal, request_context_var
from src.errors import InvalidEpisodeTransition, ProviderCallError
from src.models.episode_status import EpisodeStatus
from src.models.topic_status import TopicStatus
from src.ports.visual_port import RenderedVideoResult, RenderEpisodeRequest
from src.repositories.episode_repository import EpisodeRepository
from src.repositories.topic_repository import TopicRepository
from src.repositories.turn_asset_repository import TurnAssetRepository
from tests.unit.test_audio_pipeline import _build_sample_script_json


def _write_short_wav(wav_path: Path, duration_ms: int = 500, sample_rate: int = 24000) -> None:
    """Grava um WAV PCM 16-bit curto para o teste do `RenderController`."""
    wav_path.parent.mkdir(parents=True, exist_ok=True)
    frames = int(sample_rate * (duration_ms / 1000.0))
    raw_bytes = bytearray()
    for index in range(frames):
        amplitude = int(12000 * math.sin(2.0 * math.pi * 330.0 * (index / sample_rate)))
        raw_bytes.extend(struct.pack("<h", amplitude))

    with wave.open(str(wav_path), "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(bytes(raw_bytes))


class _OfflineNewsPreviewConnector:
    """Stub offline para impedir requisições HTTP em testes de integração local."""

    def fetch_news_preview_image(
        self,
        source_url: str | None,
        cache_path: Path,
    ) -> tuple[Path | None, str | None]:
        del source_url, cache_path
        return (None, None)


class _FailingVisualRenderer:
    """Simula falha do motor primário para provar fallback por episódio inteiro."""

    def __init__(self, renderer_name: str) -> None:
        self.renderer_name = renderer_name
        self.calls = 0

    def render_episode(self, request: RenderEpisodeRequest) -> RenderedVideoResult:
        """Falha sempre com `ProviderCallError`."""
        del request
        self.calls += 1
        raise ProviderCallError(self.renderer_name, "GPU unavailable", 503)


class _HealthyVisualRenderer:
    """Simula motor visual saudável gravando um `.mp4` stub em disco."""

    def __init__(self, renderer_name: str) -> None:
        self.renderer_name = renderer_name
        self.calls = 0
        self.last_request: RenderEpisodeRequest | None = None

    def render_episode(self, request: RenderEpisodeRequest) -> RenderedVideoResult:
        """Grava arquivo stub e devolve metadados padronizados."""
        self.calls += 1
        self.last_request = request
        request.output_mp4_path.parent.mkdir(parents=True, exist_ok=True)
        request.output_mp4_path.write_bytes(b"stub-mp4-video")
        return RenderedVideoResult(
            video_path=request.output_mp4_path,
            renderer_name=self.renderer_name,
            duration_ms=request.master_duration_ms,
            width=1080,
            height=1920,
            fps=30,
            cost_micros=0,
        )


def _seed_episode(
    context: Context,
    storage_root: Path,
    target_status: str,
) -> str:
    """Cria `Topic` + `Episode` + `episode_turn_asset` e WAVs em `storage_root`."""
    suffix = uuid4().hex[:8]
    topic = TopicRepository(context).create(
        topic_data={
            "title": f"Pauta visual {suffix}",
            "summary": "Teste de renderizacao visual com fallback de motor.",
            "source_urls": [f"https://exemplo.com/visual-{suffix}"],
            "verified_facts": ["Fato verificado para teste visual."],
            "published_at": datetime.now(UTC),
            "max_age_hours": 36,
            "brand_safety_score": 0.95,
            "friction_score": 0.90,
            "global_appeal": True,
            "dedup_fingerprint": sha256(suffix.encode()).hexdigest(),
        },
        status_enumerator=TopicStatus.QUALIFIED,
    )
    episode_repo = EpisodeRepository(context)
    turn_repo = TurnAssetRepository(context)
    episode = episode_repo.create(topic.id, "pt-BR", "pytest")
    script_json = _build_sample_script_json()
    episode.script_json = script_json
    episode.headline_card = str(script_json["headline_card"])
    episode_repo.update_status(episode, target_status, "Test setup", "pytest")

    episode_dir = storage_root / "episodes" / episode.episode_key
    _write_short_wav(episode_dir / "master.wav", duration_ms=3500)
    (episode_dir / "subtitles.ass").write_text("[Script Info]\n", encoding="utf-8")

    for turn in script_json["turns"]:
        turn_wav = episode_dir / "turns" / f"{turn['index']:02d}.wav"
        _write_short_wav(turn_wav, duration_ms=600)
        asset = turn_repo.sync_turn_metadata(
            episode_id=episode.id,
            turn_index=turn["index"],
            speaker=turn["speaker"],
            emotion=turn["emotion"],
            text=turn["text"],
        )
        turn_repo.save_audio_and_alignment(
            asset=asset,
            audio_path=str(turn_wav),
            duration_ms=600,
            alignment_json={
                "provider": "local_proportional_asr",
                "words": [{"word": "teste", "start_ms": 0, "end_ms": 500}],
            },
        )
    context.db_session.commit()
    return episode.episode_key


def test_render_controller_falls_back_and_transitions_to_awaiting_approval(
    tmp_path: Path,
) -> None:
    """Se renderer primário falha, cai para o secundário e avança para aprovação."""
    suffix = uuid4().hex[:8]
    primary_renderer = _FailingVisualRenderer(f"primary_visual_{suffix}")
    fallback_renderer = _HealthyVisualRenderer(f"fallback_visual_{suffix}")

    database_session = SessionLocal()
    context = Context(request_id="test-render-ok", db_session=database_session)
    reset_token = request_context_var.set(context)
    try:
        episode_key = _seed_episode(context, tmp_path, EpisodeStatus.AUDIO_READY)
        controller = RenderController(
            visual_renderers=[primary_renderer, fallback_renderer],
            storage_root=tmp_path,
            news_preview_connector=_OfflineNewsPreviewConnector(),
        )
        result = controller.render_episode(episode_key)

        assert primary_renderer.calls == 1
        assert fallback_renderer.calls == 1
        assert fallback_renderer.last_request is not None
        assert len(fallback_renderer.last_request.turns) == 7
        assert result["episode"]["status"] == "AWAITING_APPROVAL"
        assert result["episode"]["visual_renderer"] == fallback_renderer.renderer_name
        assert Path(result["video_path"]).exists()
    finally:
        request_context_var.reset(reset_token)
        database_session.close()


def test_render_controller_rejects_episode_not_in_audio_ready(tmp_path: Path) -> None:
    """Garante recusa `409` ao tentar renderizar episódio ainda em `SCRIPTED`."""
    database_session = SessionLocal()
    context = Context(request_id="test-render-409", db_session=database_session)
    reset_token = request_context_var.set(context)
    try:
        episode_key = _seed_episode(context, tmp_path, EpisodeStatus.SCRIPTED)
        controller = RenderController(
            visual_renderers=[_HealthyVisualRenderer("healthy_visual")],
            storage_root=tmp_path,
            news_preview_connector=_OfflineNewsPreviewConnector(),
        )
        with pytest.raises(InvalidEpisodeTransition):
            controller.render_episode(episode_key)
    finally:
        request_context_var.reset(reset_token)
        database_session.close()