"""Hybrid GraphRAG retrieval: BGE vector search + graph expansion + facts."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from neo4j.exceptions import Neo4jError

from .embeddings import get_embedder
from .knowledge import load_aliases
from .settings import Settings
from .store import Neo4jStore

ORDER_STATUS_LABELS = {
    "pending_payment": "待付款",
    "paid": "已付款，待发货",
    "processing": "备货中",
    "shipped": "已发货",
    "delivered": "已签收",
    "completed": "已完成",
    "cancelled": "已取消",
    "refunding": "退款处理中",
    "refunded": "已退款",
}

SHIPMENT_STATUS_LABELS = {
    "created": "已创建",
    "picked_up": "已揽收",
    "in_transit": "运输中",
    "out_for_delivery": "派送中",
    "delivered": "已签收",
    "exception": "物流异常",
}


@dataclass
class RetrievedChunk:
    chunk_id: str
    document_id: str
    policy_id: str
    title: str
    heading: str
    text: str
    chunk_index: int
    score: float = 0.0
    vector_score: float = 0.0
    lexical_score: float = 0.0
    entity_boost: float = 0.0
    source: str = "vector"

    def to_dict(self) -> dict[str, Any]:
        return {
            "chunk_id": self.chunk_id,
            "document_id": self.document_id,
            "policy_id": self.policy_id,
            "title": self.title,
            "heading": self.heading,
            "text": self.text,
            "chunk_index": self.chunk_index,
            "score": round(self.score, 4),
            "vector_score": round(self.vector_score, 4),
            "lexical_score": round(self.lexical_score, 4),
            "entity_boost": round(self.entity_boost, 4),
            "source": self.source,
        }


@dataclass
class GraphRAGResult:
    query: str
    entities: dict[str, list[str]]
    chunks: list[RetrievedChunk]
    facts: dict[str, Any] = field(default_factory=dict)
    context: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "query": self.query,
            "entities": self.entities,
            "chunks": [chunk.to_dict() for chunk in self.chunks],
            "facts": self.facts,
            "context": self.context,
        }


def normalize_order_no(value: str) -> str:
    return "".join(character for character in value if character.isalnum())


def _char_ngrams(text: str) -> set[str]:
    cleaned = re.sub(r"[^\w\u4e00-\u9fff]+", "", text.lower())
    if len(cleaned) < 2:
        return {cleaned} if cleaned else set()
    return {cleaned[index : index + 2] for index in range(len(cleaned) - 1)}


def _lexical_score(query: str, text: str) -> float:
    query_grams = _char_ngrams(query)
    if not query_grams:
        return 0.0
    overlap = query_grams & _char_ngrams(text)
    return len(overlap) / len(query_grams)


def _money(value: Any) -> str:
    try:
        return f"{float(value):,.2f}"
    except (TypeError, ValueError):
        return "未知"


class GraphRAGRetriever:
    """One reusable retriever bound to a Neo4j store and its entity catalog."""

    def __init__(self, store: Neo4jStore, settings: Settings | None = None) -> None:
        self.store = store
        self.settings = settings or Settings.from_env()
        self.catalog = store.entity_catalog()
        aliases = load_aliases(self.settings.aliases_path)
        self._product_terms: dict[str, str] = {}
        for product in self.catalog["products"]:
            terms = [product["name"], product["sku"], *list(product.get("aliases") or [])]
            for term in terms:
                if term:
                    self._product_terms[str(term).lower()] = product["name"]
        for alias, names in aliases.items():
            for name in names:
                self._product_terms[alias.lower()] = name
        self._categories = list(self.catalog.get("categories") or [])

    def extract_entities(self, query: str) -> dict[str, list[str]]:
        query_lower = query.lower()
        order_numbers: list[str] = []
        for candidate in re.findall(r"(?<!\d)(\d[\d\s-]{8,}\d)(?!\d)", query):
            normalized = normalize_order_no(candidate)
            if 10 <= len(normalized) <= 20 and normalized not in order_numbers:
                order_numbers.append(normalized)
        products = sorted(
            {name for term, name in self._product_terms.items() if term and term in query_lower}
        )
        categories = sorted(
            {category for category in self._categories if category and category.lower() in query_lower}
        )
        return {"order_no": order_numbers, "products": products, "categories": categories}

    def _entity_boost(self, text: str, entities: dict[str, list[str]]) -> float:
        lowered = text.lower()
        for product in entities["products"]:
            if product.lower() in lowered:
                return 1.0
        for category in entities["categories"]:
            if category.lower() in lowered:
                return 0.8
        return 0.0

    def _chunk_from_row(self, row: dict[str, Any]) -> RetrievedChunk | None:
        chunk_id = row.get("chunk_id")
        if not chunk_id:
            return None
        return RetrievedChunk(
            chunk_id=chunk_id,
            document_id=row.get("document_id") or "",
            policy_id=row.get("policy_id") or "",
            title=row.get("title") or "",
            heading=row.get("heading") or "",
            text=row.get("text") or "",
            chunk_index=int(row.get("chunk_index") or 0),
        )

    def _search_chunks(
        self,
        query: str,
        embedding: list[float],
        entities: dict[str, list[str]],
        top_k: int,
        expand: bool,
    ) -> list[RetrievedChunk]:
        candidates: dict[str, RetrievedChunk] = {}
        vector_rows = self.store.vector_search(embedding, limit=max(top_k * 2, 10))
        for row in vector_rows:
            chunk = self._chunk_from_row(row)
            if chunk is None:
                continue
            chunk.vector_score = float(row.get("score") or 0.0)
            chunk.source = "vector"
            candidates[chunk.chunk_id] = chunk

        try:
            fulltext_rows = self.store.fulltext_search(query, limit=max(top_k * 2, 8))
        except Neo4jError:
            fulltext_rows = []
        for row in fulltext_rows:
            chunk = self._chunk_from_row(row)
            if chunk is None:
                continue
            if chunk.chunk_id in candidates:
                candidates[chunk.chunk_id].source = "vector+fulltext"
            else:
                chunk.source = "fulltext"
                candidates[chunk.chunk_id] = chunk

        for chunk in candidates.values():
            chunk.lexical_score = _lexical_score(query, chunk.text)
            chunk.entity_boost = self._entity_boost(chunk.text, entities)
            if chunk.source.startswith("vector"):
                chunk.score = (
                    0.60 * chunk.vector_score
                    + 0.30 * chunk.lexical_score
                    + 0.10 * chunk.entity_boost
                )
            else:
                chunk.score = 0.35 * chunk.lexical_score + 0.05 * chunk.entity_boost

        ranked = sorted(candidates.values(), key=lambda item: item.score, reverse=True)
        if expand:
            seed_ids = [chunk.chunk_id for chunk in ranked[: max(3, top_k)] if chunk.score >= 0.18]
            if seed_ids:
                max_seed_score = max(
                    (chunk.vector_score for chunk in ranked if chunk.chunk_id in seed_ids),
                    default=0.0,
                )
                for row in self.store.related_chunks(seed_ids, limit=max(top_k * 2, 8)):
                    chunk = self._chunk_from_row(row)
                    if chunk is None or chunk.chunk_id in candidates:
                        continue
                    chunk.source = "graph"
                    chunk.lexical_score = _lexical_score(query, chunk.text)
                    chunk.entity_boost = self._entity_boost(chunk.text, entities)
                    chunk.score = (
                        0.35 * max_seed_score
                        + 0.30 * chunk.lexical_score
                        + 0.10 * chunk.entity_boost
                    )
                    candidates[chunk.chunk_id] = chunk

        return sorted(candidates.values(), key=lambda item: item.score, reverse=True)[:top_k]

    def _build_facts(self, entities: dict[str, list[str]]) -> dict[str, Any]:
        facts: dict[str, Any] = {}
        order_numbers = entities.get("order_no") or []
        if order_numbers:
            order = self.store.order_facts(order_numbers[0])
            if order:
                facts["order"] = order
            else:
                facts["order_not_found"] = order_numbers[0]
        products = entities.get("products") or []
        if products:
            facts["products"] = self.store.product_facts(products)
        return facts

    def _format_facts(self, facts: dict[str, Any]) -> str:
        lines: list[str] = []
        order = facts.get("order")
        if isinstance(order, dict):
            summary = order.get("order") or {}
            order_no = summary.get("order_no", "")
            status = ORDER_STATUS_LABELS.get(
                str(summary.get("status") or ""), str(summary.get("status") or "未知")
            )
            lines.append(
                f"- 订单 {order_no}：{status}，金额 {_money(summary.get('total_amount'))} 元，"
                f"下单时间 {summary.get('created_at') or '暂无'}。"
            )
            if summary.get("customer_name"):
                lines.append(
                    f"- 下单客户：{summary['customer_name']}"
                    f"（{summary.get('member_level') or '普通会员'}）。"
                )
            if summary.get("shipping_address"):
                lines.append(f"- 收货地址：{summary['shipping_address']}。")
            for item in order.get("items") or []:
                lines.append(
                    f"- 商品：{item.get('name')} ×{item.get('quantity')}，"
                    f"小计 {_money(item.get('subtotal'))} 元，品类 {item.get('category')}。"
                )
            shipment = order.get("shipment")
            if shipment:
                shipment_status = SHIPMENT_STATUS_LABELS.get(
                    str(shipment.get("status") or ""), str(shipment.get("status") or "未知")
                )
                lines.append(
                    f"- 物流：{shipment.get('carrier') or shipment.get('carrier_name')} "
                    f"{shipment.get('tracking_no')}，{shipment_status}，"
                    f"当前位置 {shipment.get('current_location') or '暂无'}。"
                )
                for event in (order.get("events") or [])[:3]:
                    lines.append(
                        f"  - {event.get('event_time')} {event.get('location') or '未知地点'}："
                        f"{event.get('description')}"
                    )
            for ticket in order.get("tickets") or []:
                lines.append(
                    f"- 售后工单：{ticket.get('ticket_no')}，{ticket.get('type')}，"
                    f"状态 {ticket.get('status')}，原因：{ticket.get('reason')}。"
                )
        elif facts.get("order_not_found"):
            lines.append(f"- 未在业务图中找到订单 {facts['order_not_found']}。")

        for product in facts.get("products") or []:
            lines.append(
                f"- 商品知识：{product.get('name')}（{product.get('sku')}），"
                f"品类 {product.get('category')}，售价 {_money(product.get('price'))} 元。"
                f"{product.get('description') or ''}"
            )
        return "\n".join(lines)

    def _build_context(self, facts: dict[str, Any], chunks: list[RetrievedChunk]) -> str:
        sections: list[str] = []
        facts_text = self._format_facts(facts)
        if facts_text:
            sections.append("### 图数据库事实\n" + facts_text)
        if chunks:
            lines = ["### 知识库片段"]
            for index, chunk in enumerate(chunks, start=1):
                lines.append(
                    f"[{index}] {chunk.title} / {chunk.heading} "
                    f"(score={chunk.score:.3f}, source={chunk.source})\n{chunk.text}"
                )
            sections.append("\n\n".join(lines))
        else:
            sections.append("### 知识库片段\n未检索到相关知识片段。")
        return "\n\n".join(sections)

    def retrieve(
        self,
        query: str,
        top_k: int = 5,
        expand: bool = True,
    ) -> GraphRAGResult:
        query = query.strip()
        if not query:
            raise ValueError("Query must not be empty")
        entities = self.extract_entities(query)
        embedding = get_embedder(self.settings).encode_query(query)
        chunks = self._search_chunks(query, embedding, entities, top_k, expand)
        facts = self._build_facts(entities)
        return GraphRAGResult(
            query=query,
            entities=entities,
            chunks=chunks,
            facts=facts,
            context=self._build_context(facts, chunks),
        )


def retrieve(query: str, top_k: int = 5, expand: bool = True) -> GraphRAGResult:
    """Convenience entry point for scripts and the future FastAPI service."""
    settings = Settings.from_env()
    with Neo4jStore(settings) as store:
        return GraphRAGRetriever(store, settings).retrieve(query, top_k=top_k, expand=expand)
