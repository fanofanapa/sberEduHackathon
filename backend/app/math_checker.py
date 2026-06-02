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
- LC oscillation period (physics): "емкость C=80 мкФ, индуктивность L=0.3 Гн"
- Pendulum period: "нить длиной 2 м"
- Right triangle: "стороны 3 см и 4 см"
- Circle area: "радиус 5 см"
- Triangle area: "основание 6 см и высота 4 см"
- Trapezoid area: "основания 3 см и 7 см, высота 4 см"
- Ohm's law: "напряжение 12 В, сопротивление 4 Ом"
- Work/power: "сила 5 Н, расстояние 10 м"
"""

from __future__ import annotations

import logging
import math
import re
from typing import Any

logger = logging.getLogger(__name__)


# ============================================================
# Arithmetic expression evaluator
# ============================================================

def _extract_arithmetic_expression(task_text: str) -> str | None:
    """
    Extract a pure arithmetic expression from task text.
    """
    clean = task_text.replace("$", "").strip()
    clean = clean.replace("\\div", "÷").replace("div", "÷")
    clean = clean.replace("\\times", "×").replace("imes", "×")

    patterns = [
        r'[=: ]+([\d\s÷×/+-\-*().]+)',
        r'выражен(?:ие|ия|ию)[:\s]+([\d\s÷×/+-\-*().]+)',
        r'пример[:\s]+([\d\s÷×/+-\-*().]+)',
    ]

    for pattern in patterns:
        match = re.search(pattern, clean, re.IGNORECASE)
        if match:
            expr = match.group(1).strip()
            nums = re.findall(r'\d+', expr)
            ops = re.findall(r'[÷×/*+\-]', expr)
            if len(nums) >= 2 and len(ops) >= 1 and len(expr) > 3:
                return expr

    return None


def _evaluate_arithmetic(expr: str) -> str | None:
    """Safely evaluate a basic arithmetic expression."""
    try:
        py_expr = expr.replace("÷", "/").replace("×", "*")
        result = eval(py_expr)  # noqa: S307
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
    """Solve linear equation of form ax + b = c."""
    clean = task_text.replace("$", "").strip()

    match = re.search(
        r'([+-]?\s*\d*)\s*([a-zA-Zа-яА-ЯёЁ])\s*([+-]\s*\d+)\s*=\s*([+-]?\s*\d+)',
        clean,
    )
    if not match:
        match2 = re.search(
            r'([+-]?\s*\d*)\s*([a-zA-Zа-яА-ЯёЁ])\s*=\s*([+-]?\s*\d+)',
            clean,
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
        if a == 0:
            return var, None
        solution = (c - b) / a
        return var, solution
    except (ValueError, ZeroDivisionError):
        return var, None


# ============================================================
# Geometry calculators
# ============================================================

def _calc_rectangle_area(task_text: str) -> float | None:
    """Area of rectangle."""
    clean = task_text.lower()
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


def _calc_triangle_area(task_text: str) -> float | None:
    """Area of triangle = base × height / 2."""
    clean = task_text.lower()
    match = re.search(
        r'(?:основание|основани(?:е|я))\s*(\d+(?:[.,]\d+)?).*?(?:высота|высот(?:а|у))\s*(\d+(?:[.,]\d+)?)',
        clean,
    )
    if match:
        try:
            b = float(match.group(1).replace(",", "."))
            h = float(match.group(2).replace(",", "."))
            return b * h / 2
        except ValueError:
            pass
    return None


def _calc_trapezoid_area(task_text: str) -> float | None:
    """Area of trapezoid = (a + b) / 2 × h."""
    clean = task_text.lower()
    match = re.search(
        r'(?:основания|основани(?:я|и))\s*(\d+(?:[.,]\d+)?).*?(\d+(?:[.,]\d+)?).*?(?:высота|высот(?:а|у))\s*(\d+(?:[.,]\d+)?)',
        clean,
    )
    if match:
        try:
            a = float(match.group(1).replace(",", "."))
            b = float(match.group(2).replace(",", "."))
            h = float(match.group(3).replace(",", "."))
            return (a + b) / 2 * h
        except ValueError:
            pass
    return None


def _calc_circle(task_text: str) -> tuple[float | None, float | None]:
    """Return (area, circumference) of circle."""
    clean = task_text.lower()
    match = re.search(r'радиус\w*\s*(\d+(?:[.,]\d+)?)', clean)
    if match:
        try:
            r = float(match.group(1).replace(",", "."))
            area = math.pi * r * r
            circ = 2 * math.pi * r
            return area, circ
        except ValueError:
            pass
    return None, None


def _calc_right_triangle(task_text: str) -> float | None:
    """Hypotenuse of right triangle = √(a² + b²)."""
    clean = task_text.lower()
    match = re.search(
        r'(?:прямоугольный|катет[аыо])\s*(?:треугольник)?.*?(\d+(?:[.,]\d+)?)\s*(?:см|м|км|мм).*?(\d+(?:[.,]\d+)?)\s*(?:см|м|км|мм)',
        clean,
    )
    if match:
        try:
            a = float(match.group(1).replace(",", "."))
            b = float(match.group(2).replace(",", "."))
            return math.sqrt(a * a + b * b)
        except ValueError:
            pass
    return None


# ============================================================
# Physics calculators
# ============================================================

def _calc_ohms_law(task_text: str) -> float | None:
    """I = U / R (Ohm's law)."""
    clean = task_text.lower()
    match = re.search(r'(?:напряжение|напряжени(?:е|я))\s*(\d+(?:[.,]\d+)?).*?(?:сопротивление|сопротивлени(?:е|я))\s*(\d+(?:[.,]\d+)?)', clean)
    if not match:
        match = re.search(r'(?:U|В)\s*=\s*(\d+(?:[.,]\d+)?).*?(?:R|Ом)\s*=\s*(\d+(?:[.,]\d+)?)', clean)
    if match:
        try:
            u = float(match.group(1).replace(",", "."))
            r = float(match.group(2).replace(",", "."))
            if r != 0:
                return u / r
        except ValueError:
            pass
    return None


def _calc_work_power(task_text: str) -> float | None:
    """Work W = F × s."""
    clean = task_text.lower()
    match = re.search(r'(?:сила|сил[аы])\s*(\d+(?:[.,]\d+)?).*?(?:расстояни|перемещени|дорог)(?:е|я|ю)?\s*(\d+(?:[.,]\d+)?)', clean)
    if not match:
        match = re.search(r'(?:F|Н)\s*=\s*(\d+(?:[.,]\d+)?).*?(?:s|м)\s*=\s*(\d+(?:[.,]\d+)?)', clean)
    if match:
        try:
            f = float(match.group(1).replace(",", "."))
            s = float(match.group(2).replace(",", "."))
            return f * s
        except ValueError:
            pass
    return None


def _calc_lc_period(task_text: str) -> tuple[float | None, float | None]:
    """T = 2π√(LC), f = 1/T. Return (T, f)."""
    clean = task_text.lower().replace("$", "")
    # Case-insensitive matching for Cyrillic units
    c_match = re.search(
        r'(?:ёмкост|емкост|c)\w*\s*(\d+(?:[.,]\d+)?)\s*(?:мкф|µf|uf|nf|pf)',
        clean,
        re.IGNORECASE,
    )
    l_match = re.search(
        r'(?:индуктивност|l)\w*\s*(\d+(?:[.,]\d+)?)\s*(?:гн|h)',
        clean,
        re.IGNORECASE,
    )
    if c_match and l_match:
        try:
            c = float(c_match.group(1).replace(",", "."))
            l = float(l_match.group(1).replace(",", "."))
            c_farads = c * 1e-6
            t = 2 * math.pi * math.sqrt(l * c_farads)
            f = 1 / t
            return t, f
        except (ValueError, ZeroDivisionError):
            pass
    return None, None


def _calc_pendulum_period(task_text: str) -> float | None:
    """T = 2π√(L/g)."""
    clean = task_text.lower().replace("$", "")
    match = re.search(r'(?:длин|L)\w*\s*(\d+(?:[.,]\d+)?)\s*(?:м|m)', clean, re.IGNORECASE)
    if match:
        try:
            l = float(match.group(1).replace(",", "."))
            g = 9.8
            t = 2 * math.pi * math.sqrt(l / g)
            return t
        except (ValueError, ZeroDivisionError):
            pass
    return None


# ============================================================
# Percentage and distance
# ============================================================

def _calc_percentage(task_text: str) -> float | None:
    match = re.search(r'(\d+(?:[.,]\d+)?)\s*%\s*от\s*числ(?:а|о)\s*(\d+(?:[.,]\d+)?)', task_text)
    if match:
        try:
            pct = float(match.group(1).replace(",", "."))
            num = float(match.group(2).replace(",", "."))
            return pct * num / 100
        except ValueError:
            pass
    return None


def _calc_distance(task_text: str) -> float | None:
    clean = task_text.lower()
    match = re.search(
        r'(\d+(?:[.,]\d+)?)\s*(?:час|ч|минут|мин).*?(?:скорост(?:ью|и))\s*(\d+(?:[.,]\d+)?)\s*км',
        clean,
    )
    if not match:
        match = re.search(
            r'(\d+(?:[.,]\d+)?)\s*(?:час|ч|минут|мин).*?(\d+(?:[.,]\d+)?)\s*км/ч',
            clean,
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
# Quadratic equation solver (ax² + b = 0)
# ============================================================

def _solve_quadratic_simple(task_text: str) -> str | None:
    clean = task_text.replace("$", "").strip()
    match = re.search(
        r"(\d+)\s*([a-zA-Zа-яА-ЯёЁ])\s*\^\s*2\s*([+-])\s*(\d+)\s*=\s*0",
        clean,
    )
    if match:
        a = float(match.group(1))
        var = match.group(2)
        sign = match.group(3)
        b = float(match.group(4))
        if sign == "-":
            discriminant = b / a
        else:
            discriminant = -b / a
        if discriminant < 0:
            return "нет действительных корней"
        elif discriminant == 0:
            return f"{var} = 0"
        else:
            sqrt_val = discriminant ** 0.5
            if sqrt_val == int(sqrt_val):
                val = int(sqrt_val)
            else:
                val = round(sqrt_val, 4)
            return f"{var} = ±{val}"

    match2 = re.search(
        r"([a-zA-Zа-яА-ЯёЁ])\s*\^\s*2\s*=\s*(\d+(?:[.,]\d+)?)",
        clean,
    )
    if match2:
        var = match2.group(1)
        val = float(match2.group(2).replace(",", "."))
        sqrt_val = val ** 0.5
        if sqrt_val == int(sqrt_val):
            return f"{var} = ±{int(sqrt_val)}"
        else:
            return f"{var} = ±{round(sqrt_val, 4)}"

    return None


# ============================================================
# Main post-processor
# ============================================================

def postprocess_variant(variant: dict[str, Any]) -> dict[str, Any]:
    """
    Post-process a single variant, correcting the answer if possible.

    Checks in order: arithmetic, physics, geometry, equations, etc.
    First match wins — returns immediately with corrected answer.
    """
    task = variant.get("task", "")
    original_answer = variant.get("answer", "")
    if not task:
        return variant

    # Normalize "null" string to actual None
    if isinstance(original_answer, str) and original_answer.strip().lower() in (
        "null", "none", "нет", "нет ответа", "n/a", "",
    ):
        variant["answer"] = None
        original_answer = None

    clean_lower = task.lower()
    new_answer = None

    # 1. Try arithmetic expression
    expr = _extract_arithmetic_expression(task)
    if expr:
        new_answer = _evaluate_arithmetic(expr)
        if new_answer is not None:
            logger.info("Arithmetic fix: %s = %s (was: %s)", expr, new_answer, original_answer)
            variant["answer"] = new_answer
            return variant

    # 2. Physics — LC oscillation (T=2π√(LC))
    if "контур" in clean_lower or "конденсатор" in clean_lower or "колебат" in clean_lower:
        t, _ = _calc_lc_period(task)
        if t is not None:
            new_answer = f"T={t:.4f} с"
            logger.info("LC fix: T=%s (was: %s)", new_answer, original_answer)
            variant["answer"] = new_answer
            return variant

    # 3. Physics — pendulum (T=2π√(L/g))
    if "маятник" in clean_lower or "нить" in clean_lower:
        t = _calc_pendulum_period(task)
        if t is not None:
            new_answer = f"T={t:.4f} с"
            logger.info("Pendulum fix: T=%s (was: %s)", new_answer, original_answer)
            variant["answer"] = new_answer
            return variant

    # 4. Physics — Ohm's law (I=U/R)
    if "сопротивлен" in clean_lower or "напряжен" in clean_lower or "ток" in clean_lower:
        i = _calc_ohms_law(task)
        if i is not None:
            new_answer = f"I={i:.2f} А"
            logger.info("Ohm fix: I=%s (was: %s)", new_answer, original_answer)
            variant["answer"] = new_answer
            return variant

    # 5. Physics — work/power (W=F×s)
    if "сил" in clean_lower and "расстояни" in clean_lower:
        w = _calc_work_power(task)
        if w is not None:
            new_answer = f"W={w:.2f} Дж"
            logger.info("Work fix: W=%s (was: %s)", new_answer, original_answer)
            variant["answer"] = new_answer
            return variant

    # 6. Geometry — right triangle
    if "прямоугольный" in clean_lower and "треугольник" in clean_lower:
        c = _calc_right_triangle(task)
        if c is not None:
            new_answer = f"c={c:.2f} см"
            logger.info("Triangle fix: c=%s (was: %s)", new_answer, original_answer)
            variant["answer"] = new_answer
            return variant

    # 7. Geometry — circle
    if "круг" in clean_lower or "окружност" in clean_lower or "радиус" in clean_lower:
        area, circ = _calc_circle(task)
        if area is not None:
            new_answer = f"S={area:.2f} см²"
            logger.info("Circle fix: S=%s (was: %s)", new_answer, original_answer)
            variant["answer"] = new_answer
            return variant

    # 8. Geometry — triangle area
    if "площад" in clean_lower and "треугольник" in clean_lower:
        area = _calc_triangle_area(task)
        if area is not None:
            new_answer = f"S={area:.2f} см²"
            logger.info("Triangle area fix: S=%s (was: %s)", new_answer, original_answer)
            variant["answer"] = new_answer
            return variant

    # 9. Geometry — trapezoid area
    if "площад" in clean_lower and "трапец" in clean_lower:
        area = _calc_trapezoid_area(task)
        if area is not None:
            new_answer = f"S={area:.2f} см²"
            logger.info("Trapezoid fix: S=%s (was: %s)", new_answer, original_answer)
            variant["answer"] = new_answer
            return variant

    # 10. Geometry — rectangle area
    if "площад" in clean_lower and "прямоуг" in clean_lower:
        area = _calc_rectangle_area(task)
        if area is not None:
            new_answer = str(int(area)) if area == int(area) else f"{area:.2f}"
            logger.info("Area fix: %s (was: %s)", new_answer, original_answer)
            variant["answer"] = new_answer
            return variant

    # 11. Try quadratic equation
    if "^2" in clean_lower or "²" in clean_lower:
        quad_answer = _solve_quadratic_simple(task)
        if quad_answer is not None:
            logger.info("Quadratic fix: %s (was: %s)", quad_answer, original_answer)
            variant["answer"] = quad_answer
            return variant

    # 12. Try linear equation
    if "уравн" in clean_lower or "решите" in clean_lower:
        var_name, solution = _solve_linear_equation(task)
        if solution is not None:
            new_answer = f"{var_name} = {solution:g}"
            logger.info("Equation fix: %s = %s (was: %s)", var_name, solution, original_answer)
            variant["answer"] = new_answer
            return variant

    # 13. Try percentage
    if "%" in task:
        pct_result = _calc_percentage(task)
        if pct_result is not None:
            new_answer = str(int(pct_result)) if pct_result == int(pct_result) else f"{pct_result:.2f}"
            logger.info("Percentage fix: %s (was: %s)", new_answer, original_answer)
            variant["answer"] = new_answer
            return variant

    # 14. Try distance/speed/time
    if "скорост" in clean_lower or "км/ч" in clean_lower:
        dist = _calc_distance(task)
        if dist is not None:
            new_answer = str(int(dist)) if dist == int(dist) else f"{dist:.2f}"
            logger.info("Distance fix: %s (was: %s)", new_answer, original_answer)
            variant["answer"] = new_answer
            return variant

    return variant


def postprocess_variants(variants: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Post-process all variants in a list."""
    return [postprocess_variant(dict(v)) for v in variants]
