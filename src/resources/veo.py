"""Resource HTTP para montagem, pós-produção e preview de vídeos Veo Studio."""

import re
import shutil
import tempfile
from pathlib import Path
from typing import Annotated, Literal

from fastapi import File, Form, UploadFile, status
from fastapi.responses import FileResponse, JSONResponse

from src.controllers.veo_controller import VeoController
from src.errors import EpisodeNotFound, InvalidEpisodeTransition

SAFE_EPISODE_KEY_RE = re.compile(r"^[A-Za-z0-9._-]+$")
DEFAULT_STORAGE_ROOT = Path("storage")


class VeoResource:
    """Porta de entrada HTTP para upload de clipes Veo 3 e preview do MP4 final."""

    async def on_post_assemble(
        self,
        episode_key: str,
        clips: Annotated[list[UploadFile], File(...)],
        bgm_mood: Annotated[str | None, Form()] = None,
        include_bgm: Annotated[bool, Form()] = True,
        show_headline_card: Annotated[bool, Form()] = True,
        show_subtitles: Annotated[bool, Form()] = True,
        part_number: Annotated[int | None, Form()] = None,
        auto_trim_silence: Annotated[bool, Form()] = True,
        submit_for_approval: Annotated[bool, Form()] = True,
    ) -> JSONResponse:
        """Processa `POST /veo/episode/{episode_key}/assemble` via multipart."""
        if not SAFE_EPISODE_KEY_RE.fullmatch(episode_key):
            raise EpisodeNotFound(
                description=f"Invalid episode key '{episode_key}'.",
                translation="Chave de episódio inválida.",
            )
        if not clips:
            raise InvalidEpisodeTransition(
                description="At least one Veo clip must be uploaded.",
                translation="Envie pelo menos um clipe Veo (.mp4).",
            )
        if part_number not in (None, 1, 2):
            raise InvalidEpisodeTransition(
                description="part_number must be 1, 2, or omitted.",
                translation="O número da parte deve ser 1, 2 ou vazio.",
            )

        resolved_part: Literal[1, 2] | None = (
            1 if part_number == 1 else 2 if part_number == 2 else None
        )

        with tempfile.TemporaryDirectory(prefix="ase_veo_upload_") as upload_dir_str:
            upload_dir = Path(upload_dir_str)
            saved_paths: list[Path] = []
            for idx, upload in enumerate(clips):
                dest_path = upload_dir / f"{idx:02d}.mp4"
                with dest_path.open("wb") as target_file:
                    shutil.copyfileobj(upload.file, target_file)
                saved_paths.append(dest_path)

            controller = VeoController(storage_root=DEFAULT_STORAGE_ROOT)
            result = controller.assemble_episode_clips(
                episode_key=episode_key,
                clip_paths=saved_paths,
                bgm_mood=bgm_mood or None,
                include_bgm=include_bgm,
                show_headline_card=show_headline_card,
                show_subtitles=show_subtitles,
                part_number=resolved_part,
                auto_trim_silence=auto_trim_silence,
                submit_for_approval=submit_for_approval,
            )

        return JSONResponse(content=result, status_code=status.HTTP_200_OK)

    def on_get_preview(self, episode_key: str) -> FileResponse:
        """Serve `storage/episodes/{episode_key}/final.mp4` com bloqueio de traversal."""
        if not SAFE_EPISODE_KEY_RE.fullmatch(episode_key):
            raise EpisodeNotFound(
                description=f"Invalid episode key '{episode_key}'.",
                translation="Chave de episódio inválida.",
            )

        episodes_root = (DEFAULT_STORAGE_ROOT / "episodes").resolve()
        video_path = (episodes_root / episode_key / "final.mp4").resolve()
        if not str(video_path).startswith(f"{episodes_root}/") or not video_path.is_file():
            raise EpisodeNotFound(
                description=f"Rendered video for '{episode_key}' was not found.",
                translation=f"Vídeo renderizado do episódio '{episode_key}' não encontrado.",
            )

        return FileResponse(
            path=video_path,
            media_type="video/mp4",
            filename=f"{episode_key}.mp4",
        )
