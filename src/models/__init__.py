"""Exporta os models SQLAlchemy na ordem de dependência de chaves estrangeiras."""

from src.models.topic import Topic
from src.models.topic_status import TopicStatus

__all__ = [
    "TopicStatus",
    "Topic",
]