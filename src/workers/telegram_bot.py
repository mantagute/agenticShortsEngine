"""Composition Root e loop de polling do worker Telegram HITL (Estágio 1).

Mantém responsabilidade única: conectar `ControlPlaneClient`, `TelegramConnector`
e `HITLBotController`, executar o long-polling e fechar ambos os pools HTTP ao sair.
"""

import time

from src.config import get_settings
from src.connectors.control_plane_client import ControlPlaneClient
from src.connectors.telegram_connector import TelegramConnector
from src.controllers.hitl_bot_controller import HITLBotController
from src.utils.logger import get_logger


def run_polling_loop() -> None:
    """Inicializa os conectores HTTP e executa o polling contínuo do Telegram."""
    settings = get_settings()
    if not settings.telegram_bot_token or not settings.telegram_allowed_chat_id:
        raise RuntimeError(
            "Defina TELEGRAM_BOT_TOKEN e TELEGRAM_ALLOWED_CHAT_ID no .env para rodar o bot."
        )

    api_client = ControlPlaneClient(
        base_url=settings.api_base_url,
        internal_token=settings.internal_token,
    )
    telegram_connector = TelegramConnector(bot_token=settings.telegram_bot_token)
    controller = HITLBotController(
        api_client=api_client,
        messenger=telegram_connector,
        allowed_chat_id=settings.telegram_allowed_chat_id,
    )
    logger = get_logger(__name__)
    logger.info("Telegram HITL Bot started (API=%s)", settings.api_base_url)

    next_offset: int | None = None
    try:
        while True:
            try:
                updates = telegram_connector.get_updates(offset=next_offset)
                for update in updates:
                    next_offset = int(update["update_id"]) + 1
                    controller.handle_update(update)
            except Exception as polling_error:  # noqa: BLE001
                logger.warning("Telegram polling error: %s", polling_error)
                time.sleep(3.0)
    finally:
        telegram_connector.close()
        api_client.close()


if __name__ == "__main__":
    run_polling_loop()
