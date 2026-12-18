# 测试与回归

所有命令均在项目根目录执行。

## 单元与契约测试

```powershell
.\.venv-services\Scripts\python.exe -m pytest -q
.\.venv-rasa\Scripts\python.exe assistant\tests\test_after_sales.py -v
```

覆盖：知识加载、长文本切分、别名与订单号识别、混合检索、只读 Cypher 安全校验与自动校正、AI 接口鉴权/降级、BFF 参数与错误映射、退货工单幂等、地址修改事务和手机号核验。

## Rasa 配置检查

```powershell
Set-Location assistant
..\.venv-rasa\Scripts\rasa.exe train --dry-run --force
Set-Location ..
```

返回码 `8` 在强制训练场景表示检测到需要重新训练；仍须检查日志中是否存在配置错误。

## 真实 HTTP E2E

先启动 MySQL、Neo4j、AI Service、Rasa 和 Web BFF：

```powershell
.\.venv-services\Scripts\python.exe scripts\e2e_chat.py
```

默认覆盖订单、物流、多轮补全、退货政策、发票、商品保修、商品推荐和闲聊，不执行写操作。

```powershell
.\.venv-services\Scripts\python.exe scripts\e2e_chat.py --include-writes
```

写测试使用演示订单 `1234567892` 创建/复用退货工单，并用错误手机号验证改址拒绝。不要在真实业务库上运行写测试。

E2E 通过标准是业务内容与路由均正确，而不仅是 HTTP 200。默认英文“无知识库”回复会被判定为失败。
