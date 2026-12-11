"""Exceções de domínio e contrato único de erro HTTP (4 campos).

Todo erro retornado pela API segue o envelope padronizado na RFC-0001
(`title`, `description`, `translation`, `code` com prefixo `ASE`), proibindo
respostas `200 OK` com mensagens de erro embutidas no corpo.
"""

from fastapi import status


class ASEError(Exception):
    """Exceção base de domínio do Agentic Shorts Engine.

    Subclasses definem o status HTTP adequado e o código estável `ASE...`
    para que clientes (como o Bot Telegram) tratem falhas sem depender de texto.
    """

    status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR
    title: str = "Internal Server Error"
    description: str = "An unexpected internal error occurred."
    translation: str = "Ocorreu um erro interno inesperado."
    code: str = "ASE005000"

    def __init__(
        self,
        description: str | None = None,
        translation: str | None = None,
    ) -> None:
        """Inicializa a exceção permitindo sobrescrever descrição e tradução."""
        if description is not None:
            self.description = description
        if translation is not None:
            self.translation = translation
        super().__init__(self.description)

    def to_dict(self) -> dict[str, str]:
        """Serializa o erro no contrato público fixo de 4 campos."""
        return {
            "title": self.title,
            "description": self.description,
            "translation": self.translation,
            "code": self.code,
        }


class InvalidRequestSchema(ASEError):
    """Disparado quando o payload ou query string viola o contrato Pydantic."""

    status_code = status.HTTP_400_BAD_REQUEST
    title = "Invalid Request Schema"
    description = "The request payload or query parameters do not match the contract."
    translation = "O corpo da requisição ou os parâmetros não seguem o contrato esperado."
    code = "ASE000001"


class ForbiddenNotInternal(ASEError):
    """Disparado pelo middleware quando o header `INTERNAL-TOKEN` falha."""

    status_code = status.HTTP_403_FORBIDDEN
    title = "Forbidden Not Internal"
    description = "Missing or invalid INTERNAL-TOKEN header."
    translation = "Cabeçalho INTERNAL-TOKEN ausente ou inválido."
    code = "ASE000002"


class ServiceUnavailable(ASEError):
    """Disparado quando uma dependência crítica (ex.: PostgreSQL) está fora."""

    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    title = "Service Unavailable"
    description = "A required internal dependency is currently unavailable."
    translation = "Uma dependência interna obrigatória está indisponível no momento."
    code = "ASE005001"