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
    recover_interrupted_veo_jobs,
    requeue_failed_veo_job,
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

    retried, reason = requeue_failed_veo_job("ep-queue-1", storage_root=tmp_path)
    assert reason is None
    assert retried is not None and retried["status"] == "QUEUED"
    assert retried["error"] is None

    _, not_failed_reason = requeue_failed_veo_job("ep-queue-1", storage_root=tmp_path)
    assert not_failed_reason == "not_failed"

    _, missing_job_reason = requeue_failed_veo_job("missing", storage_root=tmp_path)
    assert missing_job_reason == "not_found"

    clip.unlink()
    update_veo_job("ep-queue-1", status="FAILED", error="boom", storage_root=tmp_path)
    _, clips_missing_reason = requeue_failed_veo_job("ep-queue-1", storage_root=tmp_path)
    assert clips_missing_reason == "clips_missing"


def test_probe_mp4_duration_ms_pure_python_and_invalid_bytes(tmp_path: Path) -> None:
    """Extrai duração via parser ISO BMFF puro (`moov/mvhd`) e tolera arquivo inválido."""
    import io
    from unittest.mock import patch

    from src.engines.veo_slot_store import (
        delete_veo_slot,
        get_veo_slot_file_path,
        list_veo_slots_summary,
        probe_mp4_duration_ms,
        resolve_ordered_slot_clips,
        save_veo_slot,
    )

    clip = _make_synthetic_clip(tmp_path / "sample.mp4", duration_s=1.8)
    with patch("src.engines.veo_slot_store.shutil.which", return_value=None):
        measured = probe_mp4_duration_ms(clip)
    assert measured is not None
    assert 1650 <= measured <= 1950

    corrupt = tmp_path / "bad.mp4"
    corrupt.write_bytes(b"not-a-valid-mp4")
    with patch("src.engines.veo_slot_store.shutil.which", return_value=None):
        assert probe_mp4_duration_ms(corrupt) is None

    # Ciclo completo de slots persistidos + substituição individual.
    raw_bytes = clip.read_bytes()
    save_veo_slot("ep-slot-1", 0, io.BytesIO(raw_bytes), "take_a.mp4", storage_root=tmp_path)
    save_veo_slot("ep-slot-1", 2, io.BytesIO(raw_bytes), "take_c.mp4", storage_root=tmp_path)

    summary = list_veo_slots_summary("ep-slot-1", expected_shots=3, storage_root=tmp_path)
    assert summary["uploaded_count"] == 2
    assert summary["missing_shot_indices"] == [1]
    assert summary["tiktok_monetizable"] is False
    assert 3300 <= summary["total_duration_ms"] <= 3900

    # Substitui apenas o slot 0 sem perder o slot 2.
    shorter = _make_synthetic_clip(tmp_path / "short.mp4", duration_s=0.8)
    save_veo_slot(
        "ep-slot-1",
        0,
        io.BytesIO(shorter.read_bytes()),
        "take_a_v2.mp4",
        storage_root=tmp_path,
    )
    updated = list_veo_slots_summary("ep-slot-1", expected_shots=3, storage_root=tmp_path)
    assert updated["uploaded_count"] == 2
    assert updated["slots"][0]["original_filename"] == "take_a_v2.mp4"
    assert updated["slots"][1]["original_filename"] == "take_c.mp4"
    assert get_veo_slot_file_path("ep-slot-1", 0, storage_root=tmp_path) is not None
    assert get_veo_slot_file_path("ep-slot-1", 1, storage_root=tmp_path) is None

    ordered = resolve_ordered_slot_clips("ep-slot-1", storage_root=tmp_path)
    assert [idx for idx, _ in ordered] == [0, 2]

    assert delete_veo_slot("ep-slot-1", 0, storage_root=tmp_path) is True
    assert delete_veo_slot("ep-slot-1", 0, storage_root=tmp_path) is False
    after_del = list_veo_slots_summary("ep-slot-1", expected_shots=3, storage_root=tmp_path)
    assert after_del["uploaded_count"] == 1
    assert after_del["missing_shot_indices"] == [0, 1]


def test_veo_controller_uses_shot_indices_for_metadata_resolution() -> None:
    """`shot_indices` garante que slots fora de sequência contínua usem a fala correta."""
    from src.controllers.veo_controller import VeoController
    from src.schemas.script_schema import EpisodeScriptSchema

    cast = [
        ("intelectual", "desprezo"),
        ("ira", "indignado"),
        ("caotico", "falando"),
    ]
    script = EpisodeScriptSchema.model_validate(
        {
            "headline_card": "Debate teste",
            "bgm_mood": "studio_groove",
            "turns": [
                {
                    "index": idx,
                    "speaker": cast[idx % 3][0],
                    "emotion": cast[idx % 3][1],
                    "tts_style": "satirico",
                    "text": (
                        f"Turno numero {idx} trazendo contexto pratico "
                        "e bem objetivo sobre o absurdo do dia agora."
                    ),
                    "interrupt_prev_ms": 0 if idx == 0 else (150 if idx in (1, 2) else 0),
                    "camera_shot": "closeup",
                    "reaction_cutaway": None,
                    "sfx": None,
                }
                for idx in range(9)
            ],
            "catchphrases_used": [],
            "callback_ref": None,
        }
    )

    speaker_0, _, text_0 = VeoController._resolve_clip_metadata(script, 0)
    speaker_2, _, text_2 = VeoController._resolve_clip_metadata(script, 2)
    assert speaker_0 == "intelectual"
    assert "Turno numero 0" in text_0
    assert speaker_2 == "caotico"
    assert "Turno numero 2" in text_2


def test_recover_interrupted_veo_jobs(tmp_path: Path) -> None:
    """Recupera jobs presos em `PROCESSING` após restart sem tocar nos demais estados."""
    clip = tmp_path / "shot_00.mp4"
    clip.write_bytes(b"mp4")
    missing_clip = tmp_path / "gone.mp4"

    enqueue_veo_job("ep-recover-ok", [clip], {}, storage_root=tmp_path)
    update_veo_job("ep-recover-ok", status="PROCESSING", error="stale", storage_root=tmp_path)

    enqueue_veo_job("ep-recover-missing", [missing_clip], {}, storage_root=tmp_path)
    update_veo_job("ep-recover-missing", status="PROCESSING", storage_root=tmp_path)

    enqueue_veo_job("ep-queued", [clip], {}, storage_root=tmp_path)

    enqueue_veo_job("ep-done", [clip], {}, storage_root=tmp_path)
    update_veo_job("ep-done", status="DONE", result={"ok": True}, storage_root=tmp_path)

    enqueue_veo_job("ep-failed", [clip], {}, storage_root=tmp_path)
    update_veo_job("ep-failed", status="FAILED", error="ffmpeg exit 1", storage_root=tmp_path)

    (tmp_path / "veo_jobs" / "corrupt.json").write_text("{bad", encoding="utf-8")

    recovered = recover_interrupted_veo_jobs(storage_root=tmp_path)
    assert recovered == [
        {
            "episode_key": "ep-recover-missing",
            "status": "FAILED",
            "reason": "clips_missing",
        },
        {
            "episode_key": "ep-recover-ok",
            "status": "QUEUED",
            "reason": "interrupted_processing",
        },
    ]

    ok_job = read_veo_job("ep-recover-ok", storage_root=tmp_path)
    assert ok_job is not None and ok_job["status"] == "QUEUED" and ok_job["error"] is None

    missing_job = read_veo_job("ep-recover-missing", storage_root=tmp_path)
    assert missing_job is not None and missing_job["status"] == "FAILED"
    assert missing_job["error"]

    queued_job = read_veo_job("ep-queued", storage_root=tmp_path)
    assert queued_job is not None and queued_job["status"] == "QUEUED"

    done_job = read_veo_job("ep-done", storage_root=tmp_path)
    assert done_job is not None and done_job["status"] == "DONE"
    assert done_job["result"] == {"ok": True}

    failed_job = read_veo_job("ep-failed", storage_root=tmp_path)
    assert failed_job is not None and failed_job["status"] == "FAILED"
    assert failed_job["error"] == "ffmpeg exit 1"


def test_run_worker_forever_recovers_veo_jobs_only_in_daemon_mode() -> None:
    """Executa recuperação de jobs Veo no startup apenas quando `run_once=False`."""
    from unittest.mock import patch

    import pytest

    from src.workers.pipeline_worker import run_worker_forever

    class _StopLoopError(RuntimeError):
        pass

    cycle_stub = {
        "curated_topic": None,
        "veo_jobs_processed": 0,
        "work_item": None,
        "publications_attempted": 0,
        "storage_cleaned": [],
    }

    with (
        patch(
            "src.workers.pipeline_worker.recover_interrupted_veo_jobs",
            return_value=[],
        ) as recover_mock,
        patch("src.workers.pipeline_worker.run_single_cycle", return_value=cycle_stub),
        patch("src.workers.pipeline_worker.capture_metrics_now") as metrics_mock,
    ):
        metrics_mock.return_value = {
            "video_snapshots_created": 0,
            "audience_snapshots_created": 0,
        }
        run_worker_forever(run_once=True)
        recover_mock.assert_not_called()

        with patch("src.workers.pipeline_worker.time.sleep", side_effect=_StopLoopError()):
            with pytest.raises(_StopLoopError):
                run_worker_forever(run_once=False)
        recover_mock.assert_called_once_with()
