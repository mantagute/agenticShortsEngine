"""Testes unitários do `AudioTurnEngine` e mapeamento do `EdgeTTSConnector`."""

import math
import shutil
import struct
import wave
from pathlib import Path

import pytest

from src.connectors.tts_connector import EdgeTTSConnector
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


def test_edge_tts_connector_resolves_configured_voices_and_rejects_unknown() -> None:
    """Valida resolução de vozes PT-BR/EN-US e erro tipado para speaker inválido."""
    connector = EdgeTTSConnector()
    assert connector.resolve_voice_id("pt-BR", "intelectual") == "pt-BR-AntonioNeural"
    assert connector.resolve_voice_id("en-US", "ira") == "en-US-GuyNeural"

    with pytest.raises(ProviderCallError):
        connector.resolve_voice_id("pt-BR", "desconhecido")