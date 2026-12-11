"""Tradutores de exceções Python para respostas HTTP padronizadas."""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from src.errors.base_error import ASEError, InvalidRequestSchema
from src.utils.logger import get_logger

logger = get_logger(__name__)


def ase_exception_to_response(exc: ASEError) -> JSONResponse:
    """Converte uma `ASEError` diretamente em `JSONResponse`.

    Middlewares devem retornar o resultado desta função em vez de levantar a
    exceção, pois os exception handlers da FastAPI atuam apenas na camada
    interna de rotas; dar `raise` em middleware transformaria o erro em 500.
    """
    return JSONResponse(
        status_code=exc.status_code,
        content=exc.to_dict(),
    )


def register_exception_handlers(application: FastAPI) -> None:
    """Registra na FastAPI os tradutores globais para erros esperados e 500.

    Garante que erros de domínio (`ASEError`), falhas de validação Pydantic
    (`RequestValidationError`) e exceções inesperadas devolvam sempre o mesmo
    envelope de 4 campos sem expor stack traces ao cliente.
    """

    @application.exception_handler(ASEError)
    async def handle_ase_error(_request: Request, exc: ASEError) -> JSONResponse:
        """Traduz erros de domínio (`ASEError`) para o envelope JSON padrão."""
        return ase_exception_to_response(exc)

    @application.exception_handler(RequestValidationError)
    async def handle_validation_error(
        _request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        """Traduz falhas de schema Pydantic v2 para HTTP 400 (`ASE000001`)."""
        first_error = exc.errors()[0] if exc.errors() else {}
        location = ".".join(str(part) for part in first_error.get("loc", []))
        msg = first_error.get("msg", "Invalid payload.")
        error = InvalidRequestSchema(
            description=f"Validation error at '{location}': {msg}",
            translation=f"Erro de validação no campo '{location}': {msg}",
        )
        return ase_exception_to_response(error)

    @application.exception_handler(Exception)
    async def handle_unexpected_error(_request: Request, exc: Exception) -> JSONResponse:
        """Registra o traceback em log JSON e devolve HTTP 500 genérico."""
        logger.exception("Unhandled exception while processing request", exc_info=exc)
        return ase_exception_to_response(ASEError())