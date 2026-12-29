"""Engine CPU local para padronização, concatenação e mixagem de clipes Veo 3.

Padroniza clipes vindos do Google Flow (`720x1280` ou `1080x1920` @ 24fps) para
`1080x1920 @ 30fps`, aplica auto-trim opcional de silêncio final, concatena na
timeline única (`veo_full.mp4`) e mixa BGM royalty-free contínua com sidechain
ducking + normalização `-14 LUFS` para monetização segura.
"""

import shutil
import subprocess
import tempfile
from pathlib import Path

from src.engines.audio_engine import AudioTurnEngine

TARGET_WIDTH = 1080
TARGET_HEIGHT = 1920
TARGET_FPS = 30
TARGET_SAMPLE_RATE = 48_000
MIN_TRIM_END_MS = 500


def probe_video_duration_ms(video_path: Path, timeout_seconds: int = 15) -> int:
    """Mede a duração total de um vídeo em milissegundos usando `ffprobe`."""
    if not video_path.exists():
        raise FileNotFoundError(f"Video file not found: '{video_path}'.")

    command = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(video_path),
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
        raise RuntimeError(f"ffprobe failed on '{video_path}': {stderr_tail}")

    raw_duration = completed.stdout.strip()
    try:
        seconds = float(raw_duration)
    except ValueError as parse_error:
        raise RuntimeError(
            f"Unexpected ffprobe duration '{raw_duration}' for '{video_path}'."
        ) from parse_error
    return max(1, round(seconds * 1000))


def extract_audio_wav(
    video_path: Path,
    output_wav_path: Path,
    timeout_seconds: int = 30,
) -> int:
    """Extrai o áudio de um vídeo em WAV PCM 48kHz mono e retorna duração em ms."""
    if not video_path.exists():
        raise FileNotFoundError(f"Video file not found: '{video_path}'.")

    output_wav_path.parent.mkdir(parents=True, exist_ok=True)
    command = [
        "ffmpeg",
        "-y",
        "-i",
        str(video_path),
        "-vn",
        "-ar",
        str(TARGET_SAMPLE_RATE),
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
        raise RuntimeError(f"FFmpeg audio extraction failed: {stderr_tail}")

    return AudioTurnEngine.measure_wav_duration_ms(output_wav_path)


def normalize_veo_clip(
    input_mp4: Path,
    output_mp4: Path,
    trim_end_ms: int | None = None,
    timeout_seconds: int = 90,
) -> int:
    """Padroniza um clipe Veo para `1080x1920 @ 30fps` com corte final opcional."""
    if not input_mp4.exists():
        raise FileNotFoundError(f"Veo clip not found: '{input_mp4}'.")

    output_mp4.parent.mkdir(parents=True, exist_ok=True)
    raw_duration_ms = probe_video_duration_ms(input_mp4)
    should_trim = trim_end_ms is not None and trim_end_ms > MIN_TRIM_END_MS
    effective_ms = (
        min(raw_duration_ms, trim_end_ms)
        if should_trim and trim_end_ms
        else raw_duration_ms
    )
    fade_s = 0.02
    fade_out_start = max(0.0, (effective_ms / 1000.0) - fade_s)
    audio_filter = (
        f"afade=t=in:st=0:d={fade_s:.3f},"
        f"afade=t=out:st={fade_out_start:.3f}:d={fade_s:.3f}"
    )

    video_filter = (
        f"scale={TARGET_WIDTH}:{TARGET_HEIGHT}:force_original_aspect_ratio=increase,"
        f"crop={TARGET_WIDTH}:{TARGET_HEIGHT},fps={TARGET_FPS},setsar=1"
    )

    command: list[str] = ["ffmpeg", "-y", "-i", str(input_mp4)]
    if should_trim and trim_end_ms is not None:
        command.extend(["-t", f"{trim_end_ms / 1000.0:.3f}"])

    command.extend(
        [
            "-vf",
            video_filter,
            "-af",
            audio_filter,
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-ar",
            str(TARGET_SAMPLE_RATE),
            "-ac",
            "1",
            "-b:a",
            "192k",
            "-movflags",
            "+faststart",
            str(output_mp4),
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
        stderr_tail = completed.stderr[-300:]
        raise RuntimeError(f"FFmpeg Veo clip normalization failed: {stderr_tail}")

    return probe_video_duration_ms(output_mp4)


def concat_veo_clips(
    clip_paths: list[Path],
    output_mp4_path: Path,
    timeout_seconds: int = 120,
) -> int:
    """Concatena clipes já padronizados (`1080x1920 @ 30fps`) em um único MP4."""
    if not clip_paths:
        raise ValueError("clip_paths cannot be empty.")

    output_mp4_path.parent.mkdir(parents=True, exist_ok=True)
    if len(clip_paths) == 1:
        source_clip = clip_paths[0]
        if not source_clip.exists():
            raise FileNotFoundError(f"Veo clip not found: '{source_clip}'.")
        if source_clip.resolve() != output_mp4_path.resolve():
            shutil.copy2(source_clip, output_mp4_path)
        return probe_video_duration_ms(output_mp4_path)

    for clip_path in clip_paths:
        if not clip_path.exists():
            raise FileNotFoundError(f"Veo clip not found: '{clip_path}'.")

    with tempfile.NamedTemporaryFile(
        mode="w",
        suffix=".txt",
        prefix="ase_veo_concat_",
        encoding="utf-8",
        delete=False,
    ) as concat_file:
        concat_list_path = Path(concat_file.name)
        for clip_path in clip_paths:
            escaped_path = str(clip_path.resolve()).replace("'", "'\\''")
            concat_file.write(f"file '{escaped_path}'\n")

    try:
        command = [
            "ffmpeg",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_list_path),
            "-c",
            "copy",
            "-movflags",
            "+faststart",
            str(output_mp4_path),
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
            raise RuntimeError(f"FFmpeg Veo concat failed: {stderr_tail}")
    finally:
        concat_list_path.unlink(missing_ok=True)

    return probe_video_duration_ms(output_mp4_path)


def mix_veo_master_audio(
    voice_wav_path: Path,
    output_master_wav: Path,
    bgm_path: Path | None = None,
    bgm_gain_db: float = -24.0,
    timeout_seconds: int = 90,
) -> int:
    """Mixa voz Veo com BGM contínua (sidechain ducking) e masteriza em -14 LUFS."""
    if not voice_wav_path.exists():
        raise FileNotFoundError(f"Voice WAV not found: '{voice_wav_path}'.")

    output_master_wav.parent.mkdir(parents=True, exist_ok=True)
    total_duration_s = AudioTurnEngine.measure_wav_duration_ms(voice_wav_path) / 1000.0

    if bgm_path is None or not bgm_path.exists():
        command = [
            "ffmpeg",
            "-y",
            "-i",
            str(voice_wav_path),
            "-af",
            (
                f"aformat=sample_rates={TARGET_SAMPLE_RATE}:channel_layouts=mono,"
                "loudnorm=I=-14:TP=-1.0:LRA=11"
            ),
            "-ar",
            str(TARGET_SAMPLE_RATE),
            "-ac",
            "1",
            "-c:a",
            "pcm_s16le",
            str(output_master_wav),
        ]
    else:
        fade_in_dur = min(0.30, max(0.05, total_duration_s * 0.12))
        fade_out_dur = min(0.45, max(0.05, total_duration_s * 0.18))
        fade_out_start = max(0.0, total_duration_s - fade_out_dur)
        filter_complex = (
            f"[0:a]aformat=sample_rates={TARGET_SAMPLE_RATE}:channel_layouts=mono,"
            "asplit=2[v_mix][v_sc];"
            f"[1:a]aformat=sample_rates={TARGET_SAMPLE_RATE}:channel_layouts=mono,"
            f"atrim=0:{total_duration_s:.3f},asetpts=PTS-STARTPTS,"
            f"afade=t=in:st=0:d={fade_in_dur:.3f},"
            f"afade=t=out:st={fade_out_start:.3f}:d={fade_out_dur:.3f},"
            f"volume={bgm_gain_db:.1f}dB[bgm_raw];"
            "[bgm_raw][v_sc]sidechaincompress=threshold=0.02:ratio=6:"
            "attack=25:release=350[bgm_duck];"
            "[v_mix][bgm_duck]amix=inputs=2:normalize=0:dropout_transition=0:"
            "duration=first,loudnorm=I=-14:TP=-1.0:LRA=11[master]"
        )
        command = [
            "ffmpeg",
            "-y",
            "-i",
            str(voice_wav_path),
            "-stream_loop",
            "-1",
            "-i",
            str(bgm_path),
            "-filter_complex",
            filter_complex,
            "-map",
            "[master]",
            "-ar",
            str(TARGET_SAMPLE_RATE),
            "-ac",
            "1",
            "-c:a",
            "pcm_s16le",
            str(output_master_wav),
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
        raise RuntimeError(f"FFmpeg Veo master mix failed: {stderr_tail}")

    return AudioTurnEngine.measure_wav_duration_ms(output_master_wav)
