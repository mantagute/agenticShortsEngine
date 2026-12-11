"""Testes de contrato HTTP para `/health` e middlewares base da API."""

from fastapi.testclient import TestClient
from pytest import MonkeyPatch
from sqlalchemy.exc import SQLAlchemyError

from src.app import create_app
from src.constants import INTERNAL_TOKEN_HEADER
from src.repositories.health_repository import HealthRepository

client = TestClient(create_app())


def test_health_returns_200_and_request_id_header() -> None:
    """Valida rota pública `/health`, conexão real com Postgres e `X-Request-ID`."""
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "connected"}
    assert "X-Request-ID" in response.headers


def test_private_route_without_token_returns_403_four_field_envelope() -> None:
    """Garante que rota privada sem `INTERNAL-TOKEN` retorna 403 padronizado."""
    response = client.get("/episodes")

    assert response.status_code == 403
    assert response.json() == {
        "title": "Forbidden Not Internal",
        "description": "Missing or invalid INTERNAL-TOKEN header.",
        "translation": "Cabeçalho INTERNAL-TOKEN ausente ou inválido.",
        "code": "ASE000002",
    }


def test_private_route_with_wrong_token_returns_403() -> None:
    """Garante recusa quando `INTERNAL-TOKEN` enviado não corresponde ao esperado."""
    response = client.get(
        "/episodes",
        headers={INTERNAL_TOKEN_HEADER: "wrong-token"},
    )

    assert response.status_code == 403
    assert response.json()["code"] == "ASE000002"


def test_health_returns_503_when_database_fails(monkeypatch: MonkeyPatch) -> None:
    """Garante tradução de falha de banco para HTTP 503 (`ASE005001`)."""

    def simulate_database_failure(self: HealthRepository) -> None:
        raise SQLAlchemyError("simulated connection failure")

    monkeypatch.setattr(HealthRepository, "ping", simulate_database_failure)

    response = client.get("/health")

    assert response.status_code == 503
    assert response.json()["code"] == "ASE005001"