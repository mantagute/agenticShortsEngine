"""Model da tabela enumeradora `topic_status`.

Mantém no banco a lista fechada de estados válidos de uma pauta, impedindo
estados inventados via chave estrangeira sem depender de validações espalhadas.
"""

from sqlalchemy import Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from src.database import Base


class TopicStatus(Base):
    """Espelho da tabela `topic_status` (estados possíveis de um `Topic`)."""

    __tablename__ = "topic_status"

    FETCHED = "FETCHED"
    QUALIFIED = "QUALIFIED"
    DISCARDED = "DISCARDED"
    EXPIRED = "EXPIRED"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    enumerator: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)