"""
Post-processing for generated variant answers.

LLMs (including GigaChat-Max) frequently make arithmetic mistakes.
This module detects arithmetic expressions and equations in variant tasks,
computes correct answers in Python, and replaces the model's answer.

Supported patterns:
- Arithmetic: "Вычислите: 252 ÷ 7 + 18 × 12 - 200"
- Linear equations: "Решите уравнение: 3x + 5 = 20. Найдите x."
- Area of rectangle: "Найдите площадь прямоугольника со сторонами 6см и 9см."
- Percentage: "Найдите 25% от числа 200."
- Distance/Speed/Time: "Автомобиль ехал 3 часа со скоростью 60 км/ч."
"""

from __future__ import annotations

import logging
import re
from typing import Any

logger = logging.getLogger(__name__)


# ============================================================
# Arithmetic expression evaluator
# ============================================================

def _extract_arithmetic_expression(task_text: str) -> str | None:
    """
    Extract a pure arithmetic expression from task text.

    Recognizes patterns like:
    - "Вычислите: 144 ÷ 12 + 35 × 8 - 200"
    - "Найдите значение выражения: 360 ÷ 15 + 29 × 7 - 180"
    - With LaTeX (broken escapes): "Вычислите: $72 div 8 + 24 imes 5 - 100$"
    - With LaTeX (intact): "Вычислите: $72 \\div 8 + 24 \\times 5 - 100$"
    """
    clean = task_text.replace("$", "").strip()
    # Fix broken LaTeX escapes: "div" → "÷", "imes" → "×", "\\div" → "÷"
    clean = clean.replace("\\div", "÷").replace("div", "÷")
    clean = clean.replace("\\times", "×").replace("imes", "×")

    # Match after colon or after common prefixes
    patterns = [
        r'[=: ]+([\d\s÷×/+\-*().]+)',
        r'выражен(?:ие|ия|ию)[:\s]+([\d\s÷×/+\-*().]+)',
        r'пример[:\s]+([\d\s÷×/+\-*().]+)',
    ]

    for pattern in patterns:
        match = re.search(pattern, clean, re.IGNORECASE)
        if match:
            expr = match.group(1).strip()
            # Validate it looks like arithmetic (must contain at least 2 numbers and an operator)
            nums = re.findall(r'\d+', expr)
            ops = re.findall(r'[÷×/*+\-]', expr)
            if len(nums) >= 2 and len(ops) >= 1 and len(expr) > 3:
                return expr

    return None


def _evaluate_arithmetic(expr: str) -> str | None:
    """Safely evaluate a basic arithmetic expression."""
    try:
        # Convert Unicode operators to Python
        py_expr = expr.replace("÷", "/").replace("×", "*")
        result = eval(py_expr)  # noqa: S307 — only digits and math operators
        if isinstance(result, float):
            if result == int(result):
                return str(int(result))
            return f"{result:.4f}".rstrip("0").rstrip(".")
        return str(result)
    except Exception:
        return None


# ============================================================
# Linear equation solver
# ============================================================

def _solve_linear_equation(task_text: str) -> tuple[str, float | None]:
    """
    Solve a linear equation of the form ax + b = c or ax - b = c.

    Returns (variable_name, solution) or (variable_name, None) if can't solve.
    """
    clean = task_text.replace("$", "").strip()

    # Match pattern: N*x [+|-] M = K, find x
    # Supports: "2x + 5 = 17", "3x - 7 = 14", "-4x + 8 = -16"
    match = re.search(
        r'([+-]?\s*\d*)\s*([a-zA-Zа-яА-ЯёЁ])\s*([+-]\s*\d+)\s*=\s*([+-]?\s*\d+)',
        clean
    )
    if not match:
        # Try without constant term: "5x = 35"
        match2 = re.search(
            r'([+-]?\s*\d*)\s*([a-zA-Zа-яА-ЯёЁ])\s*=\s*([+-]?\s*\d+)',
            clean
        )
        if match2:
            coef = match2.group(1).strip()
            if not coef or coef == '+':
                coef = '1'
            elif coef == '-':
                coef = '-1'
            var = match2.group(2)
            rhs = float(match2.group(3).replace(" ", ""))
            try:
                solution = rhs / float(coef.replace(" ", ""))
                return var, solution
            except (ValueError, ZeroDivisionError):
                return var, None
        return "", None

    coef_str = match.group(1).strip()
    if not coef_str or coef_str == '+':
        coef_str = '1'
    elif coef_str == '-':
        coef_str = '-1'

    var = match.group(2)
    const_str = match.group(3).replace(" ", "")
    rhs_str = match.group(4).replace(" ", "")

    try:
        a = float(coef_str)
        b = float(const_str)
        c = float(rhs_str)
        # ax + b = c => x = (c - b) / a
        if a == 0:
            return var, None
        solution = (c - b) / a
        return var, solution
    except (ValueError, ZeroDivisionError):
        return var, None


# ============================================================
# Rectangle area calculator
# ============================================================

def _calc_rectangle_area(task_text: str) -> float | None:
    """
    Calculate area of rectangle from text like:
    'прямоугольника со сторонами 6см и 9см'
    'прямоугольной площадки размером 10 м на 5 м'
    'длиной 8 метров и шириной 5 метров'
    """
    clean = task_text.lower()

    # Pattern: N <unit> and/or M <unit>
    # Various phrasings
    patterns = [
        r'сторон(?:ами|ы|)\s*(\d+(?:[.,]\d+)?)\s*(?:см|м|км|мм|дм).*?(\d+(?:[.,]\d+)?)\s*(?:см|м|км|мм|дм)',
        r'размером\s*(\d+(?:[.,]\d+)?)\s*(?:см|м|км|мм|дм).*?(\d+(?:[.,]\d+)?)\s*(?:см|м|км|мм|дм)',
        r'длиной\s*(\d+(?:[.,]\d+)?)\s*(?:см|м|км|мм|дм).*?шириной\s*(\d+(?:[.,]\d+)?)\s*(?:см|м|км|мм|дм)',
    ]

    for pattern in patterns:
        match = re.search(pattern, clean)
        if match:
            try:
                a = float(match.group(1).replace(",", "."))
                b = float(match.group(2).replace(",", "."))
                return a * b
            except ValueError:
                pass

    return None


# ============================================================
# Percentage calculator
# ============================================================

def _calc_percentage(task_text: str) -> float | None:
    """
    Calculate percentage from text like:
    'Найдите 25% от числа 200'
    'Вычислите 30% от числа 180'
    """
    match = re.search(r'(\d+(?:[.,]\d+)?)\s*%\s*от\s*числ(?:а|о)\s*(\d+(?:[.,]\d+)?)', task_text)
    if match:
        try:
            pct = float(match.group(1).replace(",", "."))
            num = float(match.group(2).replace(",", "."))
            return pct * num / 100
        except ValueError:
            pass
    return None


# ============================================================
# Distance = speed × time calculator
# ============================================================

def _calc_distance(task_text: str) -> float | None:
    """
    Calculate distance from text like:
    'ехал 3 часа со скоростью 60 км/ч'
    'двигался 2 часа со скоростью 15 км/ч'
    """
    clean = task_text.lower()
    match = re.search(
        r'(\d+(?:[.,]\d+)?)\s*(?:час|ч|минут|мин).*?(?:скорост(?:ью|и))\s*(\d+(?:[.,]\d+)?)\s*км',
        clean
    )
    if not match:
        match = re.search(
            r'(\d+(?:[.,]\d+)?)\s*(?:час|ч|минут|мин).*?(\d+(?:[.,]\d+)?)\s*км/ч',
            clean
        )
    if match:
        try:
            time_h = float(match.group(1).replace(",", "."))
            speed = float(match.group(2).replace(",", "."))
            return time_h * speed
        except ValueError:
            pass
    return None


# ============================================================
# Main post-processor
# ============================================================

def postprocess_variant(variant: dict[str, Any]) -> dict[str, Any]:
    """
    Post-process a single variant, correcting the answer if possible.

    Returns the variant with a corrected answer field if computation succeeds.
    """
    task = variant.get("task", "")
    original_answer = variant.get("answer", "")
    if not task:
        return variant

    new_answer = None

    # 1. Try arithmetic expression
    expr = _extract_arithmetic_expression(task)
    if expr:
        new_answer = _evaluate_arithmetic(expr)
        if new_answer is not None:
            logger.info(f"Arithmetic fix: {expr} = {new_answer} (was: {original_answer})")
            variant["answer"] = new_answer
            return variant

    # 2. Try linear equation
    if "уравн" in task.lower() or "решите" in task.lower():
        var_name, solution = _solve_linear_equation(task)
        if solution is not None:
            new_answer = f"{var_name} = {solution:g}"
            logger.info(f"Equation fix: {var_name} = {solution} (was: {original_answer})")
            variant["answer"] = new_answer
            return variant

    # 3. Try rectangle area
    if "площад" in task.lower() and "прямоуг" in task.lower():
        area = _calc_rectangle_area(task)
        if area is not None:
            new_answer = str(int(area)) if area == int(area) else f"{area:.2f}"
            logger.info(f"Area fix: {area} (was: {original_answer})")
            variant["answer"] = new_answer
            return variant

    # 4. Try percentage
    if "%" in task:
        pct_result = _calc_percentage(task)
        if pct_result is not None:
            new_answer = str(int(pct_result)) if pct_result == int(pct_result) else f"{pct_result:.2f}"
            logger.info(f"Percentage fix: {pct_result} (was: {original_answer})")
            variant["answer"] = new_answer
            return variant

    # 5. Try distance/speed/time
    if "скорост" in task.lower() or "км/ч" in task.lower():
        dist = _calc_distance(task)
        if dist is not None:
            new_answer = str(int(dist)) if dist == int(dist) else f"{dist:.2f}"
            logger.info(f"Distance fix: {dist} (was: {original_answer})")
            variant["answer"] = new_answer
            return variant

    return variant


def postprocess_variants(variants: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Post-process all variants in a list."""
    return [postprocess_variant(dict(v)) for v in variants]
