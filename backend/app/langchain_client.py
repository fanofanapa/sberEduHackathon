"""
LangChain structured-output client for OpenAI-compatible APIs.

When LLM_PROVIDER is not 'gigachat' and not 'mock', we use
langchain-openai's with_structured_output to force valid JSON
via the model's json_mode / response_format feature.

This is a REPLACEMENT for the raw httpx path in llm_client.py
for providers that support OpenAI-compatible structured output.

Fallback: if the model provider does NOT support json_mode,
we fall back to plain text + parse_json_robust (same as before).
"""

from __future__ import annotations

import logging
from typing import Any

from pydantic import BaseModel

from app.config import get_settings
from app.schemas import TokenUsage

logger = logging.getLogger(__name__)

# Graceful degradation if langchain packages are not installed
try:
    from langchain_openai import ChatOpenAI
    from langchain_core.messages import SystemMessage, HumanMessage
    _LANGCHAIN_AVAILABLE = True
except ImportError as _import_error:
    logger.warning(
        "langchain-openai not installed (%s). Structured output will not be available.",
        _import_error,
    )
    ChatOpenAI = None  # type: ignore[misc, assignment]
    SystemMessage = None  # type: ignore[misc, assignment]
    HumanMessage = None  # type: ignore[misc, assignment]
    _LANGCHAIN_AVAILABLE = False


def _build_openai_kwargs() -> dict[str, Any]:
    """Build kwargs for ChatOpenAI from settings.

    Handles:
    - custom base_url (e.g. LM Studio, localai, etc.)
    - custom api_key
    - model name
    - SSL verification toggle
    """
    settings = get_settings()
    kwargs: dict[str, Any] = {
        "model": settings.llm_model,
        "api_key": settings.llm_api_key,
        "temperature": 0.1,
        "top_p": 0.95,
    }
    if settings.llm_base_url:
        kwargs["base_url"] = settings.llm_base_url
    return kwargs


async def _call_llm_structured(
    messages: list[dict[str, str]],
    schema: type[BaseModel],
    max_tokens: int | None = None,
) -> tuple[BaseModel, TokenUsage | None, str]:
    """Call LLM with structured output via LangChain.

    Returns:
        (parsed_model, token_usage, model_name)

    Raises:
        ValueError: on LLM error or parsing failure (caller retries with raw text)
    """
    if not _LANGCHAIN_AVAILABLE:
        raise ValueError("langchain-openai is not installed")

    settings = get_settings()
    kwargs = _build_openai_kwargs()
    if max_tokens is not None:
        kwargs["max_tokens"] = max_tokens

    llm = ChatOpenAI(**kwargs)

    # Native json_mode (OpenAI-compatible servers that support it)
    structured_llm = llm.with_structured_output(
        schema,
        method="json_mode",
        include_raw=True,
    )

    lc_messages = []
    for m in messages:
        if m["role"] == "system":
            lc_messages.append(SystemMessage(content=m["content"]))
        else:
            lc_messages.append(HumanMessage(content=m["content"]))

    result = await structured_llm.ainvoke(lc_messages)

    # result["raw"] is the raw AIMessage
    # result["parsed"] is the Pydantic model
    # result["parsing_error"] is set if parsing failed
    parsed = result.get("parsed")
    if parsed is None:
        parsing_error = result.get("parsing_error")
        raise ValueError(
            f"Structured output parsing failed: {parsing_error}"
        )

    raw_msg = result.get("raw")
    token_usage: TokenUsage | None = None
    if raw_msg is not None and hasattr(raw_msg, "usage_metadata"):
        um = raw_msg.usage_metadata
        prompt_tokens = um.get("input_tokens", 0)
        completion_tokens = um.get("output_tokens", 0)
        # LangChain's usage_metadata may not include precached tokens.
        # Check response_metadata for the raw provider token_usage.
        if hasattr(raw_msg, "response_metadata"):
            provider_usage = raw_msg.response_metadata.get("token_usage", {})
            precached = provider_usage.get("precached_prompt_tokens", 0)
            if precached:
                prompt_tokens += precached
        total_tokens = prompt_tokens + completion_tokens
        token_usage = TokenUsage(
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
        )

    return parsed, token_usage, settings.llm_model
