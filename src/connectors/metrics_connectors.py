"""Conectores de analytics para YouTube Analytics API v2, Instagram Reels e Facebook Reels."""

from datetime import UTC, datetime, timedelta
from typing import Any

import httpx2

from src.connectors.social_publishers import META_GRAPH_BASE_URL
from src.connectors.youtube_publisher import (
    GOOGLE_OAUTH_TOKEN_URL,
    YOUTUBE_CHANNELS_URL,
    YOUTUBE_COMMENTS_URL,
    YOUTUBE_VIDEOS_URL,
)
from src.errors import ProviderCallError
from src.ports.metrics_port import ChannelAudienceData, VideoAnalyticsSnapshot
from src.ports.publish_port import PlatformId

YOUTUBE_ANALYTICS_REPORTS_URL = "https://youtubeanalytics.googleapis.com/v2/reports"
METRICS_HTTP_TIMEOUT = httpx2.Timeout(30.0, connect=10.0)

class YouTubeAnalyticsReader:
    """Coleta Data API v3 + YouTube Analytics v2 (curva 1%→100%, tráfego e demografia)."""

    platform: PlatformId = "youtube"

    def __init__(
        self,
        locale_tag: str,
        client_id: str,
        client_secret: str,
        refresh_token: str,
        http_client: httpx2.Client | None = None,
    ) -> None:
        """Configura credenciais OAuth2 do projeto GCP (`br` ou `us`)."""
        self.provider_name = f"youtube_analytics:{locale_tag.lower()}"
        self.client_id = client_id
        self.client_secret = client_secret
        self.refresh_token = refresh_token
        self._client = http_client

    def _get_client(self) -> tuple[httpx2.Client, bool]:
        if self._client is not None:
            return (self._client, False)
        return (httpx2.Client(timeout=METRICS_HTTP_TIMEOUT), True)

    def _exchange_refresh_token(self, client: httpx2.Client) -> str:
        try:
            response = client.post(
                GOOGLE_OAUTH_TOKEN_URL,
                data={
                    "client_id": self.client_id,
                    "client_secret": self.client_secret,
                    "refresh_token": self.refresh_token,
                    "grant_type": "refresh_token",
                },
            )
            response.raise_for_status()
            return str(response.json()["access_token"])
        except (httpx2.HTTPError, KeyError, ValueError) as auth_error:
            raise ProviderCallError(
                provider_name=self.provider_name,
                message=f"YouTube Analytics OAuth refresh failed: {auth_error}",
            ) from auth_error

    def _query_analytics(
        self,
        client: httpx2.Client,
        access_token: str,
        params: dict[str, str],
    ) -> list[list[Any]]:
        """Executa consulta segura em `youtubeanalytics.googleapis.com/v2/reports`."""
        try:
            resp = client.get(
                YOUTUBE_ANALYTICS_REPORTS_URL,
                headers={"Authorization": f"Bearer {access_token}"},
                params=params,
            )
            if resp.status_code >= 400:
                return []
            return list(resp.json().get("rows", []))
        except (httpx2.HTTPError, ValueError):
            return []


    def fetch_video_analytics(
        self,
        external_video_id: str,
        max_comments: int = 10,
    ) -> VideoAnalyticsSnapshot:
        """Combina `videos.list`, `commentThreads.list` e curva de retenção 1%→100%."""
        client, should_close = self._get_client()
        try:
            token = self._exchange_refresh_token(client)
            headers = {"Authorization": f"Bearer {token}"}

            stats_resp = client.get(
                YOUTUBE_VIDEOS_URL,
                headers=headers,
                params={"part": "statistics", "id": external_video_id},
            )
            if stats_resp.status_code >= 400:
                raise ProviderCallError(
                    provider_name=self.provider_name,
                    message=f"HTTP {stats_resp.status_code}: {stats_resp.text[:300]}",
                    status_code=stats_resp.status_code,
                )
            items = stats_resp.json().get("items", [])
            stats = items[0].get("statistics", {}) if items else {}
            views = int(stats.get("viewCount", 0))
            likes = int(stats.get("likeCount", 0))
            comments_count = int(stats.get("commentCount", 0))

            top_comments: list[str] = []
            comments_resp = client.get(
                YOUTUBE_COMMENTS_URL,
                headers=headers,
                params={
                    "part": "snippet",
                    "videoId": external_video_id,
                    "order": "relevance",
                    "maxResults": max(1, min(max_comments, 50)),
                    "textFormat": "plainText",
                },
            )
            if comments_resp.status_code < 400:
                for item in comments_resp.json().get("items", []):
                    snippet = item.get("snippet", {}).get("topLevelComment", {}).get("snippet", {})
                    text = str(snippet.get("textDisplay", "")).strip()
                    if text:
                        top_comments.append(text)

            end_date = datetime.now(UTC).date().isoformat()
            start_date = (datetime.now(UTC).date() - timedelta(days=90)).isoformat()

            summary_rows = self._query_analytics(
                client,
                token,
                {
                    "ids": "channel==MINE",
                    "startDate": start_date,
                    "endDate": end_date,
                    "metrics": (
                        "views,shares,averageViewDuration,"
                        "averageViewPercentage,subscribersGained"
                    ),
                    "filters": f"video=={external_video_id}",
                },
            )
            shares = 0
            avg_watch_ms = 0
            avg_view_pct = 0.0
            subs_gained = 0
            if summary_rows:
                row = summary_rows[0]
                views = max(views, int(row[0] or 0))
                shares = int(row[1] or 0)
                avg_watch_ms = int(float(row[2] or 0) * 1000)
                avg_view_pct = round(float(row[3] or 0.0), 2)
                subs_gained = int(row[4] or 0)

            curve_rows = self._query_analytics(
                client,
                token,
                {
                    "ids": "channel==MINE",
                    "startDate": start_date,
                    "endDate": end_date,
                    "metrics": "audienceWatchRatio,relativeRetentionPerformance",
                    "dimensions": "elapsedVideoTimeRatio",
                    "filters": f"video=={external_video_id}",
                },
            )
            retention_curve = [
                {
                    "ratio": round(float(row[0]), 4),
                    "watch_ratio": round(float(row[1]), 4),
                    "relative": round(float(row[2]), 4),
                }
                for row in curve_rows
                if len(row) >= 3
            ]

            traffic_rows = self._query_analytics(
                client,
                token,
                {
                    "ids": "channel==MINE",
                    "startDate": start_date,
                    "endDate": end_date,
                    "metrics": "views",
                    "dimensions": "insightTrafficSourceType",
                    "filters": f"video=={external_video_id}",
                },
            )
            traffic_sources = {
                str(row[0]): int(row[1] or 0)
                for row in traffic_rows
                if len(row) >= 2
            }

            return VideoAnalyticsSnapshot(
                platform="youtube",
                external_video_id=external_video_id,
                views=views,
                likes=likes,
                comments=comments_count,
                shares=shares,
                avg_watch_ms=avg_watch_ms,
                avg_view_pct=avg_view_pct,
                subs_gained=subs_gained,
                retention_curve=retention_curve,
                traffic_sources=traffic_sources,
                top_comments=top_comments,
            )
        except ProviderCallError:
            raise
        except (httpx2.HTTPError, ValueError) as fetch_error:
            raise ProviderCallError(
                provider_name=self.provider_name,
                message=f"YouTube analytics fetch failed: {fetch_error}",
            ) from fetch_error
        finally:
            if should_close:
                client.close()

    def fetch_channel_audience(self) -> ChannelAudienceData | None:
        """Coleta inscritos + distribuição por país e idade/gênero nos últimos 28 dias."""
        client, should_close = self._get_client()
        try:
            token = self._exchange_refresh_token(client)
            ch_resp = client.get(
                YOUTUBE_CHANNELS_URL,
                headers={"Authorization": f"Bearer {token}"},
                params={"part": "statistics", "mine": "true"},
            )
            followers = 0
            if ch_resp.status_code < 400:
                items = ch_resp.json().get("items", [])
                if items:
                    followers = int(items[0].get("statistics", {}).get("subscriberCount", 0))

            end_date = datetime.now(UTC).date().isoformat()
            start_date = (datetime.now(UTC).date() - timedelta(days=28)).isoformat()

            country_rows = self._query_analytics(
                client,
                token,
                {
                    "ids": "channel==MINE",
                    "startDate": start_date,
                    "endDate": end_date,
                    "metrics": "views",
                    "dimensions": "country",
                    "sort": "-views",
                    "maxResults": "15",
                },
            )
            country_breakdown = {
                str(row[0]): float(row[1] or 0) for row in country_rows if len(row) >= 2
            }

            demo_rows = self._query_analytics(
                client,
                token,
                {
                    "ids": "channel==MINE",
                    "startDate": start_date,
                    "endDate": end_date,
                    "metrics": "viewerPercentage",
                    "dimensions": "ageGroup,gender",
                },
            )
            age_gender_breakdown = {
                f"{row[0]}_{row[1]}": round(float(row[2] or 0.0), 2)
                for row in demo_rows
                if len(row) >= 3
            }

            return ChannelAudienceData(
                platform="youtube",
                followers_count=followers,
                country_breakdown=country_breakdown,
                age_gender_breakdown=age_gender_breakdown,
            )
        except ProviderCallError:
            raise
        except (httpx2.HTTPError, ValueError) as aud_error:
            raise ProviderCallError(
                provider_name=self.provider_name,
                message=f"YouTube audience fetch failed: {aud_error}",
            ) from aud_error
        finally:
            if should_close:
                client.close()

class InstagramMetricsReader:
    """Coleta insights de Reels (`views`, `reach`, `saved`, `ig_reels_avg_watch_time`) e público."""

    platform: PlatformId = "instagram"

    def __init__(
        self,
        locale_tag: str,
        ig_account_id: str,
        access_token: str,
        http_client: httpx2.Client | None = None,
    ) -> None:
        """Configura conta IG Business/Creator e System User Token da Meta."""
        self.provider_name = f"instagram_insights:{locale_tag.lower()}"
        self.ig_account_id = ig_account_id
        self.access_token = access_token
        self._client = http_client


    def fetch_video_analytics(
        self,
        external_video_id: str,
        max_comments: int = 10,
    ) -> VideoAnalyticsSnapshot:
        """Consulta métricas do Reel + comentários recentes via Meta Graph API."""
        client = self._client or httpx2.Client(timeout=METRICS_HTTP_TIMEOUT)
        should_close = self._client is None
        try:
            media_resp = client.get(
                f"{META_GRAPH_BASE_URL}/{external_video_id}",
                params={
                    "fields": "like_count,comments_count",
                    "access_token": self.access_token,
                },
            )
            if media_resp.status_code >= 400:
                raise ProviderCallError(
                    provider_name=self.provider_name,
                    message=f"HTTP {media_resp.status_code}: {media_resp.text[:300]}",
                    status_code=media_resp.status_code,
                )
            media_data = media_resp.json()
            likes = int(media_data.get("like_count", 0))
            comments_count = int(media_data.get("comments_count", 0))

            insights: dict[str, int] = {}
            ins_resp = client.get(
                f"{META_GRAPH_BASE_URL}/{external_video_id}/insights",
                params={
                    "metric": "views,reach,saved,shares,ig_reels_avg_watch_time",
                    "access_token": self.access_token,
                },
            )
            if ins_resp.status_code < 400:
                for entry in ins_resp.json().get("data", []):
                    name = str(entry.get("name", ""))
                    values = entry.get("values") or []
                    if name and values:
                        insights[name] = int(values[0].get("value", 0) or 0)

            top_comments: list[str] = []
            comm_resp = client.get(
                f"{META_GRAPH_BASE_URL}/{external_video_id}/comments",
                params={
                    "fields": "text",
                    "limit": max(1, min(max_comments, 50)),
                    "access_token": self.access_token,
                },
            )
            if comm_resp.status_code < 400:
                for item in comm_resp.json().get("data", []):
                    text = str(item.get("text", "")).strip()
                    if text:
                        top_comments.append(text)

            return VideoAnalyticsSnapshot(
                platform="instagram",
                external_video_id=external_video_id,
                views=insights.get("views", 0),
                reach=insights.get("reach", 0),
                likes=likes,
                comments=comments_count,
                shares=insights.get("shares", 0),
                saves=insights.get("saved", 0),
                avg_watch_ms=insights.get("ig_reels_avg_watch_time", 0),
                top_comments=top_comments,
            )
        except ProviderCallError:
            raise
        except (httpx2.HTTPError, ValueError) as ig_error:
            raise ProviderCallError(
                provider_name=self.provider_name,
                message=f"Instagram insights fetch failed: {ig_error}",
            ) from ig_error
        finally:
            if should_close:
                client.close()

    def fetch_channel_audience(self) -> ChannelAudienceData | None:
        """Coleta seguidores e demografia por país (disponível a partir de 100 seguidores)."""
        client = self._client or httpx2.Client(timeout=METRICS_HTTP_TIMEOUT)
        should_close = self._client is None
        try:
            acc_resp = client.get(
                f"{META_GRAPH_BASE_URL}/{self.ig_account_id}",
                params={"fields": "followers_count", "access_token": self.access_token},
            )
            followers = 0
            if acc_resp.status_code < 400:
                followers = int(acc_resp.json().get("followers_count", 0))

            country_breakdown: dict[str, float] = {}
            demo_resp = client.get(
                f"{META_GRAPH_BASE_URL}/{self.ig_account_id}/insights",
                params={
                    "metric": "follower_demographics",
                    "period": "lifetime",
                    "metric_type": "total_value",
                    "breakdown": "country",
                    "access_token": self.access_token,
                },
            )
            if demo_resp.status_code < 400:
                for entry in demo_resp.json().get("data", []):
                    breakdowns = entry.get("total_value", {}).get("breakdowns", [])
                    for bd in breakdowns:
                        for res in bd.get("results", []):
                            dims = res.get("dimension_values") or []
                            if dims:
                                country_breakdown[str(dims[0])] = float(res.get("value", 0) or 0)

            return ChannelAudienceData(
                platform="instagram",
                followers_count=followers,
                country_breakdown=country_breakdown,
            )
        except (httpx2.HTTPError, ValueError) as aud_error:
            raise ProviderCallError(
                provider_name=self.provider_name,
                message=f"Instagram audience fetch failed: {aud_error}",
            ) from aud_error
        finally:
            if should_close:
                client.close()


class FacebookMetricsReader:
    """Coleta insights de Facebook Reels (`video_insights`) e seguidores da Página."""

    platform: PlatformId = "facebook"

    def __init__(
        self,
        locale_tag: str,
        page_id: str,
        access_token: str,
        http_client: httpx2.Client | None = None,
    ) -> None:
        """Configura `page_id` e System User Token da Meta."""
        self.provider_name = f"facebook_insights:{locale_tag.lower()}"
        self.page_id = page_id
        self.access_token = access_token
        self._client = http_client

    def _resolve_page_info(self, client: httpx2.Client) -> tuple[str, int]:
        resp = client.get(
            f"{META_GRAPH_BASE_URL}/{self.page_id}",
            params={
                "fields": "access_token,followers_count",
                "access_token": self.access_token,
            },
        )
        if resp.status_code >= 400:
            raise ProviderCallError(
                provider_name=self.provider_name,
                message=f"HTTP {resp.status_code}: {resp.text[:300]}",
                status_code=resp.status_code,
            )
        data = resp.json()
        page_token = str(data.get("access_token", "")).strip()
        if not page_token:
            raise ProviderCallError(
                provider_name=self.provider_name,
                message=f"No page access_token returned for page '{self.page_id}'.",
            )
        return (page_token, int(data.get("followers_count", 0)))

    def fetch_video_analytics(
        self,
        external_video_id: str,
        max_comments: int = 10,
    ) -> VideoAnalyticsSnapshot:
        """Consulta `video_insights` e comentários do Reel no Facebook."""
        client = self._client or httpx2.Client(timeout=METRICS_HTTP_TIMEOUT)
        should_close = self._client is None
        try:
            page_token, _ = self._resolve_page_info(client)
            metrics_list = (
                "total_video_views,total_video_impressions,"
                "total_video_avg_time_watched,total_video_complete_views_30s"
            )
            ins_resp = client.get(
                f"{META_GRAPH_BASE_URL}/{external_video_id}/video_insights",
                params={"metric": metrics_list, "access_token": page_token},
            )
            if ins_resp.status_code >= 400:
                raise ProviderCallError(
                    provider_name=self.provider_name,
                    message=f"HTTP {ins_resp.status_code}: {ins_resp.text[:300]}",
                    status_code=ins_resp.status_code,
                )
            insights: dict[str, int] = {}
            for entry in ins_resp.json().get("data", []):
                name = str(entry.get("name", ""))
                values = entry.get("values") or []
                if name and values:
                    insights[name] = int(values[0].get("value", 0) or 0)

            top_comments: list[str] = []
            comm_resp = client.get(
                f"{META_GRAPH_BASE_URL}/{external_video_id}/comments",
                params={
                    "fields": "message",
                    "limit": max(1, min(max_comments, 50)),
                    "access_token": page_token,
                },
            )
            if comm_resp.status_code < 400:
                for item in comm_resp.json().get("data", []):
                    text = str(item.get("message", "")).strip()
                    if text:
                        top_comments.append(text)

            return VideoAnalyticsSnapshot(
                platform="facebook",
                external_video_id=external_video_id,
                views=insights.get("total_video_views", 0),
                reach=insights.get("total_video_impressions", 0),
                comments=len(top_comments),
                avg_watch_ms=insights.get("total_video_avg_time_watched", 0),
                top_comments=top_comments,
            )
        except ProviderCallError:
            raise
        except (httpx2.HTTPError, ValueError) as fb_error:
            raise ProviderCallError(
                provider_name=self.provider_name,
                message=f"Facebook video insights fetch failed: {fb_error}",
            ) from fb_error
        finally:
            if should_close:
                client.close()

    def fetch_channel_audience(self) -> ChannelAudienceData | None:
        """Coleta seguidores atuais da Página do Facebook."""
        client = self._client or httpx2.Client(timeout=METRICS_HTTP_TIMEOUT)
        should_close = self._client is None
        try:
            _, followers = self._resolve_page_info(client)
            return ChannelAudienceData(platform="facebook", followers_count=followers)
        except ProviderCallError:
            raise
        except (httpx2.HTTPError, ValueError) as aud_error:
            raise ProviderCallError(
                provider_name=self.provider_name,
                message=f"Facebook audience fetch failed: {aud_error}",
            ) from aud_error
        finally:
            if should_close:
                client.close()