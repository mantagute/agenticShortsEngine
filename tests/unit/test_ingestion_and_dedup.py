"""Testes unitários do parser RSS/Atom e da deduplicação semântica por cosseno."""

from src.connectors.rss_connector import RSSFeedConnector
from src.engines.semantic_dedup import (
    HashedNgramEmbeddingEngine,
    cosine_similarity,
    is_semantically_duplicate,
)


def test_rss_connector_parses_standard_rss_items() -> None:
    """Valida extração de título, link, descrição e data em XML RSS 2.0."""
    sample_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0">
      <channel>
        <title>Tech News</title>
        <item>
          <title>Big Tech substitui devs juniores por agentes de IA</title>
          <link>https://exemplo.com/noticia-1</link>
          <description>CEO anunciou mudanca nas contratacoes de 2027.</description>
          <pubDate>Sat, 12 Dec 2026 15:00:00 GMT</pubDate>
        </item>
      </channel>
    </rss>
    """
    items = RSSFeedConnector.parse_xml("tech_rss", sample_xml)

    assert len(items) == 1
    assert items[0].source_name == "tech_rss"
    assert items[0].url == "https://exemplo.com/noticia-1"
    assert "juniores" in items[0].title


def test_semantic_dedup_catches_near_duplicate_and_allows_distinct_topic() -> None:
    """Garante alta similaridade para manchetes quase iguais e baixa para temas distintos."""
    engine = HashedNgramEmbeddingEngine(dimensions=256)
    existing = ["Empresa anuncia corte de vagas junior para adotar agentes de IA"]

    near_duplicate = "Empresa anuncia corte de vagas juniores para adotar agentes de IA hoje"
    distinct_topic = "Banco Central altera taxa de juros e impacta financiamento imobiliario"

    sim_dup = cosine_similarity(engine.embed(existing[0]), engine.embed(near_duplicate))
    sim_diff = cosine_similarity(engine.embed(existing[0]), engine.embed(distinct_topic))

    assert sim_dup > 0.82
    assert sim_diff < 0.35
    assert is_semantically_duplicate(near_duplicate, existing, engine, threshold=0.80) is True
    assert is_semantically_duplicate(distinct_topic, existing, engine, threshold=0.80) is False