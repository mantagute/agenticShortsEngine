"""Resource HTTP para fila assíncrona, montagem e preview de vídeos Veo Studio."""

import re
import shutil
from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import File, Form, UploadFile, status
from fastapi.responses import FileResponse, JSONResponse

from src.database import get_current_context
from src.engines.veo_job_queue import enqueue_veo_job, read_veo_job, update_veo_job
from src.errors import EpisodeNotFound, InvalidEpisodeTransition
from src.repositories.episode_repository import EpisodeRepository

SAFE_EPISODE_KEY_RE = re.compile(r"^[A-Za-z0-9._-]+$")
DEFAULT_STORAGE_ROOT = Path("storage")


class VeoResource:
    """Porta de entrada HTTP para upload de clipes Veo 3, status da fila e preview."""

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
        sync: Annotated[bool, Form()] = False,
    ) -> JSONResponse:
        """Processa `POST /veo/episode/{episode_key}/assemble` (assíncrono por padrão)."""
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

        context = get_current_context()
        if EpisodeRepository(context).get_by_key(episode_key) is None:
            raise EpisodeNotFound(
                description=f"Episode '{episode_key}' was not found.",
                translation=f"O episódio '{episode_key}' não foi encontrado.",
            )

        resolved_part: Literal[1, 2] | None = (
            1 if part_number == 1 else 2 if part_number == 2 else None
        )
        job_id = uuid4().hex[:12]
        upload_dir = DEFAULT_STORAGE_ROOT / "episodes" / episode_key / "veo_uploads" / job_id
        upload_dir.mkdir(parents=True, exist_ok=True)

        saved_paths: list[Path] = []
        for idx, upload in enumerate(clips):
            dest_path = upload_dir / f"{idx:02d}.mp4"
            with dest_path.open("wb") as target_file:
                shutil.copyfileobj(upload.file, target_file)
            saved_paths.append(dest_path)

        options = {
            "bgm_mood": bgm_mood or None,
            "include_bgm": include_bgm,
            "show_headline_card": show_headline_card,
            "show_subtitles": show_subtitles,
            "part_number": resolved_part,
            "auto_trim_silence": auto_trim_silence,
            "submit_for_approval": submit_for_approval,
        }

        if sync:
            from src.controllers.veo_controller import VeoController

            try:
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
            finally:
                shutil.rmtree(upload_dir, ignore_errors=True)
            return JSONResponse(
                content={
                    "job_id": job_id,
                    "episode_key": episode_key,
                    "status": "DONE",
                    "clips_count": len(saved_paths),
                    "result": result,
                    "error": None,
                },
                status_code=status.HTTP_200_OK,
            )

        manifest = enqueue_veo_job(
            episode_key=episode_key,
            clip_paths=saved_paths,
            options=options,
            storage_root=DEFAULT_STORAGE_ROOT,
            job_id=job_id,
        )
        return JSONResponse(
            content={
                "job_id": manifest["job_id"],
                "episode_key": episode_key,
                "status": "QUEUED",
                "clips_count": manifest["clips_count"],
                "result": None,
                "error": None,
                "status_url": f"/veo/episode/{episode_key}/status",
            },
            status_code=status.HTTP_202_ACCEPTED,
        )

    def on_get_status(self, episode_key: str) -> JSONResponse:
        """Retorna o status atual do job assíncrono de montagem Veo."""
        if not SAFE_EPISODE_KEY_RE.fullmatch(episode_key):
            raise EpisodeNotFound(
                description=f"Invalid episode key '{episode_key}'.",
                translation="Chave de episódio inválida.",
            )

        manifest = read_veo_job(episode_key, storage_root=DEFAULT_STORAGE_ROOT)
        if manifest is None:
            return JSONResponse(
                content={
                    "episode_key": episode_key,
                    "status": "IDLE",
                    "result": None,
                    "error": None,
                },
                status_code=status.HTTP_200_OK,
            )

        return JSONResponse(
            content={
                "job_id": manifest.get("job_id"),
                "episode_key": manifest.get("episode_key", episode_key),
                "status": manifest.get("status", "IDLE"),
                "clips_count": manifest.get("clips_count"),
                "created_at": manifest.get("created_at"),
                "updated_at": manifest.get("updated_at"),
                "result": manifest.get("result"),
                "error": manifest.get("error"),
            },
            status_code=status.HTTP_200_OK,
        )

    def on_post_retry(self, episode_key: str) -> JSONResponse:
        """Reenfileira um job Veo `FAILED` reaproveitando os clipes já salvos em disco."""
        if not SAFE_EPISODE_KEY_RE.fullmatch(episode_key):
            raise EpisodeNotFound(
                description=f"Invalid episode key '{episode_key}'.",
                translation="Chave de episódio inválida.",
            )

        manifest = read_veo_job(episode_key, storage_root=DEFAULT_STORAGE_ROOT)
        if manifest is None:
            raise EpisodeNotFound(
                description=f"No Veo job found for '{episode_key}'.",
                translation=f"Nenhum job Veo encontrado para '{episode_key}'.",
            )
        if manifest.get("status") != "FAILED":
            raise InvalidEpisodeTransition(
                description="Only FAILED jobs can be retried.",
                translation="Apenas jobs com status FAILED podem ser reenfileirados.",
            )

        clip_paths = [Path(str(path_str)) for path_str in manifest.get("clip_paths", [])]
        if not clip_paths or any(not clip_path.is_file() for clip_path in clip_paths):
            raise InvalidEpisodeTransition(
                description="Uploaded clips are no longer on disk; please re-upload.",
                translation="Os clipes enviados não estão mais no disco; reenvie os arquivos.",
            )

        updated = update_veo_job(
            episode_key,
            status="QUEUED",
            error=None,
            storage_root=DEFAULT_STORAGE_ROOT,
        )
        return JSONResponse(
            content={
                "job_id": updated.get("job_id") if updated else manifest.get("job_id"),
                "episode_key": episode_key,
                "status": "QUEUED",
                "clips_count": (
                    updated.get("clips_count") if updated else manifest.get("clips_count")
                ),
                "result": None,
                "error": None,
            },
            status_code=status.HTTP_202_ACCEPTED,
        )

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
