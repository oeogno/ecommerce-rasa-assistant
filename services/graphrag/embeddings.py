"""BGE sentence embeddings used by the GraphRAG vector index.

The model is loaded lazily so commands that only inspect Neo4j do not pay the
model startup cost.  BGE's Chinese retrieval instruction is added to queries
only; documents are embedded as-is.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Sequence

import numpy as np

from .settings import Settings

QUERY_INSTRUCTION = "为这个句子生成表示以用于检索相关文章："


class Embedder:
    """Thin wrapper around SentenceTransformer with a stable interface."""

    def __init__(self, model_name: str, device: str, expected_dim: int) -> None:
        from sentence_transformers import SentenceTransformer

        self.model_name = model_name
        self.expected_dim = expected_dim
        self.model = SentenceTransformer(model_name, device=device)
        dimension_getter = getattr(
            self.model, "get_embedding_dimension", self.model.get_sentence_embedding_dimension
        )
        actual_dim = int(dimension_getter())
        if actual_dim != expected_dim:
            raise ValueError(
                f"Embedding dimension mismatch: {model_name} returns {actual_dim}, "
                f"but EMBEDDING_DIM={expected_dim}. Update .env and the Neo4j index."
            )

    def encode_documents(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        vectors = self.model.encode(
            list(texts),
            batch_size=32,
            show_progress_bar=False,
            convert_to_numpy=True,
            normalize_embeddings=True,
        )
        return np.asarray(vectors, dtype=np.float32).tolist()

    def encode_query(self, text: str) -> list[float]:
        vectors = self.model.encode(
            [f"{QUERY_INSTRUCTION}{text}"],
            show_progress_bar=False,
            convert_to_numpy=True,
            normalize_embeddings=True,
        )
        return np.asarray(vectors, dtype=np.float32)[0].tolist()


@lru_cache(maxsize=1)
def get_embedder(settings: Settings | None = None) -> Embedder:
    config = settings or Settings.from_env()
    return Embedder(
        model_name=config.embedding_model,
        device=config.embedding_device,
        expected_dim=config.embedding_dim,
    )
