"""Testes unitários do `NewsPreviewConnector` e helpers de metadados jornalísticos."""

from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image

from src.connectors.news_preview_connector import (
    NewsPreviewConnector,
    extract_domain_and_site_name,
    format_published_date,
    parse_og_metadata,
)


class _FakeHttpResponse:
    """Resposta HTTP mínima em memória para simular downloads de página e imagem."""

    def __init__(self, status_code: int, text: str = "", content: bytes = b"") -> None:
        self.status_code = status_code
        self.text = text
        self.content = content


def _make_png_bytes(width: int = 1200, height: int = 800) -> bytes:
    """Gera um PNG válido em memória para exercitar conversão JPEG via Pillow."""
    buffer = BytesIO()
    image = Image.new("RGB", (width, height), color=(30, 64, 175))
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def test_extract_domain_and_site_name_handles_known_and_custom_urls() -> None:
    """Reconhece portais conhecidos, remove `www.` e aplica fallback seguro."""
    assert extract_domain_and_site_name("https://www.techcrunch.com/2026/12/post") == (
        "techcrunch.com",
        "TechCrunch",
    )
    assert extract_domain_and_site_name("https://meu-blog-tech.io/artigo") == (
        "meu-blog-tech.io",
        "Meu Blog Tech",
    )
    assert extract_domain_and_site_name("https://www.bbc.co.uk/news/articles/123") == (
        "bbc.co.uk",
        "BBC News",
    )
    assert extract_domain_and_site_name("https://www.cnbc.com/2026/12/22/story.html") == (
        "cnbc.com",
        "CNBC",
    )
    assert extract_domain_and_site_name(None) == ("portal.news", "Portal News")


def test_format_published_date_localizes_pt_br_and_en_us() -> None:
    """Formata datas sem depender do locale instalado no sistema operacional."""
    published = datetime(2026, 12, 13, 16, 0, tzinfo=UTC)
    assert format_published_date(published, "pt-BR") == "13 dez 2026"
    assert format_published_date(published, "en-US") == "Dec 13, 2026"
    assert format_published_date(None, "pt-BR") == ""


def test_parse_og_metadata_resolves_relative_image_and_site_name() -> None:
    """Extrai `og:image` relativo e `og:site_name` (com fallback em `twitter:image`)."""
    html = """
    <html>
      <head>
        <meta property="og:site_name" content="Daily Satire" />
        <meta property="og:image" content="/assets/hero.png" />
      </head>
    </html>
    """
    image_url, site_name = parse_og_metadata(html, "https://example.com/news/1")
    assert image_url == "https://example.com/assets/hero.png"
    assert site_name == "Daily Satire"

    twitter_only_html = '<meta name="twitter:image" content="https://cdn.ex/card.jpg">'
    tw_image, tw_site = parse_og_metadata(twitter_only_html, "https://example.com")
    assert tw_image == "https://cdn.ex/card.jpg"
    assert tw_site is None


def test_news_preview_connector_caches_resized_jpeg_and_reuses_disk(tmp_path: Path) -> None:
    """Baixa `og:image`, converte para JPEG redimensionado e reutiliza cache local."""
    calls: list[str] = []
    png_bytes = _make_png_bytes(1400, 900)
    html = (
        '<meta property="og:site_name" content="Custom Portal" />'
        '<meta property="og:image" content="https://cdn.example.com/cover.png" />'
    )

    def _fake_get(url: str, **kwargs: Any) -> _FakeHttpResponse:
        del kwargs
        calls.append(url)
        if url.endswith("cover.png"):
            return _FakeHttpResponse(200, content=png_bytes)
        return _FakeHttpResponse(200, text=html)

    connector = NewsPreviewConnector(http_get=_fake_get)
    cache_path = tmp_path / "news_preview.jpg"

    saved_path, site_name = connector.fetch_news_preview_image(
        "https://example.com/post",
        cache_path,
    )
    assert saved_path == cache_path
    assert site_name == "Custom Portal"
    assert cache_path.exists()
    assert len(calls) == 2

    with Image.open(cache_path) as saved_image:
        assert saved_image.format == "JPEG"
        assert saved_image.width <= 1080
        assert saved_image.height <= 720

    # Segunda chamada deve ler direto do cache sem acionar HTTP.
    cached_path, cached_site = connector.fetch_news_preview_image(
        "https://example.com/post",
        cache_path,
    )
    assert cached_path == cache_path
    assert cached_site is None
    assert len(calls) == 2


def test_news_preview_connector_fails_gracefully_on_network_error(tmp_path: Path) -> None:
    """Falhas de rede retornam `(None, None)` sem interromper o pipeline de render."""

    def _broken_get(url: str, **kwargs: Any) -> _FakeHttpResponse:
        del url, kwargs
        raise RuntimeError("Connection timed out")

    connector = NewsPreviewConnector(http_get=_broken_get)
    cache_path = tmp_path / "missing_preview.jpg"

    result_path, site_name = connector.fetch_news_preview_image(
        "https://blocked.example.com/article",
        cache_path,
    )
    assert result_path is None
    assert site_name is None
    assert not cache_path.exists()
