"""Classe base compartilhada por todos os controllers de negócio."""

from src.database import get_current_context
from src.utils.logger import get_logger


class BaseController:
    """Fornece contexto da requisição, sessão de banco e logger estruturado.

    Centraliza o acesso a `self.context`, `self.session` e `self.logger` para
    que cada controller foque apenas nas regras de negócio e no `commit()`.
    """

    def __init__(self, logger_name: str) -> None:
        """Inicializa o controller a partir do contexto ativo da requisição."""
        self.context = get_current_context()
        if self.context.db_session is None:
            raise RuntimeError("Database session is not initialized in request context.")
        self.session = self.context.db_session
        self.logger = get_logger(logger_name)