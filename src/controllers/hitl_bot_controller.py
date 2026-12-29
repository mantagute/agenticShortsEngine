"""Controller de orquestração HITL (Estágios 1 e 2) agnóstico de mensageiro.

Depende exclusivamente das portas `EpisodeControlPlane` e `HITLMessenger`:
- Aplica segurança Fail-Closed validando `allowed_chat_id` antes de agir.
- Formata cartões de roteiro e teclados inline de aprovação/rejeição.
- Oferece edição guiada por botões (`ForceReply`) sem precisar copiar UUIDs.
- Carimba cartões in-place após decisão final, removendo os botões de ação.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.connectors.control_plane_client import ControlPlaneAPIError
from src.dtos.hitl_presenter import (
    build_script_review_keyboard,
    build_turn_picker_keyboard,
    build_video_review_keyboard,
    format_decided_script_card,
    format_decided_video_caption,
    format_episode_analysis_card,
    format_metrics_overview_card,
    format_publications_card,
    format_script_review_card,
    format_video_review_caption,
)
from src.ports.hitl_port import EpisodeControlPlane, HITLMessenger
from src.utils.logger import get_logger

SCRIPT_ACTION_MAP: dict[str, tuple[str, str | None]] = {
    "approve_veo": ("APPROVED", "veo_manual"),
    "approve_2d": ("APPROVED", "remotion_2d"),
    "approve_script": ("APPROVED", None),
    "reject_script": ("REJECTED", None),
}
VIDEO_DECISION_MAP: dict[str, str] = {
    "approve_video": "APPROVED",
    "reject_video": "REJECTED",
}


@dataclass(frozen=True)
class PendingTurnEdit:
    """Representa uma sessão ativa de edição guiada aguardando texto do operador."""

    episode_key: str
    turn_index: int
    card_message_id: int | None


class HITLBotController:
    """Orquestra revisões humanas de roteiro com autorização fail-closed."""

    def __init__(
        self,
        api_client: EpisodeControlPlane,
        messenger: HITLMessenger,
        allowed_chat_id: str,
        reviewer_name: str = "telegram_operator",
    ) -> None:
        """Injeta portas de API/mensageiro e fixa o único `chat_id` autorizado."""
        self.api_client = api_client
        self.messenger = messenger
        self.allowed_chat_id = str(allowed_chat_id)
        self.reviewer_name = reviewer_name
        self._pending_edits: dict[str, PendingTurnEdit] = {}
        self._notified_script_keys: set[str] = set()
        self._notified_video_keys: set[str] = set()
        self._notified_publication_states: dict[str, tuple[tuple[str, str], ...]] = {}
        self.logger = get_logger(__name__)

    def handle_update(self, update: dict[str, Any]) -> None:
        """Roteia uma mensagem de texto ou clique de botão após validar acesso."""
        if "callback_query" in update:
            self._handle_callback_query(update["callback_query"])
            return
        if "message" in update:
            self._handle_message(update["message"])

    def poll_and_notify_pending(self, limit: int = 5) -> int:
        """Envia push automático para novos episódios `SCRIPTED` ou `AWAITING_APPROVAL`."""
        notifications_sent = 0
        notifications_sent += self._push_unseen_scripts(limit=limit)
        notifications_sent += self._push_unseen_videos(limit=limit)
        return notifications_sent

    def seed_notified_publications(self, limit: int = 10) -> None:
        """Marca publicações já concluídas no boot para evitar reenvio após restart."""
        try:
            episodes = self.api_client.list_episodes(status_filter="PUBLISHED", limit=limit)
        except ControlPlaneAPIError as api_error:
            self.logger.warning("Publication seed check failed: %s", api_error)
            return

        for summary in episodes:
            episode_key = str(summary["episode_key"])
            try:
                full_episode = self.api_client.get_episode(episode_key)
            except ControlPlaneAPIError:
                continue
            signature = self._publication_state_signature(full_episode)
            if signature:
                self._notified_publication_states[episode_key] = signature

    def poll_and_notify_publications(self, limit: int = 5) -> int:
        """Notifica automaticamente o chat quando um episódio publica ou falha."""
        try:
            episodes = self.api_client.list_episodes(status_filter="PUBLISHED", limit=limit)
        except ControlPlaneAPIError as api_error:
            self.logger.warning("Push check (PUBLISHED) failed: %s", api_error)
            return 0

        sent_count = 0
        for summary in episodes:
            episode_key = str(summary["episode_key"])
            try:
                full_episode = self.api_client.get_episode(episode_key)
            except ControlPlaneAPIError:
                continue
            signature = self._publication_state_signature(full_episode)
            if not signature:
                continue
            if self._notified_publication_states.get(episode_key) == signature:
                continue
            self.messenger.send_message(
                chat_id=self.allowed_chat_id,
                text=format_publications_card(full_episode),
            )
            self._notified_publication_states[episode_key] = signature
            sent_count += 1
        return sent_count

    @staticmethod
    def _publication_state_signature(episode: dict[str, Any]) -> tuple[tuple[str, str], ...]:
        """Gera assinatura estável `(platform, status)` das publicações finalizadas."""
        publications = episode.get("publications") or []
        return tuple(
            sorted(
                (str(pub.get("platform", "")), str(pub.get("status", "")))
                for pub in publications
                if pub.get("status") in {"PUBLISHED", "FAILED"}
            )
        )

    def _push_unseen_scripts(self, limit: int) -> int:
        """Notifica proativamente roteiros `SCRIPTED` ainda não enviados nesta sessão."""
        try:
            episodes = self.api_client.list_episodes(status_filter="SCRIPTED", limit=limit)
        except ControlPlaneAPIError as api_error:
            self.logger.warning("Push check (SCRIPTED) failed: %s", api_error)
            return 0

        sent_count = 0
        for summary in episodes:
            episode_key = str(summary["episode_key"])
            if episode_key in self._notified_script_keys:
                continue
            full_episode = self.api_client.get_episode(episode_key)
            self.messenger.send_message(
                chat_id=self.allowed_chat_id,
                text=format_script_review_card(full_episode),
                reply_markup=build_script_review_keyboard(episode_key),
            )
            self._notified_script_keys.add(episode_key)
            sent_count += 1
        return sent_count

    def _push_unseen_videos(self, limit: int) -> int:
        """Notifica proativamente vídeos `AWAITING_APPROVAL` ainda não enviados."""
        try:
            episodes = self.api_client.list_episodes(
                status_filter="AWAITING_APPROVAL",
                limit=limit,
            )
        except ControlPlaneAPIError as api_error:
            self.logger.warning("Push check (AWAITING_APPROVAL) failed: %s", api_error)
            return 0

        sent_count = 0
        for summary in episodes:
            episode_key = str(summary["episode_key"])
            if episode_key in self._notified_video_keys:
                continue
            full_episode = self.api_client.get_episode(episode_key)
            if self._send_video_review_card(
                chat_id=self.allowed_chat_id,
                episode=full_episode,
                notify_missing=False,
            ):
                self._notified_video_keys.add(episode_key)
                sent_count += 1
        return sent_count

    def _is_authorized(self, chat_id: str) -> bool:
        """Bloqueia silenciosamente qualquer chat diferente de `allowed_chat_id`."""
        if str(chat_id) != self.allowed_chat_id:
            self.logger.warning("Unauthorized Telegram chat_id ignored: %s", chat_id)
            return False
        return True

    def _handle_message(self, message: dict[str, Any]) -> None:
        """Interpreta comandos (`/pending`, `/videos`, `/edit`, `/cancel`, `/help`)."""
        chat_id = str(message.get("chat", {}).get("id", ""))
        if not self._is_authorized(chat_id):
            return

        text = str(message.get("text", "")).strip()
        if not text:
            return

        if text.startswith("/cancel"):
            self._handle_cancel_command(chat_id)
        elif text.startswith("/pending"):
            self._handle_pending_command(chat_id)
        elif text.startswith("/videos"):
            self._handle_videos_command(chat_id)
        elif text.startswith("/publications"):
            self._handle_publications_command(chat_id)
        elif text.startswith("/metrics"):
            self._handle_metrics_command(chat_id, text)
        elif text.startswith("/analyze"):
            self._handle_analyze_command(chat_id, text)
        elif text.startswith("/edit"):
            self._handle_edit_command(chat_id, text)
        elif text.startswith("/start") or text.startswith("/help"):
            self.messenger.send_message(
                chat_id=chat_id,
                text=(
                    "Comandos HITL (Estágios 1 e 2):\n"
                    "/pending — listar roteiros SCRIPTED para revisão\n"
                    "/videos — enviar vídeos AWAITING_APPROVAL (.mp4)\n"
                    "/publications — consultar links e erros de publicação\n"
                    "/metrics [pt-BR|en-US] — resumo geral de métricas e audiência\n"
                    "/analyze <episode_key> — retenção por turno e maior queda\n"
                    "/edit <episode_key> <turn_index> <novo texto> — atalho direto\n"
                    "/cancel — cancelar edição guiada em andamento"
                ),
            )
        elif not text.startswith("/") and chat_id in self._pending_edits:
            self._apply_pending_edit(chat_id, text)

    def _handle_cancel_command(self, chat_id: str) -> None:
        """Cancela a sessão de edição pendente e restaura os botões do cartão."""
        pending = self._pending_edits.pop(chat_id, None)
        if pending is None:
            self.messenger.send_message(chat_id, "Nenhuma edição ativa no momento.")
            return

        if pending.card_message_id is not None:
            try:
                episode = self.api_client.get_episode(pending.episode_key)
                self.messenger.edit_message_text(
                    chat_id=chat_id,
                    message_id=pending.card_message_id,
                    text=format_script_review_card(episode),
                    reply_markup=build_script_review_keyboard(pending.episode_key),
                )
            except ControlPlaneAPIError:
                pass

        self.messenger.send_message(chat_id, "Edição cancelada.")

    def _apply_pending_edit(self, chat_id: str, new_text: str) -> None:
        """Envia o novo texto da sessão guiada para a API e atualiza o cartão."""
        pending = self._pending_edits[chat_id]
        try:
            self.api_client.patch_turn_text(pending.episode_key, pending.turn_index, new_text)
        except ControlPlaneAPIError as api_error:
            self.messenger.send_message(
                chat_id,
                f"Erro [{api_error.code}]: {api_error.translation}\n"
                "Envie um novo texto ou /cancel para cancelar.",
            )
            return

        self._pending_edits.pop(chat_id, None)
        if pending.card_message_id is not None:
            updated_episode = self.api_client.get_episode(pending.episode_key)
            self.messenger.edit_message_text(
                chat_id=chat_id,
                message_id=pending.card_message_id,
                text=format_script_review_card(updated_episode),
                reply_markup=build_script_review_keyboard(pending.episode_key),
            )

        self.messenger.send_message(
            chat_id,
            f"✅ Turno {pending.turn_index} atualizado! O cartão acima já reflete o novo texto.",
        )

    def _handle_pending_command(self, chat_id: str) -> None:
        """Lista episódios `SCRIPTED` na Control Plane API e envia cartões."""
        try:
            episodes = self.api_client.list_episodes(status_filter="SCRIPTED", limit=5)
        except ControlPlaneAPIError as api_error:
            self.messenger.send_message(
                chat_id,
                f"Erro [{api_error.code}]: {api_error.translation}",
            )
            return

        if not episodes:
            self.messenger.send_message(
                chat_id,
                "Nenhum episódio SCRIPTED aguardando revisão.",
            )
            return

        for summary in episodes:
            episode_key = str(summary["episode_key"])
            full_episode = self.api_client.get_episode(episode_key)
            self.messenger.send_message(
                chat_id=chat_id,
                text=format_script_review_card(full_episode),
                reply_markup=build_script_review_keyboard(episode_key),
            )
            self._notified_script_keys.add(episode_key)

    def _handle_videos_command(self, chat_id: str) -> None:
        """Lista episódios `AWAITING_APPROVAL` e envia cada `.mp4` para revisão."""
        try:
            episodes = self.api_client.list_episodes(
                status_filter="AWAITING_APPROVAL",
                limit=5,
            )
        except ControlPlaneAPIError as api_error:
            self.messenger.send_message(
                chat_id,
                f"Erro [{api_error.code}]: {api_error.translation}",
            )
            return

        if not episodes:
            self.messenger.send_message(
                chat_id,
                "Nenhum vídeo AWAITING_APPROVAL aguardando aprovação.",
            )
            return

        for summary in episodes:
            episode_key = str(summary["episode_key"])
            full_episode = self.api_client.get_episode(episode_key)
            if self._send_video_review_card(
                chat_id=chat_id,
                episode=full_episode,
                notify_missing=True,
            ):
                self._notified_video_keys.add(episode_key)

    def _handle_publications_command(self, chat_id: str) -> None:
        """Lista os últimos episódios `PUBLISHED` com status/links por plataforma."""
        try:
            episodes = self.api_client.list_episodes(
                status_filter="PUBLISHED",
                limit=5,
            )
        except ControlPlaneAPIError as api_error:
            self.messenger.send_message(
                chat_id,
                f"Erro [{api_error.code}]: {api_error.translation}",
            )
            return

        if not episodes:
            self.messenger.send_message(
                chat_id,
                "Nenhum episódio PUBLISHED encontrado.",
            )
            return

        for summary in episodes:
            episode_key = str(summary["episode_key"])
            full_episode = self.api_client.get_episode(episode_key)
            self.messenger.send_message(
                chat_id=chat_id,
                text=format_publications_card(full_episode),
            )

    def _handle_metrics_command(self, chat_id: str, text: str) -> None:
        """Exibe overview consolidado de métricas e audiência por idioma/rede."""
        parts = text.split(maxsplit=1)
        locale: str | None = None
        if len(parts) == 2:
            candidate = parts[1].strip()
            if candidate not in {"pt-BR", "en-US"}:
                self.messenger.send_message(
                    chat_id,
                    "Uso: /metrics ou /metrics pt-BR ou /metrics en-US",
                )
                return
            locale = candidate

        try:
            overview = self.api_client.get_analytics_overview(locale=locale, limit=20)
        except ControlPlaneAPIError as api_error:
            self.messenger.send_message(
                chat_id,
                f"Erro [{api_error.code}]: {api_error.translation}",
            )
            return

        self.messenger.send_message(
            chat_id,
            format_metrics_overview_card(overview),
        )

    def _handle_analyze_command(self, chat_id: str, text: str) -> None:
        """Exibe análise de retenção por turno e comentários de um episódio."""
        parts = text.split(maxsplit=1)
        if len(parts) < 2 or not parts[1].strip():
            self.messenger.send_message(
                chat_id,
                "Uso: /analyze <episode_key>",
            )
            return

        episode_key = parts[1].strip()
        try:
            analysis = self.api_client.get_episode_analytics(episode_key)
        except ControlPlaneAPIError as api_error:
            self.messenger.send_message(
                chat_id,
                f"Erro [{api_error.code}]: {api_error.translation}",
            )
            return

        self.messenger.send_message(
            chat_id,
            format_episode_analysis_card(analysis),
        )

    def _send_video_review_card(
        self,
        chat_id: str,
        episode: dict[str, Any],
        notify_missing: bool,
    ) -> bool:
        """Valida existência do `.mp4` em disco e envia o preview com botões."""
        episode_key = str(episode["episode_key"])
        raw_render_path = episode.get("render_path")
        video_path = Path(str(raw_render_path)) if raw_render_path else None
        if video_path is None or not video_path.exists():
            if notify_missing:
                self.messenger.send_message(
                    chat_id,
                    f"⚠️ Vídeo de {episode_key} não encontrado em disco ({raw_render_path}).",
                )
            return False

        self.messenger.send_video(
            chat_id=chat_id,
            video_path=video_path,
            caption=format_video_review_caption(episode),
            reply_markup=build_video_review_keyboard(episode_key),
        )
        return True

    def _handle_edit_command(self, chat_id: str, raw_command: str) -> None:
        """Valida sintaxe de `/edit` e envia alteração de fala via `PATCH /turn`."""
        parts = raw_command.split(maxsplit=3)
        if len(parts) < 4:
            self.messenger.send_message(
                chat_id,
                "Uso: /edit <episode_key> <turn_index> <novo texto>",
            )
            return

        _, episode_key, raw_index, new_text = parts
        try:
            turn_index = int(raw_index)
        except ValueError:
            self.messenger.send_message(
                chat_id,
                "O índice do turno precisa ser um número inteiro.",
            )
            return

        try:
            self.api_client.patch_turn_text(episode_key, turn_index, new_text)
        except ControlPlaneAPIError as api_error:
            self.messenger.send_message(
                chat_id,
                f"Erro [{api_error.code}]: {api_error.translation}",
            )
            return

        self.messenger.send_message(
            chat_id,
            f"Turno {turn_index} de {episode_key} atualizado com sucesso! Cache invalidado.",
        )

    def _handle_callback_query(self, callback_query: dict[str, Any]) -> None:
        """Processa navegação de edição, seleção de turno e decisões finais HITL."""
        callback_id = str(callback_query.get("id", ""))
        message = callback_query.get("message") or {}
        chat_id = str(message.get("chat", {}).get("id", ""))
        if not self._is_authorized(chat_id):
            return

        raw_message_id = message.get("message_id")
        message_id = int(raw_message_id) if raw_message_id is not None else None
        original_text = message.get("text")
        original_caption = message.get("caption")

        callback_data = str(callback_query.get("data", ""))
        parts = callback_data.split(":")
        action = parts[0]

        if action == "pick_edit" and len(parts) == 2:
            self._handle_pick_edit_callback(chat_id, message_id, callback_id, parts[1])
            return
        if action == "back_card" and len(parts) == 2:
            self._handle_back_card_callback(chat_id, message_id, callback_id, parts[1])
            return
        if action == "edit_turn" and len(parts) == 3:
            self._handle_select_turn_callback(
                chat_id=chat_id,
                message_id=message_id,
                callback_id=callback_id,
                episode_key=parts[1],
                raw_turn_index=parts[2],
            )
            return
        if action in SCRIPT_ACTION_MAP and len(parts) == 2:
            decision, production_track = SCRIPT_ACTION_MAP[action]
            self._handle_decision_callback(
                chat_id=chat_id,
                message_id=message_id,
                original_text=original_text,
                callback_id=callback_id,
                episode_key=parts[1],
                decision=decision,
                production_track=production_track,
            )
            return
        if action in VIDEO_DECISION_MAP and len(parts) == 2:
            self._handle_video_decision_callback(
                chat_id=chat_id,
                message_id=message_id,
                original_caption=original_caption,
                callback_id=callback_id,
                episode_key=parts[1],
                decision=VIDEO_DECISION_MAP[action],
            )
            return

        self.messenger.answer_callback_query(callback_id, "Ação desconhecida.")

    def _handle_pick_edit_callback(
        self,
        chat_id: str,
        message_id: int | None,
        callback_id: str,
        episode_key: str,
    ) -> None:
        """Troca os botões do cartão pela lista clicável de turnos do episódio."""
        try:
            episode = self.api_client.get_episode(episode_key)
        except ControlPlaneAPIError as api_error:
            self.messenger.answer_callback_query(callback_id, f"Erro {api_error.code}")
            self.messenger.send_message(
                chat_id,
                f"Erro [{api_error.code}]: {api_error.translation}",
            )
            return

        turns = (episode.get("script_json") or {}).get("turns", [])
        picker_keyboard = build_turn_picker_keyboard(episode_key, turns)
        if message_id is not None:
            self.messenger.edit_message_text(
                chat_id=chat_id,
                message_id=message_id,
                text=format_script_review_card(episode),
                reply_markup=picker_keyboard,
            )
        else:
            self.messenger.send_message(
                chat_id=chat_id,
                text=format_script_review_card(episode),
                reply_markup=picker_keyboard,
            )
        self.messenger.answer_callback_query(callback_id, "Escolha qual turno editar")

    def _handle_back_card_callback(
        self,
        chat_id: str,
        message_id: int | None,
        callback_id: str,
        episode_key: str,
    ) -> None:
        """Restaura os botões principais do cartão e limpa edição pendente."""
        self._pending_edits.pop(chat_id, None)
        if message_id is not None:
            episode = self.api_client.get_episode(episode_key)
            self.messenger.edit_message_text(
                chat_id=chat_id,
                message_id=message_id,
                text=format_script_review_card(episode),
                reply_markup=build_script_review_keyboard(episode_key),
            )
        self.messenger.answer_callback_query(callback_id, "Voltou ao cartão")

    def _handle_select_turn_callback(
        self,
        chat_id: str,
        message_id: int | None,
        callback_id: str,
        episode_key: str,
        raw_turn_index: str,
    ) -> None:
        """Registra o turno escolhido e solicita o novo texto com `ForceReply`."""
        try:
            turn_index = int(raw_turn_index)
        except ValueError:
            self.messenger.answer_callback_query(callback_id, "Turno inválido.")
            return

        episode = self.api_client.get_episode(episode_key)
        turns = (episode.get("script_json") or {}).get("turns", [])
        selected_turn = next((t for t in turns if int(t["index"]) == turn_index), None)
        if selected_turn is None:
            self.messenger.answer_callback_query(callback_id, "Turno não encontrado.")
            return

        self._pending_edits[chat_id] = PendingTurnEdit(
            episode_key=episode_key,
            turn_index=turn_index,
            card_message_id=message_id,
        )
        self.messenger.answer_callback_query(callback_id, f"Editando turno {turn_index}")
        self.messenger.send_message(
            chat_id=chat_id,
            text=(
                f"✏️ Editando turno [{turn_index}] ({selected_turn['speaker'].upper()}):\n"
                f"Texto atual: \"{selected_turn['text']}\"\n\n"
                "Envie apenas o novo texto (ou /cancel para cancelar):"
            ),
            reply_markup={"force_reply": True, "selective": True},
        )

    def _handle_decision_callback(
        self,
        chat_id: str,
        message_id: int | None,
        original_text: str | None,
        callback_id: str,
        episode_key: str,
        decision: str,
        production_track: str | None = None,
    ) -> None:
        """Publica aprovação/rejeição na API, remove botões e carimba o cartão."""
        try:
            self.api_client.submit_review(
                episode_key=episode_key,
                stage="SCRIPT",
                decision=decision,
                reviewer=self.reviewer_name,
                production_track=production_track,
            )
        except ControlPlaneAPIError as api_error:
            self.messenger.answer_callback_query(callback_id, f"Erro {api_error.code}")
            self.messenger.send_message(
                chat_id,
                f"Erro [{api_error.code}]: {api_error.translation}",
            )
            return

        pending = self._pending_edits.get(chat_id)
        if pending is not None and pending.episode_key == episode_key:
            self._pending_edits.pop(chat_id, None)

        if decision == "APPROVED" and production_track == "veo_manual":
            toast = "Aprovado para Veo!"
        elif decision == "APPROVED" and production_track == "remotion_2d":
            toast = "Aprovado 2D Auto!"
        else:
            toast = f"Roteiro {decision}!"
        self.messenger.answer_callback_query(callback_id, toast)
        if message_id is not None:
            episode_fallback = None if original_text else self.api_client.get_episode(episode_key)
            stamped_text = format_decided_script_card(
                episode_key=episode_key,
                decision=decision,
                original_text=original_text,
                episode=episode_fallback,
                production_track=production_track,
            )
            self.messenger.edit_message_text(
                chat_id=chat_id,
                message_id=message_id,
                text=stamped_text,
                reply_markup={"inline_keyboard": []},
            )
            return

        track_suffix = f" ({production_track})" if production_track else ""
        self.messenger.send_message(
            chat_id,
            f"Decisão registrada: {episode_key} -> SCRIPT {decision}{track_suffix}.",
        )

    def _handle_video_decision_callback(
        self,
        chat_id: str,
        message_id: int | None,
        original_caption: str | None,
        callback_id: str,
        episode_key: str,
        decision: str,
    ) -> None:
        """Registra aprovação/rejeição de vídeo (`VIDEO`) e carimba a legenda."""
        try:
            self.api_client.submit_review(
                episode_key=episode_key,
                stage="VIDEO",
                decision=decision,
                reviewer=self.reviewer_name,
            )
        except ControlPlaneAPIError as api_error:
            self.messenger.answer_callback_query(callback_id, f"Erro {api_error.code}")
            self.messenger.send_message(
                chat_id,
                f"Erro [{api_error.code}]: {api_error.translation}",
            )
            return

        self.messenger.answer_callback_query(callback_id, f"Vídeo {decision}!")
        if message_id is not None:
            episode_fallback = (
                None if original_caption else self.api_client.get_episode(episode_key)
            )
            stamped_caption = format_decided_video_caption(
                episode_key=episode_key,
                decision=decision,
                original_caption=original_caption,
                episode=episode_fallback,
            )
            self.messenger.edit_message_caption(
                chat_id=chat_id,
                message_id=message_id,
                caption=stamped_caption,
                reply_markup={"inline_keyboard": []},
            )
            return

        self.messenger.send_message(
            chat_id,
            f"Decisão registrada: {episode_key} -> VIDEO {decision}.",
        )
