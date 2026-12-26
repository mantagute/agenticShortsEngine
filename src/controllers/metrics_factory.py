"""Factory opt-in de leitores de analytics por locale (`pt-BR` e `en-US`)."""

from src.config import Settings, get_settings
from src.connectors.metrics_connectors import (
    FacebookMetricsReader,
    InstagramMetricsReader,
    YouTubeAnalyticsReader,
)
from src.ports.metrics_port import PlatformMetricsReader


def build_metrics_readers_by_locale(
    settings: Settings | None = None,
) -> dict[str, dict[str, PlatformMetricsReader]]:
    """Monta leitores de analytics ativos por idioma e plataforma a partir do `.env`."""
    cfg = settings or get_settings()
    locale_specs = [
        (
            "pt-BR",
            "br",
            cfg.youtube_br_client_id,
            cfg.youtube_br_client_secret,
            cfg.youtube_br_refresh_token,
            cfg.instagram_br_account_id,
            cfg.instagram_br_access_token,
            cfg.facebook_br_page_id,
            cfg.facebook_br_access_token,
        ),
        (
            "en-US",
            "us",
            cfg.youtube_us_client_id,
            cfg.youtube_us_client_secret,
            cfg.youtube_us_refresh_token,
            cfg.instagram_us_account_id,
            cfg.instagram_us_access_token,
            cfg.facebook_us_page_id,
            cfg.facebook_us_access_token,
        ),
    ]

    readers: dict[str, dict[str, PlatformMetricsReader]] = {}
    for locale, tag, yt_id, yt_sec, yt_ref, ig_id, ig_tok, fb_id, fb_tok in locale_specs:
        locale_readers: dict[str, PlatformMetricsReader] = {}
        if yt_id and yt_sec and yt_ref:
            locale_readers["youtube"] = YouTubeAnalyticsReader(
                locale_tag=tag,
                client_id=yt_id,
                client_secret=yt_sec,
                refresh_token=yt_ref,
            )
        if ig_id and ig_tok:
            locale_readers["instagram"] = InstagramMetricsReader(
                locale_tag=tag,
                ig_account_id=ig_id,
                access_token=ig_tok,
            )
        if fb_id and fb_tok:
            locale_readers["facebook"] = FacebookMetricsReader(
                locale_tag=tag,
                page_id=fb_id,
                access_token=fb_tok,
            )
        readers[locale] = locale_readers

    return readers