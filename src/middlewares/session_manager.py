"""Middleware responsável pelo ciclo de vida da sessão SQLAlchemy."""

from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response

from src.database import SessionLocal, get_current_context


def register_session_manager_middleware(application: FastAPI) -> None:
    """Abre uma sessão de banco por requisição e garante rollback e fechamento.

    Camada mais interna dos middlewares: só é executada depois que o token
    interno foi validado. Nunca executa `commit()` — essa responsabilidade é
    exclusiva da última linha de cada método de negócio no `controller`.
    """

    @application.middleware("http")
    async def manage_database_session(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        """Anexa sessão SQLAlchemy ao contexto e garante rollback/fechamento."""
        if request.url.path == "/studio" or request.url.path.startswith("/studio/"):
            return await call_next(request)
        request_context = get_current_context()
        database_session = SessionLocal()
        request_context.db_session = database_session

        try:
            response = await call_next(request)
            if response.status_code >= 400:
                database_session.rollback()
            return response
        except Exception:
            database_session.rollback()
            raise
        finally:
            database_session.close()
            request_context.db_session = None