"""
GigaChat API client with OAuth authentication and SSL certificate handling.

Unlike OpenAI-compatible endpoints, GigaChat requires:
1. OAuth token exchange via Sberbank's auth server
2. Token refresh before expiration
3. SSL verification toggle (verify_ssl_certs=False for production GigaChat)

This client handles all of that transparently.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from typing import Any

import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)


class GigaChatClient:
    """Async GigaChat client with automatic OAuth token management."""

    def __init__(self) -> None:
        self._access_token: str | None = None
        self._token_expires_at: float = 0  # Unix timestamp
        self._lock = asyncio.Lock()

    async def _get_access_token(self) -> str:
        """
        Obtain a new OAuth access token from GigaChat auth server.
        Returns the raw token string.
        """
        settings = get_settings()

        auth_url = settings.llm_gigachat_auth_url
        headers = {
            "Authorization": f"Bearer {settings.llm_api_key}",
            "RqUID": str(uuid.uuid4()),
            "Content-Type": "application/x-www-form-urlencoded",
        }
        data = {"scope": settings.llm_gigachat_scope}

        async with httpx.AsyncClient(
            timeout=30,
            verify=settings.llm_verify_ssl_certs,
        ) as client:
            response = await client.post(auth_url, headers=headers, data=data)
            response.raise_for_status()
            result = response.json()

        access_token = result["access_token"]
        expires_in = result.get("expires_in", 1800)  # Default 30 min

        self._access_token = access_token
        self._token_expires_at = time.time() + expires_in - 60  # 1 min buffer

        logger.info("GigaChat OAuth token refreshed (expires in %d sec)", expires_in)
        return access_token

    async def _ensure_token(self) -> str:
        """Ensure we have a valid (non-expired) access token."""
        if self._access_token and time.time() < self._token_expires_at:
            return self._access_token

        async with self._lock:
            # Double-check after acquiring lock
            if self._access_token and time.time() < self._token_expires_at:
                return self._access_token
            return await self._get_access_token()

    async def chat_completions(
        self,
        messages: list[dict[str, str]],
        model: str | None = None,
        temperature: float = 0.3,
        max_tokens: int | None = None,
        stream: bool = False,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """
        Call GigaChat chat completions API.

        Args:
            messages: List of message dicts with 'role' and 'content'.
            model: Model name (defaults to settings.llm_model).
            temperature: Sampling temperature (0.0–1.0).
            max_tokens: Maximum tokens in response.
            stream: Whether to stream the response.
            **kwargs: Additional parameters passed to the API.

        Returns:
            Raw response dict from GigaChat API.
        """
        settings = get_settings()

        access_token = await self._ensure_token()
        model = model or settings.llm_model

        url = settings.llm_base_url.rstrip("/") + "/chat/completions"
        headers = {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        }

        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "top_p": 0.95,  # More deterministic for math tasks
            "stream": stream,
        }

        if max_tokens is not None:
            payload["max_tokens"] = max_tokens

        payload.update(kwargs)

        async with httpx.AsyncClient(
            timeout=120,
            verify=settings.llm_verify_ssl_certs,
        ) as client:
            response = await client.post(url, headers=headers, json=payload)
            response.raise_for_status()
            return response.json()


# Module-level singleton
_gigachat_client: GigaChatClient | None = None


def get_gigachat_client() -> GigaChatClient:
    """Get or create the singleton GigaChat client."""
    global _gigachat_client
    if _gigachat_client is None:
        _gigachat_client = GigaChatClient()
    return _gigachat_client
