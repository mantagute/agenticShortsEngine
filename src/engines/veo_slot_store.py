"""Armazenamento persistido por slot (`veo_slots/`) para clipes Veo 3.

Usa exclusivamente a biblioteca padrão Python para funcionar dentro da imagem
leve `api` (sem `ffmpeg`, `Pillow` ou `numpy`), permitindo subir, inspecionar,
previewar e substituir shots individuais no Veo Studio antes da montagem final.
"""

import json
import os
import shutil
import struct
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

VEO_SLOTS_DIRNAME = "veo_slots"
MANIFEST_FILENAME = "manifest.json"
TIKTOK_MONETIZABLE_MS = 60_000
MAX_SLOT_INDEX = 30


def _slots_dir(episode_key: str, storage_root: Path) -> Path:
    """Retorna o diretório de slots do episódio em `storage/episodes/{key}/veo_slots`."""
    return storage_root / "episodes" / episode_key / VEO_SLOTS_DIRNAME


def _manifest_path(episode_key: str, storage_root: Path) -> Path:
    """Retorna o caminho do manifest JSON de slots do episódio."""
    return _slots_dir(episode_key, storage_root) / MANIFEST_FILENAME


def _slot_filename(shot_index: int) -> str:
    """Formata o nome determinístico do arquivo MP4 de um slot."""
    return f"shot_{shot_index:02d}.mp4"


def _now_iso() -> str:
    """Retorna o timestamp UTC atual em ISO-8601."""
    return datetime.now(UTC).isoformat()


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    """Grava JSON atomicamente via arquivo temporário + `os.replace`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(".json.tmp")
    tmp_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    os.replace(tmp_path, path)


def _read_manifest(episode_key: str, storage_root: Path) -> dict[str, dict[str, Any]]:
    """Lê `manifest.json` indexado por string de `shot_index` (tolerando ausência/corrupção)."""
    path = _manifest_path(episode_key, storage_root)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(data, dict):
        return {}
    raw_slots = data.get("slots")
    return dict(raw_slots) if isinstance(raw_slots, dict) else {}


def _write_manifest(
    episode_key: str,
    slots: dict[str, dict[str, Any]],
    storage_root: Path,
) -> None:
    """Persiste o mapa completo de slots em `manifest.json` de forma atômica."""
    _write_json_atomic(
        _manifest_path(episode_key, storage_root),
        {"episode_key": episode_key, "updated_at": _now_iso(), "slots": slots},
    )


def _parse_isobmff_mvhd_duration_ms(mp4_path: Path) -> int | None:
    """Extrai duração em ms do box `moov -> mvhd` (v0/v1) sem dependências externas."""
    try:
        file_size = mp4_path.stat().st_size
        with mp4_path.open("rb") as stream:
            offset = 0
            while offset + 8 <= file_size:
                stream.seek(offset)
                header = stream.read(8)
                if len(header) < 8:
                    return None
                box_size, box_type = struct.unpack(">I4s", header)
                header_len = 8
                if box_size == 1:
                    ext = stream.read(8)
                    if len(ext) < 8:
                        return None
                    box_size = struct.unpack(">Q", ext)[0]
                    header_len = 16
                elif box_size == 0:
                    box_size = file_size - offset

                if box_size < header_len:
                    return None

                if box_type == b"moov":
                    moov_end = min(file_size, offset + box_size)
                    child_offset = offset + header_len
                    while child_offset + 8 <= moov_end:
                        stream.seek(child_offset)
                        child_header = stream.read(8)
                        if len(child_header) < 8:
                            return None
                        child_size, child_type = struct.unpack(">I4s", child_header)
                        child_header_len = 8
                        if child_size == 1:
                            ext_child = stream.read(8)
                            if len(ext_child) < 8:
                                return None
                            child_size = struct.unpack(">Q", ext_child)[0]
                            child_header_len = 16
                        elif child_size == 0:
                            child_size = moov_end - child_offset

                        if child_size < child_header_len:
                            return None

                        if child_type == b"mvhd":
                            payload_len = child_size - child_header_len
                            if payload_len < 20:
                                return None
                            payload = stream.read(min(32, payload_len))
                            if len(payload) < 20:
                                return None
                            version = payload[0]
                            if version == 0:
                                timescale, duration = struct.unpack(">II", payload[12:20])
                            elif version == 1 and len(payload) >= 32:
                                timescale, duration = struct.unpack(">IQ", payload[20:32])
                            else:
                                return None
                            if timescale <= 0:
                                return None
                            return max(1, round((duration / timescale) * 1000))

                        child_offset += child_size
                    return None

                offset += box_size
    except OSError:
        return None
    return None


def probe_mp4_duration_ms(mp4_path: Path) -> int | None:
    """Mede a duração de um MP4 em ms via parser ISO BMFF puro, com fallback `ffprobe`."""
    if not mp4_path.is_file():
        return None

    parsed = _parse_isobmff_mvhd_duration_ms(mp4_path)
    if parsed is not None:
        return parsed

    ffprobe_bin = shutil.which("ffprobe")
    if ffprobe_bin is None:
        return None

    try:
        completed = subprocess.run(
            [
                ffprobe_bin,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(mp4_path),
            ],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None

    if completed.returncode != 0:
        return None
    try:
        seconds = float(completed.stdout.strip())
    except ValueError:
        return None
    return max(1, round(seconds * 1000)) if seconds > 0 else None


def save_veo_slot(
    episode_key: str,
    shot_index: int,
    source_file: Any,
    original_filename: str,
    storage_root: Path = Path("storage"),
) -> dict[str, Any]:
    """Salva ou substitui atomicamente o MP4 do slot `shot_index` e atualiza o manifest."""
    directory = _slots_dir(episode_key, storage_root)
    directory.mkdir(parents=True, exist_ok=True)
    filename = _slot_filename(shot_index)
    dest_path = directory / filename
    tmp_path = directory / f"{filename}.tmp"

    try:
        with tmp_path.open("wb") as target_file:
            shutil.copyfileobj(source_file, target_file)
        os.replace(tmp_path, dest_path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise

    entry: dict[str, Any] = {
        "shot_index": shot_index,
        "filename": filename,
        "original_filename": Path(original_filename).name or filename,
        "size_bytes": dest_path.stat().st_size,
        "duration_ms": probe_mp4_duration_ms(dest_path),
        "uploaded_at": _now_iso(),
    }
    slots = _read_manifest(episode_key, storage_root)
    slots[str(shot_index)] = entry
    _write_manifest(episode_key, slots, storage_root)
    return entry


def delete_veo_slot(
    episode_key: str,
    shot_index: int,
    storage_root: Path = Path("storage"),
) -> bool:
    """Remove o MP4 e a entrada do manifest para `shot_index` (retorna se existia)."""
    directory = _slots_dir(episode_key, storage_root)
    slot_path = directory / _slot_filename(shot_index)
    existed = slot_path.is_file()
    slot_path.unlink(missing_ok=True)

    slots = _read_manifest(episode_key, storage_root)
    if str(shot_index) in slots:
        slots.pop(str(shot_index), None)
        _write_manifest(episode_key, slots, storage_root)
        existed = True
    return existed


def get_veo_slot_file_path(
    episode_key: str,
    shot_index: int,
    storage_root: Path = Path("storage"),
) -> Path | None:
    """Retorna o caminho validado de um slot MP4 existente (proteção contra traversal)."""
    episodes_root = (storage_root / "episodes").resolve()
    slots_root = (episodes_root / episode_key / VEO_SLOTS_DIRNAME).resolve()
    if not str(slots_root).startswith(f"{episodes_root}/"):
        return None
    candidate = (slots_root / _slot_filename(shot_index)).resolve()
    if not str(candidate).startswith(f"{slots_root}/") or not candidate.is_file():
        return None
    return candidate


def list_veo_slots_summary(
    episode_key: str,
    expected_shots: int = 0,
    storage_root: Path = Path("storage"),
) -> dict[str, Any]:
    """Resume todos os slots presentes em disco, duração total e pendências."""
    directory = _slots_dir(episode_key, storage_root)
    manifest_slots = _read_manifest(episode_key, storage_root)

    entries: list[dict[str, Any]] = []
    present_indices: set[int] = set()
    total_duration_ms = 0

    for key, raw_entry in manifest_slots.items():
        if not isinstance(raw_entry, dict):
            continue
        try:
            idx = int(raw_entry.get("shot_index", key))
        except (TypeError, ValueError):
            continue
        filename = _slot_filename(idx)
        slot_path = directory / filename
        if not slot_path.is_file():
            continue

        raw_duration = raw_entry.get("duration_ms")
        duration_ms = int(raw_duration) if isinstance(raw_duration, (int, float)) else None
        if duration_ms is not None and duration_ms > 0:
            total_duration_ms += duration_ms
        present_indices.add(idx)
        entries.append(
            {
                "shot_index": idx,
                "filename": filename,
                "original_filename": str(raw_entry.get("original_filename") or filename),
                "size_bytes": slot_path.stat().st_size,
                "duration_ms": duration_ms,
                "uploaded_at": raw_entry.get("uploaded_at"),
                "preview_url": f"/veo/episode/{episode_key}/slots/{idx}/file",
            }
        )

    entries.sort(key=lambda item: int(item["shot_index"]))
    missing_indices = [
        idx for idx in range(max(0, expected_shots)) if idx not in present_indices
    ]
    return {
        "episode_key": episode_key,
        "expected_shots": max(0, expected_shots),
        "uploaded_count": len(entries),
        "total_duration_ms": total_duration_ms,
        "tiktok_monetizable": total_duration_ms >= TIKTOK_MONETIZABLE_MS,
        "missing_shot_indices": missing_indices,
        "slots": entries,
    }


def resolve_ordered_slot_clips(
    episode_key: str,
    storage_root: Path = Path("storage"),
) -> list[tuple[int, Path]]:
    """Retorna pares `(shot_index, path)` ordenados para os slots salvos em disco."""
    directory = _slots_dir(episode_key, storage_root)
    if not directory.is_dir():
        return []
    summary = list_veo_slots_summary(episode_key, expected_shots=0, storage_root=storage_root)
    ordered: list[tuple[int, Path]] = []
    for item in summary["slots"]:
        idx = int(item["shot_index"])
        slot_path = directory / _slot_filename(idx)
        if slot_path.is_file():
            ordered.append((idx, slot_path))
    return ordered
