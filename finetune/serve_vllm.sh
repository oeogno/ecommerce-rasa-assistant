#!/usr/bin/env bash
set -euo pipefail

: "${MODEL_DIR:?Set MODEL_DIR to a real merged Qwen3 weight directory}"
: "${VLLM_API_KEY:?Set VLLM_API_KEY to a non-default secret}"

exec python -m vllm.entrypoints.openai.api_server \
  --model "${MODEL_DIR}" \
  --served-model-name "${SERVED_MODEL_NAME:-ecommerce-rasa-qwen3-8b}" \
  --host 127.0.0.1 \
  --port "${VLLM_PORT:-8010}" \
  --api-key "${VLLM_API_KEY}" \
  --max-model-len "${MAX_MODEL_LEN:-4096}" \
  --gpu-memory-utilization "${GPU_MEMORY_UTILIZATION:-0.85}"
