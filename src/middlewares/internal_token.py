"""Middleware de autenticação interna via header `INTERNAL-TOKEN`."""

import hmac
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response

from src.config import get_settings
from src.constants import BYPASS_ENDPOINTS, INTERNAL_TOKEN_HEADER
from src.errors import ForbiddenNotInternal, ase_exception_to_response


def register_internal_token_middleware(application: FastAPI) -> None:
    """Bloqueia chamadas sem o header `INTERNAL-TOKEN` válido.

    Rotas listadas em `BYPASS_ENDPOINTS` (como `/health`) e preflight `OPTIONS`
    são liberadas. Em falha, retorna `JSONResponse` diretamente sem levantar
    exceção, evitando que o erro vire HTTP 500 fora dos exception handlers.
    """

    @application.middleware("http")
    async def verify_internal_token(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        """Valida `INTERNAL-TOKEN` usando comparação em tempo constante."""
        is_public_route = request.url.path in BYPASS_ENDPOINTS
        if request.method == "OPTIONS" or is_public_route:
            return await call_next(request)

        provided_token = request.headers.get(INTERNAL_TOKEN_HEADER, "")
        expected_token = get_settings().internal_token
        if not hmac.compare_digest(provided_token, expected_token):
            return ase_exception_to_response(ForbiddenNotInternal())

        return await call_next(request)