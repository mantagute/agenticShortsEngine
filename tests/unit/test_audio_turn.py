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
