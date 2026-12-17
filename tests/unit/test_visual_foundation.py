"""Testes determinísticos do envelope RMS e do Asset Pack 3D (Bloco 7A)."""

import math
import struct
import wave
from pathlib import Path

from src.engines.asset_pack import CharacterAssetPack
from src.engines.rms_envelope import extract_mouth_keyframes


def _write_two_phase_wav(wav_path: Path, sample_rate: int = 24000) -> None:
    """Grava WAV de 360ms: 180ms de silêncio absoluto + 180ms de senoide forte."""
    wav_path.parent.mkdir(parents=True, exist_ok=True)
    phase_frames = int(sample_rate * 0.18)
    raw_frames = bytearray()
    for _ in range(phase_frames):
        raw_frames.extend(struct.pack("<h", 0))
    for frame_index in range(phase_frames):
        amplitude = int(20000 * math.sin(2.0 * math.pi * 440.0 * (frame_index / sample_rate)))
        raw_frames.extend(struct.pack("<h", amplitude))

    with wave.open(str(wav_path), "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(bytes(raw_frames))


def test_rms_envelope_keeps_silence_closed_and_opens_mouth_on_speech(tmp_path: Path) -> None:
    """Garante boca fechada no silêncio e aberta quando há energia vocal real."""
    sample_wav = tmp_path / "turn.wav"
    _write_two_phase_wav(sample_wav)

    keyframes = extract_mouth_keyframes(sample_wav, window_ms=60)

    assert len(keyframes) == 6
    assert [keyframe.mouth_state for keyframe in keyframes[:3]] == [
        "closed",
        "closed",
        "closed",
    ]
    assert [keyframe.mouth_state for keyframe in keyframes[3:]] == [
        "open",
        "open",
        "open",
    ]
    assert keyframes[0].start_ms == 0
    assert keyframes[-1].end_ms == 360


def test_asset_pack_generates_all_45_sprites_and_is_idempotent(tmp_path: Path) -> None:
    """Valida geração completa dos 45 sprites (3x5x3) e idempotência na 2ª chamada."""
    pack = CharacterAssetPack(assets_root=tmp_path / "sprites_3d")

    assert len(pack.find_missing_sprites()) == 45
    created_first = pack.ensure_placeholder_pack()
    created_second = pack.ensure_placeholder_pack()

    assert created_first == 45
    assert created_second == 0
    assert pack.find_missing_sprites() == []
    assert pack.sprite_path("ira", "indignado", "open").exists()