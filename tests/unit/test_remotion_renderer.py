"""Testes unitários do adaptador `RemotionVisualRenderer` (Bloco 7B Parte 2)."""

import json
import math
import struct
import subprocess
import wave
from pathlib import Path
from typing import Any

import pytest

from src.engines.asset_pack import CharacterAssetPack
from src.engines.remotion_renderer import RemotionVisualRenderer, build_remotion_props
from src.errors import ProviderCallError
from src.ports.asr_port import AlignedWord
from src.ports.visual_port import RenderEpisodeRequest, VisualTurnInput
from src.schemas.script_schema import ReactionCutawaySchema


def _write_tone_wav(wav_path: Path, duration_ms: int = 300, sample_rate: int = 24000) -> None:
    """Grava um WAV PCM 16-bit curto para alimentar o extrator RMS nos testes."""
    wav_path.parent.mkdir(parents=True, exist_ok=True)
    frame_count = int(sample_rate * (duration_ms / 1000.0))
    raw_bytes = bytearray()
    for frame_index in range(frame_count):
        amplitude = int(18000 * math.sin(2.0 * math.pi * 440.0 * (frame_index / sample_rate)))
        raw_bytes.extend(struct.pack("<h", amplitude))

    with wave.open(str(wav_path), "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(bytes(raw_bytes))


def _build_sample_request(tmp_path: Path) -> RenderEpisodeRequest:
    """Constrói um `RenderEpisodeRequest` realista com 2 turnos e cutaway."""
    turn0_wav = tmp_path / "turn_0.wav"
    turn1_wav = tmp_path / "turn_1.wav"
    master_wav = tmp_path / "master.wav"
    subtitles_ass = tmp_path / "subtitles.ass"

    _write_tone_wav(turn0_wav, duration_ms=1000)
    _write_tone_wav(turn1_wav, duration_ms=1200)
    _write_tone_wav(master_wav, duration_ms=2050)
    subtitles_ass.write_text("[Script Info]\n", encoding="utf-8")

    turns = [
        VisualTurnInput(
            turn_index=0,
            speaker="intelectual",
            emotion="desprezo",
            text="Falta mindset",
            audio_path=turn0_wav,
            start_ms=0,
            end_ms=1000,
            duration_ms=1000,
            camera_shot="closeup",
            words=[AlignedWord("Falta", 0, 400), AlignedWord("mindset", 400, 950)],
        ),
        VisualTurnInput(
            turn_index=1,
            speaker="ira",
            emotion="indignado",
            text="Paga boleto!",
            audio_path=turn1_wav,
            start_ms=850,
            end_ms=2050,
            duration_ms=1200,
            camera_shot="split",
            sfx="vine_boom",
            reaction_cutaway=ReactionCutawaySchema(
                speaker="caotico",
                emotion="chocado",
                duration_ms=500,
            ),
            words=[AlignedWord("Paga", 0, 450), AlignedWord("boleto!", 450, 1100)],
        ),
    ]
    news_preview_jpg = tmp_path / "news_preview.jpg"
    news_preview_jpg.write_bytes(b"fake-news-jpg")

    return RenderEpisodeRequest(
        episode_key="ep-remotion-test",
        locale="pt-BR",
        headline_card="Vikings de IA e o Boleto",
        master_wav_path=master_wav,
        subtitles_ass_path=subtitles_ass,
        master_duration_ms=2050,
        turns=turns,
        output_mp4_path=tmp_path / "out" / "final.mp4",
        news_source_name="TechCrunch",
        news_source_domain="techcrunch.com",
        news_original_title="There's more to the AI viking slop",
        news_published_label="13 dez 2026",
        news_preview_image_path=news_preview_jpg,
        speaker_display_names={
            "intelectual": "ENZO",
            "ira": "SOL",
            "caotico": "CARLÃO",
        },
    )


def test_build_remotion_props_shifts_mouth_keyframes_and_words_to_absolute_clock(
    tmp_path: Path,
) -> None:
    """Garante tradução `camelCase` e deslocamento exato pelo `start_ms` de cada turno."""
    request = _build_sample_request(tmp_path)

    props = build_remotion_props(request, fps=30)

    assert props["episodeKey"] == "ep-remotion-test"
    assert props["newsCard"] == {
        "sourceName": "TechCrunch",
        "sourceDomain": "techcrunch.com",
        "originalTitle": "There's more to the AI viking slop",
        "publishedLabel": "13 dez 2026",
        "previewImageFile": "news_preview.jpg",
    }
    assert props["speakerDisplayNames"] == {
        "intelectual": "ENZO",
        "ira": "SOL",
        "caotico": "CARLÃO",
    }
    assert props["durationInFrames"] == 62
    assert props["masterAudioFile"] == "master.wav"
    assert len(props["turns"]) == 2

    second_turn = props["turns"][1]
    assert second_turn["startMs"] == 850
    assert second_turn["sfx"] == "vine_boom"
    assert second_turn["reactionCutaway"] == {
        "speaker": "caotico",
        "emotion": "chocado",
        "durationMs": 500,
    }
    assert second_turn["words"][0] == {"word": "Paga", "startMs": 850, "endMs": 1300}
    assert second_turn["mouthKeyframes"][0]["startMs"] == 850


def test_remotion_renderer_stages_assets_and_invokes_cli_with_high_quality_flags(
    tmp_path: Path,
) -> None:
    """Valida montagem do `--public-dir` (45 sprites + WAV) e flags H.264/CRF 18."""
    request = _build_sample_request(tmp_path)
    fake_renderer_dir = tmp_path / "renderer"
    fake_renderer_dir.mkdir()
    captured: dict[str, Any] = {}

    def _fake_runner(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        captured["command"] = command
        captured["cwd"] = kwargs["cwd"]
        props_path = Path(command[command.index("--props") + 1])
        public_dir = Path(command[command.index("--public-dir") + 1])
        output_mp4 = Path(command[5])

        captured["props_exists"] = props_path.exists()
        captured["props_json"] = json.loads(props_path.read_text(encoding="utf-8"))
        captured["master_staged"] = (public_dir / "master.wav").exists()
        captured["news_preview_staged"] = (public_dir / "news_preview.jpg").exists()
        captured["sprite_staged"] = (
            public_dir / "sprites" / "ira" / "indignado_open.png"
        ).exists()

        output_mp4.write_bytes(b"fake-mp4-bytes")
        return subprocess.CompletedProcess(command, 0, stdout="ok", stderr="")

    renderer = RemotionVisualRenderer(
        renderer_dir=fake_renderer_dir,
        asset_pack=CharacterAssetPack(assets_root=tmp_path / "sprites_3d"),
        command_runner=_fake_runner,
    )
    result = renderer.render_episode(request)

    assert captured["cwd"] == str(fake_renderer_dir.resolve())
    assert captured["props_exists"] is True
    assert captured["master_staged"] is True
    assert captured["news_preview_staged"] is True
    assert captured["sprite_staged"] is True
    assert "--crf" in captured["command"]
    assert "18" in captured["command"]
    assert "yuv420p" in captured["command"]
    assert result.video_path == request.output_mp4_path.resolve()
    assert result.renderer_name == "remotion_3d_reactive"
    assert result.cost_micros == 0


def test_remotion_renderer_raises_provider_call_error_on_cli_failure(
    tmp_path: Path,
) -> None:
    """Falha no processo Remotion levanta `ProviderCallError` para o Circuit Breaker."""
    request = _build_sample_request(tmp_path)
    fake_renderer_dir = tmp_path / "renderer"
    fake_renderer_dir.mkdir()

    def _failing_runner(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        del kwargs
        return subprocess.CompletedProcess(command, 1, stdout="", stderr="Chromium OOM")

    renderer = RemotionVisualRenderer(
        renderer_dir=fake_renderer_dir,
        asset_pack=CharacterAssetPack(assets_root=tmp_path / "sprites_3d"),
        command_runner=_failing_runner,
    )

    with pytest.raises(ProviderCallError, match="Chromium OOM"):
        renderer.render_episode(request)