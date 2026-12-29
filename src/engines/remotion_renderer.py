"""Adapter `VisualRenderer` que aciona a engine Remotion (`renderer/`) via CLI.

Atua como camada anticorrupção entre o domínio Python (`snake_case`, DSP RMS e
Asset Pack 3D) e a composição React/TypeScript (`camelCase`, `--props` e
`--public-dir`), mantendo o isolamento Hexagonal sem conhecer banco ou HTTP.
"""

import json
import math
import shutil
import subprocess
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from src.engines.asset_pack import CharacterAssetPack
from src.engines.rms_envelope import extract_mouth_keyframes
from src.errors import ProviderCallError
from src.ports.visual_port import RenderedVideoResult, RenderEpisodeRequest

DEFAULT_VIDEO_WIDTH = 1080
DEFAULT_VIDEO_HEIGHT = 1920
DEFAULT_VIDEO_FPS = 30
MIN_DURATION_FRAMES = 30
DEFAULT_RENDER_TIMEOUT_SECONDS = 900
BLINK_STAGGER_STEP_MS = 700
COMPOSITION_ENTRY = "src/index.ts"
COMPOSITION_ID = "ShortsEpisode"

CommandRunner = Callable[..., subprocess.CompletedProcess[str]]

def build_remotion_props(
    request: RenderEpisodeRequest,
    fps: int = DEFAULT_VIDEO_FPS,
    width: int = DEFAULT_VIDEO_WIDTH,
    height: int = DEFAULT_VIDEO_HEIGHT,
) -> dict[str, Any]:
    """Serializa `RenderEpisodeRequest` no JSON `camelCase` da composição Remotion.

    Extrai o envelope RMS (`60ms`) de cada turno isolado e desloca tanto os
    keyframes de boca quanto os timestamps de palavras para o relógio absoluto
    do episódio (`turn.start_ms + offset`).
    """
    duration_in_frames = max(
        MIN_DURATION_FRAMES,
        math.ceil((request.master_duration_ms / 1000.0) * fps),
    )

    is_cinema_3d = request.full_video_path is not None
    serialized_turns: list[dict[str, Any]] = []
    for turn in request.turns:
        if is_cinema_3d:
            absolute_keyframes: list[dict[str, Any]] = []
        else:
            raw_keyframes = extract_mouth_keyframes(
                wav_path=turn.audio_path,
                blink_offset_ms=turn.turn_index * BLINK_STAGGER_STEP_MS,
            )
            absolute_keyframes = [
                {
                    "startMs": turn.start_ms + keyframe.start_ms,
                    "endMs": turn.start_ms + keyframe.end_ms,
                    "mouthState": keyframe.mouth_state,
                    "isBlinking": keyframe.is_blinking,
                }
                for keyframe in raw_keyframes
            ]
        absolute_words = [
            {
                "word": aligned_word.word,
                "startMs": turn.start_ms + aligned_word.start_ms,
                "endMs": turn.start_ms + aligned_word.end_ms,
            }
            for aligned_word in turn.words
        ]
        cutaway_payload = (
            {
                "speaker": turn.reaction_cutaway.speaker,
                "emotion": turn.reaction_cutaway.emotion,
                "durationMs": turn.reaction_cutaway.duration_ms,
            }
            if turn.reaction_cutaway is not None
            else None
        )
        serialized_turns.append(
            {
                "turnIndex": turn.turn_index,
                "speaker": turn.speaker,
                "emotion": turn.emotion,
                "startMs": turn.start_ms,
                "endMs": turn.end_ms,
                "cameraShot": turn.camera_shot,
                "sfx": turn.sfx,
                "reactionCutaway": cutaway_payload,
                "mouthKeyframes": absolute_keyframes,
                "words": absolute_words,
            }
        )

    return {
        "episodeKey": request.episode_key,
        "locale": request.locale,
        "headlineCard": request.headline_card,
        "masterAudioFile": "master.wav",
        "fullVideoFile": "veo_full.mp4" if is_cinema_3d else None,
        "partNumber": request.part_number,
        "showHeadlineCard": request.show_headline_card,
        "showSubtitles": request.show_subtitles,
        "newsCard": {
            "sourceName": request.news_source_name or "Portal",
            "sourceDomain": request.news_source_domain or "news",
            "originalTitle": request.news_original_title or request.headline_card,
            "publishedLabel": request.news_published_label or "",
            "previewImageFile": (
                "news_preview.jpg" if request.news_preview_image_path is not None else None
            ),
        },
        "speakerDisplayNames": request.speaker_display_names,
        "durationInFrames": duration_in_frames,
        "fps": fps,
        "width": width,
        "height": height,
        "turns": serialized_turns,
    }


def stage_public_assets(
    master_wav_path: Path,
    asset_pack: CharacterAssetPack,
    public_dir: Path,
    allow_placeholders: bool = True,
    news_preview_image_path: Path | None = None,
    full_video_path: Path | None = None,
) -> None:
    """Copia `master.wav`, preview de notícia e vídeo 3D ou sprites para `--public-dir`."""
    public_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(master_wav_path, public_dir / "master.wav")
    if news_preview_image_path is not None and news_preview_image_path.exists():
        shutil.copy2(news_preview_image_path, public_dir / "news_preview.jpg")

    if full_video_path is not None:
        if not full_video_path.exists():
            raise FileNotFoundError(f"Full Cinema 3D video not found: '{full_video_path}'.")
        shutil.copy2(full_video_path, public_dir / "veo_full.mp4")
        return

    if allow_placeholders:
        asset_pack.ensure_placeholder_pack()
    else:
        missing_sprites = asset_pack.find_missing_sprites()
        if missing_sprites:
            raise FileNotFoundError(
                f"Missing {len(missing_sprites)} sprite files in '{asset_pack.assets_root}'."
            )

    shutil.copytree(asset_pack.assets_root, public_dir / "sprites", dirs_exist_ok=True)

class RemotionVisualRenderer:
    """Implementação de `VisualRenderer` usando Remotion 4 + H.264 alta qualidade."""

    def __init__(
        self,
        renderer_dir: Path = Path("renderer"),
        asset_pack: CharacterAssetPack | None = None,
        allow_placeholders: bool = True,
        fps: int = DEFAULT_VIDEO_FPS,
        crf: int = 18,
        timeout_seconds: int = DEFAULT_RENDER_TIMEOUT_SECONDS,
        command_runner: CommandRunner = subprocess.run,
    ) -> None:
        """Configura diretório do projeto Remotion, Asset Pack, CRF e executor CLI."""
        self.renderer_name = "remotion_3d_reactive"
        self.renderer_dir = renderer_dir.resolve()
        self.asset_pack = asset_pack or CharacterAssetPack()
        self.allow_placeholders = allow_placeholders
        self.fps = fps
        self.crf = crf
        self.timeout_seconds = timeout_seconds
        self._run_command = command_runner

    def render_episode(self, request: RenderEpisodeRequest) -> RenderedVideoResult:
        """Prepara assets/props temporários, aciona `npx remotion render` e valida saída."""
        if not self.renderer_dir.exists():
            raise ProviderCallError(
                provider_name=self.renderer_name,
                message=f"Remotion project directory not found: '{self.renderer_dir}'.",
            )
        if not request.master_wav_path.exists():
            raise ProviderCallError(
                provider_name=self.renderer_name,
                message=f"Master audio file not found: '{request.master_wav_path}'.",
            )

        output_mp4_path = request.output_mp4_path.resolve()
        output_mp4_path.parent.mkdir(parents=True, exist_ok=True)

        props_payload = build_remotion_props(
            request=request,
            fps=self.fps,
            width=DEFAULT_VIDEO_WIDTH,
            height=DEFAULT_VIDEO_HEIGHT,
        )

        with tempfile.TemporaryDirectory(prefix="ase_remotion_") as staging_root_str:
            staging_root = Path(staging_root_str).resolve()
            public_dir = staging_root / "public"
            props_file = staging_root / "render_props.json"

            stage_public_assets(
                master_wav_path=request.master_wav_path,
                asset_pack=self.asset_pack,
                public_dir=public_dir,
                allow_placeholders=self.allow_placeholders,
                news_preview_image_path=request.news_preview_image_path,
                full_video_path=request.full_video_path,
            )
            props_file.write_text(
                json.dumps(props_payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

            command = [
                "npx",
                "remotion",
                "render",
                COMPOSITION_ENTRY,
                COMPOSITION_ID,
                str(output_mp4_path),
                "--props",
                str(props_file),
                "--public-dir",
                str(public_dir),
                "--codec",
                "h264",
                "--crf",
                str(self.crf),
                "--pixel-format",
                "yuv420p",
                "--audio-codec",
                "aac",
                "--audio-bitrate",
                "192k",
            ]
            try:
                completed = self._run_command(
                    command,
                    cwd=str(self.renderer_dir),
                    capture_output=True,
                    text=True,
                    timeout=self.timeout_seconds,
                    check=False,
                )
            except (OSError, subprocess.TimeoutExpired) as process_error:
                raise ProviderCallError(
                    provider_name=self.renderer_name,
                    message=f"Remotion process failed to run: {process_error}",
                ) from process_error

            if completed.returncode != 0 or not output_mp4_path.exists():
                stderr_tail = (completed.stderr or completed.stdout or "")[-500:]
                raise ProviderCallError(
                    provider_name=self.renderer_name,
                    message=f"Remotion render exited {completed.returncode}: {stderr_tail}",
                )

        return RenderedVideoResult(
            video_path=output_mp4_path,
            renderer_name=self.renderer_name,
            duration_ms=request.master_duration_ms,
            width=DEFAULT_VIDEO_WIDTH,
            height=DEFAULT_VIDEO_HEIGHT,
            fps=self.fps,
            cost_micros=0,
        )