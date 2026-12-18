# 项目架构

## 服务组成

- Web BFF（`8080`）：聊天页面、Rasa REST 请求转发、服务健康聚合。
- Rasa Pro CALM（`5005`）：任务流选择、槽位收集、会话修复、上下文响应重述。
- AI Service（`8001`）：GraphRAG、DeepSeek 回答生成和安全闲聊；只接受内部令牌。
- MySQL：订单、商品、物流、售后及状态历史。
- Neo4j：业务关系、政策层级、知识片段、向量与全文索引。

## Rasa 业务流

| 流程 | 动作 |
| --- | --- |
| 订单/物流查询 | 读取 MySQL 订单、运单和轨迹 |
| 发票/平台政策 | AI Service + GraphRAG |
| 商品搜索、比较、推荐、保修 | AI Service + GraphRAG |
| 申请退货 | 校验订单状态，幂等创建售后工单 |
| 修改地址 | 校验手机号与未发货状态，事务更新订单和状态历史 |
| 默认知识搜索 `pattern_search` | 回退到 GraphRAG，而不是固定“无知识库” |
| 闲聊 `pattern_chitchat` | 内部 `/chat` 安全闲聊接口 |

`utter_ask_continue_conversation` 及 Rasa 默认可重述模板使用 `type: rephrase` 的 NLG 端点。事实型自定义动作不让 LLM 重写金额、订单号、运单号等字段。

## GraphRAG 链路

1. LLM 抽取实体及标签，同时合并规则识别出的订单号、商品别名和品类。
2. 入口节点混合检索：精确属性匹配、BGE 向量、Lucene 全文及 `MENTIONS` 图扩展。
3. LLM 根据固定 Schema 和候选入口节点生成只读 Cypher。
4. 本地校验仅允许单条只读查询，并限制为最多 25 行；禁止写操作、多语句、注释和过程调用。
5. Neo4j 使用 `EXPLAIN` 做语法/Schema 验证，再在只读事务中执行。
6. 失败时把错误回传给 LLM，最多校正一次；仍失败则回退到确定性混合检索。
7. 查询结果与知识片段一起进入回答提示词，引用编号只对应真实返回片段。

关闭 `GRAPH_LLM_CYPHER_ENABLED` 或未配置 LLM 时，系统使用确定性 GraphRAG，不影响基础查询能力。

## 安全边界

- 开发启动脚本把 Rasa 绑定到 `127.0.0.1`，避免无认证 API 暴露到局域网。
- AI Service 的 `/retrieve`、`/answer`、`/chat` 都需要内部令牌。
- Cypher 静态校验、`EXPLAIN` 和只读事务是三道独立限制。
- 地址修改要求完整手机号和可修改订单状态；退货工单在订单行锁内检查重复申请。
- 当前仍是演示系统：生产环境还需要统一用户认证、订单归属授权、HTTPS、密钥管理及审计。
