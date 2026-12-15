"""Exceções de domínio específicas da entidade `Episode` (faixa `ASE002xxx`)."""

from fastapi import status

from src.errors.base_error import ASEError


class EpisodeNotFound(ASEError):
    """Disparado quando o `episode_key` informado não existe no banco."""

    status_code = status.HTTP_404_NOT_FOUND
    title = "Episode Not Found"
    description = "The requested episode_key does not exist."
    translation = "O episódio informado (episode_key) não foi encontrado."
    code = "ASE002001"


class InvalidEpisodeTransition(ASEError):
    """Disparado quando a transição na máquina de estados não é permitida."""

    status_code = status.HTTP_409_CONFLICT
    title = "Invalid Episode Transition"
    description = "The requested state transition is not allowed for this episode."
    translation = "A transição de estado solicitada não é permitida para este episódio."
    code = "ASE002002"

class DuplicatedEpisodeLocale(ASEError):
    """Disparado quando já existe episódio para o par único `(topic_id, locale)`."""

    status_code = status.HTTP_409_CONFLICT
    title = "Duplicated Episode Locale"
    description = "An episode already exists for this topic_key and locale."
    translation = "Já existe um episódio cadastrado para esta pauta e idioma."
    code = "ASE002003"

class ScriptBudgetViolated(ASEError):
    """Disparado quando roteiro ou edição de turno viola orçamento de palavras."""

    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    title = "Script Budget Violated"
    description = "Script violates word count or turn duration constraints."
    translation = "O roteiro viola os limites de palavras ou duração definidos para Shorts."
    code = "ASE002004"

class TurnNotFound(ASEError):
    """Disparado quando o `turn_index` solicitado não existe no episódio."""

    status_code = status.HTTP_404_NOT_FOUND
    title = "Turn Not Found"
    description = "The requested turn_index does not exist in this episode."
    translation = "O turno informado (turn_index) não existe neste episódio."
    code = "ASE002005"
