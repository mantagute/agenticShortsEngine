"""Repositório de cache por conteúdo (`episode_turn_asset`) de cada turno."""

from hashlib import sha256
from typing import Any
from uuid import uuid4

from sqlalchemy import select

from src.database import Context
from src.models.turn_asset import EpisodeTurnAsset


def compute_turn_content_hash(
    speaker: str,
    emotion: str,
    text: str,
    voice_signature: str = "default",
) -> str:
    """Gera SHA-256 determinístico dos atributos que afetam o áudio/visual."""
    canonical = f"{speaker}|{emotion}|{voice_signature}|{text.strip()}"
    return sha256(canonical.encode("utf-8")).hexdigest()

class TurnAssetRepository:
    """Gerencia leitura, sincronização de hash e gravação de mídia por turno."""

    def __init__(self, request_context: Context) -> None:
        """Extrai a sessão SQLAlchemy ativa a partir do contexto."""
        if request_context.db_session is None:
            raise RuntimeError("Database session is not initialized in request context.")
        self.session = request_context.db_session

    def list_by_episode(self, episode_id: int) -> list[EpisodeTurnAsset]:
        """Retorna todos os turnos de um episódio ordenados por `turn_index`."""
        statement = (
            select(EpisodeTurnAsset)
            .where(EpisodeTurnAsset.episode_id == episode_id)
            .order_by(EpisodeTurnAsset.turn_index.asc())
        )
        return list(self.session.execute(statement).scalars().all())

    def get_by_episode_and_index(
        self,
        episode_id: int,
        turn_index: int,
    ) -> EpisodeTurnAsset | None:
        """Busca o asset de um turno específico pelo par `(episode_id, turn_index)`."""
        statement = select(EpisodeTurnAsset).where(
            EpisodeTurnAsset.episode_id == episode_id,
            EpisodeTurnAsset.turn_index == turn_index,
        )
        return self.session.execute(statement).scalar_one_or_none()

    def sync_turn_metadata(
        self,
        episode_id: int,
        turn_index: int,
        speaker: str,
        emotion: str,
        text: str,
        voice_signature: str = "default",
    ) -> EpisodeTurnAsset:
        """Cria ou atualiza o turno invalidando mídia apenas se o hash mudou."""
        new_hash = compute_turn_content_hash(speaker, emotion, text, voice_signature)
        asset = self.get_by_episode_and_index(episode_id, turn_index)

        if asset is None:
            asset = EpisodeTurnAsset(
                turn_asset_key=str(uuid4()),
                episode_id=episode_id,
                turn_index=turn_index,
                speaker=speaker,
                emotion=emotion,
                content_hash=new_hash,
            )
            self.session.add(asset)
        elif asset.content_hash != new_hash:
            asset.speaker = speaker
            asset.emotion = emotion
            asset.content_hash = new_hash
            asset.audio_path = None
            asset.alignment_json = None
            asset.visual_path = None
            asset.duration_ms = None

        self.session.flush()
        return asset

    def save_audio_and_alignment(
        self,
        asset: EpisodeTurnAsset,
        audio_path: str,
        duration_ms: int,
        alignment_json: dict[str, Any],
    ) -> EpisodeTurnAsset:
        """Registra o WAV processado, duração exata e timestamps pré-mix do turno."""
        asset.audio_path = audio_path
        asset.duration_ms = duration_ms
        asset.alignment_json = alignment_json
        self.session.flush()
        return asset