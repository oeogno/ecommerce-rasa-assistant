"""Small OpenAI-compatible chat client used for grounded answers.

The client deliberately uses a plain HTTP request instead of adding another
LLM framework dependency.  It is compatible with DeepSeek and any other
OpenAI-compatible `/chat/completions` endpoint.
"""

from __future__ import annotations

import logging
from typing import Any

import httpx

from .settings import LLMSettings

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """你是电商平台的智能客服知识助手。

请严格依据用户问题后附的【检索上下文】回答：
1. 先给结论，再给必要的条件、步骤或时效。
2. 如果上下文包含订单、商品、物流或售后图数据库事实，直接使用这些事实。
3. 引用政策知识时使用 [1]、[2] 这样的片段编号。
4. 不要编造上下文没有的信息；信息不足时明确说明，并建议用户联系人工客服。
5. 使用简体中文，表达简洁，最多 5 条要点。
"""


CHITCHAT_SYSTEM_PROMPT = """你是电商平台的友好客服助手，正在进行业务之外的日常闲聊。

规则：
1. 使用简体中文，温和自然地回应，每次不超过 3 句话。
2. 可以回应问候、情绪和日常话题，并适度引导回订单、物流、商品或售后服务。
3. 不编造平台政策、订单状态、商品参数或个人信息。
4. 对违法违规、危险、色情、歧视、侮辱或敏感政治内容不予展开，改用简短安全回应。
5. 用户需要专业医疗、法律或金融意见时，只给一般性提醒并建议咨询专业人士。
"""


class LLMError(RuntimeError):
    """Raised when the configured LLM cannot produce a usable answer."""


class OpenAICompatibleLLM:
    """Thin wrapper around an OpenAI-compatible chat completion API."""

    def __init__(self, settings: LLMSettings, client: httpx.Client | None = None) -> None:
        self.settings = settings
        self._client = client

    @property
    def configured(self) -> bool:
        return self.settings.configured

    def _get_client(self) -> httpx.Client:
        if self._client is None:
            timeout = max(self.settings.timeout, 1.0)
            self._client = httpx.Client(
                timeout=httpx.Timeout(timeout, connect=min(10.0, timeout))
            )
        return self._client

    def complete(
        self,
        user_prompt: str,
        system_prompt: str = SYSTEM_PROMPT,
        max_tokens: int = 600,
    ) -> str:
        if not self.configured:
            raise LLMError("LLM is not configured")

        payload: dict[str, Any] = {
            "model": self.settings.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": self.settings.temperature,
            "max_tokens": max_tokens,
        }
        if self.settings.thinking in {"enabled", "disabled"}:
            payload["thinking"] = {"type": self.settings.thinking}
        try:
            response = self._get_client().post(
                f"{self.settings.api_base}/chat/completions",
                headers={"Authorization": f"Bearer {self.settings.api_key}"},
                json=payload,
            )
            response.raise_for_status()
            content = response.json()["choices"][0]["message"]["content"]
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as exc:
            raise LLMError(f"LLM request failed: {type(exc).__name__}") from exc

        if not isinstance(content, str) or not content.strip():
            raise LLMError("LLM returned an empty answer")
        return content.strip()

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None


def build_user_prompt(query: str, context: str) -> str:
    return f"用户问题：{query}\n\n【检索上下文】\n{context}\n\n请基于检索上下文回答用户问题。"
