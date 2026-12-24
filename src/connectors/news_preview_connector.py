"""Conector HTTP para captura de metadados e imagem `og:image` da notícia real.

Permite renderizar no Remotion um recorte editorial autêntico com cabeçalho do
portal, data formatada e imagem real da matéria sem depender de navegador
headless (evitando quebras com banners de cookie e paywalls).
"""

import logging
from collections.abc import Callable
from datetime import datetime
from html.parser import HTMLParser
from io import BytesIO
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx2
from PIL import Image

logger = logging.getLogger(__name__)

KNOWN_SITE_NAMES: dict[str, str] = {
    "techcrunch.com": "TechCrunch",
    "theverge.com": "The Verge",
    "kidscreen.com": "Kidscreen",
    "g1.globo.com": "G1",
    "g1.com.br": "G1",
    "folha.uol.com.br": "Folha de S.Paulo",
    "uol.com.br": "UOL",
    "estadao.com.br": "Estadão",
    "infomoney.com.br": "InfoMoney",
    "cnnbrasil.com.br": "CNN Brasil",
    "cnn.com": "CNN",
    "cnbc.com": "CNBC",
    "wired.com": "WIRED",
    "arstechnica.com": "Ars Technica",
    "bbc.com": "BBC News",
    "bbc.co.uk": "BBC News",
    "theguardian.com": "The Guardian",
    "nytimes.com": "The New York Times",
    "wsj.com": "WSJ",
    "apnews.com": "AP News",
    "reuters.com": "Reuters",
    "bloomberg.com": "Bloomberg",
}

PT_MONTHS: dict[int, str] = {
    1: "jan",
    2: "fev",
    3: "mar",
    4: "abr",
    5: "mai",
    6: "jun",
    7: "jul",
    8: "ago",
    9: "set",
    10: "out",
    11: "nov",
    12: "dez",
}

EN_MONTHS: dict[int, str] = {
    1: "Jan",
    2: "Feb",
    3: "Mar",
    4: "Apr",
    5: "May",
    6: "Jun",
    7: "Jul",
    8: "Aug",
    9: "Sep",
    10: "Oct",
    11: "Nov",
    12: "Dec",
}

MAX_PREVIEW_IMAGE_BYTES = 5 * 1024 * 1024
MAX_PREVIEW_DIMENSIONS = (1080, 720)
DEFAULT_USER_AGENT = "Mozilla/5.0 (compatible; AgenticShortsBot/1.0)"


class _OpenGraphMetaParser(HTMLParser):
    """Parser HTML leve para extrair `og:image`, `twitter:image` e `og:site_name`."""

    def __init__(self) -> None:
        super().__init__()
        self.og_image: str | None = None
        self.twitter_image: str | None = None
        self.site_name: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """Captura tags `<meta>` relevantes para composição do card editorial."""
        if tag.lower() != "meta":
            return
        attr_map = {key.lower(): (value or "").strip() for key, value in attrs}
        content = attr_map.get("content", "")
        if not content:
            return

        meta_key = (attr_map.get("property") or attr_map.get("name") or "").lower()
        if meta_key == "og:image" and self.og_image is None:
            self.og_image = content
        elif meta_key == "twitter:image" and self.twitter_image is None:
            self.twitter_image = content
        elif meta_key == "og:site_name" and self.site_name is None:
            self.site_name = content


def extract_domain_and_site_name(source_url: str | None) -> tuple[str, str]:
    """Extrai `(domain, site_name)` normalizado a partir da URL da notícia."""
    if not source_url:
        return ("portal.news", "Portal News")

    parsed = urlparse(source_url.strip())
    domain = parsed.netloc.lower().strip()
    if domain.startswith("www."):
        domain = domain[4:]
    if not domain:
        return ("portal.news", "Portal News")

    if domain in KNOWN_SITE_NAMES:
        return (domain, KNOWN_SITE_NAMES[domain])

    primary_label = domain.split(".")[0].replace("-", " ").replace("_", " ").strip()
    site_name = primary_label.title() if primary_label else "Portal News"
    return (domain, site_name)


def format_published_date(published_at: datetime | None, locale: str) -> str:
    """Formata data de publicação no idioma do episódio sem depender do SO."""
    if published_at is None:
        return ""

    if locale.lower().startswith("pt"):
        month_label = PT_MONTHS.get(published_at.month, "")
        return f"{published_at.day:02d} {month_label} {published_at.year}"

    month_label = EN_MONTHS.get(published_at.month, "")
    return f"{month_label} {published_at.day}, {published_at.year}"


def parse_og_metadata(html: str, base_url: str) -> tuple[str | None, str | None]:
    """Extrai `(image_url, site_name)` absoluto de um HTML de notícia."""
    parser = _OpenGraphMetaParser()
    parser.feed(html)
    raw_image_url = parser.og_image or parser.twitter_image
    resolved_image_url = urljoin(base_url, raw_image_url) if raw_image_url else None
    return (resolved_image_url, parser.site_name)


class NewsPreviewConnector:
    """Obtém e armazena em cache local a imagem `og:image` da notícia original."""

    def __init__(
        self,
        timeout_seconds: float = 5.0,
        http_get: Callable[..., Any] = httpx2.get,
    ) -> None:
        """Configura timeout e função HTTP injetável para testes determinísticos."""
        self.timeout_seconds = timeout_seconds
        self._http_get = http_get

    def fetch_news_preview_image(
        self,
        source_url: str | None,
        cache_path: Path,
    ) -> tuple[Path | None, str | None]:
        """Baixa, redimensiona e salva em JPEG a imagem principal da matéria.

        Retorna `(cache_path, og_site_name)` ou `(None, og_site_name)` em caso de
        indisponibilidade, garantindo que a renderização nunca falhe por rede.
        """
        if not source_url:
            return (None, None)

        if cache_path.exists() and cache_path.stat().st_size > 0:
            return (cache_path, None)

        headers = {"User-Agent": DEFAULT_USER_AGENT}
        try:
            page_response = self._http_get(
                source_url,
                headers=headers,
                follow_redirects=True,
                timeout=self.timeout_seconds,
            )
            if page_response.status_code >= 400:
                return (None, None)

            image_url, og_site_name = parse_og_metadata(page_response.text, source_url)
            if not image_url:
                return (None, og_site_name)

            image_response = self._http_get(
                image_url,
                headers=headers,
                follow_redirects=True,
                timeout=self.timeout_seconds,
            )
            if image_response.status_code >= 400:
                return (None, og_site_name)

            content = image_response.content
            if not content or len(content) > MAX_PREVIEW_IMAGE_BYTES:
                return (None, og_site_name)

            with Image.open(BytesIO(content)) as opened_image:
                rgb_image = opened_image.convert("RGB")
                rgb_image.thumbnail(MAX_PREVIEW_DIMENSIONS, Image.Resampling.LANCZOS)
                cache_path.parent.mkdir(parents=True, exist_ok=True)
                rgb_image.save(cache_path, format="JPEG", quality=90)

            return (cache_path, og_site_name)
        except Exception as fetch_error:
            logger.warning(
                "Could not fetch news preview image for '%s': %s",
                source_url,
                fetch_error,
            )
            return (None, None)
