"""Engine local pura para higiene de disco de episódios finalizados."""

import shutil
from pathlib import Path


def purge_episode_storage(
    episode_key: str,
    storage_root: Path = Path("storage"),
) -> bool:
    """Remove o diretório `storage/episodes/<episode_key>` de forma segura."""
    episodes_root = (storage_root / "episodes").resolve()
    target_dir = (episodes_root / episode_key).resolve()
    if episodes_root not in target_dir.parents:
        raise ValueError(f"Unsafe episode storage path: '{target_dir}'.")
    if not target_dir.exists():
        return False

    shutil.rmtree(target_dir)
    return True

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