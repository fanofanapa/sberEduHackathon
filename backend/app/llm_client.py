"""
LLM client with robust JSON parsing via Pydantic schemas.

Key changes:
- Pydantic models (LLMGenerationResponse, LLMRegenerationResponse) validate LLM output.
- `json_parser.py` handles markdown wrappers, invalid escapes, truncated braces.
- Fallback to post-processing fixes (math_checker) after validation.
- Both mock and real modes return fully validated objects.

Structured output:
- For OpenAI-compatible providers: uses LangChain json_mode when available.
- Falls back to raw text + parse_json_robust if structured output fails.
- GigaChat: always raw text + parse_json_robust (GigaChat API does not support json_mode).
"""

from __future__ import annotations

import logging
from typing import Any

import httpx
from pydantic import BaseModel

from app.config import get_settings
from app.gigachat_client import get_gigachat_client
from app.json_parser import parse_json_robust
from app.prompts import (
    SYSTEM_PROMPT,
    build_generation_prompt,
    build_single_variant_regeneration_prompt,
)
from app.schemas import (
    GenerateRequest,
    GenerateResponse,
    LLMGenerationResponse,
    LLMRegenerationResponse,
    TaskVariant,
    TokenUsage,
)
from app.math_checker import postprocess_variants

logger = logging.getLogger(__name__)

# Graceful degradation if langchain is not installed
try:
    from app.langchain_client import _call_llm_structured
    _LANGCHAIN_AVAILABLE = True
except ImportError:
    logger.warning("langchain-openai not installed. Structured output disabled.")
    _call_llm_structured = None  # type: ignore[assignment, misc]
    _LANGCHAIN_AVAILABLE = False


def _build_chat_completions_url(base_url: str) -> str:
    base_url = base_url.rstrip("/")
    if base_url.endswith("/v1"):
        return f"{base_url}/chat/completions"
    return f"{base_url}/v1/chat/completions"


def _is_gigachat_provider(provider: str) -> bool:
    return provider.lower() in ("gigachat", "gigachat_api", "gigachat-api", "sber")


def _parse_response_content(data: dict[str, Any]) -> tuple[str, TokenUsage | None]:
    content = data["choices"][0]["message"]["content"]

    token_usage = None
    usage = data.get("usage")
    if usage:
        prompt_tokens = usage.get("prompt_tokens", 0)
        # GigaChat (via OpenAI-compatible API) splits prompt into cached and uncached
        precached = usage.get("precached_prompt_tokens", 0)
        if precached:
            prompt_tokens += precached
        completion_tokens = usage.get("completion_tokens", 0)
        # Recalculate total because the API may not include precached in total_tokens
        total_tokens = prompt_tokens + completion_tokens
        token_usage = TokenUsage(
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
        )

    return content, token_usage


async def _call_llm_raw(
    messages: list[dict[str, str]],
    temperature: float = 0.3,
    max_tokens: int | None = None,
) -> tuple[str, TokenUsage | None, str]:
    """Call the LLM (GigaChat or OpenAI-compatible) and return raw text."""
    settings = get_settings()

    if _is_gigachat_provider(settings.llm_provider):
        client = get_gigachat_client()
        kwargs: dict[str, Any] = {}
        if max_tokens is not None:
            kwargs["max_tokens"] = max_tokens

        response_data = await client.chat_completions(
            messages=messages,
            temperature=temperature,
            **kwargs,
        )
        content, token_usage = _parse_response_content(response_data)
        return content, token_usage, settings.llm_model

    # OpenAI-compatible path
    url = _build_chat_completions_url(settings.llm_base_url)

    payload: dict[str, Any] = {
        "model": settings.llm_model,
        "messages": messages,
        "temperature": temperature,
        "top_p": 0.95,
    }
    if max_tokens is not None:
        payload["max_tokens"] = max_tokens

    headers = {
        "Authorization": f"Bearer {settings.llm_api_key}",
        "Content-Type": "application/json",
    }

    async with httpx.AsyncClient(
        timeout=120,
        verify=settings.llm_verify_ssl_certs,
    ) as client:
        response = await client.post(url, headers=headers, json=payload)
        response.raise_for_status()

    data = response.json()
    content, token_usage = _parse_response_content(data)
    return content, token_usage, settings.llm_model


async def call_llm_with_schema(
    messages: list[dict[str, str]],
    schema: type[BaseModel],
    max_tokens: int | None = None,
) -> tuple[BaseModel, TokenUsage | None, str, str | None]:
    """Call LLM and return a validated Pydantic model.

    Strategy:
      - GigaChat: raw text + parse_json_robust (GigaChat does not support json_mode).
      - OpenAI-compatible: try LangChain structured output (json_mode).
        If structured output fails, fall back to raw text + parse_json_robust.

    Returns:
        (parsed_model, token_usage, model_name, raw_text_or_none)
        raw_text is set only when fallback was used (for debugging).
    """
    settings = get_settings()

    if _is_gigachat_provider(settings.llm_provider):
        content, token_usage, model_name = await _call_llm_raw(
            messages, temperature=0.1, max_tokens=max_tokens
        )
        parsed = parse_json_robust(content, schema)
        return parsed, token_usage, model_name, content

    # OpenAI-compatible: try structured output first
    if _LANGCHAIN_AVAILABLE and _call_llm_structured is not None:
        try:
            parsed, token_usage, model_name = await _call_llm_structured(
                messages, schema, max_tokens=max_tokens
            )
            return parsed, token_usage, model_name, None
        except Exception as e:
            logger.warning(
                "Structured output failed for %s: %s. Falling back to raw text.",
                schema.__name__,
                e,
            )

    # Fallback: raw text + parse_json_robust
    content, token_usage, model_name = await _call_llm_raw(
        messages, temperature=0.1, max_tokens=max_tokens
    )
    parsed = parse_json_robust(content, schema)
    return parsed, token_usage, model_name, content


# ============================================================
# Mock responses
# ============================================================


def _build_mock_response(request: GenerateRequest) -> GenerateResponse:
    variants = []
    for number in range(1, request.variants_count + 1):
        variants.append(
            TaskVariant(
                number=number,
                task=(
                    f"Вариант {number}. На основе исходного задания: "
                    f"«{request.source_task}». Измени числовые данные, имена или контекст "
                    f"так, чтобы сохранились тип задания, сложность и способ решения."
                ),
                answer=(
                    f"Мок-ответ для варианта {number}. Учителю нужно проверить ответ "
                    f"по той же логике, что и в исходном задании."
                    if request.with_answers
                    else None
                ),
            )
        )

    return GenerateResponse(
        id=None,
        analysis=(
            "Мок-анализ: исходное задание проанализировано как школьное задание. "
            "Вариативными элементами считаются числа, имена, объекты, порядок условий "
            "и второстепенный контекст. Инвариантными элементами считаются тип задания, "
            "дидактическая цель, способ решения и уровень сложности."
        ),
        variants=variants,
        raw_text=None,
        model_name="mock",
    )


def _build_mock_single_variant(
    variant_number: int,
    source_task: str,
    with_answers: bool,
) -> TaskVariant:
    return TaskVariant(
        number=variant_number,
        task=(
            f"ПЕРЕГЕНЕРИРОВАННЫЙ Вариант {variant_number}. "
            f"На основе исходного задания: «{source_task}». "
            f"Измени числовые данные, имена или контекст так, "
            f"чтобы сохранились тип задания, сложность и способ решения. "
            f"Это новая версия, отличающаяся от предыдущей."
        ),
        answer=(
            f"Мок-ответ для перегенерированного варианта {variant_number}. "
            f"Учителю нужно проверить ответ по той же логике, что и в исходном задании."
            if with_answers
            else None
        ),
    )


# ============================================================
# Public API: generate multiple variants
# ============================================================


async def generate_task_variants(request: GenerateRequest) -> GenerateResponse:
    settings = get_settings()

    if settings.llm_provider == "mock":
        return _build_mock_response(request)

    if not settings.llm_api_key:
        raise ValueError("LLM_API_KEY is required when LLM_PROVIDER is not mock.")

    prompt = build_generation_prompt(
        source_task=request.source_task,
        subject=request.subject,
        grade_level=request.grade_level,
        variants_count=request.variants_count,
        with_answers=request.with_answers,
        variation_types=request.variation_types,
    )

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": prompt},
    ]

    llm_response = None
    token_usage = None
    model_name = None
    raw_text = None

    try:
        llm_response, token_usage, model_name, raw_text = await call_llm_with_schema(
            messages=messages,
            schema=LLMGenerationResponse,
            max_tokens=8192,
        )
    except httpx.HTTPError as error:
        raise ValueError(f"LLM request failed: {error}") from error
    except (KeyError, IndexError, TypeError) as error:
        raise ValueError(f"Unexpected LLM response format: {error}") from error
    except ValueError as error:
        logger.warning("Failed to parse LLM generation response: %s", error)
        return GenerateResponse(
            id=None,
            analysis="Не удалось распарсить JSON-ответ модели. Попробуйте ещё раз.",
            variants=[],
            raw_text=raw_text,
            model_name=settings.llm_model,
            token_usage=token_usage,
        )

    # Convert to TaskVariant objects
    # Fix: some models return number starting from 0 or with wrong values
    # We always renumber sequentially to ensure 1-based indexing
    variants = []
    for i, item in enumerate(llm_response.variants):
        variants.append(
            TaskVariant(
                number=i + 1,
                task=item.task,
                answer=item.answer,
            )
        )

    # Post-process: verify and fix arithmetic/equation answers
    if variants:
        variant_dicts = [v.model_dump() for v in variants]
        # Save original answers before math_checker
        original_answers = [v.get("answer") for v in variant_dicts]
        corrected = postprocess_variants(variant_dicts)
        # Level 3: LLM verification for answers math_checker didn't fix
        try:
            from app.answer_verifier import verify_variants_answers
            corrected = await verify_variants_answers(corrected, original_answers)
        except ImportError:
            pass
        variants = [
            TaskVariant(
                number=c["number"],
                task=c["task"],
                answer=c.get("answer"),
            )
            for c in corrected
        ]

    return GenerateResponse(
        id=None,
        analysis=llm_response.analysis,
        variants=variants,
        raw_text=raw_text,
        model_name=model_name,
        token_usage=token_usage,
    )


# ============================================================
# Public API: regenerate a single variant
# ============================================================


async def regenerate_single_variant(
    generation_id: int,
    variant_number: int,
    source_task: str,
    subject: str,
    grade_level: str,
    existing_variants: list[dict],
    with_answers: bool,
    variation_types: list[str] | None = None,
) -> TaskVariant:
    settings = get_settings()

    if variant_number < 1 or variant_number > len(existing_variants):
        raise ValueError(
            f"Неверный номер варианта: {variant_number}. "
            f"Допустимый диапазон: 1–{len(existing_variants)}"
        )

    if settings.llm_provider == "mock":
        return _build_mock_single_variant(variant_number, source_task, with_answers)

    prompt = build_single_variant_regeneration_prompt(
        source_task=source_task,
        subject=subject,
        grade_level=grade_level,
        existing_variants=existing_variants,
        variant_number=variant_number,
        with_answers=with_answers,
        variation_types=variation_types,
    )

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": prompt},
    ]

    try:
        llm_response, _token_usage, _model_name, _raw_text = await call_llm_with_schema(
            messages=messages,
            schema=LLMRegenerationResponse,
            max_tokens=4096,
        )
    except httpx.HTTPError as error:
        raise ValueError(f"LLM request failed: {error}") from error
    except (KeyError, IndexError, TypeError) as error:
        raise ValueError(f"Unexpected LLM response format: {error}") from error
    except ValueError as parse_error:
        logger.error("Failed to parse regeneration response: %s", parse_error)
        raise ValueError(
            "Не удалось распарсить JSON-ответ модели при перегенерации. "
            "Возможно, ответ был обрезан или содержит синтаксические ошибки."
        ) from parse_error

    variant = llm_response.variant
    return TaskVariant(
        number=variant.number,
        task=variant.task,
        answer=variant.answer,
    )
