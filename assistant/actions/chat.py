"""Safety-constrained chitchat through the internal AI Service."""

from __future__ import annotations

import logging
import os
import re
from typing import Any

import httpx
from rasa_sdk import Action, Tracker
from rasa_sdk.executor import CollectingDispatcher

logger = logging.getLogger(__name__)

_SMALLTALK_RE = re.compile(r"你好|您好|哈喽|嗨|早上好|晚上好|心情|随便聊聊|聊一聊|周末|天气|笑话|你是谁|谢谢|再见")
_BUSINESS_RE = re.compile(r"订单|物流|发票|退货|退款|商品|耳机|手机|保修|会员|支付|配送|运费|工单|地址|价格|多少钱|购买")


def is_casual_smalltalk(message: str) -> bool:
    """Conservative fallback when CALM sends smalltalk to pattern_search."""
    return bool(_SMALLTALK_RE.search(message)) and not bool(_BUSINESS_RE.search(message))


def request_chitchat(message: str) -> str:
    service_url = os.getenv("AI_SERVICE_URL", "http://127.0.0.1:8001").rstrip("/")
    token = os.getenv("INTERNAL_API_TOKEN", "")
    headers = {"X-Internal-Token": token} if token else {}
    try:
        with httpx.Client(timeout=httpx.Timeout(45.0, connect=5.0)) as client:
            response = client.post(
                f"{service_url}/chat", json={"message": message}, headers=headers
            )
        response.raise_for_status()
        answer = str(response.json().get("answer") or "").strip()
    except Exception:  # noqa: BLE001
        logger.exception("Failed to call AI Service chitchat endpoint")
        answer = ""
    return answer or "我在呢。你可以随便聊聊，也可以让我帮你查订单、物流或商品政策。"


class ActionSafeChitChat(Action):
    def name(self) -> str:
        return "action_safe_chit_chat"

    def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: dict[str, Any],
    ) -> list:
        message = str((tracker.latest_message or {}).get("text") or "").strip()
        if not message:
            dispatcher.utter_message(text="我在呢，有什么想聊的？")
            return []

        answer = request_chitchat(message)
        dispatcher.utter_message(text=answer)
        return []
