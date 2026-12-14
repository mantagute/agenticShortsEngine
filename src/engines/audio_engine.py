"""Engine CPU local para pós-processamento FFmpeg e medição exata de turnos WAV."""

import subprocess
import wave
from pathlib import Path

SILENCE_FILTER = (
    "silenceremove=start_periods=1:start_duration=0.03:start_threshold=-42dB:"
    "stop_periods=-1:stop_duration=0.14:stop_threshold=-42dB"
)

class AudioTurnEngine:
    """Converte áudio bruto de TTS em WAV PCM 48kHz mono sem silêncios mortos."""

    def trim_and_normalize_turn(
        self,
        raw_audio_path: Path,
        output_wav_path: Path,
        timeout_seconds: int = 30,
    ) -> int:
        """Aplica trim de silêncio (>140ms), converte para WAV 48kHz e mede ms."""
        output_wav_path.parent.mkdir(parents=True, exist_ok=True)
        command = [
            "ffmpeg",
            "-y",
            "-i",
            str(raw_audio_path),
            "-af",
            SILENCE_FILTER,
            "-ar",
            "48000",
            "-ac",
            "1",
            "-c:a",
            "pcm_s16le",
            str(output_wav_path),
        ]
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
        if completed.returncode != 0:
            stderr_tail = completed.stderr[-300:]
            raise RuntimeError(f"FFmpeg turn processing failed: {stderr_tail}")

        return self.measure_wav_duration_ms(output_wav_path)

    @staticmethod
    def measure_wav_duration_ms(wav_path: Path) -> int:
        """Calcula a duração exata em milissegundos lendo o cabeçalho PCM do WAV."""
        with wave.open(str(wav_path), "rb") as wav_file:
            frame_count = wav_file.getnframes()
            sample_rate = wav_file.getframerate()
        if sample_rate <= 0:
            raise ValueError(f"Invalid sample rate in WAV file '{wav_path}'.")
        return max(1, round((frame_count / sample_rate) * 1000))