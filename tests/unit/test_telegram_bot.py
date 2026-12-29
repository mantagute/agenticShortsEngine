"""Testes do `HITLBotController` (segurança fail-closed, edição guiada e carimbos)."""

from datetime import date, datetime
from pathlib import Path
from typing import Any

from src.connectors.control_plane_client import ControlPlaneAPIError
from src.controllers.hitl_bot_controller import HITLBotController
from src.workers.telegram_bot import resolve_due_push_slot


class _FakeControlPlaneClient:
    """Dublê em memória de `EpisodeControlPlane` para testar o fluxo HITL."""

    def __init__(self) -> None:
        self.reviews_submitted: list[dict[str, Any]] = []
        self.turns_patched: list[tuple[str, int, str]] = []
        self.fail_next_review: ControlPlaneAPIError | None = None
        self.video_render_path: str | None = None
        self.published_episode_keys: list[str] = []
        self.publications_by_key: dict[str, list[dict[str, Any]]] = {}
        self.analytics_overview_calls: list[tuple[str | None, int]] = []
        self.episode_analytics_calls: list[str] = []
        self.turn_texts: dict[int, str] = {
            0: "Falta mindset para extrair valuation.",
            1: "Valuation o caralho, paga meu boleto!",
        }

    def list_episodes(
        self,
        status_filter: str,
        locale: str | None = None,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        """Simula `GET /episodes` para Estágio 1 (`SCRIPTED`) e Estágio 2."""
        del locale, limit
        if status_filter == "SCRIPTED":
            return [{"episode_key": "ep-123"}]
        if status_filter == "AWAITING_APPROVAL" and self.video_render_path is not None:
            return [{"episode_key": "ep-vid-1"}]
        if status_filter == "PUBLISHED":
            return [{"episode_key": key} for key in self.published_episode_keys]
        return []

    def get_episode(self, episode_key: str) -> dict[str, Any]:
        """Simula `GET /episode/{episode_key}` refletindo edições e vídeo."""
        is_video = episode_key == "ep-vid-1"
        return {
            "episode_key": episode_key,
            "locale": "pt-BR",
            "headline_card": "Vikings de IA e o Boleto",
            "status": "AWAITING_APPROVAL" if is_video else "SCRIPTED",
            "visual_renderer": "remotion_3d_reactive" if is_video else None,
            "render_path": self.video_render_path if is_video else None,
            "total_cost_usd": 0.0,
            "publications": self.publications_by_key.get(episode_key, []),
            "script_json": {
                "turns": [
                    {
                        "index": 0,
                        "speaker": "intelectual",
                        "emotion": "desprezo",
                        "text": self.turn_texts[0],
                    },
                    {
                        "index": 1,
                        "speaker": "ira",
                        "emotion": "indignado",
                        "text": self.turn_texts[1],
                    },
                ]
            },
        }

    def submit_review(
        self,
        episode_key: str,
        stage: str,
        decision: str,
        reviewer: str,
        notes: str | None = None,
        production_track: str | None = None,
    ) -> dict[str, Any]:
        """Registra a revisão em memória ou simula erro HTTP da API."""
        if self.fail_next_review is not None:
            raise self.fail_next_review
        record = {
            "episode_key": episode_key,
            "stage": stage,
            "decision": decision,
            "reviewer": reviewer,
            "notes": notes,
            "production_track": production_track,
        }
        self.reviews_submitted.append(record)
        return record

    def patch_turn_text(
        self,
        episode_key: str,
        turn_index: int,
        new_text: str,
    ) -> dict[str, Any]:
        """Registra alterações de fala enviadas e atualiza o estado em memória."""
        self.turns_patched.append((episode_key, turn_index, new_text))
        self.turn_texts[turn_index] = new_text
        return {"episode_key": episode_key, "turn_index": turn_index, "text": new_text}

    def get_analytics_overview(
        self,
        locale: str | None = None,
        limit: int = 20,
    ) -> dict[str, Any]:
        """Simula `GET /analytics/overview` registrando o filtro solicitado."""
        self.analytics_overview_calls.append((locale, limit))
        return {
            "locale_filter": locale,
            "published_episodes_analyzed": 2,
            "by_locale_platform": {
                "pt-BR": {
                    "youtube": {
                        "views": 1200,
                        "likes": 85,
                        "comments": 14,
                        "shares": 7,
                        "saves": 0,
                        "avg_view_pct": 62.5,
                    }
                }
            },
            "audience": [
                {"locale": "pt-BR", "platform": "youtube", "followers_count": 42}
            ],
            "top_episodes": [
                {
                    "episode_key": "ep-top-1",
                    "locale": "pt-BR",
                    "headline_card": "Taxa do Cafe",
                    "total_views": 1200,
                }
            ],
        }

    def get_episode_analytics(self, episode_key: str) -> dict[str, Any]:
        """Simula `GET /analytics/episode/{episode_key}` com retenção e comentários."""
        self.episode_analytics_calls.append(episode_key)
        return {
            "episode_key": episode_key,
            "locale": "pt-BR",
            "headline_card": "Taxa do Cafe",
            "platforms": {
                "youtube": {
                    "views": 1200,
                    "likes": 85,
                    "comments": 14,
                    "shares": 7,
                    "saves": 0,
                    "avg_view_pct": 62.5,
                    "top_comments": ["Quero parte 2!"],
                }
            },
            "retention_analysis": {
                "has_curve": True,
                "source_platform": "youtube",
                "diagnosis": "sharp_turn_dropoff",
                "hook_hold_3s_pct": 82.0,
                "retention_25_pct": 78.0,
                "retention_50_pct": 66.0,
                "retention_75_pct": 45.0,
                "retention_end_pct": 40.0,
                "biggest_dropoff_turn": {
                    "turn_index": 2,
                    "speaker": "intelectual",
                    "start_s": 8.0,
                    "end_s": 13.0,
                    "drop_pct": 21.0,
                    "text": "Explicacao longa sobre margem operacional.",
                },
            },
        }


class _FakeHITLMessenger:
    """Dublê em memória de `HITLMessenger` capturando envios e edições."""

    def __init__(self) -> None:
        self.messages: list[dict[str, Any]] = []
        self.videos: list[dict[str, Any]] = []
        self.edited_messages: list[dict[str, Any]] = []
        self.edited_captions: list[dict[str, Any]] = []
        self.callbacks: list[tuple[str, str]] = []

    def send_message(
        self,
        chat_id: str,
        text: str,
        reply_markup: dict[str, Any] | None = None,
    ) -> None:
        """Armazena a mensagem enviada para inspeção nos asserts."""
        self.messages.append(
            {"chat_id": chat_id, "text": text, "reply_markup": reply_markup}
        )

    def send_video(
        self,
        chat_id: str,
        video_path: Path,
        caption: str,
        reply_markup: dict[str, Any] | None = None,
    ) -> None:
        """Armazena envios de `.mp4` para inspeção nos asserts."""
        self.videos.append(
            {
                "chat_id": chat_id,
                "video_path": video_path,
                "caption": caption,
                "reply_markup": reply_markup,
            }
        )

    def answer_callback_query(self, callback_query_id: str, text: str) -> None:
        """Armazena a resposta de callback para inspeção nos asserts."""
        self.callbacks.append((callback_query_id, text))

    def edit_message_text(
        self,
        chat_id: str,
        message_id: int,
        text: str,
        reply_markup: dict[str, Any] | None = None,
    ) -> None:
        """Armazena edições in-place de cartões para inspeção nos asserts."""
        self.edited_messages.append(
            {
                "chat_id": chat_id,
                "message_id": message_id,
                "text": text,
                "reply_markup": reply_markup,
            }
        )

    def edit_message_caption(
        self,
        chat_id: str,
        message_id: int,
        caption: str,
        reply_markup: dict[str, Any] | None = None,
    ) -> None:
        """Armazena edições in-place de legendas de vídeo para inspeção."""
        self.edited_captions.append(
            {
                "chat_id": chat_id,
                "message_id": message_id,
                "caption": caption,
                "reply_markup": reply_markup,
            }
        )


def test_unauthorized_chat_id_is_silently_blocked() -> None:
    """Chat não autorizado não pode listar nem aprovar episódios (fail-closed)."""
    api_client = _FakeControlPlaneClient()
    messenger = _FakeHITLMessenger()
    controller = HITLBotController(
        api_client=api_client,
        messenger=messenger,
        allowed_chat_id="999",
    )

    controller.handle_update({"message": {"chat": {"id": "111"}, "text": "/pending"}})
    controller.handle_update(
        {
            "callback_query": {
                "id": "cb-1",
                "data": "approve_script:ep-123",
                "message": {"chat": {"id": "111"}, "message_id": 10},
            }
        }
    )

    assert messenger.messages == []
    assert messenger.edited_messages == []
    assert api_client.reviews_submitted == []


def test_pending_formats_card_with_inline_approval_and_edit_buttons() -> None:
    """Comando `/pending` envia cartão com Aprovar Veo, Aprovar 2D, Editar e Rejeitar."""
    api_client = _FakeControlPlaneClient()
    messenger = _FakeHITLMessenger()
    controller = HITLBotController(
        api_client=api_client,
        messenger=messenger,
        allowed_chat_id="999",
    )

    controller.handle_update({"message": {"chat": {"id": "999"}, "text": "/pending"}})

    assert len(messenger.messages) == 1
    sent = messenger.messages[0]
    assert "Vikings de IA e o Boleto" in sent["text"]
    assert "[0] INTELECTUAL" in sent["text"]
    keyboard = sent["reply_markup"]["inline_keyboard"]
    assert keyboard[0][0]["callback_data"] == "approve_veo:ep-123"
    assert keyboard[0][1]["callback_data"] == "approve_2d:ep-123"
    assert keyboard[1][0]["callback_data"] == "pick_edit:ep-123"
    assert keyboard[1][1]["callback_data"] == "reject_script:ep-123"


def test_approve_veo_and_approve_2d_route_production_track() -> None:
    """Botões `approve_veo` e `approve_2d` enviam `production_track` e carimbam correto."""
    api_client = _FakeControlPlaneClient()
    messenger = _FakeHITLMessenger()
    controller = HITLBotController(
        api_client=api_client,
        messenger=messenger,
        allowed_chat_id="999",
    )

    controller.handle_update(
        {
            "callback_query": {
                "id": "cb-veo",
                "data": "approve_veo:ep-123",
                "message": {"chat": {"id": "999"}, "message_id": 10, "text": "Card Veo"},
            }
        }
    )
    assert api_client.reviews_submitted[-1]["production_track"] == "veo_manual"
    assert "APROVADO PARA VEO" in messenger.edited_messages[-1]["text"]

    controller.handle_update(
        {
            "callback_query": {
                "id": "cb-2d",
                "data": "approve_2d:ep-123",
                "message": {"chat": {"id": "999"}, "message_id": 11, "text": "Card 2D"},
            }
        }
    )
    assert api_client.reviews_submitted[-1]["production_track"] == "remotion_2d"
    assert "APROVADO 2D AUTO" in messenger.edited_messages[-1]["text"]


def test_approve_stamps_card_and_removes_inline_buttons() -> None:
    """Aprovar carimba o cartão original e remove os botões para evitar duplo clique."""
    api_client = _FakeControlPlaneClient()
    messenger = _FakeHITLMessenger()
    controller = HITLBotController(
        api_client=api_client,
        messenger=messenger,
        allowed_chat_id="999",
    )

    controller.handle_update(
        {
            "callback_query": {
                "id": "cb-stamp",
                "data": "approve_script:ep-123",
                "message": {
                    "chat": {"id": "999"},
                    "message_id": 42,
                    "text": "Cartao original do episodio",
                },
            }
        }
    )

    assert api_client.reviews_submitted[0]["decision"] == "APPROVED"
    assert messenger.callbacks == [("cb-stamp", "Roteiro APPROVED!")]
    assert len(messenger.edited_messages) == 1
    edited = messenger.edited_messages[0]
    assert edited["message_id"] == 42
    assert "✅ DECISÃO: APROVADO (SCRIPT_APPROVED)" in edited["text"]
    assert "Cartao original do episodio" in edited["text"]
    assert edited["reply_markup"] == {"inline_keyboard": []}


def test_guided_button_edit_flow_updates_turn_and_refreshes_card() -> None:
    """Edição por botões pede texto via ForceReply e atualiza o cartão in-place."""
    api_client = _FakeControlPlaneClient()
    messenger = _FakeHITLMessenger()
    controller = HITLBotController(
        api_client=api_client,
        messenger=messenger,
        allowed_chat_id="999",
    )

    # 1. Usuario toca em "Editar Fala"
    controller.handle_update(
        {
            "callback_query": {
                "id": "cb-pick",
                "data": "pick_edit:ep-123",
                "message": {"chat": {"id": "999"}, "message_id": 55},
            }
        }
    )
    picker_buttons = messenger.edited_messages[-1]["reply_markup"]["inline_keyboard"]
    assert picker_buttons[0][1]["callback_data"] == "edit_turn:ep-123:1"
    assert picker_buttons[1][0]["callback_data"] == "back_card:ep-123"

    # 2. Usuario toca no turno [1] IRA
    controller.handle_update(
        {
            "callback_query": {
                "id": "cb-turn",
                "data": "edit_turn:ep-123:1",
                "message": {"chat": {"id": "999"}, "message_id": 55},
            }
        }
    )
    prompt_msg = messenger.messages[-1]
    assert prompt_msg["reply_markup"] == {"force_reply": True, "selective": True}
    assert "Editando turno [1] (IRA)" in prompt_msg["text"]

    # 3. Usuario digita apenas o novo texto (sem /edit nem UUID)
    controller.handle_update(
        {
            "message": {
                "chat": {"id": "999"},
                "text": "Ninguem aguenta mais discurso de coach no busao!",
            }
        }
    )

    assert api_client.turns_patched == [
        ("ep-123", 1, "Ninguem aguenta mais discurso de coach no busao!")
    ]
    refreshed = messenger.edited_messages[-1]
    assert refreshed["message_id"] == 55
    assert "Ninguem aguenta mais discurso de coach no busao!" in refreshed["text"]
    assert refreshed["reply_markup"]["inline_keyboard"][0][0]["callback_data"] == (
        "approve_veo:ep-123"
    )


def test_cancel_guided_edit_restores_card_and_clears_state() -> None:
    """Comando `/cancel` interrompe edição guiada e restaura botões originais."""
    api_client = _FakeControlPlaneClient()
    messenger = _FakeHITLMessenger()
    controller = HITLBotController(
        api_client=api_client,
        messenger=messenger,
        allowed_chat_id="999",
    )

    controller.handle_update(
        {
            "callback_query": {
                "id": "cb-turn",
                "data": "edit_turn:ep-123:0",
                "message": {"chat": {"id": "999"}, "message_id": 77},
            }
        }
    )
    controller.handle_update({"message": {"chat": {"id": "999"}, "text": "/cancel"}})
    controller.handle_update(
        {"message": {"chat": {"id": "999"}, "text": "Mensagem solta apos cancelar"}}
    )

    assert api_client.turns_patched == []
    assert "Edição cancelada." in messenger.messages[-1]["text"]
    assert messenger.edited_messages[-1]["message_id"] == 77


def test_edit_command_shortcut_and_validation() -> None:
    """Atalho `/edit` continua funcionando e valida índice inteiro."""
    api_client = _FakeControlPlaneClient()
    messenger = _FakeHITLMessenger()
    controller = HITLBotController(
        api_client=api_client,
        messenger=messenger,
        allowed_chat_id="999",
    )

    controller.handle_update({"message": {"chat": {"id": "999"}, "text": "/edit ep-123"}})
    controller.handle_update(
        {"message": {"chat": {"id": "999"}, "text": "/edit ep-123 abc Texto"}}
    )
    controller.handle_update(
        {
            "message": {
                "chat": {"id": "999"},
                "text": "/edit ep-123 0 Novo texto ajustado.",
            }
        }
    )

    assert "Uso: /edit" in messenger.messages[0]["text"]
    assert "número inteiro" in messenger.messages[1]["text"]
    assert api_client.turns_patched == [("ep-123", 0, "Novo texto ajustado.")]


def test_api_error_surfaces_friendly_translation_to_telegram() -> None:
    """Erro 409 da Control Plane API exibe `code` e `translation` no chat."""
    api_client = _FakeControlPlaneClient()
    api_client.fail_next_review = ControlPlaneAPIError(
        status_code=409,
        payload={
            "code": "ASE002003",
            "translation": "Revisão não permitida no estado atual.",
        },
    )
    messenger = _FakeHITLMessenger()
    controller = HITLBotController(
        api_client=api_client,
        messenger=messenger,
        allowed_chat_id="999",
    )

    controller.handle_update(
        {
            "callback_query": {
                "id": "cb-3",
                "data": "approve_script:ep-123",
                "message": {"chat": {"id": "999"}},
            }
        }
    )

    assert messenger.callbacks == [("cb-3", "Erro ASE002003")]
    assert "ASE002003" in messenger.messages[0]["text"]
    assert "Revisão não permitida" in messenger.messages[0]["text"]


def test_videos_command_sends_mp4_with_publish_and_reject_buttons(tmp_path: Path) -> None:
    """Comando `/videos` envia `.mp4` existente com botões de Estágio 2."""
    fake_mp4 = tmp_path / "final.mp4"
    fake_mp4.write_bytes(b"fake-mp4-content")

    api_client = _FakeControlPlaneClient()
    api_client.video_render_path = str(fake_mp4)
    messenger = _FakeHITLMessenger()
    controller = HITLBotController(
        api_client=api_client,
        messenger=messenger,
        allowed_chat_id="999",
    )

    controller.handle_update({"message": {"chat": {"id": "999"}, "text": "/videos"}})

    assert len(messenger.videos) == 1
    sent_video = messenger.videos[0]
    assert sent_video["video_path"] == fake_mp4
    assert "Vikings de IA e o Boleto" in sent_video["caption"]
    buttons = sent_video["reply_markup"]["inline_keyboard"][0]
    assert buttons[0]["callback_data"] == "approve_video:ep-vid-1"
    assert buttons[1]["callback_data"] == "reject_video:ep-vid-1"


def test_approve_video_submits_stage2_review_and_stamps_caption() -> None:
    """Aprovar vídeo registra `VIDEO/APPROVED`, carimba legenda e remove botões."""
    api_client = _FakeControlPlaneClient()
    messenger = _FakeHITLMessenger()
    controller = HITLBotController(
        api_client=api_client,
        messenger=messenger,
        allowed_chat_id="999",
    )

    controller.handle_update(
        {
            "callback_query": {
                "id": "cb-vid-ok",
                "data": "approve_video:ep-vid-1",
                "message": {
                    "chat": {"id": "999"},
                    "message_id": 88,
                    "caption": "Preview original do video",
                },
            }
        }
    )

    assert api_client.reviews_submitted == [
        {
            "episode_key": "ep-vid-1",
            "stage": "VIDEO",
            "decision": "APPROVED",
            "reviewer": "telegram_operator",
            "notes": None,
            "production_track": None,
        }
    ]
    assert messenger.callbacks == [("cb-vid-ok", "Vídeo APPROVED!")]
    assert len(messenger.edited_captions) == 1
    edited = messenger.edited_captions[0]
    assert edited["message_id"] == 88
    assert "✅ DECISÃO: VÍDEO APROVADO (PUBLISHED)" in edited["caption"]
    assert edited["reply_markup"] == {"inline_keyboard": []}


def test_poll_and_notify_pending_pushes_once_without_duplicates(tmp_path: Path) -> None:
    """Push automático envia roteiro e vídeo novos apenas uma vez por episódio."""
    fake_mp4 = tmp_path / "final.mp4"
    fake_mp4.write_bytes(b"fake-mp4-content")

    api_client = _FakeControlPlaneClient()
    api_client.video_render_path = str(fake_mp4)
    messenger = _FakeHITLMessenger()
    controller = HITLBotController(
        api_client=api_client,
        messenger=messenger,
        allowed_chat_id="999",
    )

    first_count = controller.poll_and_notify_pending()
    second_count = controller.poll_and_notify_pending()

    assert first_count == 2
    assert second_count == 0
    assert len(messenger.messages) == 1
    assert len(messenger.videos) == 1


def test_resolve_due_push_slot_triggers_only_once_at_9am_and_9pm() -> None:
    """Janela agendada dispara apenas uma vez às `09:00` e às `21:00`."""
    day_one = date(2026, 12, 22)
    day_two = date(2026, 12, 23)

    assert resolve_due_push_slot(datetime(2026, 12, 22, 8, 59), None) is None

    morning_slot = resolve_due_push_slot(datetime(2026, 12, 22, 9, 0), None)
    assert morning_slot == (day_one, 9)
    assert resolve_due_push_slot(datetime(2026, 12, 22, 9, 30), morning_slot) is None
    assert resolve_due_push_slot(datetime(2026, 12, 22, 15, 0), morning_slot) is None

    night_slot = resolve_due_push_slot(datetime(2026, 12, 22, 21, 5), morning_slot)
    assert night_slot == (day_one, 21)
    assert resolve_due_push_slot(datetime(2026, 12, 22, 21, 40), night_slot) is None

    next_morning_slot = resolve_due_push_slot(datetime(2026, 12, 23, 9, 0), night_slot)
    assert next_morning_slot == (day_two, 9)


def test_publications_command_lists_links_errors_and_pending() -> None:
    """Comando `/publications` exibe links publicados, erros e pendentes."""
    api_client = _FakeControlPlaneClient()
    api_client.published_episode_keys = ["ep-pub-1", "ep-pub-2"]
    api_client.publications_by_key = {
        "ep-pub-1": [
            {
                "platform": "youtube",
                "status": "PUBLISHED",
                "external_url": "https://www.youtube.com/shorts/yt-ok1",
                "last_error": None,
            },
            {
                "platform": "tiktok",
                "status": "FAILED",
                "external_url": None,
                "last_error": "HTTP 503: upstream unavailable",
            },
        ],
        "ep-pub-2": [],
    }
    messenger = _FakeHITLMessenger()
    controller = HITLBotController(
        api_client=api_client,
        messenger=messenger,
        allowed_chat_id="999",
    )

    controller.handle_update({"message": {"chat": {"id": "999"}, "text": "/publications"}})

    assert len(messenger.messages) == 2
    first_card = messenger.messages[0]["text"]
    assert "✅ YOUTUBE: https://www.youtube.com/shorts/yt-ok1" in first_card
    assert "❌ TIKTOK: HTTP 503: upstream unavailable" in first_card
    second_card = messenger.messages[1]["text"]
    assert "⏳ Aguardando worker publicar" in second_card


def test_poll_and_notify_publications_skips_seeded_and_notifies_state_changes() -> None:
    """Seed evita reenvio no restart; novas publicações e recuperação notificam 1x."""
    api_client = _FakeControlPlaneClient()
    api_client.published_episode_keys = ["ep-old", "ep-new"]
    api_client.publications_by_key = {
        "ep-old": [
            {
                "platform": "youtube",
                "status": "PUBLISHED",
                "external_url": "https://www.youtube.com/shorts/old-1",
                "last_error": None,
            }
        ],
        "ep-new": [],
    }
    messenger = _FakeHITLMessenger()
    controller = HITLBotController(
        api_client=api_client,
        messenger=messenger,
        allowed_chat_id="999",
    )

    controller.seed_notified_publications()
    assert controller.poll_and_notify_publications() == 0

    api_client.publications_by_key["ep-new"] = [
        {
            "platform": "youtube",
            "status": "FAILED",
            "external_url": None,
            "last_error": "HTTP 503",
        }
    ]
    assert controller.poll_and_notify_publications() == 1
    assert controller.poll_and_notify_publications() == 0
    assert "❌ YOUTUBE: HTTP 503" in messenger.messages[-1]["text"]

    api_client.publications_by_key["ep-new"] = [
        {
            "platform": "youtube",
            "status": "PUBLISHED",
            "external_url": "https://www.youtube.com/shorts/new-1",
            "last_error": None,
        }
    ]
    assert controller.poll_and_notify_publications() == 1
    assert controller.poll_and_notify_publications() == 0
    assert "✅ YOUTUBE: https://www.youtube.com/shorts/new-1" in messenger.messages[-1]["text"]


def test_format_script_review_card_shows_youtube_title_when_present() -> None:
    """Cartão `/pending` exibe `Título YT:` quando o roteiro define o campo."""
    from src.dtos.hitl_presenter import format_script_review_card

    card = format_script_review_card(
        {
            "episode_key": "ep-yt-card",
            "locale": "pt-BR",
            "headline_card": "Manchete editorial",
            "status": "SCRIPTED",
            "total_cost_usd": 0.0,
            "script_json": {
                "youtube_title": "Salário derretendo e o Enzo achando lindo",
                "turns": [],
            },
        }
    )
    assert "Manchete: Manchete editorial" in card
    assert "Título YT: Salário derretendo e o Enzo achando lindo" in card


def test_metrics_command_formats_overview_and_validates_locale() -> None:
    """`/metrics` exibe resumo geral, aceita filtro de locale e valida argumento."""
    api_client = _FakeControlPlaneClient()
    messenger = _FakeHITLMessenger()
    controller = HITLBotController(
        api_client=api_client,
        messenger=messenger,
        allowed_chat_id="999",
    )

    controller.handle_update({"message": {"chat": {"id": "999"}, "text": "/metrics"}})
    overview_card = messenger.messages[-1]["text"]
    assert "📊 Métricas Gerais (TODOS)" in overview_card
    assert "YOUTUBE: 1200 views" in overview_card
    assert "pt-BR YOUTUBE: 42" in overview_card
    assert "/analyze ep-top-1" in overview_card
    assert api_client.analytics_overview_calls[-1] == (None, 20)

    controller.handle_update({"message": {"chat": {"id": "999"}, "text": "/metrics pt-BR"}})
    assert api_client.analytics_overview_calls[-1] == ("pt-BR", 20)

    calls_before_invalid = len(api_client.analytics_overview_calls)
    controller.handle_update({"message": {"chat": {"id": "999"}, "text": "/metrics es-ES"}})
    assert len(api_client.analytics_overview_calls) == calls_before_invalid
    assert "Uso: /metrics" in messenger.messages[-1]["text"]


def test_analyze_command_formats_retention_and_dropoff() -> None:
    """`/analyze` valida uso sem chave e formata curva, queda e comentários."""
    api_client = _FakeControlPlaneClient()
    messenger = _FakeHITLMessenger()
    controller = HITLBotController(
        api_client=api_client,
        messenger=messenger,
        allowed_chat_id="999",
    )

    controller.handle_update({"message": {"chat": {"id": "999"}, "text": "/analyze"}})
    assert messenger.messages[-1]["text"] == "Uso: /analyze <episode_key>"
    assert api_client.episode_analytics_calls == []

    controller.handle_update({"message": {"chat": {"id": "999"}, "text": "/analyze ep-top-1"}})
    card = messenger.messages[-1]["text"]
    assert "🔎 Análise [pt-BR] — ep-top-1" in card
    assert "Hook 3s: 82.0%" in card
    assert "⚠️ Maior queda: T2 INTELECTUAL" in card
    assert "💬 Top comentários:" in card
    assert "Quero parte 2!" in card
    assert api_client.episode_analytics_calls == ["ep-top-1"]
