"""Logger estruturado em JSON com correlação automática por `request_id`."""

import json
import logging
import sys
from datetime import UTC, datetime

from src.database import request_context_var


class JsonFormatter(logging.Formatter):
    """Serializa registros de log em JSON linha-a-linha para observabilidade.

    Lê o `request_id` diretamente de `request_context_var`, eliminando a
    necessidade de repassar identificadores de rastreio em cada chamada de log.
    """

    def format(self, record: logging.LogRecord) -> str:
        """Formata um `LogRecord` como string JSON com timestamp UTC e contexto."""
        context = request_context_var.get()
        payload = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "request_id": context.request_id if context else None,
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def get_logger(name: str) -> logging.Logger:
    """Cria ou recupera um logger configurado com saída JSON em `stdout`.

    Define `propagate = False` para evitar que o logger raiz do Uvicorn ou do
    Python duplique a mesma linha em texto puro, e verifica `logger.handlers`
    para impedir handlers duplicados em múltiplos imports.
    """
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(JsonFormatter())
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
    return logger