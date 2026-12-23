"""Testes unitários do `AudioTurnEngine` e do `GeminiTTSConnector`."""

import base64
import math
import shutil
import struct
import wave
from pathlib import Path

import httpx2
import pytest

from src.connectors.tts_connector import GeminiTTSConnector
from src.engines.audio_engine import AudioTurnEngine
from src.engines.sound_design import SUPPORTED_SFX, SoundDesignPack
from src.errors import ProviderCallError


def _write_sine_wav(path: Path, duration_ms: int = 500, sample_rate: int = 48000) -> None:
    """Gera um WAV PCM 16-bit com tom senoidal audível para testes determinísticos."""
    total_frames = int(sample_rate * (duration_ms / 1000.0))
    with wave.open(str(path), "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        frames = bytearray()
        for idx in range(total_frames):
            sample = int(12000 * math.sin(2.0 * math.pi * 440.0 * (idx / sample_rate)))
            frames.extend(struct.pack("<h", sample))
        wav_file.writeframes(bytes(frames))


def test_measure_wav_duration_ms_returns_exact_milliseconds(tmp_path: Path) -> None:
    """Garante leitura exata de milissegundos via cabeçalho PCM."""
    wav_path = tmp_path / "tone.wav"
    _write_sine_wav(wav_path, duration_ms=650)

    measured = AudioTurnEngine.measure_wav_duration_ms(wav_path)
    assert measured == 650


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg binary not installed")
def test_ffmpeg_trim_and_normalize_produces_48khz_mono_wav(tmp_path: Path) -> None:
    """Valida pipeline FFmpeg gerando WAV 48kHz mono limpo."""
    raw_path = tmp_path / "raw.wav"
    out_path = tmp_path / "clean.wav"
    _write_sine_wav(raw_path, duration_ms=500, sample_rate=24000)

    duration_ms = AudioTurnEngine().trim_and_normalize_turn(raw_path, out_path)

    assert out_path.exists()
    assert 450 <= duration_ms <= 520


def test_gemini_tts_resolves_cast_voices_and_rejects_unknown_speaker() -> None:
    """Valida mapeamento de vozes expressivas do trio e erro para speaker inválido."""
    connector = GeminiTTSConnector(api_key="test-key")
    assert connector.resolve_voice_id("intelectual") == "Charon"
    assert connector.resolve_voice_id("ira") == "Fenrir"
    assert connector.resolve_voice_id("caotico") == "Puck"

    with pytest.raises(ProviderCallError):
        connector.resolve_voice_id("desconhecido")


def test_gemini_tts_writes_valid_24khz_wav_from_pcm_response(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Garante conversão correta do PCM base64 retornado pela API para WAV 24kHz."""
    pcm_half_second = b"\x00\x00" * 12000  # 12000 frames @ 24kHz = 500ms
    encoded_pcm = base64.b64encode(pcm_half_second).decode("ascii")

    class _FakeResponse:
        status_code = 200

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {
                "candidates": [
                    {"content": {"parts": [{"inlineData": {"data": encoded_pcm}}]}}
                ]
            }

    monkeypatch.setattr(httpx2, "post", lambda *args, **kwargs: _FakeResponse())

    output_wav = tmp_path / "gemini_turn.wav"
    result = GeminiTTSConnector(api_key="test-key").synthesize_to_file(
        text="Valuation o caramba!",
        locale="pt-BR",
        speaker="ira",
        tts_style="indignado e rapido",
        output_path=output_wav,
    )

    assert result.voice_id == "Fenrir"
    assert result.cost_micros == 0
    assert output_wav.exists()
    assert AudioTurnEngine.measure_wav_duration_ms(output_wav) == 500


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg binary not installed")
def test_gemini_tts_writes_riff_wav_directly_and_uses_speech_metadata_for_3_8(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Preserva RIFF WAV único do Gemini 3.8 sem ruído C2PA e sem vazar prompt."""
    inner_wav = tmp_path / "inner.wav"
    _write_sine_wav(inner_wav, duration_ms=400, sample_rate=24000)
    wav_with_c2pa_trailer = inner_wav.read_bytes() + b"JUNK\x18\x00\x00\x00trainedAlgorithmicMedia!"
    encoded_wav = base64.b64encode(wav_with_c2pa_trailer).decode("ascii")
    captured_body: dict = {}

    class _FakeResponse:
        status_code = 200

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "inlineData": {
                                        "mimeType": "audio/wav",
                                        "data": encoded_wav,
                                    }
                                }
                            ]
                        }
                    }
                ]
            }

    def _fake_post(*args, **kwargs):
        del args
        captured_body.update(kwargs["json"])
        return _FakeResponse()

    monkeypatch.setattr(httpx2, "post", _fake_post)

    raw_output = tmp_path / "gemini_38_raw.wav"
    clean_output = tmp_path / "gemini_38_clean.wav"
    GeminiTTSConnector(api_key="test-key", model_id="gemini-3.8-flash-tts").synthesize_to_file(
        text="Valuation o caramba!",
        locale="pt-BR",
        speaker="ira",
        tts_style="indignado e rapido",
        output_path=raw_output,
    )

    request_part = captured_body["contents"][0]["parts"][0]
    assert request_part["text"] == "Valuation o caramba!"
    assert "indignado e rapido" in request_part["speechMetadata"]["style"]

    raw_bytes = raw_output.read_bytes()
    assert raw_bytes[:4] == b"RIFF"
    assert raw_bytes[44:48] != b"RIFF"

    AudioTurnEngine().trim_and_normalize_turn(raw_output, clean_output)
    with wave.open(str(clean_output), "rb") as wav_file:
        samples = struct.unpack(f"<{wav_file.getnframes()}h", wav_file.readframes(-1))
    assert max(abs(sample) for sample in samples) < 20000


def test_gemini_tts_legacy_model_omits_speech_metadata(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Modelos 2.5/3.1 não enviam `speechMetadata` nem instruções longas em inglês."""
    encoded_pcm = base64.b64encode(b"\x00\x00" * 6000).decode("ascii")
    captured_body: dict = {}

    class _FakeResponse:
        status_code = 200

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {
                "candidates": [
                    {"content": {"parts": [{"inlineData": {"data": encoded_pcm}}]}}
                ]
            }

    def _fake_post(*args, **kwargs):
        del args
        captured_body.update(kwargs["json"])
        return _FakeResponse()

    monkeypatch.setattr(httpx2, "post", _fake_post)

    GeminiTTSConnector(
        api_key="test-key",
        model_id="gemini-2.5-flash-preview-tts",
    ).synthesize_to_file(
        text="Valuation o caramba!",
        locale="pt-BR",
        speaker="ira",
        tts_style="indignado",
        output_path=tmp_path / "legacy.wav",
    )

    request_part = captured_body["contents"][0]["parts"][0]
    assert "speechMetadata" not in request_part
    assert "Say ONLY" not in request_part["text"]
    assert "Valuation o caramba!" in request_part["text"]


def test_sound_design_pack_generates_and_caches_sfx_and_bgm(tmp_path: Path) -> None:
    """Valida síntese procedural 48kHz PCM para todos os SFX e loops BGM."""
    pack = SoundDesignPack(
        assets_root=tmp_path / "audio",
        cache_root=tmp_path / "audio_cache",
    )

    for sfx_id in SUPPORTED_SFX:
        sfx_path = pack.resolve_sfx(sfx_id)
        assert sfx_path.exists()
        assert AudioTurnEngine.measure_wav_duration_ms(sfx_path) >= 300

    bgm_path = pack.resolve_bgm("tense_comedic")
    assert bgm_path.exists()
    assert AudioTurnEngine.measure_wav_duration_ms(bgm_path) >= 12000
    assert pack.resolve_bgm("tense_comedic") == bgm_path


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg binary not installed")
def test_mix_episode_master_includes_sfx_bgm_and_tail_pad(tmp_path: Path) -> None:
    """Masteriza vozes + SFX + BGM com respiro final exato de 450ms."""
    turn0 = tmp_path / "t0.wav"
    turn1 = tmp_path / "t1.wav"
    _write_sine_wav(turn0, duration_ms=500, sample_rate=48000)
    _write_sine_wav(turn1, duration_ms=600, sample_rate=48000)

    pack = SoundDesignPack(
        assets_root=tmp_path / "audio",
        cache_root=tmp_path / "audio_cache",
    )
    sfx_path = pack.resolve_sfx("vine_boom")
    bgm_path = pack.resolve_bgm("upbeat_satire")
    master_out = tmp_path / "master.wav"

    master_ms = AudioTurnEngine().mix_episode_master(
        turn_tracks=[(turn0, 0), (turn1, 450)],
        output_master_path=master_out,
        sfx_events=[(sfx_path, 450, -10.0)],
        bgm_path=bgm_path,
        bgm_gain_db=-23.0,
        tail_pad_ms=450,
    )

    assert master_out.exists()
    # Vozes encerram em 450 + 600 = 1050ms; +450ms tail pad = ~1500ms.
    assert 1450 <= master_ms <= 1560
