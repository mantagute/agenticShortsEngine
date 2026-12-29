"""Testes unitários offline do engine `veo_assembler` e modo Cinema 3D no Remotion."""

import subprocess
import wave
from pathlib import Path

from src.engines.audio_engine import AudioTurnEngine
from src.engines.remotion_renderer import build_remotion_props
from src.engines.sound_design import SoundDesignPack
from src.engines.veo_assembler import (
    concat_veo_clips,
    extract_audio_wav,
    mix_veo_master_audio,
    normalize_veo_clip,
    probe_video_duration_ms,
)
from src.engines.veo_job_queue import (
    enqueue_veo_job,
    list_queued_veo_jobs,
    read_veo_job,
    update_veo_job,
)
from src.ports.asr_port import AlignedWord
from src.ports.visual_port import RenderEpisodeRequest, VisualTurnInput


def _make_synthetic_clip(output_path: Path, duration_s: float = 2.0) -> Path:
    """Gera um clipe sintético 720x1280 @ 24fps com áudio senoidal via ffmpeg."""
    command = [
        "ffmpeg",
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"testsrc2=size=720x1280:rate=24:duration={duration_s}",
        "-f",
        "lavfi",
        "-i",
        f"sine=frequency=440:sample_rate=44100:duration={duration_s}",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-shortest",
        str(output_path),
    ]
    completed = subprocess.run(command, capture_output=True, text=True, check=False)
    assert completed.returncode == 0, completed.stderr[-300:]
    return output_path


def _probe_video_stream(video_path: Path) -> tuple[int, int, str]:
    """Retorna `(width, height, r_frame_rate)` do primeiro stream de vídeo."""
    command = [
        "ffprobe",
        "-v",
        "error",
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=width,height,r_frame_rate",
        "-of",
        "csv=p=0:s=,",
        str(video_path),
    ]
    completed = subprocess.run(command, capture_output=True, text=True, check=False)
    assert completed.returncode == 0, completed.stderr[-300:]
    width_str, height_str, fps_str = completed.stdout.strip().split(",")
    return int(width_str), int(height_str), fps_str


def test_normalize_veo_clip_scales_and_trims(tmp_path: Path) -> None:
    """Normaliza clipe 720x1280@24fps para 1080x1920@30fps e aplica corte final."""
    raw_clip = _make_synthetic_clip(tmp_path / "raw.mp4", duration_s=2.0)
    norm_clip = tmp_path / "norm.mp4"

    duration_ms = normalize_veo_clip(raw_clip, norm_clip, trim_end_ms=1100)

    assert norm_clip.exists()
    width, height, fps_str = _probe_video_stream(norm_clip)
    assert (width, height) == (1080, 1920)
    assert fps_str in {"30/1", "30"}
    assert 950 <= duration_ms <= 1250


def test_concat_veo_clips_combines_duration(tmp_path: Path) -> None:
    """Concatena dois clipes padronizados somando suas durações."""
    clip_a = _make_synthetic_clip(tmp_path / "a.mp4", duration_s=1.2)
    clip_b = _make_synthetic_clip(tmp_path / "b.mp4", duration_s=1.4)
    norm_a = tmp_path / "a_norm.mp4"
    norm_b = tmp_path / "b_norm.mp4"
    dur_a = normalize_veo_clip(clip_a, norm_a)
    dur_b = normalize_veo_clip(clip_b, norm_b)

    combined = tmp_path / "full.mp4"
    total_ms = concat_veo_clips([norm_a, norm_b], combined)

    assert combined.exists()
    assert abs(total_ms - (dur_a + dur_b)) <= 120
    assert probe_video_duration_ms(combined) == total_ms


def test_mix_veo_master_audio_with_bgm_ducking(tmp_path: Path) -> None:
    """Extrai voz e mixa com BGM procedural via sidechain ducking em WAV 48kHz mono."""
    raw_clip = _make_synthetic_clip(tmp_path / "voice_clip.mp4", duration_s=1.5)
    voice_wav = tmp_path / "voice.wav"
    voice_ms = extract_audio_wav(raw_clip, voice_wav)

    bgm_path = SoundDesignPack(cache_root=tmp_path / "audio_cache").resolve_bgm("studio_groove")
    master_wav = tmp_path / "master.wav"
    master_ms = mix_veo_master_audio(voice_wav, master_wav, bgm_path=bgm_path)

    assert master_wav.exists()
    with wave.open(str(master_wav), "rb") as wav_file:
        assert wav_file.getnchannels() == 1
        assert wav_file.getframerate() == 48_000
    assert abs(master_ms - voice_ms) <= 150
    assert AudioTurnEngine.measure_wav_duration_ms(master_wav) == master_ms


def test_build_remotion_props_cinema_3d_mode(tmp_path: Path) -> None:
    """Quando `full_video_path` está presente, pula boca RMS e serializa flags 3D."""
    full_video = tmp_path / "veo_full.mp4"
    full_video.write_bytes(b"fake-mp4")
    dummy_wav = tmp_path / "master.wav"
    dummy_wav.write_bytes(b"fake-wav")

    request = RenderEpisodeRequest(
        episode_key="ep-veo-test",
        locale="pt-BR",
        headline_card="Água mineral dispara nos mercados",
        master_wav_path=dummy_wav,
        subtitles_ass_path=tmp_path / "subtitles.ass",
        master_duration_ms=4000,
        turns=[
            VisualTurnInput(
                turn_index=0,
                speaker="ira",
                emotion="indignado",
                text="Olha esse absurdo",
                audio_path=tmp_path / "missing_turn_wav.wav",
                start_ms=0,
                end_ms=2000,
                duration_ms=2000,
                camera_shot="closeup",
                words=[AlignedWord(word="Olha", start_ms=0, end_ms=400)],
            )
        ],
        output_mp4_path=tmp_path / "final.mp4",
        full_video_path=full_video,
        part_number=1,
        show_headline_card=False,
        show_subtitles=True,
    )

    props = build_remotion_props(request)

    assert props["fullVideoFile"] == "veo_full.mp4"
    assert props["partNumber"] == 1
    assert props["showHeadlineCard"] is False
    assert props["showSubtitles"] is True
    assert props["turns"][0]["mouthKeyframes"] == []
    assert props["turns"][0]["words"] == [{"word": "Olha", "startMs": 0, "endMs": 400}]


def test_veo_job_queue_lifecycle(tmp_path: Path) -> None:
    """Valida fila atômica `QUEUED -> PROCESSING -> DONE / FAILED` em disco."""
    clip = tmp_path / "00.mp4"
    clip.write_bytes(b"mp4")

    created = enqueue_veo_job(
        episode_key="ep-queue-1",
        clip_paths=[clip],
        options={"include_bgm": True, "show_headline_card": False},
        storage_root=tmp_path,
        job_id="abc123",
    )
    assert created["status"] == "QUEUED"
    assert created["job_id"] == "abc123"
    assert read_veo_job("missing", storage_root=tmp_path) is None

    queued = list_queued_veo_jobs(storage_root=tmp_path)
    assert len(queued) == 1
    assert queued[0]["episode_key"] == "ep-queue-1"

    processing = update_veo_job("ep-queue-1", status="PROCESSING", storage_root=tmp_path)
    assert processing is not None and processing["status"] == "PROCESSING"
    assert list_queued_veo_jobs(storage_root=tmp_path) == []

    done = update_veo_job(
        "ep-queue-1",
        status="DONE",
        result={"duration_ms": 64000, "tiktok_monetizable": True},
        error=None,
        storage_root=tmp_path,
    )
    assert done is not None and done["status"] == "DONE"
    assert done["result"]["tiktok_monetizable"] is True

    failed = update_veo_job(
        "ep-queue-1",
        status="FAILED",
        error="ffmpeg exit 1",
        storage_root=tmp_path,
    )
    assert failed is not None and failed["status"] == "FAILED"
    assert failed["error"] == "ffmpeg exit 1"
