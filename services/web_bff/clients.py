"""HTTP clients used by the Web BFF to reach internal services."""

from __future__ import annotations

from typing import Any

import httpx


class RasaClientError(Exception):
    """Base error for Rasa communication failures."""


class RasaTimeoutError(RasaClientError):
    """Rasa did not answer before the configured timeout."""


class RasaConnectionError(RasaClientError):
    """Rasa could not be reached."""


class RasaResponseError(RasaClientError):
    """Rasa returned data that cannot be used by the BFF."""


class RasaStatusError(RasaClientError):
    """Rasa answered with an HTTP error."""

    def __init__(self, message: str, status_code: int) -> None:
        super().__init__(message)
        self.status_code = status_code


class RasaClient:
    """Small synchronous client around the Rasa REST webhook."""

    def __init__(
        self,
        base_url: str,
        *,
        timeout: float = 60.0,
        connect_timeout: float = 5.0,
        client: httpx.Client | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._owns_client = client is None
        self._client = client or httpx.Client(
            base_url=self.base_url,
            timeout=httpx.Timeout(timeout, connect=connect_timeout),
            headers={"Accept": "application/json"},
            trust_env=False,
        )

    def send_message(self, session_id: str, message: str) -> list[dict[str, Any]]:
        try:
            response = self._client.post(
                f"{self.base_url}/webhooks/rest/webhook",
                json={"sender": session_id, "message": message},
            )
        except httpx.TimeoutException as exc:
            raise RasaTimeoutError("Rasa request timed out") from exc
        except httpx.HTTPError as exc:
            raise RasaConnectionError("Rasa is unreachable") from exc

        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise RasaStatusError(
                f"Rasa returned HTTP {response.status_code}",
                status_code=response.status_code,
            ) from exc

        try:
            payload = response.json()
        except ValueError as exc:
            raise RasaResponseError("Rasa returned invalid JSON") from exc

        if not isinstance(payload, list):
            raise RasaResponseError("Rasa returned an unexpected payload")

        return [item for item in payload if isinstance(item, dict)]

    def health(self) -> bool:
        if not self.base_url:
            return False
        try:
            response = self._client.get(f"{self.base_url}/", timeout=3.0)
            return 200 <= response.status_code < 400
        except httpx.HTTPError:
            return False

    def close(self) -> None:
        if self._owns_client:
            self._client.close()


class AIServiceClient:
    """Health probe for the internal GraphRAG AI Service."""

    def __init__(
        self,
        base_url: str,
        *,
        token: str = "",
        timeout: float = 5.0,
        connect_timeout: float = 3.0,
        client: httpx.Client | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._token = token
        self._owns_client = client is None
        self._client = client or httpx.Client(
            timeout=httpx.Timeout(timeout, connect=connect_timeout),
            headers={"Accept": "application/json"},
            trust_env=False,
        )

    def health(self) -> bool:
        if not self.base_url:
            return False
        headers = {"X-Internal-Token": self._token} if self._token else {}
        try:
            response = self._client.get(
                f"{self.base_url}/health", headers=headers, timeout=3.0
            )
            if response.status_code >= 400:
                return False
            payload = response.json()
        except (httpx.HTTPError, ValueError):
            return False
        return isinstance(payload, dict) and payload.get("status") == "ok"

    def close(self) -> None:
        if self._owns_client:
            self._client.close()
