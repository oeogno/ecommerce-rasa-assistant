# 电商智能客服系统

Rasa Pro + CALM + GraphRAG/Neo4j + DeepSeek 的电商智能客服作品集项目。

> 当前状态：M4 完成。FastAPI AI Service 已提供 GraphRAG 检索/回答接口，CALM 通过 `action_search_knowledge` 接入知识库问答；Web BFF 提供浏览器聊天页并代理 Rasa REST。MySQL、Neo4j、BGE、DeepSeek、Rasa 和 Web BFF 聊天 API 链路均已验证。

## 技术栈

- Rasa Pro 3.21.x（CALM）
- DeepSeek OpenAI 兼容 API
- Neo4j 5.26 + BGE-small-zh-v1.5
- MySQL 8 + SQLite Tracker Store
- FastAPI + 原生 HTML/CSS/JS

## 本地启动（M0 环境）

```powershell
Copy-Item .env.example .env
# 编辑 .env，填入 LLM_API_KEY 和 RASA_LICENSE

docker compose up -d mysql neo4j
docker compose ps

uv venv .venv-rasa --python 3.12
uv pip install --python .venv-rasa\Scripts\python.exe -r requirements-rasa.txt

uv venv .venv-services --python 3.12
uv pip install --python .venv-services\Scripts\python.exe -r requirements-services.txt
```

### 初始化业务库（M1）

```powershell
# 创建表并写入种子数据（可重复执行，已存在的记录会跳过）
.\.venv-services\Scripts\python.exe scripts\init_mysql.py

# 开发环境需要重建表时使用
.\.venv-services\Scripts\python.exe scripts\init_mysql.py --reset
```

`docker-compose.yml` 已将 `db/mysql/` 挂载到 MySQL 的 `/docker-entrypoint-initdb.d`；首次创建数据卷时会自动执行。若数据卷已存在，请使用上面的脚本。

业务表：`customers`、`products`、`orders`、`order_items`、`shipments`、`shipment_events`、`after_sales_tickets`、`order_status_history`。

### 构建 GraphRAG 知识图谱（M2）

M2 把 MySQL 业务数据和 Markdown 政策文档统一投影到 Neo4j，并使用 BGE 向量索引 + 图关系扩展做 GraphRAG 检索。

图模型：

- 业务实体：`Customer`、`Product`、`Category`、`Order`、`Shipment`、`Carrier`、`ShipmentEvent`、`AfterSalesTicket`、`OrderStatusHistory`
- 知识实体：`Policy`、`KnowledgeDocument`、`KnowledgeChunk`
- 主要关系：`PLACED`、`CONTAINS`、`IN_CATEGORY`、`HAS_SHIPMENT`、`HANDLED_BY`、`HAS_EVENT`、`HAS_TICKET`、`HAS_DOCUMENT`、`HAS_CHUNK`、`APPLIES_TO`、`MENTIONS`
- `KnowledgeChunk.embedding` 存储 `BAAI/bge-small-zh-v1.5` 的 512 维归一化向量，并建立 `knowledge_chunk_embedding` 向量索引和中文全文索引

```powershell
# 创建约束/索引，导入 MySQL 业务图 + knowledge/*.md 政策知识 + BGE 向量
.\.venv-services\Scripts\python.exe scripts\init_neo4j.py

# 开发环境需要清空 Neo4j 后重建时使用
.\.venv-services\Scripts\python.exe scripts\init_neo4j.py --reset
```

> 首次运行会从 HuggingFace 下载 `BAAI/bge-small-zh-v1.5`；模型已缓存后，重复构建不会再次下载。

政策知识库位于 `knowledge/`，当前包含退换货、配送物流、支付发票、售后服务、会员权益、商品指南和常见问题 7 篇文档。`knowledge/aliases.json` 维护“耳机 → AirPods Pro 2”等商品别名，用于查询实体识别和图谱链接。

检索验证：

```powershell
.\.venv-services\Scripts\python.exe scripts\search_graph.py "七天无理由退货需要什么条件"
.\.venv-services\Scripts\python.exe scripts\search_graph.py "订单 1234567890 的耳机保修吗" --top-k 5
.\.venv-services\Scripts\python.exe scripts\search_graph.py "发票怎么开" --json
```

GraphRAG 检索流程：

1. 用 BGE 编码问题，在 `knowledge_chunk_embedding` 中做向量召回；
2. 用 Neo4j 中文全文索引补充关键词召回；
3. 识别订单号、商品和品类实体，沿 `MENTIONS` 关系扩展相关片段；
4. 从业务图读取订单、商品、物流、售后事实；
5. 按向量相似度、字面覆盖率和实体命中率融合排序，输出可直接交给 LLM 的上下文。

单元测试：

```powershell
.\.venv-services\Scripts\python.exe -m pytest tests -q
```

> M2 通过 CLI 和 `services/graphrag/retriever.py` 验证检索；M3 通过 FastAPI AI Service 与 CALM 自定义 action 接入。

### FastAPI AI Service 与 CALM 接入（M3）

`services/ai_service/` 将 GraphRAG 检索封装为内部 HTTP 服务，避免 Rasa 进程重复加载 Neo4j 驱动和 BGE 模型。

接口：

- `GET /health`：检查服务、Neo4j 和 LLM 配置状态；
- `POST /retrieve`：返回知识片段、实体、图数据库事实和 LLM 上下文；
- `POST /answer`：先检索，再调用 DeepSeek 生成带引用的回答；LLM 不可用时自动降级为知识库原文摘录。

除 `/health` 外，接口需要 `X-Internal-Token` 请求头，默认取 `.env` 的 `INTERNAL_API_TOKEN`。

启动 AI Service：

```powershell
scripts\run_ai_service.ps1
```

另开终端验证：

```powershell
$headers = @{ 'X-Internal-Token' = $env:INTERNAL_API_TOKEN }
$body = @{ query = '七天无理由退货需要什么条件'; top_k = 3 } | ConvertTo-Json -Compress
Invoke-RestMethod -Uri http://127.0.0.1:8001/answer `
  -Method Post -ContentType 'application/json; charset=utf-8' `
  -Headers $headers -Body $body
```

CALM 侧新增：

- `assistant/actions/knowledge.py` 中的 `ActionSearchKnowledge`，读取用户最新消息并调用 `/answer`；
- `query_knowledge` 流程处理支付、发票、配送、售后、会员权益、商品使用等通用知识问题；
- `return_policy` 流程改为走 GraphRAG，避免静态回复与政策文档不一致；
- `assistant/domain/knowledge.yml` 注册 `action_search_knowledge`。

启动 Rasa（需先启动 AI Service）：

```powershell
Set-Location assistant
..\scripts\rasa.ps1 run --enable-api
```

AI Service 地址和知识片段数量由 `.env` 配置：

```dotenv
AI_SERVICE_URL=http://127.0.0.1:8001
KNOWLEDGE_TOP_K=5
```

完整测试：

```powershell
.\.venv-services\Scripts\python.exe -m pytest tests -v
```

> `tests/test_ai_service.py` 使用注入的假 retriever/LLM 验证鉴权、检索、LLM 回答和降级路径，不依赖外部服务。

### Web BFF 与前端聊天页（M4）

`services/web_bff/` 是浏览器与 Rasa 之间的 BFF（Backend for Frontend），同时托管原生 HTML/CSS/JS 聊天页面：

- `GET /`：聊天页面；
- `GET /api/health`：检查 Rasa 和 AI Service 状态；
- `POST /api/chat`：接收 `session_id` 与 `message`，调用 Rasa REST 并归一化回复。

完整链路：

```text
浏览器 → Web BFF → Rasa REST → CALM flow / custom action → AI Service → Neo4j + BGE + DeepSeek
```

浏览器只访问 BFF，不直接接触 AI Service 的 `X-Internal-Token`；BFF 也不把内部 token 返回给前端。

启动顺序（三个终端）：

```powershell
# 终端 1：先启动 AI Service
scripts\run_ai_service.ps1

# 终端 2：启动 Rasa API
Set-Location assistant
..\scripts\rasa.ps1 run --enable-api

# 终端 3：项目根目录启动 Web BFF
scripts\run_web_bff.ps1
```

打开 <http://127.0.0.1:8080> 即可聊天。页面支持订单/物流/政策快捷提问、输入中状态、服务健康提示、移动端布局和“新对话”（浏览器会生成新的会话 ID 并保存在 `localStorage`）。已通过 HTTP 冒烟测试验证页面与聊天 API；实际视觉效果和交互建议在浏览器中打开确认。

验证 BFF：

```powershell
# 健康检查
Invoke-RestMethod -Uri http://127.0.0.1:8080/api/health

# 直接调用聊天接口
$body = @{
  session_id = 'demo-session-0001'
  message    = '七天无理由退货需要什么条件？'
} | ConvertTo-Json -Compress

Invoke-RestMethod -Uri http://127.0.0.1:8080/api/chat `
  -Method Post -ContentType 'application/json; charset=utf-8' -Body $body
```

BFF 配置（`.env`）：

```dotenv
WEB_HOST=127.0.0.1
WEB_PORT=8080
RASA_URL=http://localhost:5005
AI_SERVICE_URL=http://127.0.0.1:8001
INTERNAL_API_TOKEN=dev_internal_token_change_me
BFF_REQUEST_TIMEOUT=60
BFF_CONNECT_TIMEOUT=5
```

> `tests/test_web_bff.py` 使用注入的假 Rasa/AI Service 客户端验证健康检查、消息代理、按钮归一化、参数校验和超时/网关错误映射；`tests/test_web_bff_clients.py` 使用 `httpx.MockTransport` 验证真实客户端的请求格式、错误映射和 token 传递。两组测试均不依赖外部服务。前端静态资源位于 `services/web_bff/static/`。

### 示例订单

| 订单号 | 订单状态 | 物流 |
| --- | --- | --- |
| `1234567890` | 已发货 | 顺丰速运，运输中，当前位置杭州转运中心 |
| `1234567891` | 已签收 | 圆通速递，已签收 |
| `1234567892` | 备货中 | 暂无物流 |
| `1234567893` | 待付款 | 暂无物流 |
| `1234567894` | 已取消 | 暂无物流 |
| `1234567895` | 退款处理中 | 顺丰速运，已签收 |
| `1234567896` | 已完成 | 中通快递，已签收 |
| `1234567897` | 已发货 | 京东物流，运输中 |

### 训练与试跑（M1/M3/M4）

```powershell
Set-Location assistant
..\scripts\rasa.ps1 train --force
..\scripts\rasa.ps1 run --enable-api
```

启动后可在另一个终端验证：

```powershell
$body = @{ sender = 'u1'; message = '我的订单 1234567890 到哪里了？' } | ConvertTo-Json -Compress
Invoke-RestMethod -Uri http://localhost:5005/webhooks/rest/webhook `
  -Method Post -ContentType 'application/json; charset=utf-8' -Body $body
```

自定义 action 位于 `assistant/actions/actions.py`（订单/物流）和 `assistant/actions/knowledge.py`（GraphRAG 知识问答）。订单/物流通过 `assistant/actions/db.py` 读取 MySQL；知识问答通过 AI Service 读取 Neo4j + BGE + DeepSeek。会话状态保存在 `data/rasa_tracker.db`（SQLite Tracker Store）。

`scripts/rasa.ps1` 会自动把 `.env` 中的 `LLM_API_KEY` 映射为 `OPENAI_API_KEY`，把 `LLM_API_BASE` 映射为 `OPENAI_API_BASE`，无需在配置文件中写密钥。

## License

Rasa Pro 需要 Developer Edition License：

1. 打开 https://rasa.com/rasa-pro-developer-edition-license-key-request/
2. 填写邮箱并同意 Developer Terms
3. 查收邮件中的 License Key
4. 写入本地 `.env` 的 `RASA_LICENSE=...`，不要提交到 Git

也可以安装后运行 `rasa --version`，按 CLI 提示输入邮箱申请。

## 目录

```text
assistant/   Rasa 项目（flows、domain、actions）
services/    FastAPI AI Service + GraphRAG 检索 + Web BFF + 前端聊天页
db/          MySQL / Neo4j 初始化脚本
knowledge/   GraphRAG 政策知识库（Markdown + 商品别名）
data/        合成业务数据、运行时 SQLite Tracker Store
scripts/     初始化与冒烟测试
tests/       单元/集成/E2E
docs/        设计与部署文档
finetune/    Qwen3-8B LoRA + vLLM（可选）
```
