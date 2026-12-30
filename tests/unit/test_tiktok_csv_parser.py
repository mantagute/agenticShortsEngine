"""Testes unitários offline do parser de CSV do TikTok Studio e auto-matching."""

from src.engines.tiktok_csv_parser import (
    EpisodeMatchCandidate,
    extract_video_id_from_url,
    match_csv_row_to_episodes,
    parse_tiktok_studio_csv,
)

REAL_TIKTOK_SAMPLE = (
    '\ufeff"Time","Video title","Video link","Post time","Total likes",'
    '"Total comments","Total shares","Total views"\n'
    '"29 December","#gambiarra #brasil🇧🇷 #natal  Quem mais tá se aventurando nas artes '
    'minimalistas ?  Comenta abaixo 👇 ",'
    '"https://www.tiktok.com/@mesadocaos3d/video/7724081481995275526",'
    '"27 December","1","0","0","122"\n'
    '"29 December","#ASEApp #financetok #brasil🇧🇷 #economia  Quem mais alocou taticamente '
    'o aluguel na geladeira nesse fim de ano? Comenta abaixo 👇 ",'
    '"https://www.tiktok.com/@mesadocaos3d/video/7724080983720381704",'
    '"27 December","1","0","0","101"\n'
)


def test_parse_real_tiktok_studio_content_csv() -> None:
    """Extrai linhas individuais, BOM, emojis e IDs numéricos das URLs reais."""
    result = parse_tiktok_studio_csv(REAL_TIKTOK_SAMPLE)

    assert result.is_channel_overview is False
    assert result.warning is None
    assert len(result.rows) == 2

    first, second = result.rows
    assert first.external_video_id == "7724081481995275526"
    assert first.views == 122
    assert first.likes == 1
    assert first.comments == 0
    assert first.shares == 0
    assert first.saves == 0
    assert first.avg_watch_seconds == 0.0
    assert first.avg_view_pct is None
    assert first.post_time == "27 December"

    assert second.external_video_id == "7724080983720381704"
    assert second.views == 101
    assert second.likes == 1
    assert extract_video_id_from_url(second.video_link) == "7724080983720381704"


def test_parse_channel_overview_csv_flags_warning() -> None:
    """Detecta `Overview.csv` diário (sem título/link) e orienta exportar `Content.csv`."""
    overview_csv = "Date,Video Views,Profile Views,Likes,Comments,Shares\n28 Dec,100,2,5,0,1\n"
    result = parse_tiktok_studio_csv(overview_csv)

    assert result.is_channel_overview is True
    assert result.rows == []
    assert result.warning is not None
    assert "Content" in result.warning


def test_parse_deduplicates_video_ids_and_supports_semicolon_pt_br() -> None:
    """Mantém a linha com maior `views` em duplicatas e suporta cabeçalhos PT-BR com `;`."""
    csv_pt = (
        "Título do vídeo;Link do vídeo;Visualizações de vídeo;Curtidas;Comentários;"
        "Compartilhamentos;Salvos;Tempo médio\n"
        "Video repetido;https://www.tiktok.com/@canal/video/111222333;50;2;0;0;1;10,5s\n"
        "Video repetido;https://www.tiktok.com/@canal/video/111222333;180;9;3;2;4;1:05\n"
    )
    result = parse_tiktok_studio_csv(csv_pt)

    assert len(result.rows) == 1
    row = result.rows[0]
    assert row.external_video_id == "111222333"
    assert row.views == 180
    assert row.likes == 9
    assert row.comments == 3
    assert row.shares == 2
    assert row.saves == 4
    assert row.avg_watch_seconds == 65.0


def test_match_csv_row_tiers_exact_text_and_unmatched() -> None:
    """Valida prioridade `external_id` (1.0), `text_match` via CTA e `unmatched`."""
    parsed = parse_tiktok_studio_csv(REAL_TIKTOK_SAMPLE)
    candidates = [
        EpisodeMatchCandidate(
            episode_key="ep-artes",
            locale="pt-BR",
            headline_card="Artes minimalistas disparam no Natal",
            youtube_title="Enzo cobrando caro por arte minimalista",
            engagement_cta="Quem mais tá se aventurando nas artes minimalistas?",
            topic_title="Artes minimalistas",
            script_text="Carlão fazendo gambiarra com tinta.",
        ),
        EpisodeMatchCandidate(
            episode_key="ep-aluguel",
            locale="pt-BR",
            headline_card="Aluguel caro no fim de ano",
            youtube_title="Alocando aluguel na geladeira",
            engagement_cta="Quem mais alocou taticamente o aluguel na geladeira nesse fim de ano?",
            topic_title="Custo do aluguel",
            script_text="Enzo falando de alocação tática na economia.",
        ),
    ]

    match_artes = match_csv_row_to_episodes(parsed.rows[0], candidates, {})
    assert match_artes.episode_key == "ep-artes"
    assert match_artes.reason == "text_match"
    assert match_artes.confidence >= 0.55

    match_aluguel = match_csv_row_to_episodes(parsed.rows[1], candidates, {})
    assert match_aluguel.episode_key == "ep-aluguel"
    assert match_aluguel.reason == "text_match"

    # Tier 1 vence mesmo se o texto apontasse para outro episódio.
    exact = match_csv_row_to_episodes(
        parsed.rows[0],
        candidates,
        {"7724081481995275526": "ep-aluguel"},
    )
    assert exact.episode_key == "ep-aluguel"
    assert exact.reason == "external_id"
    assert exact.confidence == 1.0

    # Vídeo sem correlação retorna `unmatched`.
    unrelated_csv = (
        '"Video title","Video link","Total views"\n'
        '"Receita secreta de bolo de cenoura com cobertura","https://www.tiktok.com/@x/video/999","42"\n'
    )
    unrelated_row = parse_tiktok_studio_csv(unrelated_csv).rows[0]
    unmatched = match_csv_row_to_episodes(unrelated_row, candidates, {})
    assert unmatched.episode_key is None
    assert unmatched.reason == "unmatched"
    assert unmatched.confidence == 0.0
