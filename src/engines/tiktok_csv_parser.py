"""Parser pure-Python de CSV do TikTok Studio (`Content.csv`) e auto-matching de episódios.

Mantém zero dependências externas para funcionar na imagem leve `api`, suporta
UTF-8 com BOM, cabeçalhos EN/PT-BR, delimitador `,` ou `;`, extração do ID do
vídeo pela URL e matching em 3 camadas (`external_id` -> `text_match` -> `unmatched`).
"""

import csv
import io
import re
import unicodedata
from dataclasses import dataclass
from hashlib import sha256
from typing import Literal

MatchReason = Literal["external_id", "text_match", "unmatched"]

TIKTOK_ID_RE = re.compile(r"/(?:video|photo)/(\d+)")
WORD_TOKEN_RE = re.compile(r"[a-z0-9]{4,}")
HASHTAG_RE = re.compile(r"#([a-z0-9_]+)")
TIME_MMSS_RE = re.compile(r"^(\d+):(\d{1,2})(?::(\d{1,2}))?$")

MATCH_STOPWORDS = frozenset(
    {
        "comenta",
        "abaixo",
        "quem",
        "mais",
        "nesse",
        "nessa",
        "comment",
        "below",
        "that",
        "this",
        "with",
        "from",
        "para",
        "como",
        "voce",
        "sobre",
        "todo",
        "toda",
        "muito",
        "aqui",
        "agora",
        "video",
        "shorts",
        "tiktok",
        "drop",
        "your",
        "have",
        "what",
        "when",
        "were",
        "they",
        "them",
        "just",
        "also",
        "only",
        "into",
        "esta",
        "este",
        "isso",
        "essa",
        "esse",
        "pelo",
        "pela",
        "dos",
        "das",
        "num",
        "numa",
    }
)

PT_LOCALE_HINTS = ("#brasil", "@mesadocaos", "comenta abaixo", "comenta ai")
EN_LOCALE_HINTS = ("@headlinechaos", "drop a comment", "comment below")


@dataclass(frozen=True)
class ParsedPlatformCsvRow:
    """Linha normalizada de métricas por vídeo extraída do CSV exportado."""

    row_index: int
    video_title: str
    video_link: str
    external_video_id: str
    post_time: str
    views: int
    reach: int
    likes: int
    comments: int
    shares: int
    saves: int
    avg_watch_seconds: float
    avg_view_pct: float | None


@dataclass(frozen=True)
class ParsedPlatformCsvResult:
    """Resultado consolidado do parse de CSV (incluindo detecção de `Overview.csv`)."""

    rows: list[ParsedPlatformCsvRow]
    is_channel_overview: bool
    warning: str | None


@dataclass(frozen=True)
class EpisodeMatchCandidate:
    """Campos textuais de um episódio usados para auto-associação com o CSV."""

    episode_key: str
    locale: str
    headline_card: str
    youtube_title: str
    engagement_cta: str
    topic_title: str
    script_text: str


@dataclass(frozen=True)
class EpisodeMatchResult:
    """Resultado do matching de uma linha do CSV contra os episódios candidatos."""

    episode_key: str | None
    episode_headline: str | None
    episode_locale: str | None
    reason: MatchReason
    confidence: float


def _strip_accents(text: str) -> str:
    """Remove acentos via normalização NFD e converte para minúsculas."""
    normalized = unicodedata.normalize("NFD", text)
    return "".join(ch for ch in normalized if unicodedata.category(ch) != "Mn").lower()


def _extract_tokens_and_hashtags(text: str) -> tuple[set[str], set[str]]:
    """Separa hashtags e tokens alfanuméricos relevantes (`>= 4` chars)."""
    lowered = _strip_accents(text)
    hashtags = {tag for tag in HASHTAG_RE.findall(lowered) if len(tag) >= 3}
    without_hashtags = HASHTAG_RE.sub(" ", lowered)
    tokens = {
        tok for tok in WORD_TOKEN_RE.findall(without_hashtags) if tok not in MATCH_STOPWORDS
    }
    return tokens, hashtags


def _parse_metric_number(raw: str) -> float | None:
    """Converte números em formatos EN/PT-BR (`1,234`, `1.234,5`, `42%`, `12s`, `1:05`)."""
    trimmed = raw.strip()
    if not trimmed or trimmed in {"-", "—"}:
        return None

    time_match = TIME_MMSS_RE.match(trimmed)
    if time_match:
        hours_or_min = int(time_match.group(1))
        second_part = int(time_match.group(2))
        third_part = time_match.group(3)
        if third_part is not None:
            return float(hours_or_min * 3600 + second_part * 60 + int(third_part))
        return float(hours_or_min * 60 + second_part)

    normalized = re.sub(r"\s+", "", trimmed).rstrip("%")
    if normalized.lower().endswith("s"):
        normalized = normalized[:-1]

    has_comma = "," in normalized
    has_dot = "." in normalized
    if has_comma and has_dot:
        if normalized.rfind(",") > normalized.rfind("."):
            normalized = normalized.replace(".", "").replace(",", ".")
        else:
            normalized = normalized.replace(",", "")
    elif has_comma:
        parts = normalized.split(",")
        if len(parts) == 2 and len(parts[1]) <= 2:
            normalized = f"{parts[0]}.{parts[1]}"
        else:
            normalized = normalized.replace(",", "")

    try:
        return float(normalized)
    except ValueError:
        return None


def _parse_int_cell(row: list[str], idx: int) -> int:
    """Lê uma célula inteira não-negativa (`0` se ausente ou inválida)."""
    if idx < 0 or idx >= len(row):
        return 0
    val = _parse_metric_number(row[idx])
    if val is None or val < 0:
        return 0
    return round(val)


def _parse_float_cell(row: list[str], idx: int) -> float | None:
    """Lê uma célula decimal não-negativa (`None` se ausente ou inválida)."""
    if idx < 0 or idx >= len(row):
        return None
    val = _parse_metric_number(row[idx])
    if val is None or val < 0:
        return None
    return round(val, 2)


def extract_video_id_from_url(url: str | None) -> str | None:
    """Extrai o ID numérico de links TikTok (`/video/<id>` ou `/photo/<id>`)."""
    if not url:
        return None
    match = TIKTOK_ID_RE.search(url.strip())
    if match:
        return match.group(1)
    return None


def _find_column_index(
    headers: list[str],
    candidates: tuple[str, ...],
    exclude: tuple[str, ...] = (),
) -> int:
    """Encontra o primeiro índice de coluna cujo cabeçalho contenha um candidato."""
    for candidate in candidates:
        for idx, header in enumerate(headers):
            if candidate in header and not any(ex in header for ex in exclude):
                return idx
    return -1


def parse_tiktok_studio_csv(raw_csv: str) -> ParsedPlatformCsvResult:
    """Faz parse por vídeo de CSVs exportados do TikTok Studio (EN ou PT-BR)."""
    cleaned = raw_csv.lstrip("\ufeff").strip()
    if not cleaned:
        return ParsedPlatformCsvResult(
            rows=[],
            is_channel_overview=False,
            warning="The uploaded CSV file is empty.",
        )

    first_line = cleaned.splitlines()[0]
    delimiter = ";" if first_line.count(";") > first_line.count(",") else ","

    reader = csv.reader(io.StringIO(cleaned), delimiter=delimiter)
    parsed_lines = [row for row in reader if any(cell.strip() for cell in row)]
    if len(parsed_lines) < 2:
        return ParsedPlatformCsvResult(
            rows=[],
            is_channel_overview=False,
            warning="The CSV file must contain a header row and at least one data row.",
        )

    headers = [cell.strip().lower() for cell in parsed_lines[0]]
    data_rows = parsed_lines[1:]

    title_idx = _find_column_index(
        headers,
        (
            "video title",
            "título do vídeo",
            "titulo do video",
            "title",
            "caption",
            "descrição",
            "descricao",
        ),
    )
    link_idx = _find_column_index(
        headers,
        ("video link", "link do vídeo", "link do video", "url", "link"),
    )
    post_time_idx = _find_column_index(
        headers,
        ("post time", "hora da publicação", "data da publicação", "publish time"),
    )

    if title_idx < 0 and link_idx < 0:
        is_overview = any(
            h in {"date", "data", "time"} or "date" in h or "data" in h for h in headers
        )
        if is_overview:
            return ParsedPlatformCsvResult(
                rows=[],
                is_channel_overview=True,
                warning=(
                    "This looks like a channel-level Overview CSV (no per-video title/link "
                    "columns). Export from TikTok Studio → Analytics → Content → Download data "
                    "to auto-import individual videos."
                ),
            )
        return ParsedPlatformCsvResult(
            rows=[],
            is_channel_overview=False,
            warning=(
                "Could not find per-video title or link columns in this CSV. Export "
                "Content.csv from TikTok Studio."
            ),
        )

    views_idx = _find_column_index(
        headers,
        (
            "total views",
            "video view",
            "visualizações de vídeo",
            "visualizacoes de video",
            "total play",
            "reproduções",
            "reproducoes",
        ),
    )
    if views_idx < 0:
        views_idx = _find_column_index(headers, ("view", "play"), exclude=("profile", "perfil"))

    reach_idx = _find_column_index(
        headers,
        ("reached audience", "reach", "alcance", "unique viewer"),
    )
    likes_idx = _find_column_index(headers, ("total likes", "like", "curtida"))
    comments_idx = _find_column_index(
        headers,
        ("total comments", "comment", "comentário", "comentario"),
    )
    shares_idx = _find_column_index(headers, ("total shares", "share", "compartilhamento"))
    saves_idx = _find_column_index(
        headers,
        ("total saves", "save", "bookmark", "favorite", "salvo"),
    )
    avg_watch_idx = _find_column_index(
        headers,
        ("average watch", "avg watch", "watch time", "tempo médio", "tempo medio"),
    )
    avg_pct_idx = _find_column_index(
        headers,
        ("watched full", "completion", "retention", "vídeo completo", "video completo"),
    )

    deduped_by_id: dict[str, ParsedPlatformCsvRow] = {}
    for row_index, cells in enumerate(data_rows):
        video_title = cells[title_idx].strip() if 0 <= title_idx < len(cells) else ""
        video_link = cells[link_idx].strip() if 0 <= link_idx < len(cells) else ""
        post_time = cells[post_time_idx].strip() if 0 <= post_time_idx < len(cells) else ""
        if not video_title and not video_link:
            continue

        extracted_id = extract_video_id_from_url(video_link)
        if extracted_id is None:
            fingerprint = f"{video_link}|{video_title}|{post_time}"
            extracted_id = f"csv_{sha256(fingerprint.encode('utf-8')).hexdigest()[:16]}"

        parsed_row = ParsedPlatformCsvRow(
            row_index=row_index,
            video_title=video_title,
            video_link=video_link,
            external_video_id=extracted_id,
            post_time=post_time,
            views=_parse_int_cell(cells, views_idx),
            reach=_parse_int_cell(cells, reach_idx),
            likes=_parse_int_cell(cells, likes_idx),
            comments=_parse_int_cell(cells, comments_idx),
            shares=_parse_int_cell(cells, shares_idx),
            saves=_parse_int_cell(cells, saves_idx),
            avg_watch_seconds=_parse_float_cell(cells, avg_watch_idx) or 0.0,
            avg_view_pct=_parse_float_cell(cells, avg_pct_idx),
        )

        existing = deduped_by_id.get(extracted_id)
        if existing is None or parsed_row.views >= existing.views:
            deduped_by_id[extracted_id] = parsed_row

    rows = sorted(deduped_by_id.values(), key=lambda item: item.row_index)
    return ParsedPlatformCsvResult(rows=rows, is_channel_overview=False, warning=None)


def match_csv_row_to_episodes(
    row: ParsedPlatformCsvRow,
    candidates: list[EpisodeMatchCandidate],
    known_episode_by_ext_id: dict[str, str],
) -> EpisodeMatchResult:
    """Associa uma linha do CSV a um episódio por ID exato ou similaridade textual."""
    by_key = {candidate.episode_key: candidate for candidate in candidates}

    # Tier 1: matching determinístico por `external_video_id` salvo em publicação/snapshot.
    known_key = known_episode_by_ext_id.get(row.external_video_id)
    if known_key and known_key in by_key:
        candidate = by_key[known_key]
        return EpisodeMatchResult(
            episode_key=candidate.episode_key,
            episode_headline=candidate.headline_card or candidate.topic_title or None,
            episode_locale=candidate.locale,
            reason="external_id",
            confidence=1.0,
        )

    # Tier 2: overlap ponderado entre legenda do vídeo e CTA/títulos/roteiro do episódio.
    title_tokens, title_hashtags = _extract_tokens_and_hashtags(row.video_title)
    if not title_tokens:
        return EpisodeMatchResult(None, None, None, "unmatched", 0.0)

    context_lower = _strip_accents(f"{row.video_title} {row.video_link}")
    scored: list[tuple[float, EpisodeMatchCandidate]] = []

    for candidate in candidates:
        cta_tokens, cta_tags = _extract_tokens_and_hashtags(candidate.engagement_cta)
        meta_tokens, meta_tags = _extract_tokens_and_hashtags(
            f"{candidate.headline_card} {candidate.youtube_title} {candidate.topic_title}"
        )
        script_tokens, script_tags = _extract_tokens_and_hashtags(candidate.script_text)

        cta_overlap = len(title_tokens & cta_tokens) / len(title_tokens) if cta_tokens else 0.0
        meta_overlap = len(title_tokens & meta_tokens) / len(title_tokens) if meta_tokens else 0.0
        script_overlap = (
            len(title_tokens & script_tokens) / len(title_tokens) if script_tokens else 0.0
        )

        best_field_score = max(
            cta_overlap * 1.0,
            meta_overlap * 0.85,
            script_overlap * 0.70,
        )
        all_candidate_tags = cta_tags | meta_tags | script_tags
        tag_overlap = (
            len(title_hashtags & all_candidate_tags) / len(title_hashtags)
            if (title_hashtags and all_candidate_tags)
            else 0.0
        )
        locale_bonus = 0.0
        if candidate.locale == "pt-BR" and any(hint in context_lower for hint in PT_LOCALE_HINTS):
            locale_bonus = 0.06
        elif candidate.locale == "en-US" and any(
            hint in context_lower for hint in EN_LOCALE_HINTS
        ):
            locale_bonus = 0.06

        score = min(0.98, best_field_score + (0.10 * tag_overlap) + locale_bonus)
        scored.append((round(score, 4), candidate))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    if not scored:
        return EpisodeMatchResult(None, None, None, "unmatched", 0.0)

    best_score, best_candidate = scored[0]
    second_score = scored[1][0] if len(scored) > 1 else 0.0
    if best_score >= 0.35 and (best_score >= 0.55 or (best_score - second_score) >= 0.05):
        return EpisodeMatchResult(
            episode_key=best_candidate.episode_key,
            episode_headline=best_candidate.headline_card or best_candidate.topic_title or None,
            episode_locale=best_candidate.locale,
            reason="text_match",
            confidence=best_score,
        )

    return EpisodeMatchResult(None, None, None, "unmatched", 0.0)
