"""Engine CPU local para pós-processamento FFmpeg e medição exata de turnos WAV."""

import subprocess
import wave
from pathlib import Path

SILENCE_FILTER = (
    "silenceremove=start_periods=1:start_duration=0.03:start_threshold=-42dB:"
    "stop_periods=-1:stop_duration=0.14:stop_threshold=-42dB,"
    "afade=t=in:d=0.01"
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

    def mix_episode_master(
        self,
        turn_tracks: list[tuple[Path, int]],
        output_master_path: Path,
        timeout_seconds: int = 60,
        sfx_events: list[tuple[Path, int, float]] | None = None,
        bgm_path: Path | None = None,
        bgm_gain_db: float = -23.0,
        tail_pad_ms: int = 450,
    ) -> int:
        """Posiciona vozes, SFX e BGM na timeline com respiro final e masteriza em -14 LUFS."""
        if not turn_tracks:
            raise ValueError("turn_tracks cannot be empty.")

        output_master_path.parent.mkdir(parents=True, exist_ok=True)
        command: list[str] = ["ffmpeg", "-y"]
        filter_parts: list[str] = []
        voice_labels: list[str] = []
        max_voice_end_ms = 0

        for idx, (wav_path, start_ms) in enumerate(turn_tracks):
            command.extend(["-i", str(wav_path)])
            label = f"v{idx}"
            filter_parts.append(f"[{idx}:a]adelay={start_ms}|{start_ms}[{label}]")
            voice_labels.append(f"[{label}]")
            track_end_ms = start_ms + self.measure_wav_duration_ms(wav_path)
            if track_end_ms > max_voice_end_ms:
                max_voice_end_ms = track_end_ms

        safe_tail_pad_ms = max(0, tail_pad_ms)
        total_duration_ms = max(1, max_voice_end_ms + safe_tail_pad_ms)
        total_duration_s = total_duration_ms / 1000.0

        joined_voices = "".join(voice_labels)
        if safe_tail_pad_ms > 0:
            filter_parts.append(
                f"{joined_voices}amix=inputs={len(turn_tracks)}:normalize=0:dropout_transition=0,"
                f"apad=whole_dur={total_duration_s:.3f},"
                f"atrim=0:{total_duration_s:.3f},asetpts=PTS-STARTPTS[voices]"
            )
        else:
            filter_parts.append(
                f"{joined_voices}amix=inputs={len(turn_tracks)}:normalize=0:dropout_transition=0,"
                f"atrim=0:{total_duration_s:.3f},asetpts=PTS-STARTPTS[voices]"
            )

        mix_labels: list[str] = ["[voices]"]
        next_input_idx = len(turn_tracks)

        if sfx_events:
            for sfx_idx, (sfx_path, start_ms, gain_db) in enumerate(sfx_events):
                if not sfx_path.exists():
                    continue
                command.extend(["-i", str(sfx_path)])
                label = f"sfx{sfx_idx}"
                safe_start_ms = max(0, start_ms)
                filter_parts.append(
                    f"[{next_input_idx}:a]aformat=sample_rates=48000:channel_layouts=mono,"
                    f"volume={gain_db:.1f}dB,adelay={safe_start_ms}|{safe_start_ms}[{label}]"
                )
                mix_labels.append(f"[{label}]")
                next_input_idx += 1

        if bgm_path is not None and bgm_path.exists():
            command.extend(["-stream_loop", "-1", "-i", str(bgm_path)])
            fade_out_dur = min(0.45, max(0.05, total_duration_s * 0.2))
            fade_out_start = max(0.0, total_duration_s - fade_out_dur)
            filter_parts.append(
                f"[{next_input_idx}:a]aformat=sample_rates=48000:channel_layouts=mono,"
                f"atrim=0:{total_duration_s:.3f},asetpts=PTS-STARTPTS,"
                f"afade=t=in:st=0:d={min(0.30, total_duration_s * 0.15):.3f},"
                f"afade=t=out:st={fade_out_start:.3f}:d={fade_out_dur:.3f},"
                f"volume={bgm_gain_db:.1f}dB[bgm]"
            )
            mix_labels.append("[bgm]")

        joined_all = "".join(mix_labels)
        if len(mix_labels) == 1:
            filter_parts.append(
                f"{joined_all}apad=whole_dur={total_duration_s:.3f},"
                f"atrim=0:{total_duration_s:.3f},asetpts=PTS-STARTPTS,"
                "loudnorm=I=-14:TP=-1.0:LRA=11[master]"
            )
        else:
            filter_parts.append(
                f"{joined_all}amix=inputs={len(mix_labels)}:normalize=0:"
                "dropout_transition=0:duration=longest,"
                f"apad=whole_dur={total_duration_s:.3f},"
                f"atrim=0:{total_duration_s:.3f},asetpts=PTS-STARTPTS,"
                "loudnorm=I=-14:TP=-1.0:LRA=11[master]"
            )

        command.extend(
            [
                "-filter_complex",
                ";".join(filter_parts),
                "-map",
                "[master]",
                "-ar",
                "48000",
                "-ac",
                "1",
                "-c:a",
                "pcm_s16le",
                str(output_master_path),
            ]
        )

        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
        if completed.returncode != 0:
            raise RuntimeError(f"FFmpeg master mix failed: {completed.stderr[-300:]}")

        return self.measure_wav_duration_ms(output_master_path)