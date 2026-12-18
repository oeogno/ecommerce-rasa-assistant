"""LLM-routed GraphRAG with validated and correctable read-only Cypher."""

from __future__ import annotations

import json
import logging
from typing import Any

from .cypher import extract_json_object, validate_read_only_cypher
from .embeddings import get_embedder
from .retriever import GraphRAGResult, GraphRAGRetriever

logger = logging.getLogger(__name__)

ROUTER_SYSTEM_PROMPT = """你是电商知识图谱的实体标签路由器。
从用户问题中抽取用于图查询的实体，只输出 JSON，不要输出解释。
允许的标签：Order（订单号）、Product（具体商品或别名）、Category（商品品类）、Policy（政策主题）。
格式：{"entities":[{"name":"实体原文","label":"Product"}]}。
没有明确实体时输出 {"entities":[]}。不要虚构订单号或商品。
"""

CYPHER_SYSTEM_PROMPT = """你是 Neo4j Cypher 查询专家。根据用户问题、图谱 Schema 和候选入口节点生成一条只读查询。
只输出 Cypher 本身，不要 Markdown、注释或解释。
查询必须以 MATCH、OPTIONAL MATCH、WITH 或 UNWIND 开始，包含 RETURN，并以不超过 25 的数字 LIMIT 结束。
禁止 CREATE、MERGE、DELETE、DETACH、SET、REMOVE、DROP、CALL、LOAD CSV、FOREACH 和任何写操作。
只使用给定 Schema 中的标签、关系和属性，不返回 embedding，不返回完整节点。
优先利用候选入口节点的属性值或 elementId；如果候选不足，可按已知属性做只读匹配。
商品推荐返回商品 name、sku、price、description、category；政策问题返回片段 title、heading、text；订单问题返回必要业务字段，避免手机号等敏感信息。

图谱 Schema：
(:Customer)-[:PLACED]->(:Order)
(:Order)-[:CONTAINS {quantity, unit_price, subtotal, order_item_id}]->(:Product)
(:Product)-[:IN_CATEGORY]->(:Category)
(:Order)-[:HAS_SHIPMENT]->(:Shipment)-[:HANDLED_BY]->(:Carrier)
(:Shipment)-[:HAS_EVENT]->(:ShipmentEvent)
(:Order)-[:HAS_TICKET]->(:AfterSalesTicket)
(:Order)-[:HAS_STATUS_EVENT]->(:OrderStatusHistory)-[:NEXT_STATUS]->(:OrderStatusHistory)
(:Policy)-[:HAS_DOCUMENT]->(:KnowledgeDocument)-[:HAS_CHUNK]->(:KnowledgeChunk)
(:KnowledgeChunk)-[:MENTIONS]->(:Product)
(:KnowledgeChunk)-[:MENTIONS]->(:Category)
(:Policy)-[:APPLIES_TO]->(:Category)
常用属性：Order(order_no,status,total_amount,created_at)、Product(product_id,name,sku,price,description,category,aliases)、Category(name)、Shipment(carrier,tracking_no,status,current_location,shipped_at,estimated_delivery)、ShipmentEvent(event_time,location,description)、AfterSalesTicket(ticket_no,type,status,reason,created_at)、Policy(policy_id,title,category,summary)、KnowledgeDocument(document_id,title)、KnowledgeChunk(chunk_id,title,heading,text,chunk_index)。
"""

CYPHER_CORRECTION_PROMPT = CYPHER_SYSTEM_PROMPT + """
你将另外收到上一次查询及 Neo4j/安全校验错误。请修正语法和逻辑错误，只输出修正后的只读 Cypher。
"""

_LABEL_TO_KEY = {
    "Order": "order_no",
    "Product": "products",
    "Category": "categories",
    "Policy": "policies",
}


def _json_safe(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if hasattr(value, "items"):
        return {str(key): _json_safe(item) for key, item in value.items()}
    return str(value)


class GenerativeGraphRAGRetriever:
    """Add LLM routing and Text-to-Cypher while retaining a deterministic fallback."""

    def __init__(self, fallback: GraphRAGRetriever, llm: Any) -> None:
        self.fallback = fallback
        self.store = fallback.store
        self.settings = fallback.settings
        self.llm = llm

    def _route_entities(self, query: str) -> dict[str, list[str]]:
        entities = self.fallback.extract_entities(query)
        if not bool(getattr(self.llm, "configured", False)):
            return entities
        try:
            raw = self.llm.complete(
                f"用户问题：{query}", system_prompt=ROUTER_SYSTEM_PROMPT, max_tokens=300
            )
            payload = extract_json_object(raw)
            for item in payload.get("entities") or []:
                if not isinstance(item, dict):
                    continue
                label = str(item.get("label") or "")
                key = _LABEL_TO_KEY.get(label)
                name = str(item.get("name") or "").strip()[:100]
                if not key or not name:
                    continue
                bucket = entities.setdefault(key, [])
                if name not in bucket:
                    bucket.append(name)
        except Exception:  # noqa: BLE001
            logger.warning("LLM entity routing failed; using rule-based entities", exc_info=True)
        return entities

    def _run_cypher(self, query: str, candidates: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]]]:
        candidate_text = json.dumps(candidates, ensure_ascii=False, default=str)
        cypher = self.llm.complete(
            f"用户问题：{query}\n候选入口节点：{candidate_text}",
            system_prompt=CYPHER_SYSTEM_PROMPT,
            max_tokens=700,
        )
        last_error = ""
        for attempt in range(2):
            try:
                validated = validate_read_only_cypher(cypher, max_rows=25)
                self.store.explain_read_only(validated)
                rows = self.store.run_read_only(validated)
                return validated, [_json_safe(row) for row in rows]
            except Exception as exc:  # noqa: BLE001
                # Both validation and Neo4j syntax/schema errors are sent back for
                # one bounded correction attempt. Unexpected LLM errors then fall
                # back to deterministic retrieval in retrieve().
                last_error = f"{type(exc).__name__}: {exc}"[:1500]
                logger.warning("Generated Cypher attempt %d failed: %s", attempt + 1, last_error)
                if attempt == 0:
                    cypher = self.llm.complete(
                        f"用户问题：{query}\n候选入口节点：{candidate_text}\n"
                        f"上一次 Cypher：{cypher}\n错误：{last_error}",
                        system_prompt=CYPHER_CORRECTION_PROMPT,
                        max_tokens=700,
                    )
        logger.warning("Text-to-Cypher did not produce a usable query: %s", last_error)
        return "", []

    def retrieve(self, query: str, top_k: int = 5, expand: bool = True) -> GraphRAGResult:
        query = query.strip()
        if not query:
            raise ValueError("Query must not be empty")
        if not self.settings.llm_cypher_enabled or not bool(getattr(self.llm, "configured", False)):
            return self.fallback.retrieve(query, top_k=top_k, expand=expand)

        try:
            entities = self._route_entities(query)
            embedding = get_embedder(self.settings).encode_query(query)
            candidates = self.store.entry_node_search(
                query, entities, embedding, limit=max(6, top_k)
            )
            chunks = self.fallback._search_chunks(query, embedding, entities, top_k, expand)
            facts = self.fallback._build_facts(entities)
            if candidates:
                cypher, rows = self._run_cypher(query, candidates)
                if cypher:
                    facts["graph_query"] = cypher
                    facts["entry_nodes"] = candidates
                    facts["cypher_results"] = rows
            context = self.fallback._build_context(facts, chunks)
            if facts.get("cypher_results"):
                context = (
                    "### 经校验的 GraphRAG 查询结果\n"
                    + json.dumps(facts["cypher_results"], ensure_ascii=False, indent=2)
                    + "\n\n"
                    + context
                )
            return GraphRAGResult(
                query=query,
                entities=entities,
                chunks=chunks,
                facts=facts,
                context=context,
            )
        except Exception:  # noqa: BLE001
            logger.exception("Generative GraphRAG failed; using deterministic fallback")
            return self.fallback.retrieve(query, top_k=top_k, expand=expand)
