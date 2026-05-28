import json
from typing import Any

import httpx

from app.config import get_settings
from app.gigachat_client import get_gigachat_client
from app.prompts import (
    SYSTEM_PROMPT,
    build_generation_prompt,
    build_single_variant_regeneration_prompt,
)
from app.schemas import GenerateRequest, GenerateResponse, TaskVariant, TokenUsage
from app.math_checker import postprocess_variants


def _build_chat_completions_url(base_url: str) -> str:
    base_url = base_url.rstrip("/")
    if base_url.endswith("/v1"):
        return f"{base_url}/chat/completions"
    return f"{base_url}/v1/chat/completions"


# -----------------------------------------------------------
# Robust JSON extraction — handles markdown wrappers,
# invalid escape sequences (e.g. \$, \d, \x from GigaChat),
# and truncated output.
# -----------------------------------------------------------

_VALID_JSON_ESCAPES = frozenset('"\\/bfnrt')
_HEX_DIGITS = frozenset('0123456789abcdefABCDEF')


def _fix_invalid_escapes(text: str) -> str:
    """Remove backslashes from invalid JSON escape sequences.

    Valid JSON escapes inside strings: backslash-quote, backslash-backslash,
    backslash-slash, backslash-b/f/n/r/t, backslash-u followed by 4 hex digits.
    LLMs (especially GigaChat) often produce backslash-dollar, backslash-d,
    backslash-x etc. which are NOT valid JSON and cause json.loads to fail.
    We strip the offending backslash and keep the character.
    """
    result: list[str] = []
    i = 0
    while i < len(text):
        if text[i] == '\\' and i + 1 < len(text):
            nxt = text[i + 1]
            if nxt in _VALID_JSON_ESCAPES:
                result.append(text[i:i + 2])
                i += 2
            elif nxt == 'u' and i + 6 <= len(text):
                hex_part = text[i + 2:i + 6]
                if all(c in _HEX_DIGITS for c in hex_part):
                    result.append(text[i:i + 6])
                    i += 6
                else:
                    result.append(nxt)  # drop the backslash
                    i += 2
            else:
                # Invalid escape — drop the backslash
                result.append(nxt)
                i += 2
        else:
            result.append(text[i])
            i += 1
    return ''.join(result)


def _extract_json(text: str) -> dict[str, Any]:
    """Extract a JSON object from an LLM response string."""
    cleaned = text.strip()

    # Strip markdown code fences
    if cleaned.startswith("```json"):
        cleaned = cleaned[7:].strip()
    if cleaned.startswith("```"):
        cleaned = cleaned[3:].strip()
    if cleaned.endswith("```"):
        cleaned = cleaned[:-3].strip()

    cleaned = _fix_invalid_escapes(cleaned)

    # 1) Try parsing the whole string
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass

    # 2) Extract outermost { ... }
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError(f"No JSON object found in response (first 200 chars: {cleaned[:200]})")

    candidate = cleaned[start:end + 1]
    candidate = _fix_invalid_escapes(candidate)

    try:
        return json.loads(candidate)
    except json.JSONDecodeError:
        pass

    # 3) Try closing unclosed braces
    open_b = candidate.count("{")
    close_b = candidate.count("}")
    if open_b > close_b:
        candidate += "}" * (open_b - close_b)
        try:
            return json.loads(candidate)
        except json.JSONDecodeError:
            pass

    # 4) Last resort — try to find a parseable prefix
    for bracket_pos in range(len(candidate) - 1, 0, -1):
        if candidate[bracket_pos] == '}':
            prefix = candidate[:bracket_pos + 1]
            open_b = prefix.count("{")
            close_b = prefix.count("}")
            if open_b == close_b:
                try:
                    return json.loads(prefix)
                except json.JSONDecodeError:
                    pass

    raise ValueError(
        f"Cannot parse JSON from LLM response.\n"
        f"First 400 chars: {cleaned[:400]}"
    )


# -----------------------------------------------------------
# Mock response (for development / demo without LLM)
# -----------------------------------------------------------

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


# -----------------------------------------------------------
# Provider detection
# -----------------------------------------------------------

def _is_gigachat_provider(provider: str) -> bool:
    return provider.lower() in ("gigachat", "gigachat_api", "gigachat-api", "sber")


# -----------------------------------------------------------
# Response parser (shared by GigaChat and OpenAI-compatible)
# -----------------------------------------------------------

def _parse_response_content(
    data: dict[str, Any], settings
) -> tuple[str, TokenUsage | None]:
    content = data["choices"][0]["message"]["content"]

    token_usage = None
    try:
        usage = data.get("usage")
        if usage:
            token_usage = TokenUsage(
                prompt_tokens=usage.get("prompt_tokens", 0),
                completion_tokens=usage.get("completion_tokens", 0),
                total_tokens=usage.get("total_tokens", 0),
            )
    except (KeyError, TypeError, AttributeError):
        pass

    return content, token_usage


# -----------------------------------------------------------
# Unified LLM caller
# -----------------------------------------------------------

async def _call_llm(
    messages: list[dict[str, str]],
    temperature: float = 0.3,
    max_tokens: int | None = None,
) -> tuple[str, TokenUsage | None, str]:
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
        content, token_usage = _parse_response_content(response_data, settings)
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
    content, token_usage = _parse_response_content(data, settings)
    return content, token_usage, settings.llm_model


# -----------------------------------------------------------
# Public API: generate variants
# -----------------------------------------------------------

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

    try:
        content, token_usage, model_name = await _call_llm(
            messages=messages,
            temperature=0.1,
            max_tokens=8192,
        )
    except httpx.HTTPError as error:
        raise ValueError(f"LLM request failed: {error}") from error
    except (KeyError, IndexError, TypeError) as error:
        raise ValueError(f"Unexpected LLM response format: {error}") from error

    try:
        parsed = _extract_json(content)
        raw_variants = parsed.get("variants", [])

        # Convert to TaskVariant objects
        variants = [
            TaskVariant(
                number=item.get("number", idx + 1),
                task=item.get("task", ""),
                answer=item.get("answer"),
            )
            for idx, item in enumerate(raw_variants)
        ]

        # Post-process: verify and fix arithmetic/equation answers
        if variants:
            variant_dicts = [v.model_dump() for v in variants]
            corrected = postprocess_variants(variant_dicts)
            for i, c in enumerate(corrected):
                variants[i] = TaskVariant(
                    number=c["number"],
                    task=c["task"],
                    answer=c.get("answer"),
                )

        return GenerateResponse(
            id=None,
            analysis=parsed.get("analysis", ""),
            variants=variants,
            raw_text=content,
            model_name=model_name,
            token_usage=token_usage,
        )
    except (TypeError, ValueError):
        return GenerateResponse(
            id=None,
            analysis="Не удалось распарсить JSON-ответ модели.",
            variants=[],
            raw_text=content,
            model_name=model_name,
            token_usage=token_usage,
        )


# -----------------------------------------------------------
# Public API: regenerate a single variant
# -----------------------------------------------------------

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
        content, _token_usage, _model_name = await _call_llm(
            messages=messages,
            temperature=0.1,
            max_tokens=4096,
        )
    except httpx.HTTPError as error:
        raise ValueError(f"LLM request failed: {error}") from error
    except (KeyError, IndexError, TypeError) as error:
        raise ValueError(f"Unexpected LLM response format: {error}") from error

    try:
        parsed = _extract_json(content)
        variant_data = parsed.get("variant", {})
        return TaskVariant(
            number=variant_data.get("number", variant_number),
            task=variant_data.get("task", ""),
            answer=variant_data.get("answer"),
        )
    except (TypeError, ValueError):
        raise ValueError("Не удалось распарсить JSON-ответ модели.")
