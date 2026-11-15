"""FastAPI AI Service exposing GraphRAG retrieval and grounded answers."""

from .app import create_app

__all__ = ["create_app"]
