"""Composition Root e loop de polling do worker Telegram HITL (Estágios 1 e 2).

Conecta `ControlPlaneClient`, `TelegramConnector` e `HITLBotController`, executa
o long-polling, dispara notificações push agendadas (09:00 e 21:00 BRT por padrão)
para novos roteiros/vídeos e fecha ambos os pools HTTP ao sair.
"""

import sys
import time
from datetime import date, datetime
from zoneinfo import ZoneInfo

from src.config import get_settings
from src.connectors.control_plane_client import ControlPlaneClient
from src.connectors.telegram_connector import TelegramConnector
from src.controllers.hitl_bot_controller import HITLBotController
from src.utils.logger import get_logger

PUSH_SCHEDULE_HOURS: tuple[int, ...] = (9, 21)
PUSH_TIMEZONE_NAME = "America/Sao_Paulo"


def resolve_due_push_slot(
    now_local: datetime,
    last_dispatched_slot: tuple[date, int] | None,
    schedule_hours: tuple[int, ...] = PUSH_SCHEDULE_HOURS,
) -> tuple[date, int] | None:
    """Retorna `(data, hora)` se a janela agendada (`09:00`/`21:00`) ainda não rodou."""
    if now_local.hour not in schedule_hours:
        return None
    current_slot = (now_local.date(), now_local.hour)
    if current_slot == last_dispatched_slot:
        return None
    return current_slot


def run_polling_loop(push_on_startup: bool = False) -> None:
    """Inicializa os conectores HTTP e executa polling + push 2x ao dia."""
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
    schedule_tz = ZoneInfo(PUSH_TIMEZONE_NAME)
    logger = get_logger(__name__)
    logger.info(
        "Telegram HITL Bot started (API=%s, push_hours=%s, tz=%s)",
        settings.api_base_url,
        PUSH_SCHEDULE_HOURS,
        PUSH_TIMEZONE_NAME,
    )

    next_offset: int | None = None
    last_dispatched_slot: tuple[date, int] | None = None
    try:
        controller.seed_notified_publications()
        if push_on_startup:
            controller.poll_and_notify_pending()

        while True:
            try:
                now_local = datetime.now(schedule_tz)
                due_slot = resolve_due_push_slot(now_local, last_dispatched_slot)
                if due_slot is not None:
                    controller.poll_and_notify_pending()
                    last_dispatched_slot = due_slot

                updates = telegram_connector.get_updates(offset=next_offset)
                for update in updates:
                    next_offset = int(update["update_id"]) + 1
                    controller.handle_update(update)
                controller.poll_and_notify_publications()
            except Exception as polling_error:  # noqa: BLE001
                logger.warning("Telegram polling error: %s", polling_error)
                time.sleep(3.0)
    finally:
        telegram_connector.close()
        api_client.close()


if __name__ == "__main__":
    push_now = "--push-now" in sys.argv[1:]
    run_polling_loop(push_on_startup=push_now)
