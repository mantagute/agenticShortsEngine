"""Testes de contrato HTTP e máquina de estados para o domínio `Episode`."""

from datetime import UTC, datetime
from hashlib import sha256
from uuid import uuid4

from fastapi.testclient import TestClient

from src.app import create_app
from src.config import get_settings
from src.constants import INTERNAL_TOKEN_HEADER
from src.database import Context, SessionLocal
from src.models.episode_status import EpisodeStatus
from src.repositories.episode_repository import EpisodeRepository

client = TestClient(create_app())


def _auth_headers() -> dict[str, str]:
    """Retorna o cabeçalho de autenticação interna válido para os testes."""
    return {INTERNAL_TOKEN_HEADER: get_settings().internal_token}


def _create_qualified_topic() -> str:
    """Cria uma pauta válida via API e devolve sua `topic_key`."""
    payload = {
        "title": "Big tech anuncia semana de 4 dias apenas para times de IA",
        "summary": "Anuncio gerou forte debate entre engenheiros e liderancas de produto.",
        "source_urls": ["https://exemplo.com/semana-4-dias-ia"],
        "verified_facts": ["Comunicado publicado oficialmente no blog da empresa."],
        "published_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "max_age_hours": 36,
        "brand_safety_score": 0.95,
        "friction_score": 0.90,
        "global_appeal": True,
        "dedup_fingerprint": sha256(str(uuid4()).encode()).hexdigest(),
    }
    response = client.post("/topic", json=payload, headers=_auth_headers())
    assert response.status_code == 201
    return response.json()["topic_key"]


def _force_episode_status(episode_key: str, target_status: str, attempts: int = 0) -> None:
    """Avança um episódio no banco para simular estágios intermediários nos testes."""
    database_session = SessionLocal()
    try:
        repository = EpisodeRepository(Context(request_id="test-setup", db_session=database_session))
        episode = repository.get_by_key(episode_key)
        assert episode is not None
        episode.attempts = attempts
        repository.update_status(
            episode=episode,
            new_status_enumerator=target_status,
            reason="Test setup transition",
            actor="pytest",
        )
        database_session.commit()
    finally:
        database_session.close()


def test_post_episode_get_by_key_and_list_happy_path() -> None:
    """Valida criação em `pt-BR` e `en-US`, trilha inicial de eventos e listagem."""
    topic_key = _create_qualified_topic()

    br_response = client.post(
        "/episode",
        json={"topic_key": topic_key, "locale": "pt-BR"},
        headers=_auth_headers(),
    )
    assert br_response.status_code == 201
    episode_key = br_response.json()["episode_key"]

    us_response = client.post(
        "/episode",
        json={"topic_key": topic_key, "locale": "en-US"},
        headers=_auth_headers(),
    )
    assert us_response.status_code == 201

    detail_response = client.get(f"/episode/{episode_key}", headers=_auth_headers())
    assert detail_response.status_code == 200
    body = detail_response.json()
    assert "id" not in body
    assert body["episode_key"] == episode_key
    assert body["topic_key"] == topic_key
    assert body["status"] == "IDEA_FETCHED"
    assert body["total_cost_usd"] == 0.0
    assert len(body["status_events"]) == 1
    assert body["status_events"][0]["from_status"] is None
    assert body["status_events"][0]["to_status"] == "IDEA_FETCHED"

    list_response = client.get("/episodes?locale=pt-BR&limit=20&page=1", headers=_auth_headers())
    assert list_response.status_code == 200
    assert episode_key in [item["episode_key"] for item in list_response.json()]


def test_post_episode_unknown_topic_returns_404() -> None:
    """Garante retorno HTTP 404 (`ASE001001`) quando `topic_key` não existe."""
    response = client.post(
        "/episode",
        json={"topic_key": str(uuid4()), "locale": "pt-BR"},
        headers=_auth_headers(),
    )
    assert response.status_code == 404
    assert response.json()["code"] == "ASE001001"


def test_post_episode_duplicate_topic_locale_returns_409() -> None:
    """Garante unicidade do par `(topic_id, locale)` retornando HTTP 409."""
    topic_key = _create_qualified_topic()
    payload = {"topic_key": topic_key, "locale": "pt-BR"}

    assert client.post("/episode", json=payload, headers=_auth_headers()).status_code == 201
    duplicate_response = client.post("/episode", json=payload, headers=_auth_headers())

    assert duplicate_response.status_code == 409
    assert duplicate_response.json()["code"] == "ASE002003"


def test_review_in_invalid_status_returns_409() -> None:
    """Garante bloqueio ao revisar `SCRIPT` quando episódio ainda está em `IDEA_FETCHED`."""
    topic_key = _create_qualified_topic()
    episode_key = client.post(
        "/episode",
        json={"topic_key": topic_key, "locale": "pt-BR"},
        headers=_auth_headers(),
    ).json()["episode_key"]

    response = client.post(
        f"/episode/{episode_key}/review",
        json={"stage": "SCRIPT", "decision": "APPROVED", "reviewer": "joao"},
        headers=_auth_headers(),
    )
    assert response.status_code == 409
    assert response.json()["code"] == "ASE002002"


def test_review_reject_locks_episode_in_final_status() -> None:
    """Valida transição `SCRIPTED -> REJECTED` e bloqueio 409 em mutação posterior."""
    topic_key = _create_qualified_topic()
    episode_key = client.post(
        "/episode",
        json={"topic_key": topic_key, "locale": "pt-BR"},
        headers=_auth_headers(),
    ).json()["episode_key"]
    _force_episode_status(episode_key, EpisodeStatus.SCRIPTED)

    reject_response = client.post(
        f"/episode/{episode_key}/review",
        json={
            "stage": "SCRIPT",
            "decision": "REJECTED",
            "reviewer": "joao",
            "notes": "Gancho fraco nos 3 primeiros segundos",
        },
        headers=_auth_headers(),
    )
    assert reject_response.status_code == 201
    assert reject_response.json()["decision"] == "REJECTED"

    detail_body = client.get(f"/episode/{episode_key}", headers=_auth_headers()).json()
    assert detail_body["status"] == "REJECTED"
    assert len(detail_body["status_events"]) == 3

    retry_review = client.post(
        f"/episode/{episode_key}/review",
        json={"stage": "SCRIPT", "decision": "APPROVED", "reviewer": "joao"},
        headers=_auth_headers(),
    )
    assert retry_review.status_code == 409
    assert retry_review.json()["code"] == "ASE002002"


def test_patch_requeue_failed_episode_resets_attempts() -> None:
    """Valida retomada idempotente de `FAILED -> IDEA_FETCHED` zerando `attempts`."""
    topic_key = _create_qualified_topic()
    episode_key = client.post(
        "/episode",
        json={"topic_key": topic_key, "locale": "en-US"},
        headers=_auth_headers(),
    ).json()["episode_key"]
    _force_episode_status(episode_key, EpisodeStatus.FAILED, attempts=3)

    response = client.patch(
        f"/episode/{episode_key}",
        json={"action": "REQUEUE", "reason": "Provider cooldown expired", "actor": "joao"},
        headers=_auth_headers(),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "IDEA_FETCHED"
    assert body["attempts"] == 0