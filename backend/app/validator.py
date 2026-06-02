"""
Validation module for generated task variants.

Checks:
1. Solvability — each variant has a meaningful answer
2. Difficulty consistency — variants match the original task's complexity
3. Uniqueness — variants differ from each other (no accidental duplicates)
4. Structural integrity — no broken LaTeX, empty fields, etc.

Two modes:
- Heuristic (fast, no LLM): basic checks on text structure and content
- LLM-based (slower, more accurate): sends variants to model for quality assessment

Uses Pydantic schemas for structured LLM output validation.
"""

from __future__ import annotations

import asyncio
import difflib
import logging
import re
from typing import Any

import httpx

from app.config import get_settings
from app.json_parser import parse_json_robust
from app.prompts import build_validation_prompt, build_validation_system_prompt
from app.schemas import LLMValidationResponse

logger = logging.getLogger(__name__)

# Graceful degradation if langchain is not installed
try:
    from app.llm_client import call_llm_with_schema
    _STRUCTURED_AVAILABLE = True
except ImportError:
    call_llm_with_schema = None  # type: ignore[assignment, misc]
    _STRUCTURED_AVAILABLE = False


# ============================================================
# Heuristic validators (fast, no LLM)
# ============================================================


def _count_words(text: str) -> int:
    """Count meaningful words in text."""
    return len([w for w in text.split() if len(w.strip()) > 2])


def _count_numbers(text: str) -> int:
    """Count numeric values in text."""
    return len(re.findall(r'\d+(?:[.,]\d+)?', text))


def _count_math_symbols(text: str) -> int:
    """Count mathematical symbols in text."""
    math_chars = set('+-×÷=≤≥∫∑∏√∞≈≠<>(){}[]/πΔ∂αβγδεζηθικλμνξρστυφχψω')
    return sum(1 for ch in text if ch in math_chars)


def _has_broken_latex(text: str) -> bool:
    """Check for broken LaTeX syntax."""
    # Count opening and closing delimiters
    dollar_count = text.count('$')
    if dollar_count % 2 != 0:
        return True

    # Check for unclosed braces
    brace_balance = 0
    for ch in text:
        if ch == '{':
            brace_balance += 1
        elif ch == '}':
            brace_balance -= 1
        if brace_balance < 0:
            return True

    return brace_balance != 0


def _has_question_or_task(text: str) -> bool:
    """Check if text contains a task/question pattern."""
    question_markers = [
        '?', 'найди', 'найдите', 'решите', 'реши', 'вычисли', 'вычислите',
        'определи', 'определите', 'докажи', 'докажите', 'составь', 'составьте',
        'запиши', 'запишите', 'раскрой', 'раскройте', 'объясни', 'объясните',
        'сравни', 'сравните', 'оцени', 'оцените', 'расскажи', 'расскажите',
        'перечисли', 'перечислите', 'какой', 'какая', 'какие', 'сколько',
        'why', 'what', 'how', 'find', 'solve', 'calculate',
        'find the', 'solve the', 'calculate the',
    ]
    text_lower = text.lower()
    return any(marker in text_lower for marker in question_markers)


def _variant_lengths_are_similar(variants: list[dict]) -> bool:
    """Check that all variants have similar length (within 50% tolerance)."""
    if len(variants) < 2:
        return True

    lengths = [_count_words(v.get("task", "")) for v in variants]
    min_len = min(lengths)
    max_len = max(lengths)

    if min_len == 0:
        return False

    ratio = max_len / min_len
    return ratio < 2.0  # No variant should be twice as long as the shortest


def _variants_have_similar_complexity(
    variants: list[dict],
    source_task: str,
) -> bool:
    """Heuristic: variants should have similar structural complexity to source."""
    source_words = _count_words(source_task)
    source_numbers = _count_numbers(source_task)
    source_math = _count_math_symbols(source_task)

    for variant in variants:
        task = variant.get("task", "")
        v_words = _count_words(task)
        v_numbers = _count_numbers(task)
        v_math = _count_math_symbols(task)

        # Words: should be within 40% of source
        if source_words > 0:
            word_ratio = v_words / source_words
            if word_ratio < 0.5 or word_ratio > 1.8:
                return False

        # Numbers: if source has numbers, variants should too
        if source_numbers > 0 and v_numbers == 0:
            return False

        # Math: if source has math symbols, variants should too
        if source_math > 0 and v_math == 0:
            return False

    return True


def _variants_are_unique(variants: list[dict], threshold: float = 0.85) -> list[tuple[int, int, float]]:
    """
    Check that variants are not too similar to each other.
    Returns list of (variant_i, variant_j, similarity) for pairs above threshold.
    """
    too_similar = []
    for i in range(len(variants)):
        for j in range(i + 1, len(variants)):
            text_i = variants[i].get("task", "")
            text_j = variants[j].get("task", "")
            similarity = difflib.SequenceMatcher(None, text_i, text_j).ratio()
            if similarity > threshold:
                too_similar.append((i + 1, j + 1, round(similarity, 2)))
    return too_similar


def _answers_are_valid(variants: list[dict]) -> list[dict]:
    """Check that answers are non-empty and different across variants."""
    issues = []
    answers = [v.get("answer", "") for v in variants if v.get("answer")]

    # Check for empty answers when they should exist
    for v in variants:
        if not v.get("answer") and v.get("answer") is not None:
            pass  # Empty answer is allowed if explicitly null

    # Check for duplicate answers
    if len(answers) > 1:
        for i in range(len(answers)):
            for j in range(i + 1, len(answers)):
                if answers[i] and answers[j] and answers[i].strip().lower() == answers[j].strip().lower():
                    issues.append({
                        "variant_numbers": [i + 1, j + 1],
                        "issue": "Одинаковые ответы в разных вариантах",
                        "severity": "warning",
                    })

    return issues


def heuristic_validate(
    source_task: str,
    variants: list[dict],
    with_answers: bool = True,
) -> dict[str, Any]:
    """
    Run all heuristic checks on generated variants.

    Returns:
        {
            "passed": bool,
            "checks": {check_name: {"passed": bool, "detail": str}},
            "warnings": [{"variant_numbers": [...], "issue": str, "severity": str}],
            "overall_score": float (0-100)
        }
    """
    checks = {}
    warnings = []
    score = 100  # Start at 100, deduct for failures

    # 1. Each variant has a task
    all_have_tasks = all(v.get("task", "").strip() for v in variants)
    checks["has_task_text"] = {
        "passed": all_have_tasks,
        "detail": "Все варианты содержат текст задания" if all_have_tasks
                  else "Некоторые варианты не содержат текста задания"
    }
    if not all_have_tasks:
        score -= 30

    # 2. Each variant has a task-like structure
    all_task_like = all(_has_question_or_task(v.get("task", "")) for v in variants)
    checks["has_task_structure"] = {
        "passed": all_task_like,
        "detail": "Все варианты содержат вопрос/задачу" if all_task_like
                  else "Некоторые варианты не содержат вопросительных конструкций"
    }
    if not all_task_like:
        score -= 20

    # 3. Similar word counts across variants
    length_ok = _variant_lengths_are_similar(variants)
    checks["similar_length"] = {
        "passed": length_ok,
        "detail": "Длины вариантов сопоставимы" if length_ok
                  else "Значительная разница в длинах вариантов (возможно, разная сложность)"
    }
    if not length_ok:
        score -= 15

    # 4. Similar structural complexity to source
    complexity_ok = _variants_have_similar_complexity(variants, source_task)
    checks["similar_complexity"] = {
        "passed": complexity_ok,
        "detail": "Структурная сложность вариантов соответствует исходному заданию" if complexity_ok
                  else "Сложность вариантов отличается от исходного задания"
    }
    if not complexity_ok:
        score -= 15

    # 5. Unique variants
    too_similar = _variants_are_unique(variants)
    uniqueness_passed = len(too_similar) == 0
    checks["unique_variants"] = {
        "passed": uniqueness_passed,
        "detail": f"Все варианты уникальны" if uniqueness_passed
                  else f"Найдены похожие варианты: " + ", ".join(
                      f"В{p[0]}↔В{p[1]} ({p[2]*100:.0f}%)" for p in too_similar
                  )
    }
    if not uniqueness_passed:
        score -= 20
        for pair in too_similar:
            warnings.append({
                "variant_numbers": [pair[0], pair[1]],
                "issue": f"Варианты слишком похожи ({pair[2]*100:.0f}%)",
                "severity": "warning",
            })

    # 6. No broken LaTeX
    no_broken_latex = not any(_has_broken_latex(v.get("task", "")) for v in variants)
    checks["valid_latex"] = {
        "passed": no_broken_latex,
        "detail": "LaTeX-формулы корректны" if no_broken_latex
                  else "Обнаружены проблемы с синтаксисом формул"
    }
    if not no_broken_latex:
        score -= 10

    # 7. Answers validation (if requested)
    if with_answers:
        answer_issues = _answers_are_valid(variants)
        answer_ok = len(answer_issues) == 0
        checks["valid_answers"] = {
            "passed": answer_ok,
            "detail": "Все ответы корректны" if answer_ok
                      else "Проблемы с ответами: " + "; ".join(i["issue"] for i in answer_issues)
        }
        if not answer_ok:
            score -= 10
            warnings.extend(answer_issues)

        # Check all answers are non-empty
        def has_answer(answer):
            if answer is None:
                return False
            if isinstance(answer, list):
                return any(a for a in answer if a)
            return bool(answer)

        all_have_answers = all(has_answer(v.get("answer")) for v in variants)
        checks["all_answers_present"] = {
            "passed": all_have_answers,
            "detail": "Все варианты содержат ответы" if all_have_answers
                      else "Некоторые варианты не содержат ответов"
        }
        if not all_have_answers:
            score -= 10

    # Clamp score
    score = max(0, score)

    return {
        "passed": score >= 60,
        "checks": checks,
        "warnings": warnings,
        "overall_score": score,
        "mode": "heuristic",
    }


# ============================================================
# LLM-based validators (slower but more accurate)
# ============================================================


def _is_gigachat_provider(provider: str) -> bool:
    """Check if the provider is GigaChat (case-insensitive)."""
    return provider.lower() in ("gigachat", "gigachat_api", "gigachat-api", "sber")


async def llm_validate(
    source_task: str,
    variants: list[dict],
    with_answers: bool = True,
) -> dict[str, Any]:
    """
    Validate generated variants using LLM assessment.

    Returns same structure as heuristic_validate but with LLM-based scoring.
    Uses Pydantic schema (LLMValidationResponse) for structured output.
    """
    settings = get_settings()

    if settings.llm_provider == "mock":
        # Mock mode: return a simulated validation result
        return heuristic_validate(source_task, variants, with_answers)

    if not settings.llm_api_key or not settings.llm_base_url:
        logger.warning("LLM API not configured, falling back to heuristic validation")
        return heuristic_validate(source_task, variants, with_answers)

    prompt = build_validation_prompt(source_task, variants)
    messages = [
        {"role": "system", "content": build_validation_system_prompt()},
        {"role": "user", "content": prompt},
    ]

    try:
        # Use unified structured-output path when available
        if _STRUCTURED_AVAILABLE and call_llm_with_schema is not None:
            llm_response, _token_usage, _model_name, _raw_text = await call_llm_with_schema(
                messages=messages,
                schema=LLMValidationResponse,
                max_tokens=4096,
            )
        else:
            # Fallback to raw httpx + parse_json_robust
            if _is_gigachat_provider(settings.llm_provider):
                from app.gigachat_client import get_gigachat_client
                client = get_gigachat_client()
                response_data = await client.chat_completions(
                    messages=messages,
                    temperature=0.1,
                )
                content = response_data["choices"][0]["message"]["content"]
            else:
                url = f"{settings.llm_base_url.rstrip('/')}/v1/chat/completions"
                if settings.llm_base_url.endswith("/v1"):
                    url = f"{settings.llm_base_url}/chat/completions"

                payload = {
                    "model": settings.llm_model,
                    "messages": messages,
                    "temperature": 0.1,
                }

                headers = {
                    "Authorization": f"Bearer {settings.llm_api_key}",
                    "Content-Type": "application/json",
                }

                async with httpx.AsyncClient(
                    timeout=90,
                    verify=settings.llm_verify_ssl_certs,
                ) as client:
                    response = await client.post(url, headers=headers, json=payload)
                    response.raise_for_status()

                data = response.json()
                content = data["choices"][0]["message"]["content"]

            llm_response = parse_json_robust(content, LLMValidationResponse)

        # Map LLM response to our standard format
        checks_mapped = {}
        for check_name, check_data in llm_response.checks.items():
            checks_mapped[check_name] = {
                "passed": check_data.passed,
                "detail": check_data.detail,
                "score": check_data.score,
            }

        return {
            "passed": llm_response.passed,
            "checks": checks_mapped,
            "warnings": llm_response.warnings,
            "overall_score": llm_response.overall_score,
            "recommendations": llm_response.recommendations,
            "mode": "llm",
        }

    except Exception as e:
        logger.error(f"LLM validation failed: {e}")
        # Fall back to heuristic validation
        return heuristic_validate(source_task, variants, with_answers)


# ============================================================
# Unified validation entry point
# ============================================================

async def validate_variants(
    source_task: str,
    variants: list[dict],
    with_answers: bool = True,
    use_llm: bool = False,
) -> dict[str, Any]:
    """
    Validate generated variants.

    If use_llm=True and LLM is configured, uses LLM-based validation.
    Otherwise, falls back to heuristic validation.

    Always runs heuristic checks first (they're fast), then adds LLM checks if enabled.
    """
    # Always run heuristic checks
    heuristic_result = heuristic_validate(source_task, variants, with_answers)

    if use_llm:
        llm_result = await llm_validate(source_task, variants, with_answers)

        # Merge results: heuristic checks + LLM checks
        merged_checks = {**heuristic_result["checks"]}
        if "checks" in llm_result:
            merged_checks.update(llm_result["checks"])

        # Use LLM overall score if available, otherwise heuristic
        overall_score = llm_result.get("overall_score", heuristic_result["overall_score"])
        passed = llm_result.get("passed", heuristic_result["passed"])

        warnings = heuristic_result.get("warnings", [])
        warnings.extend(llm_result.get("warnings", []))

        recommendations = llm_result.get("recommendations", [])

        return {
            "passed": passed,
            "checks": merged_checks,
            "warnings": warnings,
            "recommendations": recommendations,
            "overall_score": overall_score,
            "mode": "llm+heuristic",
        }

    return heuristic_result
