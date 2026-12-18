"""Load Markdown policy documents and split them into embeddable chunks.

Front matter intentionally uses a tiny ``key: value`` format instead of adding
a YAML dependency.  Values that represent lists are comma separated.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

MAX_CHARS = 700
OVERLAP_CHARS = 80


@dataclass(frozen=True)
class KnowledgeDocument:
    document_id: str
    policy_id: str
    title: str
    category: str
    summary: str
    applies_to: tuple[str, ...]
    keywords: tuple[str, ...]
    source: str
    body: str


@dataclass(frozen=True)
class KnowledgeChunk:
    chunk_id: str
    document_id: str
    policy_id: str
    title: str
    heading: str
    text: str
    chunk_index: int


def _split_list(value: str) -> tuple[str, ...]:
    normalized = value.replace("，", ",").replace("、", ",")
    return tuple(item.strip() for item in normalized.split(",") if item.strip())


def parse_front_matter(raw: str) -> tuple[dict[str, str], str]:
    """Return metadata and Markdown body from a document with front matter."""
    raw = raw.lstrip("\ufeff")
    if not raw.startswith("---"):
        return {}, raw
    parts = re.split(r"^---\s*$", raw, maxsplit=2, flags=re.MULTILINE)
    if len(parts) < 3:
        raise ValueError("Front matter starts with '---' but has no closing marker")
    metadata: dict[str, str] = {}
    for line in parts[1].splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, separator, value = line.partition(":")
        if separator:
            metadata[key.strip()] = value.strip().strip("\"'")
    return metadata, parts[2].lstrip("\n")


def _iter_sections(body: str) -> Iterable[tuple[str, str]]:
    """Yield ``(heading, text)`` for each level-2 Markdown section."""
    heading = "概述"
    lines: list[str] = []
    found_heading = False

    def flush() -> tuple[str, str] | None:
        text = "\n".join(lines).strip()
        return (heading, text) if text else None

    for line in body.splitlines():
        if line.startswith("## "):
            if found_heading or lines:
                item = flush()
                if item:
                    yield item
            heading = line[3:].strip()
            lines = []
            found_heading = True
        elif line.startswith("# "):
            # The document title is already stored in metadata.
            continue
        else:
            lines.append(line)
    item = flush()
    if item:
        yield item


def _split_text(text: str, max_chars: int = MAX_CHARS, overlap: int = OVERLAP_CHARS) -> list[str]:
    """Split long Chinese text on punctuation, with bounded overlap."""
    if max_chars < 1:
        raise ValueError("max_chars must be positive")
    if overlap < 0 or overlap >= max_chars:
        raise ValueError("overlap must satisfy 0 <= overlap < max_chars")

    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if not text:
        return []
    if len(text) <= max_chars:
        return [text]

    pieces: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + max_chars, len(text))
        if end < len(text):
            window = text[start:end]
            cut = max(window.rfind(mark) for mark in "。！？!?；;\n")
            if cut >= max_chars // 2:
                end = start + cut + 1
        piece = text[start:end].strip()
        if piece:
            pieces.append(piece)
        if end >= len(text):
            break
        # Always move beyond the current start, even when punctuation forced a
        # short chunk. The overlap preserves cross-chunk retrieval context.
        start = max(end - overlap, start + 1)
    return pieces
def build_chunks(document: KnowledgeDocument) -> list[KnowledgeChunk]:
    chunks: list[KnowledgeChunk] = []
    index = 0
    for heading, content in _iter_sections(document.body):
        for piece in _split_text(content):
            text = f"{document.title} / {heading}\n{piece}"
            chunks.append(
                KnowledgeChunk(
                    chunk_id=f"{document.policy_id}#{index:03d}",
                    document_id=document.document_id,
                    policy_id=document.policy_id,
                    title=document.title,
                    heading=heading,
                    text=text,
                    chunk_index=index,
                )
            )
            index += 1
    return chunks


def load_document(path: Path) -> KnowledgeDocument:
    metadata, body = parse_front_matter(path.read_text(encoding="utf-8"))
    document_id = metadata.get("id") or path.stem
    policy_id = metadata.get("id") or path.stem
    title = metadata.get("title") or path.stem
    return KnowledgeDocument(
        document_id=document_id,
        policy_id=policy_id,
        title=title,
        category=metadata.get("category", "通用政策"),
        summary=metadata.get("summary", ""),
        applies_to=_split_list(metadata.get("applies_to", "")),
        keywords=_split_list(metadata.get("keywords", "")),
        source=path.name,
        body=body,
    )


def load_knowledge(knowledge_dir: Path) -> tuple[list[KnowledgeDocument], list[KnowledgeChunk]]:
    if not knowledge_dir.exists():
        raise FileNotFoundError(f"Knowledge directory not found: {knowledge_dir}")
    documents = [load_document(path) for path in sorted(knowledge_dir.glob("*.md"))]
    if not documents:
        raise FileNotFoundError(f"No Markdown knowledge files found in {knowledge_dir}")
    chunks: list[KnowledgeChunk] = []
    seen_ids: set[str] = set()
    for document in documents:
        if document.document_id in seen_ids:
            raise ValueError(f"Duplicate knowledge document id: {document.document_id}")
        seen_ids.add(document.document_id)
        chunks.extend(build_chunks(document))
    return documents, chunks


def load_aliases(path: Path) -> dict[str, list[str]]:
    if not path.exists():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    aliases: dict[str, list[str]] = {}
    for alias, targets in raw.items():
        if isinstance(targets, str):
            targets = [targets]
        aliases[str(alias).strip()] = [str(target).strip() for target in targets if str(target).strip()]
    return aliases
