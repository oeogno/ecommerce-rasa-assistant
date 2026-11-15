-- ============================================================
-- 电商智能客服 GraphRAG：约束与索引
-- Neo4j 5.26 Community
-- 由 scripts/init_neo4j.py 执行
-- ============================================================

-- ---------- 业务实体唯一约束 ----------
CREATE CONSTRAINT customer_id_unique IF NOT EXISTS
FOR (n:Customer) REQUIRE n.customer_id IS UNIQUE;

CREATE CONSTRAINT product_id_unique IF NOT EXISTS
FOR (n:Product) REQUIRE n.product_id IS UNIQUE;

CREATE CONSTRAINT category_name_unique IF NOT EXISTS
FOR (n:Category) REQUIRE n.name IS UNIQUE;

CREATE CONSTRAINT order_no_unique IF NOT EXISTS
FOR (n:Order) REQUIRE n.order_no IS UNIQUE;

CREATE CONSTRAINT shipment_id_unique IF NOT EXISTS
FOR (n:Shipment) REQUIRE n.shipment_id IS UNIQUE;

CREATE CONSTRAINT shipment_event_id_unique IF NOT EXISTS
FOR (n:ShipmentEvent) REQUIRE n.event_id IS UNIQUE;

CREATE CONSTRAINT carrier_name_unique IF NOT EXISTS
FOR (n:Carrier) REQUIRE n.name IS UNIQUE;

CREATE CONSTRAINT ticket_id_unique IF NOT EXISTS
FOR (n:AfterSalesTicket) REQUIRE n.ticket_id IS UNIQUE;

CREATE CONSTRAINT status_history_id_unique IF NOT EXISTS
FOR (n:OrderStatusHistory) REQUIRE n.history_id IS UNIQUE;

-- ---------- 知识图谱唯一约束 ----------
CREATE CONSTRAINT policy_id_unique IF NOT EXISTS
FOR (n:Policy) REQUIRE n.policy_id IS UNIQUE;

CREATE CONSTRAINT knowledge_document_id_unique IF NOT EXISTS
FOR (n:KnowledgeDocument) REQUIRE n.document_id IS UNIQUE;

CREATE CONSTRAINT knowledge_chunk_id_unique IF NOT EXISTS
FOR (n:KnowledgeChunk) REQUIRE n.chunk_id IS UNIQUE;

-- ---------- BGE 向量索引 ----------
-- BAAI/bge-small-zh-v1.5 输出 512 维归一化向量，使用余弦相似度。
CREATE VECTOR INDEX knowledge_chunk_embedding IF NOT EXISTS
FOR (n:KnowledgeChunk) ON (n.embedding)
OPTIONS {
  indexConfig: {
    `vector.dimensions`: 512,
    `vector.similarity_function`: 'cosine'
  }
};

-- 辅助关键词检索：中文使用 cjk 分析器。
CREATE FULLTEXT INDEX knowledge_chunk_fulltext IF NOT EXISTS
FOR (n:KnowledgeChunk) ON EACH [n.heading, n.text]
OPTIONS {
  indexConfig: {
    `fulltext.analyzer`: 'cjk'
  }
};
