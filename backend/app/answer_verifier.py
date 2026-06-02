"""
LLM-based answer verification for variants that math_checker couldn't fix.

For each variant where math_checker didn't change the answer (complex tasks),
we send a quick LLM call to verify and correct the answer.

This is Level 3 of the answer-correction pipeline:
  1. LLM solves in generation prompt (System Prompt)
  2. math_checker fixes via Python computation (regex patterns)
  3. answer_verifier re-checks with LLM for complex unrecognized tasks
"""

from __future__ import annotations

import logging
from typing import Any

from pydantic import BaseModel, Field, field_validator

from app.llm_client import _call_llm_raw
from app.json_parser import parse_json_robust
from app.config import get_settings

logger = logging.getLogger(__name__)


class LLMVerifyResponse(BaseModel):
    """Schema for LLM answer verification response."""
    correct: bool = Field(default=True, description="Whether the provided answer is correct")
    answer: str | None = Field(default=None, description="The correct answer (same if correct, fixed if wrong)")
    explanation: str = Field(default="", description="Brief explanation of the calculation")

    @field_validator("answer", mode="before")
    @classmethod
    def normalize_answer(cls, value: Any) -> str | None:
        """Convert dict/number answers to string."""
        if value is None:
            return None
        if isinstance(value, dict):
            # e.g. {"T": 0.05, "I_max": 0.1} → "T=0.05; I_max=0.1"
            parts = []
            for k, v in value.items():
                parts.append(f"{k}={v}")
            return "; ".join(parts)
        if isinstance(value, (int, float)):
            return str(value)
        return str(value) if value else None


VERIFY_SYSTEM_PROMPT = (
    "Ты — математик и физик. Проверь ответ на школьную задачу.\n"
    "ВАЖНО: Верни ТОЛЬКО JSON, без размышлений, без markdown, без LaTeX.\n"
    "Никакого текста до или после JSON."
)


def _build_verify_prompt(task: str, answer: str | None) -> str:
    """Build a verification prompt for a single variant."""
    example = '{"correct": true, "answer": "42", "explanation": "6×7=42"}'

    return f"""Задача: {task}
Предложенный ответ: {answer if answer else "(нет)"}

Реши задачу. Сравни ответ. Верни ТОЛЬКО JSON:
{example}
"""


async def verify_answer(task: str, answer: str | None) -> str | None:
    """Verify and correct a single answer using LLM.

    Returns the verified/corrected answer, or None if verification fails.
    """
    settings = get_settings()

    if settings.llm_provider == "mock":
        return answer

    prompt = _build_verify_prompt(task, answer)
    messages = [
        {"role": "system", "content": VERIFY_SYSTEM_PROMPT},
        {"role": "user", "content": prompt},
    ]

    try:
        # Use raw LLM call (not structured) to avoid json_mode overhead
        # Then parse with robust parser
        content, _token_usage, _model_name = await _call_llm_raw(
            messages=messages,
            temperature=0.1,
            max_tokens=256,
        )
        result = parse_json_robust(content, LLMVerifyResponse)
        # If answer is None but correct=True, keep original answer
        verified_answer = result.answer if result.answer is not None else answer
        logger.info(
            "Answer verified: task='%s...' answer='%s' correct=%s",
            task[:40],
            verified_answer,
            result.correct,
        )
        return verified_answer
    except Exception as e:
        logger.warning("Answer verification failed for task '%s...': %s", task[:40], e)

    return answer


async def verify_variants_answers(
    variants: list[dict[str, Any]],
    original_answers: list[str | None] | None = None,
) -> list[dict[str, Any]]:
    """Verify answers for variants where math_checker didn't fix them.

    Args:
        variants: variants AFTER math_checker post-processing
        original_answers: answers BEFORE math_checker (if None, verifies all)

    Returns:
        variants with verified answers where math_checker didn't change anything
    """
    settings = get_settings()

    if settings.llm_provider == "mock":
        return variants

    results = []
    for i, variant in enumerate(variants):
        task = variant.get("task", "")
        answer = variant.get("answer")

        # Only verify if math_checker didn't change the answer
        needs_verify = True
        if original_answers is not None and i < len(original_answers):
            needs_verify = answer == original_answers[i]

        if needs_verify and answer is not None and task:
            verified = await verify_answer(task, answer)
            if verified is not None:
                variant["answer"] = verified

        results.append(variant)

    return results
