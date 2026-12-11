"""Resource HTTP de healthcheck da aplicação."""

from fastapi import status
from fastapi.responses import JSONResponse

from src.controllers.health_controller import HealthController


class HealthResource:
    """Porta de entrada HTTP para verificação de liveness e banco."""

    def on_get(self) -> JSONResponse:
        """Processa `GET /health` e devolve status HTTP 200 quando saudável."""
        controller = HealthController()
        health_payload = controller.check_health()
        return JSONResponse(
            content=health_payload,
            status_code=status.HTTP_200_OK,
        )