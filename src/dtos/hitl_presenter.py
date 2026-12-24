"""Presenter puro responsável por formatar cartões e teclados inline HITL.

Mantém toda a construção de strings de visualização e estruturas de botões
fora do `HITLBotController`, seguindo o mesmo princípio da camada `dtos/`:
transformação pura de dicionários de episódio sem efeitos colaterais nem I/O.
"""

from typing import Any

DECISION_STAMP_LABELS: dict[str, str] = {
    "APPROVED": "✅ DECISÃO: APROVADO (SCRIPT_APPROVED)",
    "REJECTED": "❌ DECISÃO: REJEITADO (REJECTED)",
}


def format_script_review_card(episode: dict[str, Any]) -> str:
    """Formata o roteiro completo em cartão legível para revisão no celular."""
    script_json = episode.get("script_json") or {}
    yt_title = script_json.get("youtube_title")
    yt_title_line = f"Título YT: {yt_title}\n" if yt_title else ""
    header = (
        f"Episódio [{episode['locale']}] — {episode['episode_key']}\n"
        f"Manchete: {episode.get('headline_card') or '(sem manchete)'}\n"
        f"{yt_title_line}"
        f"Status: {episode['status']} | Custo: USD {episode.get('total_cost_usd', 0.0)}\n"
        "---"
    )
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

VIDEO_DECISION_STAMP_LABELS: dict[str, str] = {
    "APPROVED": "✅ DECISÃO: VÍDEO APROVADO (PUBLISHED)",
    "REJECTED": "❌ DECISÃO: VÍDEO REJEITADO (REJECTED)",
}


def format_video_review_caption(episode: dict[str, Any]) -> str:
    """Formata a legenda do preview `.mp4` para aprovação final (Estágio 2)."""
    lines = [
        f"🎬 Preview [{episode['locale']}] — {episode['episode_key']}",
        f"Manchete: {episode.get('headline_card') or '(sem manchete)'}",
        (
            f"Renderer: {episode.get('visual_renderer') or 'desconhecido'} | "
            f"Custo: USD {episode.get('total_cost_usd', 0.0)}"
        ),
        "---",
        "Assista acima e clique para publicar ou rejeitar este vídeo.",
    ]
    return "\n".join(lines)[:1024]


def format_decided_video_caption(
    episode_key: str,
    decision: str,
    original_caption: str | None = None,
    episode: dict[str, Any] | None = None,
) -> str:
    """Aplica o carimbo imutável de decisão de vídeo no topo da legenda."""
    stamp = VIDEO_DECISION_STAMP_LABELS.get(decision, f"DECISÃO VÍDEO: {decision}")
    if original_caption:
        return f"{stamp}\n\n{original_caption}"[:1024]
    if episode is not None:
        return f"{stamp}\n\n{format_video_review_caption(episode)}"[:1024]
    return f"{stamp}\nEpisódio: {episode_key}"


def build_video_review_keyboard(episode_key: str) -> dict[str, Any]:
    """Cria teclado inline de Estágio 2 (Publicar Vídeo ou Rejeitar Vídeo)."""
    return {
        "inline_keyboard": [
            [
                {
                    "text": "✅ Publicar Vídeo",
                    "callback_data": f"approve_video:{episode_key}",
                },
                {
                    "text": "❌ Rejeitar Vídeo",
                    "callback_data": f"reject_video:{episode_key}",
                },
            ]
        ]
    }

def format_publications_card(episode: dict[str, Any]) -> str:
    """Formata o status e links de publicação multi-plataforma de um episódio."""
    header = (
        f"📡 Publicações [{episode['locale']}] — {episode['episode_key']}\n"
        f"Manchete: {episode.get('headline_card') or '(sem manchete)'}"
    )
    publications = episode.get("publications") or []
    if not publications:
        return f"{header}\n⏳ Aguardando worker publicar nas redes configuradas."

    lines = [header]
    for pub in publications:
        platform = str(pub.get("platform", "")).upper()
        status = str(pub.get("status", ""))
        if status == "PUBLISHED":
            url = pub.get("external_url") or pub.get("external_video_id") or "(sem URL)"
            lines.append(f"✅ {platform}: {url}")
        elif status == "FAILED":
            error = str(pub.get("last_error") or "erro desconhecido")[:140]
            lines.append(f"❌ {platform}: {error}")
        else:
            lines.append(f"⏳ {platform}: {status}")
    return "\n".join(lines)
