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
    part_number = episode.get("part_number") or script_json.get("part_number") or 1
    part_prefix = "🎬 PARTE 2 — " if part_number == 2 else ""
    direction = episode.get("continuation_direction")
    direction_line = (
        f"Premissa P2: {direction}\n" if part_number == 2 and direction else ""
    )
    header = (
        f"{part_prefix}Episódio [{episode['locale']}] — {episode['episode_key']}\n"
        f"Manchete: {episode.get('headline_card') or '(sem manchete)'}\n"
        f"{yt_title_line}"
        f"{direction_line}"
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
    production_track: str | None = None,
) -> str:
    """Adiciona o carimbo imutável da decisão humana no topo do cartão do episódio."""
    if decision == "APPROVED" and production_track == "veo_manual":
        stamp = "✅ DECISÃO: APROVADO PARA VEO (Aguardando clipes no Veo Studio)"
    elif decision == "APPROVED" and production_track == "remotion_2d":
        stamp = "✅ DECISÃO: APROVADO 2D AUTO (SCRIPT_APPROVED)"
    else:
        stamp = DECISION_STAMP_LABELS.get(decision, f"DECISÃO: {decision}")
    if original_text:
        return f"{stamp}\n\n{original_text}"
    if episode is not None:
        return f"{stamp}\n\n{format_script_review_card(episode)}"
    return f"{stamp}\nEpisódio: {episode_key}"


def build_script_review_keyboard(episode_key: str) -> dict[str, Any]:
    """Cria teclado inline de Estágio 1 (Veo Manual, 2D Auto, Editar e Rejeitar)."""
    return {
        "inline_keyboard": [
            [
                {
                    "text": "🎬 Aprovar Veo",
                    "callback_data": f"approve_veo:{episode_key}",
                },
                {
                    "text": "⚡ Aprovar 2D",
                    "callback_data": f"approve_2d:{episode_key}",
                },
            ],
            [
                {
                    "text": "✏️ Editar Fala",
                    "callback_data": f"pick_edit:{episode_key}",
                },
                {
                    "text": "❌ Rejeitar",
                    "callback_data": f"reject_script:{episode_key}",
                },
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

def format_metrics_overview_card(overview: dict[str, Any]) -> str:
    """Formata o resumo geral de métricas multi-plataforma e audiência."""
    locale_filter = overview.get("locale_filter") or "TODOS"
    tracked = overview.get("published_episodes_analyzed", 0)
    lines = [
        f"📊 Métricas Gerais ({locale_filter})",
        f"Episódios analisados: {tracked}",
        "---",
    ]

    by_locale = overview.get("by_locale_platform") or {}
    if not by_locale:
        lines.append("⏳ Nenhum snapshot multi-plataforma encontrado ainda.")
    else:
        for loc, platforms in by_locale.items():
            lines.append(f"🌐 {loc}")
            for platform, stats in platforms.items():
                lines.append(
                    f"  • {platform.upper()}: {stats.get('views', 0)} views | "
                    f"{stats.get('likes', 0)}👍 {stats.get('comments', 0)}💬 "
                    f"{stats.get('shares', 0)}↗️ {stats.get('saves', 0)}🔖 | "
                    f"ret média {stats.get('avg_view_pct', 0.0)}%"
                )

    audience = overview.get("audience") or []
    if audience:
        lines.append("---")
        lines.append("👥 Audiência (seguidores):")
        for item in audience:
            loc = item.get("locale", "?")
            plat = str(item.get("platform", "")).upper()
            followers = item.get("followers_count", 0)
            lines.append(f"  • {loc} {plat}: {followers}")

    top_episodes = overview.get("top_episodes") or []
    if top_episodes:
        lines.append("---")
        lines.append("🏆 Top Episódios:")
        for idx, ep in enumerate(top_episodes[:5], start=1):
            headline = ep.get("headline_card") or "(sem manchete)"
            lines.append(
                f"  {idx}. [{ep.get('locale')}] {ep.get('total_views', 0)} views — "
                f"{headline}\n     /analyze {ep.get('episode_key')}"
            )

    return "\n".join(lines)[:4000]


def format_episode_analysis_card(analysis: dict[str, Any]) -> str:
    """Formata o diagnóstico detalhado de retenção por turno de um episódio."""
    headline = analysis.get("headline_card") or "(sem manchete)"
    lines = [
        f"🔎 Análise [{analysis.get('locale')}] — {analysis.get('episode_key')}",
        f"Manchete: {headline}",
        "---",
    ]

    platforms = analysis.get("platforms") or {}
    if not platforms:
        lines.append("⏳ Sem snapshots capturados para este episódio.")
    else:
        for platform, snap in platforms.items():
            lines.append(
                f"• {platform.upper()}: {snap.get('views', 0)} views | "
                f"{snap.get('likes', 0)}👍 {snap.get('comments', 0)}💬 "
                f"{snap.get('shares', 0)}↗️ {snap.get('saves', 0)}🔖 | "
                f"ret média {snap.get('avg_view_pct', 0.0)}%"
            )

    retention = analysis.get("retention_analysis") or {}
    lines.append("---")
    diagnosis = retention.get("diagnosis") or "pending_data"
    if not retention.get("has_curve"):
        lines.append(f"📉 Retenção: aguardando curva ({diagnosis}).")
    else:
        src = str(retention.get("source_platform") or "n/a").upper()
        lines.append(f"📉 Retenção ({src}) — diagnóstico: {diagnosis}")
        lines.append(
            f"  Hook 3s: {retention.get('hook_hold_3s_pct')}% | "
            f"25%: {retention.get('retention_25_pct')}% | "
            f"50%: {retention.get('retention_50_pct')}% | "
            f"75%: {retention.get('retention_75_pct')}% | "
            f"Fim: {retention.get('retention_end_pct')}%"
        )
        dropoff = retention.get("biggest_dropoff_turn")
        if dropoff:
            snippet = str(dropoff.get("text") or "")[:120]
            lines.append(
                f"  ⚠️ Maior queda: T{dropoff.get('turn_index')} "
                f"{str(dropoff.get('speaker', '')).upper()} "
                f"({dropoff.get('start_s')}s–{dropoff.get('end_s')}s) "
                f"-{dropoff.get('drop_pct')}%\n     \"{snippet}\""
            )

    comments: list[str] = []
    for snap in platforms.values():
        for raw_comment in snap.get("top_comments") or []:
            text = str(raw_comment).strip()
            if text and text not in comments:
                comments.append(text[:120])
    if comments:
        lines.append("---")
        lines.append("💬 Top comentários:")
        for comment in comments[:5]:
            lines.append(f"  • {comment}")

    return "\n".join(lines)[:4000]
