"""Engine local pura para higiene de disco de episódios finalizados."""

import shutil
from pathlib import Path


def purge_episode_storage(
    episode_key: str,
    storage_root: Path = Path("storage"),
) -> bool:
    """Remove `storage/episodes/<key>` e o manifest `storage/veo_jobs/<key>.json`."""
    episodes_root = (storage_root / "episodes").resolve()
    target_dir = (episodes_root / episode_key).resolve()
    if episodes_root not in target_dir.parents:
        raise ValueError(f"Unsafe episode storage path: '{target_dir}'.")

    veo_jobs_root = (storage_root / "veo_jobs").resolve()
    job_manifest = (veo_jobs_root / f"{episode_key}.json").resolve()
    if veo_jobs_root not in job_manifest.parents:
        raise ValueError(f"Unsafe veo job manifest path: '{job_manifest}'.")

    removed_any = False
    if target_dir.exists():
        shutil.rmtree(target_dir)
        removed_any = True
    if job_manifest.is_file():
        job_manifest.unlink()
        removed_any = True
    return removed_any

def cleanup_expired_episode_dirs(
    expired_keys: list[str],
    storage_root: Path = Path("storage"),
) -> list[str]:
    """Remove pastas de episódios expirados e retorna as chaves efetivamente limpas."""
    removed: list[str] = []
    for episode_key in expired_keys:
        if purge_episode_storage(episode_key, storage_root=storage_root):
            removed.append(episode_key)
    return removed