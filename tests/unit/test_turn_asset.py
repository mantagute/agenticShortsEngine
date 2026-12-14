"""Testes de Content-Addressed Storage (`EpisodeTurnAsset`) por SHA-256."""

from datetime import UTC, datetime
from hashlib import sha256
from uuid import uuid4

from src.database import Context, SessionLocal
from src.models.topic_status import TopicStatus
from src.repositories.episode_repository import EpisodeRepository
from src.repositories.topic_repository import TopicRepository
from src.repositories.turn_asset_repository import TurnAssetRepository


def test_turn_asset_preserves_cache_on_same_text_and_invalidates_only_edited_turn() -> None:
    """Garante cache hit quando o texto não muda e invalidação isolada na edição."""
    database_session = SessionLocal()
    context = Context(request_id="test-turn-asset", db_session=database_session)
    try:
        topic = TopicRepository(context).create(
            topic_data={
                "title": "Teste de cache por hash de turno de audio",
                "summary": "Verifica invalidacao seletiva apenas do turno alterado.",
                "source_urls": ["https://exemplo.com/cache-turno"],
                "verified_facts": ["Fato verificado para teste de repositorio."],
                "published_at": datetime.now(UTC),
                "max_age_hours": 36,
                "brand_safety_score": 0.95,
                "friction_score": 0.85,
                "global_appeal": True,
                "dedup_fingerprint": sha256(str(uuid4()).encode()).hexdigest(),
            },
            status_enumerator=TopicStatus.QUALIFIED,
        )
        episode = EpisodeRepository(context).create(
            topic_id=topic.id,
            locale="pt-BR",
            actor="pytest",
        )
        turn_repo = TurnAssetRepository(context)

        turn0 = turn_repo.sync_turn_metadata(episode.id, 0, "intelectual", "falando", "Fala zero")
        turn1 = turn_repo.sync_turn_metadata(episode.id, 1, "ira", "indignado", "Fala um original")

        turn_repo.save_audio_and_alignment(turn0, "storage/00.wav", 2400, {"words": []})
        turn_repo.save_audio_and_alignment(turn1, "storage/01.wav", 2800, {"words": []})

        # Sincronizar o turno 0 com o MESMO texto mantem audio_path intacto (cache hit).
        same_turn0 = turn_repo.sync_turn_metadata(
            episode.id, 0, "intelectual", "falando", "Fala zero"
        )
        assert same_turn0.audio_path == "storage/00.wav"
        assert same_turn0.duration_ms == 2400

        # Editar apenas o texto do turno 1 limpa so o turno 1, preservando o turno 0.
        edited_turn1 = turn_repo.sync_turn_metadata(
            episode.id, 1, "ira", "indignado", "Fala um editada pelo revisor"
        )
        assert edited_turn1.audio_path is None
        assert edited_turn1.duration_ms is None
        assert same_turn0.audio_path == "storage/00.wav"
    finally:
        database_session.rollback()
        database_session.close()