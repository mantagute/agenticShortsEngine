"""Controller de orquestração HITL (Estágio 1) agnóstico de mensageiro.

Depende exclusivamente das portas `EpisodeControlPlane` e `HITLMessenger`:
- Aplica segurança Fail-Closed validando `allowed_chat_id` antes de agir.
- Formata cartões de roteiro e teclados inline de aprovação/rejeição.
- Oferece edição guiada por botões (`ForceReply`) sem precisar copiar UUIDs.
- Carimba cartões in-place após decisão final, removendo os botões de ação.
"""

from dataclasses import dataclass
from typing import Any

from src.connectors.control_plane_client import ControlPlaneAPIError
from src.ports.hitl_port import EpisodeControlPlane, HITLMessenger
from src.utils.logger import get_logger

SCRIPT_DECISION_MAP: dict[str, str] = {
    "approve_script": "APPROVED",
    "reject_script": "REJECTED",
}

DECISION_STAMP_LABELS: dict[str, str] = {
    "APPROVED": "✅ DECISÃO: APROVADO (SCRIPT_APPROVED)",
    "REJECTED": "❌ DECISÃO: REJEITADO (REJECTED)",
}


@dataclass(frozen=True)
class PendingTurnEdit:
    """Representa uma sessão ativa de edição guiada aguardando texto do operador."""

    episode_key: str
    turn_index: int
    card_message_id: int | None


def format_script_review_card(episode: dict[str, Any]) -> str:
    """Formata o roteiro completo em cartão legível para revisão no celular."""
    header = (
        f"Episódio [{episode['locale']}] — {episode['episode_key']}\n"
        f"Manchete: {episode.get('headline_card') or '(sem manchete)'}\n"
        f"Status: {episode['status']} | Custo: USD {episode.get('total_cost_usd', 0.0)}\n"
        "---"
    )
    script_json = episode.get("script_json") or {}
    turn_lines = [
        f"[{turn['index']}] {turn['speaker'].upper()} ({turn['emotion']}): {turn['text']}"
        for turn in script_json.get("turns", [])
    ]
    footer = "---\nUse os botões abaixo para aprovar, rejeitar ou editar uma fala."
    return "\n".join([header, *turn_lines, footer])


def format_decided_script_card(
    episode_key: str,
    decision: str,
    original_text: str | None = None,
    episode: dict[str, Any] | None = None,
) -> str:
    """Adiciona o carimbo imutável da decisão humana no topo do cartão do episódio."""
    stamp = DECISION_STAMP_LABELS.get(decision, f"DECISÃO: {decision}")
    if original_text:
        return f"{stamp}\n\n{original_text}"
    if episode is not None:
        return f"{stamp}\n\n{format_script_review_card(episode)}"
    return f"{stamp}\nEpisódio: {episode_key}"


def build_script_review_keyboard(episode_key: str) -> dict[str, Any]:
    """Cria teclado inline de Estágio 1 (Aprovar, Rejeitar e Editar Fala)."""
    return {
        "inline_keyboard": [
            [
                {
                    "text": "✅ Aprovar",
                    "callback_data": f"approve_script:{episode_key}",
                },
                {
                    "text": "❌ Rejeitar",
                    "callback_data": f"reject_script:{episode_key}",
                },
            ],
            [
                {
                    "text": "✏️ Editar Fala",
                    "callback_data": f"pick_edit:{episode_key}",
                }
            ],
        ]
    }


def build_turn_picker_keyboard(
    episode_key: str,
    turns: list[dict[str, Any]],
) -> dict[str, Any]:
    """Cria teclado inline com um botão por turno para seleção sem digitar UUID."""
    rows: list[list[dict[str, str]]] = []
    current_row: list[dict[str, str]] = []

    for turn in turns:
        turn_index = int(turn["index"])
        speaker = str(turn["speaker"]).upper()
        current_row.append(
            {
                "text": f"[{turn_index}] {speaker}",
                "callback_data": f"edit_turn:{episode_key}:{turn_index}",
            }
        )
        if len(current_row) == 2:
            rows.append(current_row)
            current_row = []

    if current_row:
        rows.append(current_row)

    rows.append([{"text": "⬅️ Voltar", "callback_data": f"back_card:{episode_key}"}])
    return {"inline_keyboard": rows}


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
        self.logger = get_logger(__name__)

    def handle_update(self, update: dict[str, Any]) -> None:
        """Roteia uma mensagem de texto ou clique de botão após validar acesso."""
        if "callback_query" in update:
            self._handle_callback_query(update["callback_query"])
            return
        if "message" in update:
            self._handle_message(update["message"])

    def _is_authorized(self, chat_id: str) -> bool:
        """Bloqueia silenciosamente qualquer chat diferente de `allowed_chat_id`."""
        if str(chat_id) != self.allowed_chat_id:
            self.logger.warning("Unauthorized Telegram chat_id ignored: %s", chat_id)
            return False
        return True

    def _handle_message(self, message: dict[str, Any]) -> None:
        """Interpreta comandos (`/pending`, `/edit`, `/cancel`, `/help`) ou texto livre."""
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
        elif text.startswith("/edit"):
            self._handle_edit_command(chat_id, text)
        elif text.startswith("/start") or text.startswith("/help"):
            self.messenger.send_message(
                chat_id=chat_id,
                text=(
                    "Comandos HITL Estágio 1:\n"
                    "/pending — listar episódios SCRIPTED para revisão\n"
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
        if action in SCRIPT_DECISION_MAP and len(parts) == 2:
            self._handle_decision_callback(
                chat_id=chat_id,
                message_id=message_id,
                original_text=original_text,
                callback_id=callback_id,
                episode_key=parts[1],
                decision=SCRIPT_DECISION_MAP[action],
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
    ) -> None:
        """Publica aprovação/rejeição na API, remove botões e carimba o cartão."""
        try:
            self.api_client.submit_review(
                episode_key=episode_key,
                stage="SCRIPT",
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

        pending = self._pending_edits.get(chat_id)
        if pending is not None and pending.episode_key == episode_key:
            self._pending_edits.pop(chat_id, None)

        self.messenger.answer_callback_query(callback_id, f"Roteiro {decision}!")
        if message_id is not None:
            episode_fallback = None if original_text else self.api_client.get_episode(episode_key)
            stamped_text = format_decided_script_card(
                episode_key=episode_key,
                decision=decision,
                original_text=original_text,
                episode=episode_fallback,
            )
            self.messenger.edit_message_text(
                chat_id=chat_id,
                message_id=message_id,
                text=stamped_text,
                reply_markup={"inline_keyboard": []},
            )
            return

        self.messenger.send_message(
            chat_id,
            f"Decisão registrada: {episode_key} -> SCRIPT {decision}.",
        )
