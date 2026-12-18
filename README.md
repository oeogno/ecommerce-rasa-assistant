# 电商智能客服系统

Rasa Pro CALM + GraphRAG/Neo4j + DeepSeek + MySQL 的电商智能客服项目，包含浏览器聊天页、业务任务流、知识问答、真实 E2E 和本地部署文档。

> 当前状态：核心功能完善版。订单/物流、退货工单、改址核验、商品与政策问答、安全闲聊、上下文重述、LLM Text-to-Cypher 及确定性回退均已接入。Qwen3-8B LoRA/vLLM 仅提供模板，未附训练权重，也未声称完成 GPU 训练。

## 功能

- 订单状态、订单详情、物流单号与最新轨迹查询。
- 多轮收集订单号、退货原因、手机号和新地址。
- 创建退货工单：检查订单状态，已有处理中工单时避免重复创建。
- 修改未发货订单地址：校验预留手机号，事务写入订单和状态历史。
- 发票、退换货、配送、会员、商品使用及保修知识问答。
- 商品搜索、比较、推荐、参数和保修咨询。
- 默认知识搜索回退到 GraphRAG；闲聊使用独立安全提示词。
- Rasa Contextual Response Rephraser 中文上下文重述。
- FastAPI BFF、内部令牌鉴权、健康检查和统一错误映射。
- 浏览器聊天页侧边栏历史对话：新建对话自动归档，可一键切换或删除，本地持久化。

## 技术栈

- Rasa Pro 3.21.x（CALM、Flows、NLG Rephraser）
- DeepSeek OpenAI 兼容 API（默认 `deepseek-flash`，即 DeepSeek-V4.1-Flash；可选 `deepseek-v4-pro`）
- Neo4j 5.26 + BGE-small-zh-v1.5
- MySQL 8 + SQLite Tracker Store
- FastAPI + 原生 HTML/CSS/JS

## GraphRAG

系统默认启用以下链路：

1. LLM 抽取实体标签，并合并规则识别出的订单号、商品别名和品类；
2. 精确属性、BGE 向量、全文索引和图扩展共同检索候选入口节点；
3. LLM 按固定 Schema 生成只读 Cypher；
4. 静态安全检查、Neo4j `EXPLAIN`、只读事务三重验证；
5. 查询失败自动校正一次，仍失败则回退到确定性混合检索；
6. 图查询结果与知识片段一起交给 DeepSeek，引用只对应真实片段。

设置 `GRAPH_LLM_CYPHER_ENABLED=false` 可关闭生成式 Cypher，只使用确定性检索。详见 `docs/architecture.md`。

## 快速启动

环境要求：Windows、Python 3.12、Docker Desktop、Rasa Pro License 和 OpenAI 兼容 LLM API。

### 1. 配置环境

```powershell
Copy-Item .env.example .env
# 编辑 .env，填写 RASA_LICENSE、LLM_API_KEY、数据库密码和内部令牌
scripts\setup_windows.ps1
```

脚本会分别创建 `.venv-rasa` 和 `.venv-services`，避免依赖冲突。

### 2. 启动并初始化数据库

```powershell
. scripts\use-env.ps1
docker compose up -d mysql neo4j
.\.venv-services\Scripts\python.exe scripts\check_services.py
.\.venv-services\Scripts\python.exe scripts\init_mysql.py
.\.venv-services\Scripts\python.exe scripts\init_neo4j.py
```

`init_mysql.py` 幂等建表并写入演示数据。`init_neo4j.py` 构建业务图、政策层级、知识片段、BGE 向量及全文索引。需要清空重建时才使用 `--reset`，不要对真实数据库执行。

### 3. 训练 Rasa

```powershell
Set-Location assistant
..\scripts\rasa.ps1 train --force
Set-Location ..
```

### 4. 启动三个服务

```powershell
# 终端 1：AI Service，127.0.0.1:8001
scripts\run_ai_service.ps1

# 终端 2：Rasa，默认仅监听 127.0.0.1:5005
Set-Location assistant
..\scripts\rasa.ps1 run --enable-api

# 终端 3：Web BFF，127.0.0.1:8080
Set-Location ..
scripts\run_web_bff.ps1
```

打开 <http://127.0.0.1:8080>。

完整链路：

```text
浏览器 → Web BFF → Rasa CALM → 自定义 Action → MySQL
                              └→ AI Service → Neo4j + BGE + DeepSeek
```

## 主要流程

| 场景 | 实现 |
| --- | --- |
| 订单/物流 | `query_order`、`query_logistics` + MySQL |
| 退货政策/平台知识 | `return_policy`、`query_knowledge` + GraphRAG |
| 发票 | `query_invoice` + GraphRAG |
| 商品推荐/参数/保修 | `product_advice` + GraphRAG |
| 申请退货 | `create_return_request` + 事务写售后工单 |
| 修改地址 | `change_shipping_address` + 手机号和状态核验 |
| 默认知识搜索 | 自定义 `pattern_search` |
| 日常闲聊 | 自定义 `pattern_chitchat` + AI Service `/chat` |

常用演示订单：`1234567890`（已发货）、`1234567892`（备货中）、`1234567893`（待付款）。其他演示数据见 `db/mysql/`。

## AI Service 接口

- `GET /health`：Neo4j 和 LLM 配置健康状态。
- `POST /retrieve`：实体、候选节点、图查询结果、知识片段和上下文。
- `POST /answer`：GraphRAG + DeepSeek 回答，失败时降级为知识摘录。
- `POST /chat`：安全日常闲聊，LLM 失败时返回固定友好回复。

除 `/health` 外均需要 `X-Internal-Token`。浏览器只接触 BFF，不会拿到内部令牌。

## 测试

```powershell
# 服务单元、契约及 Cypher 安全测试
.\.venv-services\Scripts\python.exe -m pytest -q

# Rasa 动作与数据库事务测试
.\.venv-rasa\Scripts\python.exe assistant\tests\test_after_sales.py -v

# 真实 HTTP E2E，不写数据库
.\.venv-services\Scripts\python.exe scripts\e2e_chat.py

# 追加演示库写操作测试
.\.venv-services\Scripts\python.exe scripts\e2e_chat.py --include-writes
```

E2E 要求先启动全部服务，覆盖订单、物流、多轮、政策、发票、保修、推荐和闲聊。详见 `docs/testing.md`。

## 目录

```text
assistant/   Rasa flows、domain、actions、动作测试
services/    AI Service、GraphRAG、Web BFF、聊天前端
db/          MySQL / Neo4j 初始化脚本
knowledge/   Markdown 政策知识与商品别名
scripts/     初始化、检查、检索和真实 E2E
tests/       服务单元、接口契约、GraphRAG 安全测试
docs/        架构、部署、测试文档
finetune/    数据校验、Qwen3 LoRA、vLLM 模板（未训练）
data/        运行时 SQLite Tracker Store（忽略提交）
```

## 安全与微调说明

开发启动脚本默认把 Rasa 绑定到 `127.0.0.1`。当前仍是演示项目，生产上线前必须补统一登录、订单归属授权、HTTPS、限流、审计和密钥管理。

`finetune/README.md` 说明如何校验真实 Rasa JSONL、训练 Qwen3-8B LoRA 并用 vLLM 启动。`examples.jsonl` 只是未审核格式示例，不是训练集；仓库不包含虚构的训练结果或权重。
