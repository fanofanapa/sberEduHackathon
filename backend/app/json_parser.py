"""
Robust JSON parser with Pydantic validation for LLM responses.

Extracts JSON from markdown wrappers, fixes invalid escape sequences,
repairs truncated braces, and validates against a Pydantic model.

Usage:
    from app.json_parser import parse_json_robust
    from app.schemas import LLMGenerationResponse

    parsed = parse_json_robust(raw_text, LLMGenerationResponse)
    # parsed is a validated Pydantic model instance
"""

from __future__ import annotations

import json
import logging
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

logger = logging.getLogger(__name__)

_VALID_JSON_ESCAPES = frozenset('"\\/bfnrt')
_HEX_DIGITS = frozenset('0123456789abcdefABCDEF')


def _fix_invalid_escapes(text: str) -> str:
    r"""Remove backslashes from invalid JSON escape sequences.

    Valid JSON escapes: backslash-quote, backslash-backslash, backslash-slash,
    backslash-b, backslash-f, backslash-n, backslash-r, backslash-t, backslash-uXXXX.
    LLMs (especially GigaChat) often produce backslash-dollar, backslash-d, backslash-x, etc.
    We strip the offending backslash and keep the character.
    """
    result: list[str] = []
    i = 0
    while i < len(text):
        if text[i] == '\\' and i + 1 < len(text):
            nxt = text[i + 1]
            if nxt in _VALID_JSON_ESCAPES:
                result.append(text[i : i + 2])
                i += 2
            elif nxt == 'u' and i + 6 <= len(text):
                hex_part = text[i + 2 : i + 6]
                if all(c in _HEX_DIGITS for c in hex_part):
                    result.append(text[i : i + 6])
                    i += 6
                else:
                    result.append(nxt)
                    i += 2
            else:
                # Invalid escape — drop the backslash
                result.append(nxt)
                i += 2
        else:
            result.append(text[i])
            i += 1
    return ''.join(result)


def _clean_markdown(text: str) -> str:
    """Strip markdown code fences and extra whitespace."""
    text = text.strip()
    if text.startswith('```json'):
        text = text[7:].strip()
    elif text.startswith('```'):
        text = text[3:].strip()
    if text.endswith('```'):
        text = text[:-3].strip()
    return text


def _extract_json_object(text: str) -> str:
    """Extract the outermost JSON object from text."""
    start = text.find('{')
    end = text.rfind('}')
    if start == -1 or end == -1 or end <= start:
        raise ValueError("No JSON object found")
    return text[start : end + 1]


def _balance_braces(text: str) -> str:
    """Add missing closing braces and brackets if needed.

    For balanced structures, the algorithm tracks the nesting level of
    braces and brackets, then appends the correct closing tokens in
    reverse order (e.g., [ { } ] for an array containing an object).
    """
    stack: list[str] = []
    for ch in text:
        if ch == '{' or ch == '[':
            stack.append(ch)
        elif ch == '}' or ch == ']':
            if stack:
                stack.pop()

    # Add missing closers in reverse order
    closers = []
    for opener in reversed(stack):
        if opener == '{':
            closers.append('}')
        else:
            closers.append(']')
    return text + ''.join(closers)


T = TypeVar('T', bound=BaseModel)


def parse_json_robust(text: str, model: type[T]) -> T:
    """Extract JSON from an LLM response and validate it with Pydantic.

    Steps:
      1. Clean markdown code fences.
      2. Fix invalid escape sequences (GigaChat, etc.).
      3. Try parsing the whole string as JSON.
      4. Extract outermost JSON object.
      5. Balance braces.
      6. Try progressively shorter prefixes.
      7. Validate against the Pydantic model.

    Args:
        text: Raw LLM response text.
        model: Pydantic model class to validate against.

    Returns:
        Validated Pydantic model instance.

    Raises:
        ValueError: If no valid JSON can be extracted or parsed.
    """
    # Step 1: Clean markdown fences
    cleaned = _clean_markdown(text)

    # Step 2: Fix invalid escape sequences
    cleaned = _fix_invalid_escapes(cleaned)

    # Step 3: Try parsing the whole string
    try:
        data = json.loads(cleaned)
        return model.model_validate(data)
    except (json.JSONDecodeError, ValidationError):
        pass

    # Step 4: Extract outermost JSON object
    try:
        candidate = _extract_json_object(cleaned)
    except ValueError:
        raise ValueError(
            f"No JSON object found in response (first 200 chars: {cleaned[:200]})"
        ) from None

    candidate = _fix_invalid_escapes(candidate)

    # Step 5: Balance braces and try parsing
    candidate = _balance_braces(candidate)
    try:
        data = json.loads(candidate)
        return model.model_validate(data)
    except (json.JSONDecodeError, ValidationError):
        pass

    # Step 6: Try progressively shorter prefixes with balanced braces
    for bracket_pos in range(len(candidate) - 1, 0, -1):
        if candidate[bracket_pos] == '}':
            prefix = candidate[: bracket_pos + 1]
            if prefix.count('{') == prefix.count('}'):
                try:
                    data = json.loads(prefix)
                    return model.model_validate(data)
                except (json.JSONDecodeError, ValidationError):
                    pass

    # Step 7: Last resort — try to find ANY object in the text
    # Some models wrap in arrays or wrap objects
    for obj_start in range(len(cleaned)):
        if cleaned[obj_start] == '{':
            for obj_end in range(obj_start + 1, len(cleaned)):
                if cleaned[obj_end] == '}':
                    snippet = cleaned[obj_start : obj_end + 1]
                    snippet = _fix_invalid_escapes(snippet)
                    snippet = _balance_braces(snippet)
                    try:
                        data = json.loads(snippet)
                        return model.model_validate(data)
                    except (json.JSONDecodeError, ValidationError):
                        pass

    raise ValueError(
        f"Cannot parse valid JSON matching schema {model.__name__}. "
        f"First 400 chars: {cleaned[:400]}"
    )


def parse_json_robust_dict(text: str) -> dict[str, Any]:
    """Parse JSON without schema validation — returns a plain dict.

    Useful when you need to inspect the raw JSON before deciding
    which Pydantic model to apply.
    """
    cleaned = _clean_markdown(text)
    cleaned = _fix_invalid_escapes(cleaned)

    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass

    candidate = _extract_json_object(cleaned)
    candidate = _fix_invalid_escapes(candidate)
    candidate = _balance_braces(candidate)

    try:
        return json.loads(candidate)
    except json.JSONDecodeError:
        pass

    for bracket_pos in range(len(candidate) - 1, 0, -1):
        if candidate[bracket_pos] == '}':
            prefix = candidate[: bracket_pos + 1]
            if prefix.count('{') == prefix.count('}'):
                try:
                    return json.loads(prefix)
                except json.JSONDecodeError:
                    pass

    raise ValueError(
        f"Cannot parse JSON from response. First 400 chars: {cleaned[:400]}"
    )
