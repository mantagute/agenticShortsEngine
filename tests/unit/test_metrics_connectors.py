"""Testes unitários offline dos conectores de analytics (YouTube, Instagram e Facebook)."""

import httpx2

from src.connectors.metrics_connectors import (
    FacebookMetricsReader,
    InstagramMetricsReader,
    YouTubeAnalyticsReader,
)


def test_youtube_analytics_reader_fetches_curve_traffic_comments_and_audience() -> None:
    """Coleta stats, curva de retenção 1%→100%, tráfego, comentários e demografia."""

    def _handler(request: httpx2.Request) -> httpx2.Response:
        url = str(request.url)
        if "oauth2.googleapis.com/token" in url:
            return httpx2.Response(200, json={"access_token": "yt-tok-1"})
        if "youtube/v3/videos" in url:
            return httpx2.Response(
                200,
                json={
                    "items": [
                        {
                            "statistics": {
                                "viewCount": "1200",
                                "likeCount": "95",
                                "commentCount": "14",
                            }
                        }
                    ]
                },
            )
        if "youtube/v3/commentThreads" in url:
            return httpx2.Response(
                200,
                json={
                    "items": [
                        {
                            "snippet": {
                                "topLevelComment": {
                                    "snippet": {"textDisplay": "Enzo viajou demais!"}
                                }
                            }
                        }
                    ]
                },
            )
        if "youtube/v3/channels" in url:
            return httpx2.Response(
                200,
                json={"items": [{"statistics": {"subscriberCount": "420"}}]},
            )
        if "youtubeanalytics.googleapis.com/v2/reports" in url:
            dims = request.url.params.get("dimensions", "")
            if dims == "":
                return httpx2.Response(200, json={"rows": [[1250, 18, 34.5, 68.4, 7]]})
            if dims == "elapsedVideoTimeRatio":
                return httpx2.Response(
                    200,
                    json={"rows": [[0.01, 0.98, 1.12], [0.5, 0.61, 0.95], [1.0, 0.33, 0.88]]},
                )
            if dims == "insightTrafficSourceType":
                return httpx2.Response(
                    200,
                    json={"rows": [["SHORTS", 1100], ["YT_SEARCH", 150]]},
                )
            if dims == "country":
                return httpx2.Response(200, json={"rows": [["BR", 980], ["PT", 120]]})
            if dims == "ageGroup,gender":
                return httpx2.Response(
                    200,
                    json={"rows": [["age25-34", "male", 42.5], ["age18-24", "female", 19.2]]},
                )
        return httpx2.Response(404)

    with httpx2.Client(transport=httpx2.MockTransport(_handler)) as mock_client:
        reader = YouTubeAnalyticsReader(
            locale_tag="br",
            client_id="cid",
            client_secret="csec",
            refresh_token="ref",
            http_client=mock_client,
        )
        snap = reader.fetch_video_analytics("vid-123", max_comments=5)
        aud = reader.fetch_channel_audience()

    assert snap.platform == "youtube"
    assert snap.views == 1250
    assert snap.likes == 95
    assert snap.comments == 14
    assert snap.shares == 18
    assert snap.avg_watch_ms == 34500
    assert snap.avg_view_pct == 68.4
    assert snap.subs_gained == 7
    assert snap.retention_curve == [
        {"ratio": 0.01, "watch_ratio": 0.98, "relative": 1.12},
        {"ratio": 0.5, "watch_ratio": 0.61, "relative": 0.95},
        {"ratio": 1.0, "watch_ratio": 0.33, "relative": 0.88},
    ]
    assert snap.traffic_sources == {"SHORTS": 1100, "YT_SEARCH": 150}
    assert snap.top_comments == ["Enzo viajou demais!"]

    assert aud is not None
    assert aud.platform == "youtube"
    assert aud.followers_count == 420
    assert aud.country_breakdown == {"BR": 980.0, "PT": 120.0}
    assert aud.age_gender_breakdown == {"age25-34_male": 42.5, "age18-24_female": 19.2}


def test_youtube_analytics_reader_degrades_gracefully_when_analytics_api_returns_403() -> None:
    """Sem escopo Analytics, mantém stats básicos da Data API v3 sem quebrar."""

    def _handler(request: httpx2.Request) -> httpx2.Response:
        url = str(request.url)
        if "oauth2.googleapis.com/token" in url:
            return httpx2.Response(200, json={"access_token": "yt-tok-2"})
        if "youtube/v3/videos" in url:
            return httpx2.Response(
                200,
                json={
                    "items": [
                        {"statistics": {"viewCount": "300", "likeCount": "22", "commentCount": "3"}}
                    ]
                },
            )
        if "youtube/v3/commentThreads" in url:
            return httpx2.Response(200, json={"items": []})
        if "youtubeanalytics.googleapis.com/v2/reports" in url:
            return httpx2.Response(403, json={"error": "insufficientPermissions"})
        return httpx2.Response(404)

    with httpx2.Client(transport=httpx2.MockTransport(_handler)) as mock_client:
        snap = YouTubeAnalyticsReader(
            locale_tag="br",
            client_id="cid",
            client_secret="csec",
            refresh_token="ref",
            http_client=mock_client,
        ).fetch_video_analytics("vid-456")

    assert snap.views == 300
    assert snap.likes == 22
    assert snap.comments == 3
    assert snap.retention_curve == []


def test_instagram_metrics_reader_fetches_reel_insights_comments_and_audience() -> None:
    """Coleta views, reach, saved, shares, tempo médio, comentários e país no Instagram."""

    def _handler(request: httpx2.Request) -> httpx2.Response:
        url = str(request.url)
        if url.endswith("/ig-media-1") or "/ig-media-1?" in url:
            return httpx2.Response(200, json={"like_count": 77, "comments_count": 9})
        if "/ig-media-1/insights" in url:
            return httpx2.Response(
                200,
                json={
                    "data": [
                        {"name": "views", "values": [{"value": 2400}]},
                        {"name": "reach", "values": [{"value": 1950}]},
                        {"name": "saved", "values": [{"value": 31}]},
                        {"name": "shares", "values": [{"value": 12}]},
                        {"name": "ig_reels_avg_watch_time", "values": [{"value": 18500}]},
                    ]
                },
            )
        if "/ig-media-1/comments" in url:
            return httpx2.Response(200, json={"data": [{"text": "Sol falou tudo!"}]})
        if url.endswith("/ig-acc-1") or "/ig-acc-1?" in url:
            return httpx2.Response(200, json={"followers_count": 180})
        if "/ig-acc-1/insights" in url:
            return httpx2.Response(
                200,
                json={
                    "data": [
                        {
                            "total_value": {
                                "breakdowns": [
                                    {
                                        "results": [
                                            {"dimension_values": ["BR"], "value": 140},
                                            {"dimension_values": ["US"], "value": 25},
                                        ]
                                    }
                                ]
                            }
                        }
                    ]
                },
            )
        return httpx2.Response(404)

    with httpx2.Client(transport=httpx2.MockTransport(_handler)) as mock_client:
        reader = InstagramMetricsReader(
            locale_tag="br",
            ig_account_id="ig-acc-1",
            access_token="ig-tok",
            http_client=mock_client,
        )
        snap = reader.fetch_video_analytics("ig-media-1")
        aud = reader.fetch_channel_audience()

    assert snap.platform == "instagram"
    assert snap.views == 2400
    assert snap.reach == 1950
    assert snap.likes == 77
    assert snap.comments == 9
    assert snap.shares == 12
    assert snap.saves == 31
    assert snap.avg_watch_ms == 18500
    assert snap.top_comments == ["Sol falou tudo!"]

    assert aud is not None
    assert aud.followers_count == 180
    assert aud.country_breakdown == {"BR": 140.0, "US": 25.0}


def test_facebook_metrics_reader_fetches_video_insights_and_audience() -> None:
    """Troca por Page Access Token e coleta `video_insights`, comentários e seguidores."""

    def _handler(request: httpx2.Request) -> httpx2.Response:
        url = str(request.url)
        if "/fb-page-1" in url:
            return httpx2.Response(
                200,
                json={"access_token": "fb-page-tok", "followers_count": 310},
            )
        if "/fb-vid-1/video_insights" in url:
            return httpx2.Response(
                200,
                json={
                    "data": [
                        {"name": "total_video_views", "values": [{"value": 890}]},
                        {"name": "total_video_impressions", "values": [{"value": 1020}]},
                        {"name": "total_video_avg_time_watched", "values": [{"value": 14200}]},
                        {"name": "total_video_complete_views_30s", "values": [{"value": 240}]},
                    ]
                },
            )
        if "/fb-vid-1/comments" in url:
            return httpx2.Response(200, json={"data": [{"message": "Carlão mitou!"}]})
        return httpx2.Response(404)

    with httpx2.Client(transport=httpx2.MockTransport(_handler)) as mock_client:
        reader = FacebookMetricsReader(
            locale_tag="br",
            page_id="fb-page-1",
            access_token="sys-tok",
            http_client=mock_client,
        )
        snap = reader.fetch_video_analytics("fb-vid-1")
        aud = reader.fetch_channel_audience()

    assert snap.platform == "facebook"
    assert snap.views == 890
    assert snap.reach == 1020
    assert snap.comments == 1
    assert snap.avg_watch_ms == 14200
    assert snap.top_comments == ["Carlão mitou!"]

    assert aud is not None
    assert aud.platform == "facebook"
    assert aud.followers_count == 310
