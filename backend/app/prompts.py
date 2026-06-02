"""
Prompts for LLM-based task variant generation with structured JSON output.

Design principles:
1. SYSTEM_PROMPT — role + output format + CORE RULE (solve before answering)
2. Pydantic schemas injected into prompts as JSON schemas
3. Generation prompt — structured steps: analyse → solve → vary → format
4. Regeneration prompt — focused on creating ONE new variant
5. Validation prompt — structured quality assessment with schema
6. Variation instructions — specific, actionable, with examples
"""

import json
from typing import Any

from app.schemas import LLMGenerationResponse, LLMRegenerationResponse, LLMValidationResponse
from app.schemas import VARIATION_TYPES

_Q = '"'  # reusable double-quote char for f-string escaping


# ============================================================
# Helpers: JSON schema injection for reliable LLM output
# ============================================================

def _json_schema(model_class) -> str:
    """Return a compact JSON example of a Pydantic model's schema.

    Instead of a full JSON Schema (which LLMs often struggle with), we generate
    a human-friendly example with placeholder values. This is much easier for
    LLMs to follow and produces fewer structural errors.
    """
    schema = model_class.model_json_schema()
    example = _schema_to_example(schema, schema.get("$defs", {}))
    return json.dumps(example, ensure_ascii=False, indent=2)


def _schema_to_example(schema: dict, defs: dict, depth: int = 0) -> Any:
    """Convert a JSON Schema to a concrete example with placeholder values."""
    if depth > 5:
        return "..."

    # Handle $ref references
    if "$ref" in schema:
        ref_path = schema["$ref"]
        # Typical ref: "#/$defs/SomeClass"
        if ref_path.startswith("#/$defs/"):
            ref_name = ref_path.split("/")[-1]
            if ref_name in defs:
                return _schema_to_example(defs[ref_name], defs, depth + 1)
        return "..."

    # Handle array
    if schema.get("type") == "array":
        items = schema.get("items", {})
        if "$ref" in items:
            ref_path = items["$ref"]
            if ref_path.startswith("#/$defs/"):
                ref_name = ref_path.split("/")[-1]
                if ref_name in defs:
                    return [_schema_to_example(defs[ref_name], defs, depth + 1)]
        return []

    # Handle object
    if schema.get("type") == "object":
        props = schema.get("properties", {})
        result = {}
        for key, prop_schema in props.items():
            if "$ref" in prop_schema:
                ref_path = prop_schema["$ref"]
                if ref_path.startswith("#/$defs/"):
                    ref_name = ref_path.split("/")[-1]
                    if ref_name in defs:
                        result[key] = _schema_to_example(defs[ref_name], defs, depth + 1)
                else:
                    result[key] = _schema_to_example(prop_schema, defs, depth + 1)
            elif prop_schema.get("type") == "array":
                result[key] = _schema_to_example(prop_schema, defs, depth + 1)
            elif prop_schema.get("type") == "object":
                result[key] = _schema_to_example(prop_schema, defs, depth + 1)
            else:
                result[key] = _scalar_example(prop_schema)
        return result

    # Handle scalar
    return _scalar_example(schema)


def _scalar_example(schema: dict) -> Any:
    """Return a placeholder value for a scalar JSON Schema type."""
    schema_type = schema.get("type")
    if schema_type == "string":
        return "..."
    if schema_type == "integer":
        return 0
    if schema_type == "number":
        return 0.0
    if schema_type == "boolean":
        return True
    if schema_type == "null":
        return None
    if schema_type == "array":
        return []
    if schema_type == "object":
        return {}
    return "..."



# ============================================================
# SYSTEM PROMPT — concise, focused on role and structured output
# ============================================================

SYSTEM_PROMPT = (
    "Ты — опытный учитель-методист и математик. Создаёшь варианты школьных заданий, "
    "точно сохраняя тип, дидактическую цель и уровень сложности.\n\n"
    "КРИТИЧЕСКИЕ ПРАВИЛА (нарушение = неправильный ответ):\n"
    "1. Для КАЖДОГО варианта сначала РЕШИ задание ПОЛНОСТЬЮ, потом запиши ответ.\n"
    "2. Для арифметики считай каждое действие ОТДЕЛЬНО и записывай промежуточные результаты.\n"
    "   Пример: 252 ÷ 7 + 18 × 12 = 36 + 216 = 252. Ответ: 252.\n"
    "3. Для уравнений — вырази неизвестное и ПОДСТАВЬ обратно для проверки.\n"
    "   Пример: 3x + 5 = 20 → x = 5 → 3×5 + 5 = 20 ✓. Ответ: 5.\n"
    "4. Для формул (S=a×b, T=2π√(LC) и т.д.) — подставь числа и вычисли.\n"
    "   Пример: T=2×3.14×√(0.3×80×10⁻⁶) = 2×3.14×0.0049 = 0.0308 с.\n"
    "5. В поле answer пиши ТОЛЬКО итоговый ответ (число или краткий текст), без решения.\n"
    "6. Если в задании есть формулы ($...$ или $$...$$) — сохраняй LaTeX-синтаксис.\n\n"
    "ЗАПРЕЩЕНО:\n"
    "- Не округляй без указания точности.\n"
    "- Не пропускай единицы измерения, если они есть в условии.\n"
    "- Не пиши 'примерно' в ответе — дай точное значение или округли до разумного.\n\n"
    "Формат ответа — СТРОГО JSON, без markdown-обёрток и пояснений.\n"
    "Соблюдай JSON-схему, переданную в промпте. Все поля обязательны."
)


# ============================================================
# Variation type instructions — specific and actionable
# ============================================================

VARIATION_INSTRUCTIONS = {
    "number_replace": (
        "ЗАМЕНА ЧИСЕЛ И ВЕЛИЧИН.\n"
        "    • Замени ВСЕ числа в условии на другие, того же порядка и типа.\n"
        "    • Сохрани тип операций: если в оригинале сложение и умножение — в варианте тоже.\n"
        "    • Новые числа должны давать КОРРЕКТНЫЙ ответ (целый или простой дробный).\n"
        "    • НЕ меняй структуру выражения, имена переменных, тип формулы.\n"
        "    • Пример: «25 + 17 × 3» → «34 + 26 × 2» (другие числа, та же структура)."
    ),
    "order_change": (
        "ПЕРЕСТАНОВКА ЭЛЕМЕНТОВ УСЛОВИЯ.\n"
        "    • Переставь порядок слагаемых, множителей, условий в системе, пунктов списка.\n"
        "    • Переставь варианты ответов в тестовых заданиях.\n"
        "    • Логика, результат и способ решения должны остаться прежними.\n"
        "    • Пример: «Найди x: 3x + 5 = 20» → «Найди x: 5 + 3x = 20» (порядок слагаемых)."
    ),
    "synonym_replace": (
        "СИНОНИМИЧЕСКАЯ ЗАМЕНА ФОРМУЛИРОВОК.\n"
        "    • Замени глаголы-инструкции: «вычислите» → «найдите значение», «решите» → «определите корни».\n"
        "    • Замени описательные слова: «прямоугольник» → «четырёхугольник с прямыми углами».\n"
        "    • НЕ трогай математические термины, формулы, числа, имена переменных.\n"
        "    • НЕ меняй длину задания существенно (±15% слов).\n"
        "    • Пример: «Вычислите периметр квадрата со стороной 5 см» → «Найдите сумму длин сторон квадрата, если его сторона равна 5 см»."
    ),
    "context_change": (
        "ЗАМЕНА КОНТЕКСТА / СЮЖЕТА.\n"
        "    • Замени бытовую ситуацию на другую с теми же математическими отношениями.\n"
        "    • Примеры замен: яблоки → апельсины, поезд → автобус, ученик → рабочий, магазин → склад.\n"
        "    • Сохрани ВСЕ числа, операции и логику — меняй только обёртку.\n"
        "    • НЕ меняй тип задачи: если это задача на движение — контекст остаётся про движение.\n"
        "    • Пример: «Автомобиль ехал 3 ч со скоростью 60 км/ч» → «Поезд шёл 3 ч со скоростью 60 км/ч»."
    ),
    "name_unit_change": (
        "ЗАМЕНА ИМЁН, НАЗВАНИЙ, ЕДИНИЦ ИЗМЕРЕНИЯ.\n"
        "    • Замени имена: Аня → Борис, Москва → Санкт-Петербург.\n"
        "    • Замени единицы: метры → километры, рубли → доллары, кг → тонны.\n"
        "    • При смене единиц ОБЯЗАТЕЛЬНО пересчитай числа: 1000 м → 1 км.\n"
        "    • НЕ усложняй и НЕ упрощай задачу сменой единиц.\n"
        "    • Пример: «Аня купила 3 кг яблок по 150 руб/кг» → «Борис купил 3 кг апельсинов по 180 руб/кг»."
    ),
    "step_reorder": (
        "ПЕРЕСТАНОВКА ШАГОВ В МНОГОШАГОВОМ ЗАДАНИИ.\n"
        "    • Если задание содержит несколько шагов или подпунктов — измени их порядок.\n"
        "    • Логика решения должна позволять решать в любом порядке.\n"
        "    • Для одношаговых заданий этот тип вариации не применяется.\n"
        "    • Пример: «а) Найди периметр. б) Найди площадь» → «а) Найди площадь. б) Найди периметр»."
    ),
}


def _build_variation_block(variation_types: list[str]) -> str:
    """Build variation instructions block for the prompt."""
    if not variation_types:
        lines = [
            "=== СТРАТЕГИЯ ВАРИАЦИИ (применяй ВСЕ подходящие типы) ===",
            "",
        ]
        for key, instruction in VARIATION_INSTRUCTIONS.items():
            lines.append(f"  [{key}]")
            lines.append(f"    {instruction}")
            lines.append("")
        lines.append(
            "Для КАЖДОГО варианта комбинируй НЕСКОЛЬКО типов вариации. "
            "Один вариант может менять числа + контекст, другой — порядок + синонимы. "
            "Чем больше типов задействовано, тем разнообразнее варианты."
        )
        return "\n".join(lines)

    lines = [
        "=== СТРАТЕГИЯ ВАРИАЦИИ (применяй ТОЛЬКО выбранные типы) ===",
        "",
    ]
    for key in variation_types:
        if key in VARIATION_INSTRUCTIONS:
            lines.append(f"  [{key}]")
            lines.append(f"    {VARIATION_INSTRUCTIONS[key]}")
            lines.append("")

    excluded = [k for k in VARIATION_TYPES if k not in variation_types]
    if excluded:
        excluded_names = {
            "number_replace": "замена чисел",
            "order_change": "перестановка элементов",
            "synonym_replace": "синонимическая замена",
            "context_change": "замена контекста",
            "name_unit_change": "замена имён/единиц",
            "step_reorder": "перестановка шагов",
        }
        excluded_labels = [excluded_names.get(k, k) for k in excluded]
        lines.append(
            f"НЕ применяй: {', '.join(excluded_labels)}. "
            "Остальные элементы задания оставь БЕЗ ИЗМЕНЕНИЙ."
        )

    return "\n".join(lines)


def _wrap_task(text: str) -> str:
    return f"{_Q * 3}\n{text}\n{_Q * 3}"


# ============================================================
# Main generation prompt — with JSON schema
# ============================================================

def build_generation_prompt(
    source_task: str,
    subject: str,
    grade_level: str,
    variants_count: int,
    with_answers: bool,
    variation_types: list[str] | None = None,
) -> str:
    """Build the prompt for generating N variants of a task.

    The prompt includes a JSON schema extracted from the LLMGenerationResponse
    Pydantic model so the LLM knows exactly what structure to return.
    """
    answers_block = (
        'Для каждого варианта включи поле "answer" — ПРАВИЛЬНЫЙ ОТВЕТ.\n'
        "ВАЖНО: СНАЧАЛА самостоятельно реши задание, ПРОВЕРЬ ответ подстановкой, "
        "и только затем запиши ИТОГОВЫЙ ОТВЕТ в поле answer.\n"
        "• Если задание — одно подзадание — answer: строка (число или краткий текст).\n"
        "• Если задание — несколько подзаданий — answer: массив строк.\n"
        "Не пиши пошаговое решение в ответе — только результат."
        if with_answers
        else 'Для каждого варианта верни поле "answer" со значением null.'
    )

    variation_block = _build_variation_block(variation_types or [])
    wrapped = _wrap_task(source_task)
    schema = _json_schema(LLMGenerationResponse)

    return f"""Создай {variants_count} вариантов школьного задания.

ИСХОДНОЕ ЗАДАНИЕ:
{wrapped}

ПРЕДМЕТ: {subject}
КЛАСС: {grade_level}

═══════════════════════════════════════════════
ИНСТРУКЦИЯ ПО СОЗДАНИЮ ВАРИАНТОВ
═══════════════════════════════════════════════

Каждый вариант — это ОТДЕЛЬНОЕ задание, которое:
  • Имеет тот же ТИП задания, что и исходное (задача, упражнение, вопрос, тест).
  • Решается тем же СПОСОБОМ и требует того же ОБЪЁМА операций.
  • Соответствует уровню сложности для класса {grade_level}.
  • Самостоятелен и понятен без контекста других вариантов.

{variation_block}

═══════════════════════════════════════════════
ОТВЕТЫ
═══════════════════════════════════════════════
{answers_block}

═══════════════════════════════════════════════
АЛГОРИТМ ДЛЯ КАЖДОГО ВАРИАНТА
═══════════════════════════════════════════════
  1) Скопируй структуру исходного задания.
  2) Примени указанные выше типы вариации.
  3) РЕШИ полученное задание. Если это арифметика — считай каждое действие отдельно.
  4) ПРОВЕРЬ: подставь ответ обратно в условие — должно получиться верное равенство.
  5) В поле answer запиши ТОЛЬКО итоговый ответ (без решения).
  6) Если проверка не прошла — пересчитай заново.

═══════════════════════════════════════════════
ФОРМАТ ОТВЕТА — СТРОГО JSON
═══════════════════════════════════════════════

Верни ТОЛЬКО JSON без markdown-обёрток и пояснений.
Соблюдай следующую JSON-схему:

{schema}

Ровно {variants_count} элементов в массиве variants.
""".strip()


# ============================================================
# Single variant regeneration prompt — with JSON schema
# ============================================================

def build_single_variant_regeneration_prompt(
    source_task: str,
    subject: str,
    grade_level: str,
    existing_variants: list[dict],
    variant_number: int,
    with_answers: bool,
    variation_types: list[str] | None = None,
) -> str:
    """Build the prompt for regenerating a single variant.

    Uses LLMRegenerationResponse schema for structured output.
    """
    answers_block = (
        'Включи поле "answer" — ПРАВИЛЬНЫЙ ОТВЕТ.\n'
        "ВАЖНО: СНАЧАЛА реши задание, ПРОВЕРЬ ответ подстановкой, "
        "затем запиши ИТОГОВЫЙ ОТВЕТ.\n"
        "• Если задание — одно подзадание — answer: строка.\n"
        "• Если задание — несколько подзаданий — answer: массив строк.\n"
        "Не пиши пошаговое решение в ответе — только результат."
        if with_answers
        else 'Верни поле "answer" со значением null.'
    )

    existing_list = "\n".join(
        f"  Вариант {v['number']}: {v['task']}" for v in existing_variants
    )

    old_task = ""
    for v in existing_variants:
        if v["number"] == variant_number:
            old_task = v["task"]
            break

    old_note = ""
    if old_task:
        old_note = (
            f"\nЗАМЕНИТЬ вариант №{variant_number}:\n"
            f"{_Q}{old_task}{_Q}\n"
            f"Новый вариант должен отличаться от этого."
        )

    variation_block = _build_variation_block(variation_types or [])
    wrapped = _wrap_task(source_task)
    schema = _json_schema(LLMRegenerationResponse)

    return f"""Замени ОДИН вариант в наборе, остальные не трогай.

ИСХОДНОЕ ЗАДАНИЕ:
{wrapped}

ПРЕДМЕТ: {subject}   КЛАСС: {grade_level}   ВАРИАНТ: №{variant_number}

СУЩЕСТВУЮЩИЕ ВАРИАНТЫ (не меняй их):
{existing_list}
{old_note}

═══════════════════════════════════════════════
СТРАТЕГИЯ ВАРИАЦИИ
═══════════════════════════════════════════════
{variation_block}

{answers_block}

АЛГОРИТМ:
  1) Возьми структуру исходного задания.
  2) Примени указанные выше типы вариации.
  3) РЕШИ задание. Для арифметики — считай каждое действие отдельно.
  4) ПРОВЕРЬ: подставь ответ обратно — должно получиться верное равенство.
  5) В поле answer запиши ТОЛЬКО итоговый ответ (строка или массив строк для подзаданий).
  6) Если проверка не прошла — пересчитай заново.

═══════════════════════════════════════════════
ФОРМАТ ОТВЕТА — СТРОГО JSON
═══════════════════════════════════════════════

Верни ТОЛЬКО JSON без markdown-обёрток и пояснений.
Соблюдай следующую JSON-схему:

{schema}
""".strip()


# ============================================================
# Validation prompt — with JSON schema
# ============================================================

VALIDATION_PROMPT_TEMPLATE = (
    "Ты — опытный методист и учитель. Тебе нужно оценить качество сгенерированных вариантов школьного задания.\n\n"
    "ИСХОДНОЕ ЗАДАНИЕ:\n"
    '{source_task}\n\n'
    "ВАРИАНТЫ ДЛЯ ПРОВЕРКИ:\n"
    "{variants_text}\n\n"
    "ОЦЕНИ СЛЕДУЮЩИЕ КРИТЕРИИ:\n\n"
    "1. РЕШАЕМОСТЬ: Каждый вариант должен быть решаемым (иметь однозначный ответ или чёткий способ решения).\n\n"
    "2. СООТВЕТСТВИЕ СЛОЖНОСТИ: Все варианты должны иметь одинаковую сложность с исходным заданием. Не должно быть ни упрощённых, ни усложнённых вариантов.\n\n"
    "3. СОХРАНЕНИЕ ТИПА ЗАДАНИЯ: Тип задания (задача, упражнение, тест и т.д.) должен совпадать с исходным.\n\n"
    "4. РАЗНООБРАЗИЕ: Варианты должны быть достаточно разными, чтобы исключить списывание, но одинаковыми по сложности.\n\n"
    "5. КОРРЕКТНОСТЬ ОТВЕТОВ: Ответы должны быть правильными и соответствовать заданиям.\n\n"
    "═══════════════════════════════════════════════\n"
    "ФОРМАТ ОТВЕТА — СТРОГО JSON\n"
    "═══════════════════════════════════════════════\n\n"
    "Верни ТОЛЬКО JSON без markdown-обёрток и пояснений.\n"
    "Соблюдай следующую JSON-схему:\n\n"
    "{schema}\n"
)


def build_validation_prompt(source_task: str, variants: list[dict]) -> str:
    """Build the validation prompt with a JSON schema.

    Uses LLMValidationResponse schema for structured output.
    """
    lines = []
    for v in variants:
        lines.append(f"\nВариант {v.get('number', '?')}:")
        lines.append(f"  Задание: {v.get('task', '')}")
        if v.get('answer'):
            lines.append(f"  Ответ: {v.get('answer', '')}")
    variants_text = "\n".join(lines)

    schema = _json_schema(LLMValidationResponse)

    return VALIDATION_PROMPT_TEMPLATE.format(
        source_task=source_task,
        variants_text=variants_text,
        schema=schema,
    )


def build_validation_system_prompt() -> str:
    """Build the system prompt for validation calls."""
    return (
        "Ты — опытный методист и учитель. Оценивай качество заданий "
        "объективно, строго и подробно. "
        "Верни результат ТОЛЬКО в JSON без markdown-обёрток и пояснений."
    )
