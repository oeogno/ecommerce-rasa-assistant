"""Project MySQL business data and Markdown policies into Neo4j."""

from __future__ import annotations

from dataclasses import dataclass, field
from time import perf_counter
from typing import Any

from .embeddings import get_embedder
from .knowledge import load_aliases, load_knowledge
from .settings import Settings
from .source import fetch_business_data
from .store import Neo4jStore


@dataclass
class GraphBuildStats:
    documents: int = 0
    chunks: int = 0
    nodes: list[dict[str, Any]] = field(default_factory=list)
    relationships: list[dict[str, Any]] = field(default_factory=list)
    indexes: list[dict[str, Any]] = field(default_factory=list)
    elapsed_seconds: float = 0.0


def _product_aliases(aliases: dict[str, list[str]]) -> dict[str, list[str]]:
    by_product: dict[str, list[str]] = {}
    for alias, product_names in aliases.items():
        for name in product_names:
            by_product.setdefault(name, []).append(alias)
    return by_product


def build_graph(reset: bool = False, skip_embeddings: bool = False) -> GraphBuildStats:
    """Build the full graph; safe to rerun unless ``reset`` is requested."""
    started = perf_counter()
    settings = Settings.from_env()
    documents, chunks = load_knowledge(settings.knowledge_dir)
    aliases = load_aliases(settings.aliases_path)
    business = fetch_business_data()

    embeddings: list[list[float]] = []
    if not skip_embeddings:
        embedder = get_embedder(settings)
        embeddings = embedder.encode_documents([chunk.text for chunk in chunks])
    else:
        # Placeholder vectors keep the import path testable without the model.
        embeddings = [[0.0] * settings.embedding_dim for _ in chunks]

    with Neo4jStore(settings) as store:
        store.apply_schema()
        if reset:
            store.reset()
        else:
            store.clear_knowledge_graph()
        store.write_business_graph(business, _product_aliases(aliases))
        store.write_knowledge_graph(documents, chunks, embeddings)
        store.await_indexes()
        nodes, relationships = store.counts()
        indexes = store.index_states()

    return GraphBuildStats(
        documents=len(documents),
        chunks=len(chunks),
        nodes=nodes,
        relationships=relationships,
        indexes=indexes,
        elapsed_seconds=perf_counter() - started,
    )
