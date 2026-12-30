"""Resource HTTP para fila assíncrona, montagem e preview de vídeos Veo Studio."""

import re
import shutil
from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import File, Form, UploadFile, status
from fastapi.responses import FileResponse, JSONResponse

from src.database import get_current_context
from src.engines.veo_job_queue import (
    enqueue_veo_job,
    read_veo_job,
    requeue_failed_veo_job,
)
from src.engines.veo_slot_store import (
    MAX_SLOT_INDEX,
    delete_veo_slot,
    get_veo_slot_file_path,
    list_veo_slots_summary,
    resolve_ordered_slot_clips,
    save_veo_slot,
)
from src.errors import EpisodeNotFound, InvalidEpisodeTransition
from src.models.episode import Episode
from src.repositories.episode_repository import EpisodeRepository

SAFE_EPISODE_KEY_RE = re.compile(r"^[A-Za-z0-9._-]+$")
DEFAULT_STORAGE_ROOT = Path("storage")
DEFAULT_ASSETS_ROOT = Path("assets")
CHARACTER_SHEET_FILES: dict[str, str] = {
    "intelectual": "enzo.jpeg",
    "ira": "sol.jpeg",
    "caotico": "carlao.jpeg",
}


def _expected_shots_for_episode(episode: Episode) -> int:
    """Obtém quantidade esperada de shots a partir de `veo_shots` ou `turns`."""
    script_json = episode.script_json or {}
    veo_shots = script_json.get("veo_shots")
    if isinstance(veo_shots, list) and veo_shots:
        return len(veo_shots)
    turns = script_json.get("turns")
    if isinstance(turns, list):
        return len(turns)
    return 0


def _validate_episode_key(episode_key: str) -> None:
    """Rejeita `episode_key` com caracteres inseguros contra path traversal."""
    if not SAFE_EPISODE_KEY_RE.fullmatch(episode_key):
        raise EpisodeNotFound(
            description=f"Invalid episode key '{episode_key}'.",
            translation="Chave de episódio inválida.",
        )


def _validate_slot_index(shot_index: int) -> None:
    """Restringe o índice do slot à faixa operacional segura (`0..MAX_SLOT_INDEX`)."""
    if shot_index < 0 or shot_index > MAX_SLOT_INDEX:
        raise InvalidEpisodeTransition(
            description=f"shot_index must be between 0 and {MAX_SLOT_INDEX}.",
            translation=f"O índice do slot deve estar entre 0 e {MAX_SLOT_INDEX}.",
        )


class VeoResource:
    """Porta de entrada HTTP para upload por slot, fila de montagem, fichas e preview."""

    def on_get_slots(self, episode_key: str) -> JSONResponse:
        """Retorna os slots persistidos e a duração total real do episódio."""
        _validate_episode_key(episode_key)
        episode = EpisodeRepository(get_current_context()).get_by_key(episode_key)
        if episode is None:
            raise EpisodeNotFound(
                description=f"Episode '{episode_key}' was not found.",
                translation=f"O episódio '{episode_key}' não foi encontrado.",
            )
        summary = list_veo_slots_summary(
            episode_key=episode_key,
            expected_shots=_expected_shots_for_episode(episode),
            storage_root=DEFAULT_STORAGE_ROOT,
        )
        return JSONResponse(content=summary, status_code=status.HTTP_200_OK)

    async def on_put_slot(
        self,
        episode_key: str,
        shot_index: int,
        clip: Annotated[UploadFile, File(...)],
    ) -> JSONResponse:
        """Salva ou substitui o clipe MP4 de um slot específico (`shot_index`)."""
        _validate_episode_key(episode_key)
        _validate_slot_index(shot_index)
        episode = EpisodeRepository(get_current_context()).get_by_key(episode_key)
        if episode is None:
            raise EpisodeNotFound(
                description=f"Episode '{episode_key}' was not found.",
                translation=f"O episódio '{episode_key}' não foi encontrado.",
            )
        save_veo_slot(
            episode_key=episode_key,
            shot_index=shot_index,
            source_file=clip.file,
            original_filename=clip.filename or f"shot_{shot_index:02d}.mp4",
            storage_root=DEFAULT_STORAGE_ROOT,
        )
        summary = list_veo_slots_summary(
            episode_key=episode_key,
            expected_shots=_expected_shots_for_episode(episode),
            storage_root=DEFAULT_STORAGE_ROOT,
        )
        return JSONResponse(content=summary, status_code=status.HTTP_200_OK)

    def on_delete_slot(self, episode_key: str, shot_index: int) -> JSONResponse:
        """Remove um slot MP4 persistido e devolve o resumo atualizado."""
        _validate_episode_key(episode_key)
        _validate_slot_index(shot_index)
        episode = EpisodeRepository(get_current_context()).get_by_key(episode_key)
        if episode is None:
            raise EpisodeNotFound(
                description=f"Episode '{episode_key}' was not found.",
                translation=f"O episódio '{episode_key}' não foi encontrado.",
            )
        delete_veo_slot(
            episode_key=episode_key,
            shot_index=shot_index,
            storage_root=DEFAULT_STORAGE_ROOT,
        )
        summary = list_veo_slots_summary(
            episode_key=episode_key,
            expected_shots=_expected_shots_for_episode(episode),
            storage_root=DEFAULT_STORAGE_ROOT,
        )
        return JSONResponse(content=summary, status_code=status.HTTP_200_OK)

    def on_get_slot_file(self, episode_key: str, shot_index: int) -> FileResponse:
        """Serve o clipe MP4 persistido de um slot para preview inline no Studio."""
        _validate_episode_key(episode_key)
        _validate_slot_index(shot_index)
        slot_path = get_veo_slot_file_path(
            episode_key=episode_key,
            shot_index=shot_index,
            storage_root=DEFAULT_STORAGE_ROOT,
        )
        if slot_path is None:
            raise EpisodeNotFound(
                description=f"Slot {shot_index} for '{episode_key}' was not found.",
                translation=f"Slot {shot_index} do episódio '{episode_key}' não encontrado.",
            )
        return FileResponse(
            path=slot_path,
            media_type="video/mp4",
            filename=f"{episode_key}_shot_{shot_index:02d}.mp4",
        )

    def on_get_character_sheet(self, persona_id: str) -> FileResponse:
        """Serve a ficha de referência 3D da persona a partir de whitelist fechada."""
        filename = CHARACTER_SHEET_FILES.get(persona_id)
        if filename is None:
            raise EpisodeNotFound(
                description=f"Character sheet for persona '{persona_id}' was not found.",
                translation=f"Ficha de personagem '{persona_id}' não encontrada.",
            )
        sheets_root = (DEFAULT_ASSETS_ROOT / "scenes_3d" / "character_sheets").resolve()
        sheet_path = (sheets_root / filename).resolve()
        if not str(sheet_path).startswith(f"{sheets_root}/") or not sheet_path.is_file():
            raise EpisodeNotFound(
                description=f"Character sheet file '{filename}' is not available on disk.",
                translation=f"Arquivo da ficha '{filename}' não encontrado no servidor.",
            )
        return FileResponse(
            path=sheet_path,
            media_type="image/jpeg",
            filename=filename,
        )

    async def on_post_assemble(
        self,
        episode_key: str,
        clips: Annotated[list[UploadFile] | None, File()] = None,
        bgm_mood: Annotated[str | None, Form()] = None,
        include_bgm: Annotated[bool, Form()] = True,
        show_headline_card: Annotated[bool, Form()] = True,
        show_subtitles: Annotated[bool, Form()] = True,
        part_number: Annotated[int | None, Form()] = None,
        auto_trim_silence: Annotated[bool, Form()] = True,
        submit_for_approval: Annotated[bool, Form()] = True,
        sync: Annotated[bool, Form()] = False,
    ) -> JSONResponse:
        """Processa `POST /veo/episode/{episode_key}/assemble` (slots ou upload direto)."""
        _validate_episode_key(episode_key)
        if part_number not in (None, 0, 1, 2):
            raise InvalidEpisodeTransition(
                description="part_number must be 0 (none), 1, 2, or omitted.",
                translation="O número da parte deve ser 0 (sem selo), 1, 2 ou vazio.",
            )

        context = get_current_context()
        if EpisodeRepository(context).get_by_key(episode_key) is None:
            raise EpisodeNotFound(
                description=f"Episode '{episode_key}' was not found.",
                translation=f"O episódio '{episode_key}' não foi encontrado.",
            )

        resolved_part: Literal[0, 1, 2] | None = (
            0
            if part_number == 0
            else 1
            if part_number == 1
            else 2
            if part_number == 2
            else None
        )
        job_id = uuid4().hex[:12]
        upload_dir: Path | None = None
        shot_indices: list[int] | None = None

        if clips:
            upload_dir = DEFAULT_STORAGE_ROOT / "episodes" / episode_key / "veo_uploads" / job_id
            upload_dir.mkdir(parents=True, exist_ok=True)
            saved_paths: list[Path] = []
            for idx, upload in enumerate(clips):
                dest_path = upload_dir / f"{idx:02d}.mp4"
                with dest_path.open("wb") as target_file:
                    shutil.copyfileobj(upload.file, target_file)
                saved_paths.append(dest_path)
        else:
            ordered_slots = resolve_ordered_slot_clips(
                episode_key=episode_key,
                storage_root=DEFAULT_STORAGE_ROOT,
            )
            if not ordered_slots:
                raise InvalidEpisodeTransition(
                    description=(
                        "At least one Veo clip must be uploaded or saved in veo_slots."
                    ),
                    translation=(
                        "Envie pelo menos um clipe Veo (.mp4) ou preencha os slots antes "
                        "de montar."
                    ),
                )
            shot_indices = [idx for idx, _ in ordered_slots]
            saved_paths = [path for _, path in ordered_slots]

        options: dict[str, object] = {
            "bgm_mood": bgm_mood or None,
            "include_bgm": include_bgm,
            "show_headline_card": show_headline_card,
            "show_subtitles": show_subtitles,
            "part_number": resolved_part,
            "auto_trim_silence": auto_trim_silence,
            "submit_for_approval": submit_for_approval,
        }
        if shot_indices is not None:
            options["shot_indices"] = shot_indices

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
                    shot_indices=shot_indices,
                )
            finally:
                if upload_dir is not None:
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

        updated, error_code = requeue_failed_veo_job(
            episode_key,
            storage_root=DEFAULT_STORAGE_ROOT,
        )
        if error_code == "not_found" or updated is None:
            raise EpisodeNotFound(
                description=f"No Veo job found for '{episode_key}'.",
                translation=f"Nenhum job Veo encontrado para '{episode_key}'.",
            )
        if error_code == "not_failed":
            raise InvalidEpisodeTransition(
                description="Only FAILED jobs can be retried.",
                translation="Apenas jobs com status FAILED podem ser reenfileirados.",
            )
        if error_code == "clips_missing":
            raise InvalidEpisodeTransition(
                description="Uploaded clips are no longer on disk; please re-upload.",
                translation="Os clipes enviados não estão mais no disco; reenvie os arquivos.",
            )

        return JSONResponse(
            content={
                "job_id": updated.get("job_id"),
                "episode_key": episode_key,
                "status": "QUEUED",
                "clips_count": updated.get("clips_count"),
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
