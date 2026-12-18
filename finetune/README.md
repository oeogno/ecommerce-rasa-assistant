# Qwen3-8B 命令生成微调模板

**当前状态：仅提供模板，尚未训练、合并或部署任何权重。** `examples.jsonl` 是格式示例，不是从 Rasa 收集的真实训练集，也不能用于宣称模型效果。

## 1. 数据要求

输入 JSONL 支持两种形式：

```json
{"instruction":"查询订单 1234567890 的状态","input":"","output":"start flow(\"query_order\")"}
```

或包含 `messages` 的聊天格式。`output`/助手消息必须包含至少一个 Rasa 命令。真实数据应来自人工审核后的 Rasa 成功轨迹、E2E 回归和失败案例修复，覆盖启动/中断/恢复、槽位填充、更正、澄清和未知输入。

校验、去重并划分数据集：

```powershell
python finetune\prepare_dataset.py --input real_rasa_data.jsonl --output-dir finetune\data
```

脚本不会自动生成或虚构训练样本。建议按文档目标准备约一万条以上且去重的真实/人工审核样本，并单独保留测试集。

## 2. LoRA 训练

建议在 Linux + CUDA 环境执行，安装 `finetune/requirements.txt`。8B 模型采用 4bit LoRA 时仍需要足够显存保存权重、梯度和激活；出现 OOM 时应减小 batch 或序列长度，不要跳过评估。

```bash
python finetune/train_lora.py \
  --train-file finetune/data/train.jsonl \
  --output-dir finetune/outputs/qwen3-8b-rasa-lora \
  --merged-dir finetune/outputs/qwen3-8b-rasa-merged
```

默认参数：Qwen3-8B、4bit、LoRA rank 16、alpha 32、3 epochs、batch 2、梯度累积 8、学习率 1e-4。训练后必须用独立测试集和真实 Rasa E2E 比较 DeepSeek 基线，不能只检查 loss。

## 3. vLLM 部署

Linux GPU 主机上：

```bash
export MODEL_DIR=/absolute/path/to/qwen3-8b-rasa-merged
export VLLM_API_KEY='replace-with-a-secret'
bash finetune/serve_vllm.sh
```

默认只监听 `127.0.0.1:8010`。确认合并权重存在且通过推理验证后，再把 Rasa `model_groups` 的 `api_base` 指向该服务，并重新训练和执行全部 E2E。不得把未训练模板目录配置成模型权重路径。
