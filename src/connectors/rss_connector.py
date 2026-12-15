"""Connector HTTP para coleta de feeds RSS 2.0 e Atom com timeout obrigatório.

Segue a regra de ouro de `connectors/`: impõe prazo de rede, faz parse do XML e
devolve itens brutos normalizados, sem aplicar regras de negócio nem acessar DB.
"""

import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

import httpx2

from src.errors import ProviderCallError

RSS_HTTP_TIMEOUT = httpx2.Timeout(connect=4.0, read=10.0, write=5.0, pool=4.0)
ATOM_NS = "{http://www.w3.org/2005/Atom}"

@dataclass(frozen=True)
class RawFeedItem:
    """Item bruto extraído de um feed RSS ou Atom antes da curadoria."""

    source_name: str
    title: str
    summary: str
    url: str
    published_at: datetime

class RSSFeedConnector:
    """Busca e converte feeds XML (Google News, G1, TechCrunch, Reddit, HN)."""

    def __init__(self, timeout: httpx2.Timeout = RSS_HTTP_TIMEOUT) -> None:
        """Inicializa o leitor RSS com timeout explícito para feeds externos."""
        self.timeout = timeout

    def fetch_feed(
        self,
        source_name: str,
        feed_url: str,
        max_items: int = 10,
    ) -> list[RawFeedItem]:
        """Baixa um feed XML e retorna até `max_items` normalizados."""
        headers = {"User-Agent": "AgenticShortsEngine/0.1 (+rss-curator)"}
        try:
            response = httpx2.get(feed_url, headers=headers, timeout=self.timeout)
            response.raise_for_status()
        except httpx2.HTTPStatusError as http_error:
            code = http_error.response.status_code
            raise ProviderCallError(
                provider_name=source_name,
                message=f"RSS HTTP {code}",
                status_code=code,
                is_rate_limit=(code == 429),
            ) from http_error
        except httpx2.HTTPError as transport_error:
            raise ProviderCallError(
                provider_name=source_name,
                message=str(transport_error),
            ) from transport_error

        return self.parse_xml(source_name, response.text, max_items=max_items)

    @staticmethod
    def parse_xml(
        source_name: str,
        xml_content: str,
        max_items: int = 10,
    ) -> list[RawFeedItem]:
        """Extrai itens tanto de feeds RSS 2.0 (`<item>`) quanto Atom (`<entry>`)."""
        try:
            root = ET.fromstring(xml_content)
        except ET.ParseError as parse_error:
            raise ProviderCallError(
                provider_name=source_name,
                message="Invalid RSS/Atom XML payload.",
            ) from parse_error

        items: list[RawFeedItem] = []

        rss_nodes = root.findall(".//item")
        for node in rss_nodes[:max_items]:
            title = (node.findtext("title") or "").strip()
            link = (node.findtext("link") or "").strip()
            description = (node.findtext("description") or title).strip()
            pub_raw = node.findtext("pubDate")
            if title and link:
                items.append(
                    RawFeedItem(
                        source_name=source_name,
                        title=title,
                        summary=description[:1000],
                        url=link,
                        published_at=_parse_date_or_now(pub_raw),
                    )
                )

        if items:
            return items

        atom_nodes = root.findall(f".//{ATOM_NS}entry")
        for node in atom_nodes[:max_items]:
            title = (node.findtext(f"{ATOM_NS}title") or "").strip()
            summary = (node.findtext(f"{ATOM_NS}summary") or title).strip()
            updated_raw = node.findtext(f"{ATOM_NS}updated")
            link_elem = node.find(f"{ATOM_NS}link")
            href = (link_elem.attrib.get("href", "") if link_elem is not None else "").strip()
            if title and href:
                items.append(
                    RawFeedItem(
                        source_name=source_name,
                        title=title,
                        summary=summary[:1000],
                        url=href,
                        published_at=_parse_date_or_now(updated_raw),
                    )
                )
        return items

def _parse_date_or_now(raw_date: str | None) -> datetime:
    """Converte datas RFC-2822 (RSS) ou ISO-8601 (Atom) para UTC."""
    if not raw_date:
        return datetime.now(UTC)
    cleaned = raw_date.strip()
    try:
        parsed = parsedate_to_datetime(cleaned)
        return parsed.astimezone(UTC) if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    except (TypeError, ValueError):
        pass
    try:
        iso_parsed = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
        return iso_parsed.astimezone(UTC) if iso_parsed.tzinfo else iso_parsed.replace(tzinfo=UTC)
    except ValueError:
        return datetime.now(UTC)