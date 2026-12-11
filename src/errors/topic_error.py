"""Exceções de domínio específicas da entidade `Topic` (faixa `ASE001xxx`)."""

from fastapi import status

from src.errors.base_error import ASEError


class TopicNotFound(ASEError):
    """Disparado quando uma busca por `topic_key` não encontra registro."""

    status_code = status.HTTP_404_NOT_FOUND
    title = "Topic Not Found"
    description = "The request topic_key does not exist."
    translation = "A pauta informada (topic_key) não foi encontrada."
    code = "ASE001001"

class DuplicatedTopic(ASEError):
    """Disparado quando `dedup_fingerprint` ou similaridade semântica já existe."""

    status_code = status.HTTP_409_CONFLICT
    title = "Duplicated Topic"
    description = "A topic with the same dedup_fingerprint already exists."
    translation = "Já existe uma pauta cadastrada com este mesmo fingerprint."
    code = "ASE001002"

class TopicExpiredOrUnsafe(ASEError):
    """Disparado quando a pauta viola janela de frescor ou `brand_safety_score`."""

    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    title = "Topic Expired Or Unsafe"
    description = "Topic failed freshness window or brand safety threshold."
    translation = "A pauta excedeu a janela de frescor ou não atingiu o score mínimo de segurança."
    code = "ASE001003"

