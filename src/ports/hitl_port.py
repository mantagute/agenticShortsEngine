"""Portas abstratas (`Protocol`) da camada HITL entre bot, mensageiro e API."""

from pathlib import Path
from typing import Any, Protocol


class HITLMessenger(Protocol):
    """Contrato de envio de notificações e respostas interativas ao operador.

    Permite plugar diferentes canais humanos (Telegram hoje; Discord ou Slack no
    futuro) sem alterar uma única linha da lógica de revisão do `HITLBotController`.
    """

    def send_message(
        self,
        chat_id: str,
        text: str,
        reply_markup: dict[str, Any] | None = None,
    ) -> None:
        """Envia mensagem de texto com suporte opcional a teclado de ações."""
        ...

    def send_video(
        self,
        chat_id: str,
        video_path: Path,
        caption: str,
        reply_markup: dict[str, Any] | None = None,
    ) -> None:
        """Envia um arquivo `.mp4` com legenda e teclado inline opcional."""
        ...

    def answer_callback_query(self, callback_query_id: str, text: str) -> None:
        """Confirma o recebimento de um clique em botão interativo."""
        ...

    def edit_message_text(
        self,
        chat_id: str,
        message_id: int,
        text: str,
        reply_markup: dict[str, Any] | None = None,
    ) -> None:
        """Atualiza o texto e/ou teclado inline de uma mensagem já enviada."""
        ...

    def edit_message_caption(
        self,
        chat_id: str,
        message_id: int,
        caption: str,
        reply_markup: dict[str, Any] | None = None,
    ) -> None:
        """Atualiza a legenda e/ou teclado inline de um vídeo já enviado."""
        ...


class EpisodeControlPlane(Protocol):
    """Contrato do cliente HTTP autenticado que conversa com a Control Plane API."""

    def list_episodes(
        self,
        status_filter: str,
        locale: str | None = None,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        """Lista episódios filtrados por status e opcionalmente por idioma."""
        ...

    def get_episode(self, episode_key: str) -> dict[str, Any]:
        """Obtém os detalhes completos e o roteiro estruturado de um episódio."""
        ...

    def submit_review(
        self,
        episode_key: str,
        stage: str,
        decision: str,
        reviewer: str,
        notes: str | None = None,
        production_track: str | None = None,
    ) -> dict[str, Any]:
        """Registra uma decisão HITL (`APPROVED` ou `REJECTED`) na API."""
        ...

    def patch_turn_text(
        self,
        episode_key: str,
        turn_index: int,
        new_text: str,
    ) -> dict[str, Any]:
        """Atualiza a fala de um turno específico invalidando o cache de áudio."""
        ...

    def get_analytics_overview(
        self,
        locale: str | None = None,
        limit: int = 20,
    ) -> dict[str, Any]:
        """Consulta `GET /analytics/overview` com métricas consolidadas."""
        ...

    def get_episode_analytics(self, episode_key: str) -> dict[str, Any]:
        """Consulta `GET /analytics/episode/{episode_key}` com curva por turno."""
        ...
