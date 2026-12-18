# 部署与运行

## 本地开发

环境要求：Windows、Python 3.12、Docker Desktop、Rasa Pro 授权、DeepSeek 或其他 OpenAI 兼容 API。

1. 复制 `.env.example` 为 `.env`，填写授权、数据库密码、内部令牌及 LLM 配置。
2. 执行 `scripts\setup_windows.ps1` 创建两个独立虚拟环境。
3. 启动数据库：`. scripts\use-env.ps1; docker compose up -d mysql neo4j`。
4. 初始化：`.venv-services\Scripts\python.exe scripts\init_mysql.py` 和 `scripts\init_neo4j.py`。
5. 训练：`.venv-rasa\Scripts\rasa.exe train --force`（在 `assistant` 目录执行）。
6. 依次启动 AI Service、Rasa、Web BFF，打开 `http://127.0.0.1:8080`。

具体命令以根目录 `README.md` 为准。`scripts\rasa.ps1 run --enable-api` 会自动补 `-i 127.0.0.1`；显式传入其他监听地址前必须先配置访问控制。

## 配置开关

- `GRAPH_LLM_CYPHER_ENABLED=true`：启用 LLM 标签路由与 Text-to-Cypher；失败自动回退。
- `LLM_API_HEALTH_CHECK=true`：生产环境启用 Rasa LLM 健康检查。
- `INTERNAL_API_TOKEN`：Rasa 调用 AI Service 的内部凭证，不得提交真实值。
- `BFF_REQUEST_TIMEOUT`：BFF 调用 Rasa 的超时时间。
- `LLM_MODEL`：默认 `deepseek-flash`（DeepSeek-V4.1-Flash）；旧名 `deepseek-chat`、`deepseek-v4-flash` 仅作兼容别名。
- `LLM_THINKING`：可选 `enabled` / `disabled`，控制 DeepSeek 思考模式；不填则用 API 默认（思考开启，`temperature` 不生效）。

## 生产前必须完成

- 更换所有开发密码、默认令牌和 API Key，使用密钥管理服务。
- 接入用户登录和订单归属授权；不能只凭订单号读取个人信息。
- 使用 HTTPS、反向代理、请求限流、审计日志和数据库最小权限账号。
- Rasa Tracker Store 迁移到 Redis 等适合多实例的存储。
- 对退货、改址等写操作增加确认、风控、幂等键和人工异常处理。
- 不直接对公网开放 MySQL、Neo4j、Rasa 或 AI Service。

## Qwen/vLLM

`finetune/` 仅提供数据校验、LoRA 训练和 vLLM 启动模板。本仓库未附带训练后的权重，也未声称完成 GPU 训练。只有实际产出并验证合并权重后，才能切换 Rasa 命令生成模型。
