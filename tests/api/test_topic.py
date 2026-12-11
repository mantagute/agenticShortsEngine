"""Testes de contrato HTTP ponta a ponta para o domínio `Topic`."""

from datetime import UTC, datetime, timedelta
from hashlib import sha256
from typing import Any
from uuid import uuid4

from fastapi.testclient import TestClient

from src.app import create_app
from src.config import get_settings
from src.constants import INTERNAL_TOKEN_HEADER

client = TestClient(create_app())


def _auth_headers() -> dict[str, str]:
    """Retorna o cabeçalho de autenticação interna válido para os testes."""
    return {INTERNAL_TOKEN_HEADER: get_settings().internal_token}


def _build_valid_topic_payload(**overrides: Any) -> dict[str, Any]:
    """Monta um payload válido de `POST /topic` com fingerprint único por chamada."""
    unique_fingerprint = sha256(str(uuid4()).encode()).hexdigest()
    payload: dict[str, Any] = {
        "title": "Empresa anuncia substituicao de juniores por agentes de IA",
        "summary": "CEO afirmou em entrevista que nao contratara juniores no proximo ano.",
        "source_urls": ["https://exemplo.com/noticia-ia-juniores"],
        "verified_facts": ["Declaracao registrada em conferencia tecnica de dezembro."],
        "published_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "max_age_hours": 36,
        "brand_safety_score": 0.92,
        "friction_score": 0.88,
        "global_appeal": True,
        "dedup_fingerprint": unique_fingerprint,
    }
    payload.update(overrides)
    return payload


def test_post_topic_get_by_key_and_list_happy_path() -> None:
    """Valida criação (201), leitura por key (200) sem expor `id` e listagem (200)."""
    payload = _build_valid_topic_payload()

    create_response = client.post("/topic", json=payload, headers=_auth_headers())
    assert create_response.status_code == 201
    created_body = create_response.json()
    assert list(created_body.keys()) == ["topic_key"]
    topic_key = created_body["topic_key"]

    get_response = client.get(f"/topic/{topic_key}", headers=_auth_headers())
    assert get_response.status_code == 200
    topic_body = get_response.json()
    assert "id" not in topic_body
    assert topic_body["topic_key"] == topic_key
    assert topic_body["status"] == "QUALIFIED"
    assert topic_body["title"] == payload["title"]

    list_response = client.get("/topics?status=QUALIFIED&limit=20&page=1", headers=_auth_headers())
    assert list_response.status_code == 200
    returned_keys = [item["topic_key"] for item in list_response.json()]
    assert topic_key in returned_keys


def test_post_topic_with_extra_field_returns_400_envelope() -> None:
    """Garante que `extra='forbid'` rejeita campos fora do contrato com ASE000001."""
    payload = _build_valid_topic_payload(unexpected_field="nao-permitido")

    response = client.post("/topic", json=payload, headers=_auth_headers())

    assert response.status_code == 400
    assert response.json()["code"] == "ASE000001"


def test_post_topic_duplicate_fingerprint_returns_409() -> None:
    """Garante que o segundo envio com o mesmo fingerprint retorna HTTP 409."""
    payload = _build_valid_topic_payload()

    first_response = client.post("/topic", json=payload, headers=_auth_headers())
    assert first_response.status_code == 201

    second_response = client.post("/topic", json=payload, headers=_auth_headers())
    assert second_response.status_code == 409
    assert second_response.json()["code"] == "ASE001002"


def test_post_topic_expired_returns_422() -> None:
    """Garante recusa (422) quando a pauta excede `max_age_hours`."""
    expired_timestamp = (datetime.now(UTC) - timedelta(hours=48)).isoformat()
    payload = _build_valid_topic_payload(published_at=expired_timestamp, max_age_hours=36)

    response = client.post("/topic", json=payload, headers=_auth_headers())

    assert response.status_code == 422
    assert response.json()["code"] == "ASE001003"


def test_post_topic_low_brand_safety_returns_422() -> None:
    """Garante recusa (422) quando `brand_safety_score` é menor que 0.70."""
    payload = _build_valid_topic_payload(brand_safety_score=0.50)

    response = client.post("/topic", json=payload, headers=_auth_headers())

    assert response.status_code == 422
    assert response.json()["code"] == "ASE001003"


def test_get_topic_unknown_key_returns_404() -> None:
    """Garante retorno HTTP 404 (`ASE001001`) para `topic_key` inexistente."""
    unknown_key = str(uuid4())

    response = client.get(f"/topic/{unknown_key}", headers=_auth_headers())

    assert response.status_code == 404
    assert response.json()["code"] == "ASE001001"