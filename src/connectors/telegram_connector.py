"""Connector HTTP para a Telegram Bot API usando `httpx2`.

Implementa a porta `HITLMessenger` e expõe `get_updates` (long-polling) para o
worker HITL, encapsulando timeouts, base URL e ciclo de vida do pool HTTP.
"""

import json
from pathlib import Path
from typing import Any

import httpx2

TELEGRAM_API_BASE = "https://api.telegram.org"
TELEGRAM_POLL_TIMEOUT_SECONDS = 15
TELEGRAM_HTTP_TIMEOUT = httpx2.Timeout(25.0, connect=5.0)
TELEGRAM_UPLOAD_TIMEOUT = httpx2.Timeout(120.0, connect=10.0)
TELEGRAM_MAX_CAPTION_CHARS = 1024


class TelegramConnector:
    """Adapter de rede para enviar cartões/vídeos, responder botões e ler updates."""

    def __init__(
        self,
        bot_token: str,
        http_client: httpx2.Client | None = None,
    ) -> None:
        """Inicializa o conector com token do BotFather e cliente HTTP opcional."""
        self.base_url = f"{TELEGRAM_API_BASE}/bot{bot_token}"
        self._external_client = http_client is not None
        self._client = http_client or httpx2.Client(timeout=TELEGRAM_HTTP_TIMEOUT)

    def close(self) -> None:
        """Fecha o pool HTTP se ele tiver sido criado pelo próprio conector."""
        if not self._external_client:
            self._client.close()

    def get_updates(self, offset: int | None = None) -> list[dict[str, Any]]:
        """Busca novos comandos e cliques via long-polling (`getUpdates`)."""
        params: dict[str, Any] = {"timeout": TELEGRAM_POLL_TIMEOUT_SECONDS}
        if offset is not None:
            params["offset"] = offset
        response = self._client.get(f"{self.base_url}/getUpdates", params=params)
        response.raise_for_status()
        payload = response.json()
        return list(payload.get("result", []))

    def send_message(
        self,
        chat_id: str,
        text: str,
        reply_markup: dict[str, Any] | None = None,
    ) -> None:
        """Envia mensagem de texto ao chat alvo com teclado inline opcional."""
        body: dict[str, Any] = {"chat_id": chat_id, "text": text}
        if reply_markup is not None:
            body["reply_markup"] = reply_markup
        response = self._client.post(f"{self.base_url}/sendMessage", json=body)
        response.raise_for_status()

    def send_video(
        self,
        chat_id: str,
        video_path: Path,
        caption: str,
        reply_markup: dict[str, Any] | None = None,
    ) -> None:
        """Faz upload multipart de um `.mp4` com streaming habilitado e teclado inline."""
        form_data: dict[str, str] = {
            "chat_id": chat_id,
            "caption": caption[:TELEGRAM_MAX_CAPTION_CHARS],
            "supports_streaming": "true",
        }
        if reply_markup is not None:
            form_data["reply_markup"] = json.dumps(reply_markup, ensure_ascii=False)

        with video_path.open("rb") as video_file:
            response = self._client.post(
                f"{self.base_url}/sendVideo",
                data=form_data,
                files={"video": (video_path.name, video_file, "video/mp4")},
                timeout=TELEGRAM_UPLOAD_TIMEOUT,
            )
        response.raise_for_status()

    def answer_callback_query(self, callback_query_id: str, text: str) -> None:
        """Confirma o clique de botão inline removendo o indicador de espera."""
        response = self._client.post(
            f"{self.base_url}/answerCallbackQuery",
            json={"callback_query_id": callback_query_id, "text": text},
        )
        response.raise_for_status()

    def edit_message_text(
        self,
        chat_id: str,
        message_id: int,
        text: str,
        reply_markup: dict[str, Any] | None = None,
    ) -> None:
        """Atualiza in-place texto e botões de um cartão já enviado ao chat."""
        body: dict[str, Any] = {
            "chat_id": chat_id,
            "message_id": message_id,
            "text": text,
        }
        if reply_markup is not None:
            body["reply_markup"] = reply_markup
        self._post_edit_ignoring_unmodified("editMessageText", body)

    def edit_message_caption(
        self,
        chat_id: str,
        message_id: int,
        caption: str,
        reply_markup: dict[str, Any] | None = None,
    ) -> None:
        """Atualiza in-place a legenda e botões de um vídeo já enviado ao chat."""
        body: dict[str, Any] = {
            "chat_id": chat_id,
            "message_id": message_id,
            "caption": caption[:TELEGRAM_MAX_CAPTION_CHARS],
        }
        if reply_markup is not None:
            body["reply_markup"] = reply_markup
        self._post_edit_ignoring_unmodified("editMessageCaption", body)

    def _post_edit_ignoring_unmodified(
        self,
        method_name: str,
        body: dict[str, Any],
    ) -> None:
        """Executa endpoints de edição ignorando HTTP 400 `message is not modified`."""
        try:
            response = self._client.post(f"{self.base_url}/{method_name}", json=body)
            response.raise_for_status()
        except httpx2.HTTPStatusError as http_error:
            error_text = http_error.response.text.lower()
            if http_error.response.status_code == 400 and "message is not modified" in error_text:
                return
            raise