r"""Check the configured OpenAI-compatible LLM endpoint.

Usage:
    .\.venv-services\Scripts\python.exe scripts\check_llm.py

The API key is never printed.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

base_url = os.getenv("LLM_API_BASE", "").rstrip("/")
model = os.getenv("LLM_MODEL", "")
api_key = os.getenv("LLM_API_KEY", "")

if not api_key:
    print("LLM_API_KEY 未填写。请编辑 .env，把 DeepSeek Key 填到 LLM_API_KEY= 后面。")
    sys.exit(1)

if not base_url or not model:
    print("LLM_API_BASE 或 LLM_MODEL 未填写。")
    sys.exit(1)

url = f"{base_url}/chat/completions"
payload = {
    "model": model,
    "messages": [
        {"role": "system", "content": "You are a connectivity test. Reply with exactly: OK"},
        {"role": "user", "content": "ping"},
    ],
    "temperature": 0,
    "max_tokens": 32,
    # DeepSeek V4.1 Flash 默认开启思考模式，思考 token 也占用 max_tokens，
    # 连通性检查关闭思考模式以拿到可见回复。
    "thinking": {"type": "disabled"},
}

print(f"POST {url} (model={model})", flush=True)
try:
    with httpx.Client(timeout=httpx.Timeout(30.0, connect=10.0)) as client:
        response = client.post(
            url,
            headers={"Authorization": f"Bearer {api_key}"},
            json=payload,
        )
    print(f"HTTP status: {response.status_code}", flush=True)
    response.raise_for_status()
    data = response.json()
    content = data["choices"][0]["message"]["content"]
    print(f"OK | model={data.get('model')} | reply={content!r}", flush=True)
    print(f"usage={data.get('usage')}", flush=True)
except httpx.HTTPStatusError as exc:
    print(f"HTTP {exc.response.status_code}: {exc.response.text[:500]}", flush=True)
    sys.exit(1)
except Exception as exc:  # noqa: BLE001
    print(f"ERROR {type(exc).__name__}: {exc}", flush=True)
    sys.exit(1)
