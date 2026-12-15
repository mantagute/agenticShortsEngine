"""Middleware responsável por criar e limpar o contexto de cada requisição."""

from collections.abc import Awaitable, Callable
from uuid import uuid4

from fastapi import FastAPI, Request, Response

from src.database import Context, request_context_var


def register_request_context_middleware(application: FastAPI) -> None:
    """Registra o middleware mais externo, que inicializa o `request_id`.

    O `Context` criado aqui fica disponível para logs estruturados, controllers
    e repositórios durante todo o ciclo da requisição e é limpo no `finally`.
    """

    @application.middleware("http")
    async def attach_request_context(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        """Injeta `Context` com `request_id` no `ContextVar` e devolve no header."""
        request_id = request.headers.get("X-Request-ID") or str(uuid4())
        request_context = Context(request_id=request_id)
        context_reset_token = request_context_var.set(request_context)

        try:
            response = await call_next(request)
            response.headers["X-Request-ID"] = request_id
            return response
        finally:
            request_context_var.reset(context_reset_token)