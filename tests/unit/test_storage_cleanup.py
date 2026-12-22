"""Testes unitários offline da engine de limpeza de storage."""

from pathlib import Path

import pytest

from src.engines.storage_cleanup import cleanup_expired_episode_dirs, purge_episode_storage


def test_purge_episode_storage_removes_existing_dir_and_is_idempotent(tmp_path: Path) -> None:
    """Remove o diretório do episódio na 1ª chamada e retorna `False` na 2ª."""
    episode_dir = tmp_path / "episodes" / "ep-1"
    episode_dir.mkdir(parents=True)
    (episode_dir / "final.mp4").write_bytes(b"mp4-stub")

    assert purge_episode_storage("ep-1", tmp_path) is True
    assert not episode_dir.exists()
    assert purge_episode_storage("ep-1", tmp_path) is False


def test_purge_episode_storage_blocks_path_traversal(tmp_path: Path) -> None:
    """Recusa chaves com traversal (`..`) para nunca apagar fora de `storage/episodes`."""
    with pytest.raises(ValueError, match="Unsafe episode storage path"):
        purge_episode_storage("../outside", tmp_path)


def test_cleanup_expired_episode_dirs_returns_only_removed_keys(tmp_path: Path) -> None:
    """Retorna somente as chaves cujos diretórios realmente existiam em disco."""
    old_dir = tmp_path / "episodes" / "ep-old-1"
    old_dir.mkdir(parents=True)
    (old_dir / "master.wav").write_bytes(b"wav-stub")

    removed = cleanup_expired_episode_dirs(["ep-old-1", "ep-missing"], tmp_path)

    assert removed == ["ep-old-1"]
    assert not old_dir.exists()
