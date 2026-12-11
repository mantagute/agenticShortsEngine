"""Repositório responsável por verificações de conectividade com o banco."""

from sqlalchemy import text

from src.database import Context


class HealthRepository:
    """Executa consultas mínimas de disponibilidade no PostgreSQL."""

    def __init__(self, request_context: Context) -> None:
        """Recebe o contexto da requisição e extrai a sessão SQLAlchemy ativa."""
        if request_context.db_session is None:
            raise RuntimeError("Database session is not initialized in request context.")
        self.session = request_context.db_session

    def ping(self) -> None:
        """Executa `SELECT 1` para validar que o banco aceita consultas."""
        self.session.execute(text("SELECT 1"))