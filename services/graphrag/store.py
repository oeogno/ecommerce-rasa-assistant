"""Neo4j persistence and graph queries for the e-commerce GraphRAG."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable

from neo4j import GraphDatabase, Query
from neo4j.exceptions import Neo4jError

from .knowledge import KnowledgeChunk, KnowledgeDocument
from .settings import Settings
from .source import BusinessData


class Neo4jStore:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.driver = GraphDatabase.driver(
            settings.neo4j_uri,
            auth=(settings.neo4j_user, settings.neo4j_password),
        )
        self.database = settings.neo4j_database

    def __enter__(self) -> "Neo4jStore":
        self.verify()
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        self.driver.close()

    def verify(self) -> None:
        self.driver.verify_connectivity()

    def _session(self):
        return self.driver.session(database=self.database)

    def run(self, cypher: str, **parameters: Any) -> list[dict[str, Any]]:
        with self._session() as session:
            return [record.data() for record in session.run(cypher, parameters)]

    def _write(self, query: str, rows: Iterable[dict[str, Any]]) -> None:
        batch = list(rows)
        if not batch:
            return
        with self._session() as session:
            session.execute_write(lambda tx: tx.run(query, rows=batch).consume())

    def apply_schema(self, schema_path: Path | None = None) -> None:
        path = schema_path or self.settings.schema_path
        statements = []
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.lstrip().startswith("--"):
                statements.append(line)
        with self._session() as session:
            for statement in "\n".join(statements).split(";"):
                query = statement.strip()
                if query:
                    session.run(query).consume()

    def await_indexes(self, timeout: float = 120.0) -> None:
        with self._session() as session:
            session.run("CALL db.awaitIndexes($timeout)", timeout=timeout).consume()

    def reset(self) -> None:
        self.run("MATCH (n) DETACH DELETE n")

    def index_states(self) -> list[dict[str, Any]]:
        return self.run(
            "SHOW INDEXES YIELD name, type, state, labelsOrTypes, properties "
            "RETURN name, type, state, labelsOrTypes, properties ORDER BY name"
        )

    def counts(self) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        nodes = self.run(
            "MATCH (n) UNWIND labels(n) AS label "
            "RETURN label, count(*) AS count ORDER BY label"
        )
        relationships = self.run(
            "MATCH ()-[r]->() RETURN type(r) AS type, count(*) AS count ORDER BY type"
        )
        return nodes, relationships

    def write_business_graph(
        self,
        data: BusinessData,
        product_aliases: dict[str, list[str]],
    ) -> None:
        self._write(
            """
            UNWIND $rows AS row
            MERGE (c:Customer {customer_id: row.customer_id})
            SET c.name = row.name,
                c.phone_masked = row.phone_masked,
                c.member_level = row.member_level,
                c.created_at = row.created_at
            """,
            data.customers,
        )
        self._write(
            "UNWIND $rows AS row MERGE (:Category {name: row.name})",
            ({"name": product["category"]} for product in data.products),
        )
        self._write(
            """
            UNWIND $rows AS row
            MERGE (p:Product {product_id: row.product_id})
            SET p.sku = row.sku,
                p.name = row.name,
                p.category = row.category,
                p.price = row.price,
                p.description = row.description,
                p.created_at = row.created_at,
                p.aliases = row.aliases
            WITH row, p
            MATCH (cat:Category {name: row.category})
            MERGE (p)-[:IN_CATEGORY]->(cat)
            """,
            (
                {
                    **product,
                    "aliases": product_aliases.get(str(product["name"]), []),
                }
                for product in data.products
            ),
        )
        self._write(
            """
            UNWIND $rows AS row
            MATCH (c:Customer {customer_id: row.customer_id})
            MERGE (o:Order {order_no: row.order_no})
            SET o.order_id = row.order_id,
                o.status = row.status,
                o.total_amount = row.total_amount,
                o.payment_method = row.payment_method,
                o.shipping_address = row.shipping_address,
                o.created_at = row.created_at,
                o.paid_at = row.paid_at,
                o.shipped_at = row.shipped_at,
                o.delivered_at = row.delivered_at,
                o.customer_name = row.customer_name
            MERGE (c)-[:PLACED]->(o)
            """,
            data.orders,
        )
        self._write(
            """
            UNWIND $rows AS row
            MATCH (o:Order {order_no: row.order_no})
            MATCH (p:Product {product_id: row.product_id})
            MERGE (o)-[r:CONTAINS {order_item_id: row.order_item_id}]->(p)
            SET r.quantity = row.quantity,
                r.unit_price = row.unit_price,
                r.subtotal = row.subtotal
            """,
            data.order_items,
        )
        self._write(
            """
            UNWIND $rows AS row
            MATCH (o:Order {order_no: row.order_no})
            MERGE (s:Shipment {shipment_id: row.shipment_id})
            SET s.carrier = row.carrier,
                s.tracking_no = row.tracking_no,
                s.status = row.status,
                s.current_location = row.current_location,
                s.shipped_at = row.shipped_at,
                s.estimated_delivery = row.estimated_delivery,
                s.delivered_at = row.delivered_at,
                s.updated_at = row.updated_at
            MERGE (o)-[:HAS_SHIPMENT]->(s)
            MERGE (carrier:Carrier {name: row.carrier})
            MERGE (s)-[:HANDLED_BY]->(carrier)
            """,
            data.shipments,
        )
        self._write(
            """
            UNWIND $rows AS row
            MATCH (s:Shipment {shipment_id: row.shipment_id})
            MERGE (e:ShipmentEvent {event_id: row.event_id})
            SET e.event_time = row.event_time,
                e.location = row.location,
                e.description = row.description
            MERGE (s)-[:HAS_EVENT]->(e)
            """,
            data.shipment_events,
        )
        self._write(
            """
            UNWIND $rows AS row
            MATCH (o:Order {order_no: row.order_no})
            MERGE (t:AfterSalesTicket {ticket_id: row.ticket_id})
            SET t.ticket_no = row.ticket_no,
                t.type = row.type,
                t.status = row.status,
                t.reason = row.reason,
                t.created_at = row.created_at,
                t.resolved_at = row.resolved_at
            MERGE (o)-[:HAS_TICKET]->(t)
            """,
            data.tickets,
        )
        self._write(
            """
            UNWIND $rows AS row
            MATCH (o:Order {order_no: row.order_no})
            MERGE (h:OrderStatusHistory {history_id: row.history_id})
            SET h.status = row.status,
                h.note = row.note,
                h.created_at = row.created_at
            MERGE (o)-[:HAS_STATUS_EVENT]->(h)
            """,
            data.status_history,
        )
        self.run(
            """
            MATCH (o:Order)-[:HAS_STATUS_EVENT]->(h:OrderStatusHistory)
            WITH o, h ORDER BY h.created_at
            WITH o, collect(h) AS events
            WHERE size(events) > 1
            UNWIND range(0, size(events) - 2) AS index
            WITH events[index] AS current, events[index + 1] AS next
            MERGE (current)-[:NEXT_STATUS]->(next)
            """
        )

    def clear_knowledge_graph(self) -> None:
        self.run(
            "MATCH (n) WHERE n:Policy OR n:KnowledgeDocument OR n:KnowledgeChunk "
            "DETACH DELETE n"
        )

    def write_knowledge_graph(
        self,
        documents: list[KnowledgeDocument],
        chunks: list[KnowledgeChunk],
        embeddings: list[list[float]],
    ) -> None:
        if len(chunks) != len(embeddings):
            raise ValueError("Chunk and embedding counts do not match")

        self._write(
            """
            UNWIND $rows AS row
            MERGE (p:Policy {policy_id: row.policy_id})
            SET p.title = row.title,
                p.category = row.category,
                p.summary = row.summary,
                p.keywords = row.keywords,
                p.source = row.source
            """,
            (
                {
                    "policy_id": document.policy_id,
                    "title": document.title,
                    "category": document.category,
                    "summary": document.summary,
                    "keywords": list(document.keywords),
                    "source": document.source,
                }
                for document in documents
            ),
        )
        self._write(
            """
            UNWIND $rows AS row
            MERGE (d:KnowledgeDocument {document_id: row.document_id})
            SET d.policy_id = row.policy_id,
                d.title = row.title,
                d.category = row.category,
                d.source = row.source
            WITH row, d
            MATCH (p:Policy {policy_id: row.policy_id})
            MERGE (p)-[:HAS_DOCUMENT]->(d)
            """,
            (
                {
                    "document_id": document.document_id,
                    "policy_id": document.policy_id,
                    "title": document.title,
                    "category": document.category,
                    "source": document.source,
                }
                for document in documents
            ),
        )
        self._write(
            """
            UNWIND $rows AS row
            MATCH (d:KnowledgeDocument {document_id: row.document_id})
            MERGE (c:KnowledgeChunk {chunk_id: row.chunk_id})
            SET c.document_id = row.document_id,
                c.policy_id = row.policy_id,
                c.title = row.title,
                c.heading = row.heading,
                c.text = row.text,
                c.chunk_index = row.chunk_index,
                c.embedding = row.embedding
            MERGE (d)-[:HAS_CHUNK]->(c)
            """,
            (
                {
                    "chunk_id": chunk.chunk_id,
                    "document_id": chunk.document_id,
                    "policy_id": chunk.policy_id,
                    "title": chunk.title,
                    "heading": chunk.heading,
                    "text": chunk.text,
                    "chunk_index": chunk.chunk_index,
                    "embedding": embedding,
                }
                for chunk, embedding in zip(chunks, embeddings)
            ),
        )
        self._write(
            """
            UNWIND $rows AS row
            MATCH (p:Policy {policy_id: row.policy_id})
            MATCH (cat:Category {name: row.category})
            MERGE (p)-[:APPLIES_TO]->(cat)
            """,
            (
                {"policy_id": document.policy_id, "category": category}
                for document in documents
                for category in document.applies_to
            ),
        )

        products = self.run(
            "MATCH (p:Product) "
            "RETURN p.name AS name, p.sku AS sku, p.aliases AS aliases, "
            "p.category AS category ORDER BY p.product_id"
        )
        product_rows: list[dict[str, str]] = []
        category_rows: list[dict[str, str]] = []
        for chunk in chunks:
            lowered = chunk.text.lower()
            for product in products:
                terms = [product["name"], product["sku"], *list(product.get("aliases") or [])]
                if any(term and str(term).lower() in lowered for term in terms):
                    product_rows.append({"chunk_id": chunk.chunk_id, "name": product["name"]})
            category_terms = {product["category"] for product in products}
            for category in category_terms:
                if category and category.lower() in lowered:
                    category_rows.append({"chunk_id": chunk.chunk_id, "name": category})

        self._write(
            """
            UNWIND $rows AS row
            MATCH (c:KnowledgeChunk {chunk_id: row.chunk_id})
            MATCH (p:Product {name: row.name})
            MERGE (c)-[:MENTIONS]->(p)
            """,
            product_rows,
        )
        self._write(
            """
            UNWIND $rows AS row
            MATCH (c:KnowledgeChunk {chunk_id: row.chunk_id})
            MATCH (cat:Category {name: row.name})
            MERGE (c)-[:MENTIONS]->(cat)
            """,
            category_rows,
        )

    def vector_search(self, embedding: list[float], limit: int = 10) -> list[dict[str, Any]]:
        return self.run(
            """
            CALL db.index.vector.queryNodes('knowledge_chunk_embedding', $limit, $embedding)
            YIELD node, score
            RETURN node.chunk_id AS chunk_id,
                   node.document_id AS document_id,
                   node.policy_id AS policy_id,
                   node.title AS title,
                   node.heading AS heading,
                   node.text AS text,
                   node.chunk_index AS chunk_index,
                   score
            """,
            embedding=embedding,
            limit=limit,
        )

    def fulltext_search(self, query: str, limit: int = 10) -> list[dict[str, Any]]:
        return self.run(
            """
            CALL db.index.fulltext.queryNodes(
                'knowledge_chunk_fulltext', $query, {limit: $limit}
            )
            YIELD node, score
            RETURN node.chunk_id AS chunk_id,
                   node.document_id AS document_id,
                   node.policy_id AS policy_id,
                   node.title AS title,
                   node.heading AS heading,
                   node.text AS text,
                   node.chunk_index AS chunk_index,
                   score
            """,
            query=query,
            limit=limit,
        )

    def fetch_chunks(self, chunk_ids: list[str]) -> list[dict[str, Any]]:
        if not chunk_ids:
            return []
        return self.run(
            """
            MATCH (c:KnowledgeChunk)
            WHERE c.chunk_id IN $chunk_ids
            RETURN c.chunk_id AS chunk_id,
                   c.document_id AS document_id,
                   c.policy_id AS policy_id,
                   c.title AS title,
                   c.heading AS heading,
                   c.text AS text,
                   c.chunk_index AS chunk_index
            """,
            chunk_ids=chunk_ids,
        )

    def related_chunks(self, chunk_ids: list[str], limit: int = 8) -> list[dict[str, Any]]:
        if not chunk_ids:
            return []
        return self.run(
            """
            MATCH (seed:KnowledgeChunk)-[:MENTIONS]->(entity)<-[:MENTIONS]-(related:KnowledgeChunk)
            WHERE seed.chunk_id IN $chunk_ids
              AND NOT related.chunk_id IN $chunk_ids
            WITH related, count(DISTINCT entity) AS shared_entities
            RETURN related.chunk_id AS chunk_id,
                   related.document_id AS document_id,
                   related.policy_id AS policy_id,
                   related.title AS title,
                   related.heading AS heading,
                   related.text AS text,
                   related.chunk_index AS chunk_index,
                   shared_entities
            ORDER BY shared_entities DESC, related.chunk_index
            LIMIT $limit
            """,
            chunk_ids=chunk_ids,
            limit=limit,
        )

    def entity_catalog(self) -> dict[str, Any]:
        products = self.run(
            """
            MATCH (p:Product)-[:IN_CATEGORY]->(cat:Category)
            RETURN p.name AS name, p.sku AS sku, p.aliases AS aliases,
                   p.category AS category, p.description AS description,
                   p.price AS price
            ORDER BY p.product_id
            """
        )
        categories = [row["name"] for row in self.run("MATCH (c:Category) RETURN c.name AS name")]
        return {"products": products, "categories": categories}

    def order_facts(self, order_no: str) -> dict[str, Any] | None:
        base = self.run(
            """
            MATCH (o:Order {order_no: $order_no})
            OPTIONAL MATCH (c:Customer)-[:PLACED]->(o)
            RETURN o.order_no AS order_no,
                   o.status AS status,
                   o.total_amount AS total_amount,
                   o.payment_method AS payment_method,
                   o.shipping_address AS shipping_address,
                   o.created_at AS created_at,
                   o.paid_at AS paid_at,
                   o.shipped_at AS shipped_at,
                   o.delivered_at AS delivered_at,
                   c.name AS customer_name,
                   c.member_level AS member_level
            """,
            order_no=order_no,
        )
        if not base:
            return None
        items = self.run(
            """
            MATCH (o:Order {order_no: $order_no})-[r:CONTAINS]->(p:Product)-[:IN_CATEGORY]->(cat:Category)
            RETURN p.name AS name, p.sku AS sku, r.quantity AS quantity,
                   r.unit_price AS unit_price, r.subtotal AS subtotal,
                   cat.name AS category
            ORDER BY r.order_item_id
            """,
            order_no=order_no,
        )
        shipment = self.run(
            """
            MATCH (o:Order {order_no: $order_no})-[:HAS_SHIPMENT]->(s:Shipment)
            OPTIONAL MATCH (s)-[:HANDLED_BY]->(carrier:Carrier)
            RETURN s.carrier AS carrier, s.tracking_no AS tracking_no,
                   s.status AS status, s.current_location AS current_location,
                   s.shipped_at AS shipped_at,
                   s.estimated_delivery AS estimated_delivery,
                   s.delivered_at AS delivered_at,
                   carrier.name AS carrier_name
            """,
            order_no=order_no,
        )
        events = self.run(
            """
            MATCH (o:Order {order_no: $order_no})-[:HAS_SHIPMENT]->(:Shipment)-[:HAS_EVENT]->(e:ShipmentEvent)
            RETURN e.event_time AS event_time, e.location AS location,
                   e.description AS description
            ORDER BY e.event_time DESC LIMIT 5
            """,
            order_no=order_no,
        )
        tickets = self.run(
            """
            MATCH (o:Order {order_no: $order_no})-[:HAS_TICKET]->(t:AfterSalesTicket)
            RETURN t.ticket_no AS ticket_no, t.type AS type, t.status AS status,
                   t.reason AS reason, t.created_at AS created_at
            ORDER BY t.created_at DESC
            """,
            order_no=order_no,
        )
        return {
            "order": base[0],
            "items": items,
            "shipment": shipment[0] if shipment else None,
            "events": events,
            "tickets": tickets,
        }

    def product_facts(self, names: list[str]) -> list[dict[str, Any]]:
        if not names:
            return []
        return self.run(
            """
            MATCH (p:Product)-[:IN_CATEGORY]->(cat:Category)
            WHERE p.name IN $names
            RETURN p.name AS name, p.sku AS sku, p.category AS category,
                   p.price AS price, p.description AS description
            ORDER BY p.product_id
            """,
            names=names,
        )

    def explain_read_only(self, cypher: str) -> None:
        """Ask Neo4j to parse and plan a query without executing it."""
        with self._session() as session:
            session.run(Query(f"EXPLAIN {cypher}", timeout=20)).consume()

    def run_read_only(self, cypher: str) -> list[dict[str, Any]]:
        """Execute an already validated query inside a read transaction."""
        def work(tx: Any) -> list[dict[str, Any]]:
            # neo4j 6.x managed transactions accept the query as a string;
            # Query(...) wrappers are only valid for session.run().
            return [record.data() for record in tx.run(cypher)]

        with self._session() as session:
            return session.execute_read(work)

    def entry_node_search(
        self,
        query: str,
        entities: dict[str, list[str]],
        embedding: list[float],
        limit: int = 8,
    ) -> list[dict[str, Any]]:
        """Find candidate entry nodes by exact, vector, fulltext and graph expansion."""
        candidates: dict[str, dict[str, Any]] = {}

        def add(rows: Iterable[dict[str, Any]]) -> None:
            for row in rows:
                element_id = str(row.get("element_id") or "")
                if not element_id:
                    continue
                current = candidates.get(element_id)
                if current is None:
                    candidates[element_id] = dict(row)
                    continue
                current["score"] = max(float(current.get("score") or 0), float(row.get("score") or 0))
                sources = set(str(current.get("source") or "").split("+"))
                sources.update(str(row.get("source") or "").split("+"))
                current["source"] = "+".join(sorted(source for source in sources if source))

        exact_queries = {
            "order_no": (
                "Order",
                """
                MATCH (n:Order)
                WHERE n.order_no = $name
                RETURN elementId(n) AS element_id, 'Order' AS label,
                       n.order_no AS name,
                       {order_no: n.order_no, status: n.status} AS properties,
                       1.0 AS score, 'exact' AS source
                """,
            ),
            "products": (
                "Product",
                """
                MATCH (n:Product)
                WHERE toLower(n.name) CONTAINS toLower($name)
                   OR toLower(n.sku) = toLower($name)
                   OR any(alias IN coalesce(n.aliases, [])
                          WHERE toLower(alias) CONTAINS toLower($name))
                RETURN elementId(n) AS element_id, 'Product' AS label,
                       n.name AS name,
                       {sku: n.sku, category: n.category, price: n.price,
                        description: n.description} AS properties,
                       1.0 AS score, 'exact' AS source
                """,
            ),
            "categories": (
                "Category",
                """
                MATCH (n:Category)
                WHERE toLower(n.name) CONTAINS toLower($name)
                RETURN elementId(n) AS element_id, 'Category' AS label,
                       n.name AS name, {name: n.name} AS properties,
                       1.0 AS score, 'exact' AS source
                """,
            ),
            "policies": (
                "Policy",
                """
                MATCH (n:Policy)
                WHERE toLower(n.title) CONTAINS toLower($name)
                   OR toLower(n.policy_id) = toLower($name)
                RETURN elementId(n) AS element_id, 'Policy' AS label,
                       n.title AS name,
                       {policy_id: n.policy_id, category: n.category,
                        summary: n.summary} AS properties,
                       1.0 AS score, 'exact' AS source
                """,
            ),
        }
        for key, (_label, cypher) in exact_queries.items():
            for name in entities.get(key) or []:
                if name:
                    add(self.run(cypher, name=name))

        vector_rows = self.run(
            """
            CALL db.index.vector.queryNodes('knowledge_chunk_embedding', $limit, $embedding)
            YIELD node, score
            RETURN elementId(node) AS element_id, 'KnowledgeChunk' AS label,
                   node.title + ' / ' + node.heading AS name,
                   {chunk_id: node.chunk_id, title: node.title,
                    heading: node.heading} AS properties,
                   score, 'vector' AS source
            """,
            embedding=embedding,
            limit=max(limit, 6),
        )
        add(vector_rows)

        try:
            fulltext_rows = self.run(
                """
                CALL db.index.fulltext.queryNodes(
                    'knowledge_chunk_fulltext', $query, {limit: $limit}
                ) YIELD node, score
                RETURN elementId(node) AS element_id, 'KnowledgeChunk' AS label,
                       node.title + ' / ' + node.heading AS name,
                       {chunk_id: node.chunk_id, title: node.title,
                        heading: node.heading} AS properties,
                       score, 'fulltext' AS source
                """,
                query=query,
                limit=max(limit, 6),
            )
            add(fulltext_rows)
        except Neo4jError:
            # Lucene-special user input should not disable vector/exact retrieval.
            pass

        chunk_ids = [
            str(row.get("properties", {}).get("chunk_id"))
            for row in candidates.values()
            if row.get("label") == "KnowledgeChunk"
            and row.get("properties", {}).get("chunk_id")
        ]
        if chunk_ids:
            add(
                self.run(
                    """
                    MATCH (c:KnowledgeChunk)-[:MENTIONS]->(n)
                    WHERE c.chunk_id IN $chunk_ids
                    RETURN DISTINCT elementId(n) AS element_id,
                           labels(n)[0] AS label,
                           coalesce(n.name, n.title, n.order_no, n.policy_id) AS name,
                           {sku: n.sku, category: n.category, price: n.price,
                            description: n.description} AS properties,
                           0.75 AS score, 'graph' AS source
                    LIMIT $limit
                    """,
                    chunk_ids=chunk_ids,
                    limit=limit,
                )
            )

        return sorted(
            candidates.values(), key=lambda row: float(row.get("score") or 0), reverse=True
        )[:limit]
