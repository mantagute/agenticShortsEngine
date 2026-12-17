"""Engine matemático puro (DSP) que transforma WAV PCM em keyframes de boca.

Lê amostras PCM 16-bit de um turno isolado em janelas de `60ms` (~16,6 Hz,
acima da taxa silábica humana de 4–8 Hz), calcula a energia RMS normalizada e
quantiza em 3 estados (`closed`, `half`, `open`) com piscada periódica.
"""

import math
import struct
import wave
from pathlib import Path

from src.ports.visual_port import MouthKeyframe, MouthState

DEFAULT_WINDOW_MS = 60
MIN_SPEECH_RMS = 0.015
HALF_OPEN_RELATIVE_THRESHOLD = 0.18
FULL_OPEN_RELATIVE_THRESHOLD = 0.52
BLINK_PERIOD_MS = 3200
BLINK_DURATION_MS = 120
PCM_16BIT_MAX_AMPLITUDE = 32768.0

def _compute_window_rms(samples: tuple[int, ...]) -> float:
    """Calcula a energia RMS normalizada em `[0.0, 1.0]` para uma janela PCM."""
    if not samples:
        return 0.0
    mean_square = sum(sample * sample for sample in samples) / len(samples)
    return math.sqrt(mean_square) / PCM_16BIT_MAX_AMPLITUDE

def _quantize_mouth_state(window_rms: float, peak_rms: float) -> MouthState:
    """Mapeia energia RMS da janela para `closed`, `half` ou `open`."""
    if window_rms < MIN_SPEECH_RMS or peak_rms < MIN_SPEECH_RMS:
        return "closed"
    relative_energy = window_rms / peak_rms
    if relative_energy < HALF_OPEN_RELATIVE_THRESHOLD:
        return "closed"
    if relative_energy < FULL_OPEN_RELATIVE_THRESHOLD:
        return "half"
    return "open"

def _is_blink_window(window_start_ms: int, blink_offset_ms: int) -> bool:
    """Determina deterministicamente se o personagem pisca na janela atual."""
    phase_ms = (window_start_ms + blink_offset_ms) % BLINK_PERIOD_MS
    return phase_ms < BLINK_DURATION_MS

def extract_mouth_keyframes(
    wav_path: Path,
    window_ms: int = DEFAULT_WINDOW_MS,
    blink_offset_ms: int = 0,
) -> list[MouthKeyframe]:
    """Extrai keyframes determinísticos de boca e piscada de um WAV PCM 16-bit."""
    if window_ms <= 0:
        raise ValueError("window_ms must be a positive integer.")

    with wave.open(str(wav_path), "rb") as wav_file:
        channels = wav_file.getnchannels()
        sample_width = wav_file.getsampwidth()
        sample_rate = wav_file.getframerate()
        total_frames = wav_file.getnframes()
        raw_bytes = wav_file.readframes(total_frames)

    if sample_width != 2:
        raise ValueError(f"Expected 16-bit PCM WAV (sampwidth=2); got {sample_width}.")
    if sample_rate <= 0 or total_frames == 0:
        return []

    total_samples = len(raw_bytes) // 2
    all_samples = struct.unpack(f"<{total_samples}h", raw_bytes)
    mono_samples = all_samples[::channels] if channels > 1 else all_samples

    frames_per_window = max(1, round(sample_rate * (window_ms / 1000.0)))
    duration_ms = max(1, round((len(mono_samples) / sample_rate) * 1000.0))

    raw_windows: list[tuple[int, int, float]] = []
    frame_cursor = 0
    window_index = 0
    while frame_cursor < len(mono_samples):
        slice_end = min(len(mono_samples), frame_cursor + frames_per_window)
        window_rms = _compute_window_rms(mono_samples[frame_cursor:slice_end])
        start_ms = window_index * window_ms
        end_ms = min(duration_ms, start_ms + window_ms)
        raw_windows.append((start_ms, max(start_ms + 1, end_ms), window_rms))
        frame_cursor = slice_end
        window_index += 1

    peak_rms = max((item[2] for item in raw_windows), default=0.0)
    return [
        MouthKeyframe(
            start_ms=start_ms,
            end_ms=end_ms,
            mouth_state=_quantize_mouth_state(window_rms, peak_rms),
            is_blinking=_is_blink_window(start_ms, blink_offset_ms),
        )
        for start_ms, end_ms, window_rms in raw_windows
    ]