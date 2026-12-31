"""Fila assíncrona em disco compartilhado (`storage/veo_jobs/`) para montagem Veo.

Desacopla o container leve `api` (que só recebe o upload multipart e responde
`202 Accepted`) do container `pipeline-worker` (que possui `ffmpeg`, Node.js e
Remotion/Chromium para renderizar o MP4 final sem estourar timeout HTTP).
"""

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

VEO_JOBS_DIRNAME = "veo_jobs"
JobStatus = Literal["IDLE", "QUEUED", "PROCESSING", "DONE", "FAILED"]


def _jobs_dir(storage_root: Path) -> Path:
    """Retorna (sempre criando se necessário) o diretório de manifests da fila."""
    directory = storage_root / VEO_JOBS_DIRNAME
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def _job_file_path(episode_key: str, storage_root: Path) -> Path:
    """Retorna o caminho do manifest JSON associado ao episódio."""
    return _jobs_dir(storage_root) / f"{episode_key}.json"


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    """Grava JSON de forma atômica via arquivo temporário + `os.replace`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(".json.tmp")
    tmp_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    os.replace(tmp_path, path)


def _now_iso() -> str:
    """Retorna timestamp UTC atual em formato ISO-8601."""
    return datetime.now(UTC).isoformat()


def enqueue_veo_job(
    episode_key: str,
    clip_paths: list[Path],
    options: dict[str, Any],
    storage_root: Path = Path("storage"),
    job_id: str | None = None,
) -> dict[str, Any]:
    """Cria ou substitui um job `QUEUED` em `storage/veo_jobs/{episode_key}.json`."""
    timestamp = _now_iso()
    manifest: dict[str, Any] = {
        "job_id": job_id or uuid4().hex[:12],
        "episode_key": episode_key,
        "status": "QUEUED",
        "clips_count": len(clip_paths),
        "clip_paths": [str(path) for path in clip_paths],
        "options": options,
        "created_at": timestamp,
        "updated_at": timestamp,
        "result": None,
        "error": None,
    }
    _write_json_atomic(_job_file_path(episode_key, storage_root), manifest)
    return manifest


def read_veo_job(
    episode_key: str,
    storage_root: Path = Path("storage"),
) -> dict[str, Any] | None:
    """Lê o manifest de job Veo do episódio ou retorna `None` se inexistente."""
    path = _job_file_path(episode_key, storage_root)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def list_queued_veo_jobs(
    storage_root: Path = Path("storage"),
) -> list[dict[str, Any]]:
    """Lista todos os jobs `QUEUED` em ordem FIFO (`created_at`)."""
    jobs_directory = _jobs_dir(storage_root)
    queued: list[dict[str, Any]] = []
    for candidate in sorted(jobs_directory.glob("*.json")):
        try:
            data = json.loads(candidate.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(data, dict) and data.get("status") == "QUEUED":
            queued.append(data)
    queued.sort(key=lambda item: str(item.get("created_at", "")))
    return queued


def update_veo_job(
    episode_key: str,
    status: JobStatus,
    result: dict[str, Any] | None = None,
    error: str | None = None,
    storage_root: Path = Path("storage"),
) -> dict[str, Any] | None:
    """Atualiza status, resultado ou erro do manifest existente de forma atômica."""
    manifest = read_veo_job(episode_key, storage_root=storage_root)
    if manifest is None:
        return None
    manifest["status"] = status
    manifest["updated_at"] = _now_iso()
    if result is not None:
        manifest["result"] = result
    manifest["error"] = error
    _write_json_atomic(_job_file_path(episode_key, storage_root), manifest)
    return manifest


def requeue_failed_veo_job(
    episode_key: str,
    storage_root: Path = Path("storage"),
) -> tuple[dict[str, Any] | None, str | None]:
    """Reenfileira job `FAILED` se os clipes continuarem salvos em disco.

    Retorna `(manifest, None)` em caso de sucesso ou `(None, reason_code)` onde
    `reason_code` é `"not_found"`, `"not_failed"` ou `"clips_missing"`.
    """
    manifest = read_veo_job(episode_key, storage_root=storage_root)
    if manifest is None:
        return None, "not_found"
    if manifest.get("status") != "FAILED":
        return None, "not_failed"

    clip_paths = [Path(str(path_str)) for path_str in manifest.get("clip_paths", [])]
    if not clip_paths or any(not clip_path.is_file() for clip_path in clip_paths):
        return None, "clips_missing"

    updated = update_veo_job(
        episode_key,
        status="QUEUED",
        error=None,
        storage_root=storage_root,
    )
    return updated or manifest, None


def recover_interrupted_veo_jobs(
    storage_root: Path = Path("storage"),
) -> list[dict[str, str]]:
    """Recupera jobs presos em `PROCESSING` após reinício/deploy do worker.

    Jobs com todos os clipes ainda presentes em disco voltam para `QUEUED`;
    jobs sem clipes válidos são marcados como `FAILED` para não ficarem presos.
    """
    jobs_directory = _jobs_dir(storage_root)
    recovered: list[dict[str, str]] = []
    for candidate in sorted(jobs_directory.glob("*.json")):
        try:
            data = json.loads(candidate.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(data, dict) or data.get("status") != "PROCESSING":
            continue
        episode_key = str(data.get("episode_key", "")).strip()
        if not episode_key:
            continue

        clip_paths = [Path(str(path_str)) for path_str in data.get("clip_paths", [])]
        if clip_paths and all(clip_path.is_file() for clip_path in clip_paths):
            update_veo_job(
                episode_key,
                status="QUEUED",
                error=None,
                storage_root=storage_root,
            )
            recovered.append(
                {
                    "episode_key": episode_key,
                    "status": "QUEUED",
                    "reason": "interrupted_processing",
                }
            )
        else:
            update_veo_job(
                episode_key,
                status="FAILED",
                error="Interrupted during worker restart and source clips are missing.",
                storage_root=storage_root,
            )
            recovered.append(
                {
                    "episode_key": episode_key,
                    "status": "FAILED",
                    "reason": "clips_missing",
                }
            )
    return recovered
