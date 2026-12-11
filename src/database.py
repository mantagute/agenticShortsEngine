"""Infraestrutura de conexão PostgreSQL e contexto isolado por requisição.

A sessão de banco nunca faz commit automático (`autocommit=False`): quem decide
quando uma operação de negócio terminou e pode ser persistida é exclusivamente
o `controller`, enquanto o middleware de sessão garante rollback e fechamento.
"""

from contextvars import ContextVar
from dataclasses import dataclass

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from src.config import get_settings

# `pool_pre_ping` valida conexões ociosas antes de entregá-las, evitando falhas
# silenciosas caso o container do PostgreSQL reinicie.
engine = create_engine(
    get_settings().database_url,
    pool_pre_ping=True,
)

# `autocommit=False` garante que toda escrita permaneça em rascunho até o
# `commit()` explícito no controller (ACID).
SessionLocal = sessionmaker(
    bind=engine,
    autocommit=False,
    autoflush=False,
)


class Base(DeclarativeBase):
    """Classe base declarativa para todos os models SQLAlchemy do projeto."""

    pass


@dataclass
class Context:
    """Agrupa rastreamento (`request_id`) e sessão de banco de uma execução.

    Repositórios recebem este contexto em vez de uma sessão solta, mantendo
    rastreabilidade ponta a ponta entre API, logs estruturados e banco.
    """

    request_id: str
    db_session: Session | None = None


request_context_var: ContextVar[Context | None] = ContextVar(
    "request_context",
    default=None,
)


def get_current_context() -> Context:
    """Recupera o `Context` ativo na corrotina ou thread atual.

    Levanta `RuntimeError` caso seja chamado fora do ciclo gerenciado pelo
    middleware de contexto ou fora de um escopo de worker inicializado.
    """
    context = request_context_var.get()
    if context is None:
        raise RuntimeError("Request context is not initialized.")
    return context