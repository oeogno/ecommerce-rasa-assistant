"""Runtime settings loaded from the project `.env` file."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env", override=False)


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    """Configuration shared by graph ingestion and retrieval."""

    root: Path
    knowledge_dir: Path
    aliases_path: Path
    schema_path: Path
    neo4j_uri: str
    neo4j_user: str
    neo4j_password: str
    neo4j_database: str
    embedding_model: str
    embedding_dim: int
    embedding_device: str
    llm_cypher_enabled: bool

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            root=ROOT,
            knowledge_dir=Path(os.getenv("KNOWLEDGE_DIR", ROOT / "knowledge")),
            aliases_path=Path(os.getenv("KNOWLEDGE_ALIASES", ROOT / "knowledge" / "aliases.json")),
            schema_path=Path(
                os.getenv("NEO4J_SCHEMA", ROOT / "db" / "neo4j" / "01_schema.cypher")
            ),
            neo4j_uri=os.getenv("NEO4J_URI", "bolt://127.0.0.1:7687"),
            neo4j_user=os.getenv("NEO4J_USER", "neo4j"),
            neo4j_password=os.getenv("NEO4J_PASSWORD", ""),
            neo4j_database=os.getenv("NEO4J_DATABASE", "neo4j"),
            embedding_model=os.getenv("EMBEDDING_MODEL", "BAAI/bge-small-zh-v1.5"),
            embedding_dim=int(os.getenv("EMBEDDING_DIM", "512")),
            embedding_device=os.getenv("EMBEDDING_DEVICE", "cpu"),
            llm_cypher_enabled=_env_bool("GRAPH_LLM_CYPHER_ENABLED", True),
        )
