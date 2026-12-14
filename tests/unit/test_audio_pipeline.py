"""Testes da timeline pré-mix, legendas `.ass` e fallback por episódio no TTS."""

import math
import shutil
import struct
import wave
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest

from src.controllers.audio_pipeline_controller import AudioPipelineController
from src.database import Context, SessionLocal, request_context_var
from src.engines.alignment_engine import (
    ProportionalASREngine,
    ScheduledTurn,
    compute_timeline_offsets,
    generate_ass_subtitles,
)
from src.errors import ExternalProviderUnavailable, ProviderCallError
from src.models.episode_status import EpisodeStatus
from src.models.topic_status import TopicStatus
from src.ports.asr_port import AlignedWord
from src.ports.tts_port import SynthesizedTurnAudio
from src.repositories.episode_repository import EpisodeRepository
from src.repositories.topic_repository import TopicRepository


def _write_tone_wav(path: Path, duration_ms: int = 400, sample_rate: int = 24000) -> None:
    """Escreve um WAV PCM 16-bit curto para testes locais sem chamadas externas."""
    path.parent.mkdir(parents=True, exist_ok=True)
    frames_count = int(sample_rate * (duration_ms / 1000.0))
    with wave.open(str(path), "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        raw = bytearray()
        for idx in range(frames_count):
            val = int(10000 * math.sin(2.0 * math.pi * 330.0 * (idx / sample_rate)))
            raw.extend(struct.pack("<h", val))
        wav_file.writeframes(bytes(raw))


class _FailingMidEpisodeTTS:
    """Simula HTTP 429 no turno 1 para provar fallback por episódio inteiro."""

    def __init__(self, provider_name: str) -> None:
        self.provider_name = provider_name
        self.calls = 0

    def synthesize_to_file(
        self,
        text: str,
        locale: str,
        speaker: str,
        tts_style: str,
        output_path: Path,
    ) -> SynthesizedTurnAudio:
        self.calls += 1
        if self.calls == 2:
            raise ProviderCallError(self.provider_name, "429 rate limit", 429, is_rate_limit=True)
        _write_tone_wav(output_path)
        return SynthesizedTurnAudio(output_path, self.provider_name, "V1", len(text), 0)


class _HealthyFakeTTS:
    """Simula TTS de fallback saudável gravando WAV válido em disco."""

    def __init__(self, provider_name: str) -> None:
        self.provider_name = provider_name
        self.calls = 0

    def synthesize_to_file(
        self,
        text: str,
        locale: str,
        speaker: str,
        tts_style: str,
        output_path: Path,
    ) -> SynthesizedTurnAudio:
        self.calls += 1
        _write_tone_wav(output_path)
        return SynthesizedTurnAudio(output_path, self.provider_name, "V2", len(text), 0)


class _FailOnceAtTurnTwoTTS:
    """Falha no turno 2 na primeira tentativa (503) e completa na retomada."""

    def __init__(self, provider_name: str) -> None:
        self.provider_name = provider_name
        self.calls = 0
        self.should_fail_once = True

    def synthesize_to_file(
        self,
        text: str,
        locale: str,
        speaker: str,
        tts_style: str,
        output_path: Path,
    ) -> SynthesizedTurnAudio:
        self.calls += 1
        if self.should_fail_once and self.calls == 3:
            self.should_fail_once = False
            raise ProviderCallError(self.provider_name, "transient error", 503)
        _write_tone_wav(output_path)
        return SynthesizedTurnAudio(output_path, self.provider_name, "V1", len(text), 0)


def _build_sample_script_json() -> dict[str, object]:
    """Constroi roteiro sintetico valido no `EpisodeScriptSchema` para testes."""
    sample_turns = [
        (
            "intelectual",
            "desprezo",
            0,
            "E fascinante ver a massa em panico com automacao corporativa quando "
            "ela apenas otimiza entregas medianas no mercado atual.",
        ),
        (
            "ira",
            "indignado",
            180,
            "Fala isso porque voce nunca teve que pagar aluguel atrasado depois de "
            "levar corte surpresa numa reuniao de cinco minutos.",
        ),
        (
            "caotico",
            "falando",
            120,
            "Gente se o robo pagar meu boleto e responder email chato por mim eu "
            "ate compro pilha alcalina de marca.",
        ),
        (
            "intelectual",
            "desprezo",
            150,
            "Tipica mentalidade de escassez quem domina prompt e jargao financeiro "
            "sempre escala margem acima da media do setor inteiro.",
        ),
        (
            "ira",
            "indignado",
            200,
            "Voce vive numa bolha corporativa desconectada da realidade e quer dar "
            "aula de economia domestica para trabalhador cansado.",
        ),
        (
            "caotico",
            "chocado",
            140,
            "Espera ai se essa tecnologia fizer minha planilha sozinha eu aceito "
            "dividir porcao de batata murcha nessa mesa.",
        ),
        (
            "intelectual",
            "chocado",
            160,
            "Nao e simples planilha e arquitetura exponencial de alta performance "
            "e eu esqueci minha carteira no carro espera.",
        ),
    ]
    return {
        "headline_card": "Automacao corporativa no debate",
        "bgm_mood": "tense_comedic",
        "turns": [
            {
                "index": idx,
                "speaker": spk,
                "emotion": emo,
                "tts_style": "satirico",
                "text": txt,
                "interrupt_prev_ms": intr,
                "camera_shot": "closeup",
                "reaction_cutaway": None,
                "sfx": None,
            }
            for idx, (spk, emo, intr, txt) in enumerate(sample_turns)
        ],
        "catchphrases_used": [],
        "callback_ref": None,
    }


def test_compute_timeline_offsets_applies_overlap_and_clamps_excess() -> None:
    """Garante cálculo exato de `start_ms` e clamp contra sobreposição abusiva."""
    timeline = compute_timeline_offsets(
        durations_ms=[2000, 1500, 400],
        interrupts_prev_ms=[0, 200, 1000],
    )
    assert timeline[0] == (0, 2000)
    assert timeline[1] == (1800, 3300)
    # Turno 1 tem 1500ms -> clamp maximo de overlap = 750ms -> start = 3300 - 750 = 2550
    assert timeline[2] == (2550, 2950)


def test_generate_ass_subtitles_shifts_timestamps_and_colors_speakers(tmp_path: Path) -> None:
    """Garante deslocamento pelos offsets da timeline e estilos por personagem."""
    turns = [
        ScheduledTurn(
            turn_index=0,
            speaker="intelectual",
            audio_path=tmp_path / "0.wav",
            start_ms=0,
            end_ms=1000,
            duration_ms=1000,
            words=[AlignedWord("Falta", 0, 400), AlignedWord("mindset", 400, 900)],
        ),
        ScheduledTurn(
            turn_index=1,
            speaker="ira",
            audio_path=tmp_path / "1.wav",
            start_ms=850,
            end_ms=1850,
            duration_ms=1000,
            words=[AlignedWord("Boleto", 0, 500), AlignedWord("vencido!", 500, 950)],
        ),
    ]
    ass_file = generate_ass_subtitles(turns, tmp_path / "out.ass", words_per_caption=2)
    content = ass_file.read_text(encoding="utf-8")

    assert "Dialogue: 0,0:00:00.00,0:00:00.90,intelectual,,0,0,0,,Falta mindset" in content
    assert "Dialogue: 0,0:00:00.85,0:00:01.80,ira,,0,0,0,,Boleto vencido!" in content


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg binary not installed")
def test_audio_pipeline_switches_tts_for_whole_episode_on_mid_failure(tmp_path: Path) -> None:
    """Se TTS primário falha no turno 1, o episódio inteiro é refeito no fallback."""
    suffix = uuid4().hex[:8]
    primary_tts = _FailingMidEpisodeTTS(f"primary_tts_{suffix}")
    fallback_tts = _HealthyFakeTTS(f"fallback_tts_{suffix}")

    database_session = SessionLocal()
    context = Context(request_id="test-audio-pipe", db_session=database_session)
    reset_token = request_context_var.set(context)
    try:
        topic = TopicRepository(context).create(
            topic_data={
                "title": f"Pauta audio {suffix}",
                "summary": "Teste de pipeline de audio pre-mix com fallback inteiro.",
                "source_urls": [f"https://exemplo.com/audio-{suffix}"],
                "verified_facts": ["Fato verificado para teste de audio."],
                "published_at": datetime.now(UTC),
                "max_age_hours": 36,
                "brand_safety_score": 0.95,
                "friction_score": 0.90,
                "global_appeal": True,
                "dedup_fingerprint": sha256(suffix.encode()).hexdigest(),
            },
            status_enumerator=TopicStatus.QUALIFIED,
        )
        ep_repo = EpisodeRepository(context)
        episode = ep_repo.create(topic.id, "pt-BR", "pytest")
        episode.script_json = _build_sample_script_json()
        ep_repo.update_status(episode, EpisodeStatus.SCRIPT_APPROVED, "Approved", "pytest")
        database_session.commit()

        controller = AudioPipelineController(
            tts_providers=[primary_tts, fallback_tts],
            asr_providers=[ProportionalASREngine()],
            storage_root=tmp_path,
        )
        result = controller.synthesize_episode(episode.episode_key)

        assert primary_tts.calls == 2
        assert fallback_tts.calls == 7
        assert result["episode"]["status"] == "AUDIO_READY"
        assert result["episode"]["tts_provider"] == fallback_tts.provider_name
        assert Path(result["master_wav_path"]).exists()
        assert Path(result["subtitles_ass_path"]).exists()
    finally:
        request_context_var.reset(reset_token)
        database_session.close()


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg binary not installed")
def test_audio_pipeline_checkpoints_turns_and_resumes_from_cache(tmp_path: Path) -> None:
    """Turnos já sintetizados antes de uma falha são reaproveitados no retry."""
    suffix = uuid4().hex[:8]
    flaky_tts = _FailOnceAtTurnTwoTTS(f"flaky_tts_{suffix}")

    database_session = SessionLocal()
    context = Context(request_id="test-checkpoint", db_session=database_session)
    reset_token = request_context_var.set(context)
    try:
        topic = TopicRepository(context).create(
            topic_data={
                "title": f"Pauta checkpoint {suffix}",
                "summary": "Teste de checkpoint por turno e retomada via cache.",
                "source_urls": [f"https://exemplo.com/checkpoint-{suffix}"],
                "verified_facts": ["Fato verificado para checkpoint."],
                "published_at": datetime.now(UTC),
                "max_age_hours": 36,
                "brand_safety_score": 0.95,
                "friction_score": 0.90,
                "global_appeal": True,
                "dedup_fingerprint": sha256(suffix.encode()).hexdigest(),
            },
            status_enumerator=TopicStatus.QUALIFIED,
        )
        ep_repo = EpisodeRepository(context)
        episode = ep_repo.create(topic.id, "pt-BR", "pytest")
        episode.script_json = _build_sample_script_json()
        ep_repo.update_status(episode, EpisodeStatus.SCRIPT_APPROVED, "Approved", "pytest")
        database_session.commit()

        controller = AudioPipelineController(
            tts_providers=[flaky_tts],
            asr_providers=[ProportionalASREngine()],
            storage_root=tmp_path,
        )

        # 1a tentativa: turnos 0 e 1 passam e fazem checkpoint; turno 2 falha (chamada #3).
        with pytest.raises(ExternalProviderUnavailable):
            controller.synthesize_episode(episode.episode_key)
        assert flaky_tts.calls == 3

        # 2a tentativa: turnos 0 e 1 dão CACHE HIT; só turnos 2..6 (5 chamadas) vão ao TTS.
        result = controller.synthesize_episode(episode.episode_key)
        assert flaky_tts.calls == 3 + 5
        assert result["episode"]["status"] == "AUDIO_READY"
    finally:
        request_context_var.reset(reset_token)
        database_session.close()