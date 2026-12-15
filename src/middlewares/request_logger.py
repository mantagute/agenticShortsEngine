"""Middleware de auditoria e latência de entrada e saída HTTP."""

from collections.abc import Awaitable, Callable
from time import perf_counter

from fastapi import FastAPI, Request, Response

from src.utils.logger import get_logger

logger = get_logger(__name__)


def register_request_logger_middleware(application: FastAPI) -> None:
    """Registra logs estruturados de início, fim e duração de cada requisição.

    Roda fora do middleware de autenticação para garantir visibilidade também
    sobre requisições recusadas com HTTP 403.
    """

    @application.middleware("http")
    async def log_http_request(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        """Registra início, conclusão e duração em ms de cada requisição HTTP."""
        started_at = perf_counter()
        logger.info("HTTP request started: %s %s", request.method, request.url.path)

        response = await call_next(request)

        elapsed_milliseconds = round((perf_counter() - started_at) * 1000, 2)
        logger.info(
            "HTTP request completed: %s %s -> %s (%.2f ms)",
            request.method,
            request.url.path,
            response.status_code,
            elapsed_milliseconds,
        )
        return response