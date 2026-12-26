"""Factory opt-in de publicadores multi-plataforma por locale (`pt-BR` e `en-US`)."""

from pathlib import Path
from typing import Literal

from src.config import Settings, get_settings
from src.connectors.r2_uploader import R2MediaUploader
from src.connectors.social_publishers import (
    FacebookReelsPublisher,
    InstagramReelsPublisher,
    TikTokPublisher,
)
from src.connectors.supabase_uploader import SupabaseMediaUploader
from src.connectors.youtube_publisher import YouTubePublisher
from src.ports.publish_port import PublicMediaUploader, VideoPublisher


def build_publishers_by_locale(
    settings: Settings | None = None,
) -> dict[str, list[VideoPublisher]]:
    """Monta a lista de `VideoPublisher` ativos por idioma a partir do `.env`."""
    cfg = settings or get_settings()
    tiktok_mode: Literal["draft", "direct"] = (
        "direct" if cfg.tiktok_publish_mode.lower() == "direct" else "draft"
    )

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
            cfg.tiktok_br_access_token,
            cfg.tiktok_br_refresh_token,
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
            cfg.tiktok_us_access_token,
            cfg.tiktok_us_refresh_token,
        ),
    ]

    publishers_by_locale: dict[str, list[VideoPublisher]] = {}
    for (
        locale,
        tag,
        yt_id,
        yt_secret,
        yt_refresh,
        ig_id,
        ig_token,
        fb_id,
        fb_token,
        tt_token,
        tt_refresh,
    ) in locale_specs:
        active_publishers: list[VideoPublisher] = []
        if yt_id and yt_secret and yt_refresh:
            active_publishers.append(
                YouTubePublisher(
                    locale_tag=tag,
                    client_id=yt_id,
                    client_secret=yt_secret,
                    refresh_token=yt_refresh,
                )
            )
        if ig_id and ig_token:
            active_publishers.append(
                InstagramReelsPublisher(
                    locale_tag=tag,
                    ig_account_id=ig_id,
                    access_token=ig_token,
                )
            )
        if fb_id and fb_token:
            active_publishers.append(
                FacebookReelsPublisher(
                    locale_tag=tag,
                    page_id=fb_id,
                    access_token=fb_token,
                )
            )
        has_tiktok_refresh = bool(
            cfg.tiktok_client_key and cfg.tiktok_client_secret and tt_refresh
        )
        if tt_token or has_tiktok_refresh:
            active_publishers.append(
                TikTokPublisher(
                    locale_tag=tag,
                    access_token=tt_token or "",
                    publish_mode=tiktok_mode,
                    client_key=cfg.tiktok_client_key,
                    client_secret=cfg.tiktok_client_secret,
                    refresh_token=tt_refresh,
                    token_cache_path=(
                        Path("storage") / f"tiktok_oauth_{tag}.json"
                        if has_tiktok_refresh
                        else None
                    ),
                )
            )
        publishers_by_locale[locale] = active_publishers

    return publishers_by_locale

def build_media_uploader(
    settings: Settings | None = None,
) -> PublicMediaUploader | None:
    """Instancia R2 ou Supabase Storage quando credenciais estão configuradas no `.env`."""
    cfg = settings or get_settings()
    if (
        cfg.r2_account_id
        and cfg.r2_access_key_id
        and cfg.r2_secret_access_key
        and cfg.r2_bucket_name
        and cfg.public_media_base_url
    ):
        return R2MediaUploader(
            account_id=cfg.r2_account_id,
            access_key_id=cfg.r2_access_key_id,
            secret_access_key=cfg.r2_secret_access_key,
            bucket_name=cfg.r2_bucket_name,
            public_media_base_url=cfg.public_media_base_url,
        )
    if cfg.supabase_url and cfg.supabase_service_role_key:
        return SupabaseMediaUploader(
            supabase_url=cfg.supabase_url,
            service_role_key=cfg.supabase_service_role_key,
            bucket_name=cfg.supabase_storage_bucket,
        )
    return None