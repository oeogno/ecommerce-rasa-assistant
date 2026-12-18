"""CALM custom action that asks the GraphRAG AI Service for a grounded answer."""

from __future__ import annotations

import logging
import os
from typing import Any

import httpx
from rasa_sdk import Action, Tracker
from rasa_sdk.executor import CollectingDispatcher

from .chat import is_casual_smalltalk, request_chitchat

logger = logging.getLogger(__name__)


class ActionSearchKnowledge(Action):
    """Send the latest user question to the FastAPI AI Service."""

    def name(self) -> str:
        return "action_search_knowledge"

    def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: dict[str, Any],
    ) -> list:
        query = str((tracker.latest_message or {}).get("text") or "").strip()
        if not query:
            dispatcher.utter_message(text="请告诉我你想咨询的政策或订单问题。")
            return []

        if is_casual_smalltalk(query):
            dispatcher.utter_message(text=request_chitchat(query))
            return []

        service_url = os.getenv("AI_SERVICE_URL", "http://127.0.0.1:8001").rstrip("/")
        token = os.getenv("INTERNAL_API_TOKEN", "")
        try:
            top_k = int(os.getenv("KNOWLEDGE_TOP_K", "5"))
        except ValueError:
            top_k = 5
        headers = {"X-Internal-Token": token} if token else {}
        payload = {"query": query, "top_k": max(1, min(top_k, 10))}

        try:
            with httpx.Client(timeout=httpx.Timeout(45.0, connect=5.0)) as client:
                response = client.post(
                    f"{service_url}/answer", json=payload, headers=headers
                )
            response.raise_for_status()
            data = response.json()
        except httpx.HTTPStatusError as exc:
            logger.error(
                "AI Service returned HTTP %s: %s",
                exc.response.status_code,
                exc.response.text[:500],
            )
            dispatcher.utter_message(
                text="知识库服务暂时不可用，请稍后再试，或联系人工客服。"
            )
            return []
        except Exception:  # noqa: BLE001
            logger.exception("Failed to call AI Service at %s", service_url)
            dispatcher.utter_message(
                text="知识库服务暂时不可用，请稍后再试，或联系人工客服。"
            )
            return []

        answer = str(data.get("answer") or "").strip()
        if not answer:
            dispatcher.utter_message(
                text="抱歉，我暂时没有找到相关答案，请换一种说法或联系人工客服。"
            )
            return []

        sources: list[str] = []
        for citation in data.get("citations") or []:
            label = " / ".join(
                str(part)
                for part in (citation.get("title"), citation.get("heading"))
                if part
            )
            if label and label not in sources:
                sources.append(label)
        if sources:
            answer = f"{answer}\n\n参考：{'；'.join(sources[:3])}"

        dispatcher.utter_message(text=answer)
        return []
