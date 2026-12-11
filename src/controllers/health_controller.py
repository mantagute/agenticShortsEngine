"""Controller responsável por verificar a saúde das dependências da API."""

from sqlalchemy.exc import SQLAlchemyError

from src.controllers.base_controller import BaseController
from src.errors import ServiceUnavailable
from src.repositories.health_repository import HealthRepository


class HealthController(BaseController):
    """Coordena a checagem de disponibilidade da API e do PostgreSQL."""

    def __init__(self) -> None:
        """Inicializa logger, sessão e `HealthRepository`."""
        super().__init__(__name__)
        self.health_repository = HealthRepository(self.context)

    def check_health(self) -> dict[str, str]:
        """Valida conectividade com o banco ou levanta `ServiceUnavailable` (503)."""
        try:
            self.health_repository.ping()
        except SQLAlchemyError as database_error:
            self.logger.error("Database healthcheck failed: %s", database_error)
            raise ServiceUnavailable(
                description="Database connectivity check failed.",
                translation="Falha ao verificar conectividade com o banco de dados.",
            ) from database_error

        return {"status": "ok", "database": "connected"}