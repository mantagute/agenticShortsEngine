"""Middleware de autenticação interna via header `INTERNAL-TOKEN`."""

import hmac
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response

from src.config import get_settings
from src.constants import BYPASS_ENDPOINTS, INTERNAL_TOKEN_HEADER
from src.errors import ForbiddenNotInternal, ase_exception_to_response
from src.utils.studio_session import (
    STUDIO_SESSION_COOKIE,
    verify_studio_session_cookie,
)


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
        path = request.url.path
        is_studio_public = path in {"/studio/auth/login", "/studio/auth/logout"} or (
            request.method == "GET"
            and (
                path == "/studio"
                or (path.startswith("/studio/") and not path.startswith("/studio/auth/"))
            )
        )
        if request.method == "OPTIONS" or path in BYPASS_ENDPOINTS or is_studio_public:
            return await call_next(request)

        expected_token = get_settings().internal_token
        provided_token = request.headers.get(INTERNAL_TOKEN_HEADER, "")
        session_cookie = request.cookies.get(STUDIO_SESSION_COOKIE, "")

        has_valid_header = bool(provided_token) and hmac.compare_digest(
            provided_token,
            expected_token,
        )
        has_valid_cookie = verify_studio_session_cookie(session_cookie, expected_token)

        if not (has_valid_header or has_valid_cookie):
            return ase_exception_to_response(ForbiddenNotInternal())

        return await call_next(request)