"""Unit tests for GraphRAG document parsing and hybrid scoring helpers."""

from __future__ import annotations

from pathlib import Path

from services.graphrag.knowledge import _split_text, load_knowledge, parse_front_matter
from services.graphrag.retriever import (
    GraphRAGRetriever,
    _char_ngrams,
    _lexical_score,
    normalize_order_no,
)

ROOT = Path(__file__).resolve().parents[1]


def test_parse_front_matter() -> None:
    metadata, body = parse_front_matter(
        "---\nid: demo\ntitle: 示例\nkeywords: 退货, 退款\n---\n\n# 示例\n\n内容"
    )
    assert metadata["id"] == "demo"
    assert metadata["keywords"] == "退货, 退款"
    assert body.lstrip().startswith("# 示例")


def test_load_knowledge_chunks_include_heading() -> None:
    documents, chunks = load_knowledge(ROOT / "knowledge")
    assert len(documents) >= 6
    assert chunks
    assert all(chunk.chunk_id.startswith(chunk.policy_id + "#") for chunk in chunks)
    assert any("七天无理由退货" in chunk.text for chunk in chunks)
    assert any("发票" in chunk.text for chunk in chunks)


def test_order_number_normalization() -> None:
    assert normalize_order_no(" 1234-567-890 ") == "1234567890"
    assert normalize_order_no("订单：1234567890") == "订单1234567890"


def test_lexical_score_prefers_relevant_text() -> None:
    relevant = "我们支持七天无理由退货，退款审核通过后原路退回。"
    irrelevant = "顺丰速运已揽收，快件正在运输途中。"
    assert _lexical_score("七天无理由退货", relevant) > _lexical_score(
        "七天无理由退货", irrelevant
    )
    assert "退货" in _char_ngrams("七天无理由退货")


def test_split_long_text_always_advances_and_reaches_the_end() -> None:
    text = "退货政策说明。" * 200
    pieces = _split_text(text, max_chars=100, overlap=10)
    assert len(pieces) > 1
    assert all(0 < len(piece) <= 100 for piece in pieces)
    assert pieces[-1].endswith("退货政策说明。")


class _FakeStore:
    @staticmethod
    def entity_catalog() -> dict[str, object]:
        return {
            "products": [
                {
                    "name": "AirPods Pro 2",
                    "sku": "SKU-AIRPODS-PRO2",
                    "aliases": ["降噪耳机"],
                    "category": "数码配件",
                }
            ],
            "categories": ["数码配件"],
        }


def test_extract_entities_from_query() -> None:
    retriever = GraphRAGRetriever(_FakeStore())  # type: ignore[arg-type]
    entities = retriever.extract_entities("订单 1234-567-890 的降噪耳机保修吗")
    assert entities["order_no"] == ["1234567890"]
    assert entities["products"] == ["AirPods Pro 2"]
    assert retriever._entity_boost("AirPods Pro 2 支持降噪", entities) == 1.0
