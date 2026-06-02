"""
Semantic diff module: produces human-readable, block-level differences
between texts — much more useful for teachers than char-level LCS.

Categories of change:
  - numbers: numeric values replaced
  - names: proper nouns / people names swapped
  - context: scenario / setting changed (автомобиль→поезд)
  - instructions: verb commands swapped (вычислите→найдите)
  - order: sentences rearranged
  - synonyms: paraphrasing of existing content
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from typing import Any

# ============================================================
# Instruction verb dictionary (RU)
# ============================================================

_INSTRUCTION_VERBS = {
    "вычисл", "найдите", "найди", "решите", "реши", "определите",
    "определи", "докажите", "докажи", "составьте", "составь",
    "запишите", "запиши", "раскройте", "раскрой", "объясните",
    "объясни", "сравните", "сравни", "оцените", "оцени",
    "расскажите", "расскажи", "перечислите", "перечисли",
    "посчитай", "посчитайте", "рассчитай", "рассчитайте",
    "постройте", "построй", "изобразите", "изобрази",
    "укажите", "укажи", "докажите", "докажи",
}

# ============================================================
# Context word sets (RU)
# ============================================================

_CONTEXT_PAIRS = [
    # Transportation
    ("автомобил", "поезд"), ("автобус", "поезд"), ("самолёт", "вертолёт"),
    ("машин", "автомобил"), ("поезд", "автобус"),
    # Food
    ("яблок", "апельсин"), ("яблок", "груш"), ("морков", "картофел"),
    ("рубл", "доллар"), ("рубл", "евро"),
    # People
    ("аня", "борис"), ("маша", "петя"), ("иван", "мария"),
    ("ученик", "учениц"), ("учитель", "преподаватель"),
    # Units
    ("метров", "километр"), ("километр", "метров"),
    ("грамм", "килограмм"), ("килограмм", "тонн"),
    ("минут", "час"), ("час", "минут"),
]

# ============================================================
# Data structures
# ============================================================


@dataclass
class DiffBlock:
    """One semantic block of difference."""
    category: str           # numbers | names | context | instructions | order | synonyms
    source_text: str        # text from source
    variant_text: str       # text from variant
    description: str        # human-readable description


@dataclass
class SemanticDiffResult:
    source_text: str
    variant_text: str
    similarity: float
    total_words_source: int
    total_words_variant: int
    changed_words: int
    blocks: list[DiffBlock] = field(default_factory=list)


# ============================================================
# Tokenisation helpers
# ============================================================


def _tokenise(text: str) -> list[str]:
    """Split text into tokens keeping numbers and punctuation attached."""
    # Keep Russian and English words, numbers, and punctuation as separate tokens
    tokens = re.findall(r'[а-яёa-z]+|[0-9,.]+|[^\sа-яёa-zA-Z0-9]', text, re.IGNORECASE)
    return tokens


def _is_number(token: str) -> bool:
    return bool(re.match(r'^[0-9,.]+$', token))


def _is_instruction(token: str) -> bool:
    lower = token.lower()
    return any(verb in lower for verb in _INSTRUCTION_VERBS)


def _looks_like_name(token: str) -> bool:
    """Heuristic: capitalised short word that's not a sentence starter."""
    return bool(re.match(r'^[А-ЯЁ][а-яё]{1,15}$', token))


# ============================================================
# Block-level semantic diff
# ============================================================


def build_semantic_diff(source_text: str, variant_text: str) -> SemanticDiffResult:
    """
    Compare source and variant texts at a semantic block level.

    Returns structured diff with categorised change blocks.
    """
    source_tokens = _tokenise(source_text)
    variant_tokens = _tokenise(variant_text)

    # Word-level diff via SequenceMatcher
    matcher = difflib.SequenceMatcher(None, source_tokens, variant_tokens, autojunk=False)
    opcodes = matcher.get_opcodes()

    blocks: list[DiffBlock] = []
    changed_word_count = 0

    for tag, i1, i2, j1, j2 in opcodes:
        if tag == "equal":
            continue

        source_chunk = " ".join(source_tokens[i1:i2])
        variant_chunk = " ".join(variant_tokens[j1:j2])
        changed_word_count += max(i2 - i1, j2 - j1)

        # Classify the change
        category = _classify_change(source_tokens[i1:i2], variant_tokens[j1:j2])

        description = _describe_change(category, source_chunk, variant_chunk)

        blocks.append(DiffBlock(
            category=category,
            source_text=source_chunk,
            variant_text=variant_chunk,
            description=description,
        ))

    # Compute similarity
    total = max(len(source_tokens), len(variant_tokens), 1)
    similarity = round(1.0 - changed_word_count / total, 3)

    return SemanticDiffResult(
        source_text=source_text,
        variant_text=variant_text,
        similarity=max(0.0, similarity),
        total_words_source=len(source_tokens),
        total_words_variant=len(variant_tokens),
        changed_words=changed_word_count,
        blocks=blocks,
    )


def _classify_change(source_tokens: list[str], variant_tokens: list[str]) -> str:
    """Classify a change block into a semantic category."""
    src_lower = [t.lower() for t in source_tokens]
    var_lower = [t.lower() for t in variant_tokens]

    # Check for number changes
    src_numbers = [t for t in src_lower if _is_number(t)]
    var_numbers = [t for t in var_lower if _is_number(t)]
    if src_numbers or var_numbers:
        return "numbers"

    # Check for instruction verb changes
    src_instr = [t for t in src_lower if _is_instruction(t)]
    var_instr = [t for t in var_lower if _is_instruction(t)]
    if src_instr or var_instr:
        return "instructions"

    # Check for name changes
    src_names = [t for t in source_tokens if _looks_like_name(t)]
    var_names = [t for t in variant_tokens if _looks_like_name(t)]
    if src_names or var_names:
        return "names"

    # Check for context changes (keyword pairs)
    src_text = " ".join(src_lower)
    var_text = " ".join(var_lower)
    for word_a, word_b in _CONTEXT_PAIRS:
        a_in_src = word_a in src_text
        b_in_var = word_b in var_text
        a_in_var = word_a in var_text
        b_in_src = word_b in src_text
        if (a_in_src and b_in_var) or (a_in_var and b_in_src):
            return "context"

    # Check for order change — same tokens, different order
    if sorted(src_lower) == sorted(var_lower) and src_lower != var_lower:
        return "order"

    # Default: synonym / paraphrase change
    return "synonyms"


def _describe_change(category: str, source: str, variant: str) -> str:
    """Generate a human-readable description for a change block."""
    descriptions = {
        "numbers": f"Числа: «{source}» → «{variant}»",
        "instructions": f"Глагол-инструкция: «{source}» → «{variant}»",
        "names": f"Имя/название: «{source}» → «{variant}»",
        "context": f"Контекст: «{source}» → «{variant}»",
        "order": f"Перестановка: «{source}» → «{variant}»",
        "synonyms": f"Перефразирование: «{source}» → «{variant}»",
    }
    return descriptions.get(category, f"Изменение: «{source}» → «{variant}»")


# ============================================================
# Variation type compliance check
# ============================================================


def check_variation_compliance(
    source_text: str,
    variant_text: str,
    variation_types: list[str],
) -> dict[str, Any]:
    """
    Check whether the actual changes between source and variant
    match the requested variation types.

    Returns:
        {
            "requested": ["number_replace", ...],
            "detected": {"numbers": True, "context": False, ...},
            "compliance": [
                {"type": "number_replace", "applied": True, "detail": "..."},
                ...
            ],
            "unexpected": ["context_change"],  # changed but not requested
            "score": 80  # 0-100 compliance score
        }
    """
    diff = build_semantic_diff(source_text, variant_text)

    # Map variation types to change categories
    type_to_category = {
        "number_replace": "numbers",
        "order_change": "order",
        "synonym_replace": "synonyms",
        "context_change": "context",
        "name_unit_change": "names",
        "step_reorder": "order",  # also maps to order detection
    }

    # Detect which categories actually changed
    detected_categories = set()
    for block in diff.blocks:
        detected_categories.add(block.category)

    # Build compliance report
    compliance = []
    applied_count = 0
    total_requested = len(variation_types) if variation_types else 0

    for vtype in variation_types:
        category = type_to_category.get(vtype)
        if category is None:
            compliance.append({
                "type": vtype,
                "applied": False,
                "detail": "Не удалось определить тип вариации",
            })
            continue

        is_applied = category in detected_categories

        # For number_replace — more detailed check
        if vtype == "number_replace" and is_applied:
            numbers_changed = [
                b for b in diff.blocks if b.category == "numbers"
            ]
            detail = f"Найдено {len(numbers_changed)} групп(а) изменений чисел"
        else:
            blocks_of_type = [b for b in diff.blocks if b.category == category]
            detail = f"Обнаружено {len(blocks_of_type)} изменени(е/я)" if blocks_of_type else "Изменений не обнаружено"

        if is_applied:
            applied_count += 1
            compliance.append({
                "type": vtype,
                "applied": True,
                "detail": detail,
            })
        else:
            compliance.append({
                "type": vtype,
                "applied": False,
                "detail": f"Тип вариации «{vtype}» не применён",
            })

    # Detect unexpected changes (variations applied but not requested)
    requested_categories = {type_to_category.get(vt) for vt in variation_types if vt in type_to_category}
    unexpected = [
        cat for cat in detected_categories
        if cat not in requested_categories
        and cat != "synonyms"  # synonyms are always expected as a side effect
    ]

    # Score: how well applied types match requested
    if total_requested == 0:
        score = 100  # no specific types requested = auto mode, always passes
    else:
        score = round((applied_count / total_requested) * 100)

    return {
        "requested": variation_types,
        "detected": {
            cat: cat in detected_categories
            for cat in ["numbers", "names", "context", "instructions", "order", "synonyms"]
        },
        "compliance": compliance,
        "unexpected": unexpected,
        "score": score,
    }


# ============================================================
# Variant-vs-variant comparison (for the matrix hover)
# ============================================================


def compare_two_variants(
    variant_a: dict[str, Any],
    variant_b: dict[str, Any],
) -> dict[str, Any]:
    """
    Produce a detailed semantic comparison between two variants.
    Used for the hover/click detail in the comparison matrix.
    """
    text_a = variant_a.get("task", "")
    text_b = variant_b.get("task", "")

    diff = build_semantic_diff(text_a, text_b)

    # Summarise changes by category
    category_counts = {}
    for block in diff.blocks:
        category_counts[block.category] = category_counts.get(block.category, 0) + 1

    # Build summary description
    summary_parts = []
    for cat, count in sorted(category_counts.items(), key=lambda x: -x[1]):
        cat_labels = {
            "numbers": "чисел",
            "names": "имён",
            "context": "контекста",
            "instructions": "инструкций",
            "order": "порядка",
            "synonyms": "формулировок",
        }
        summary_parts.append(f"{count} измен. {cat_labels.get(cat, cat)}")

    summary = ", ".join(summary_parts) if summary_parts else "Минимальные различия"

    return {
        "variant_a": variant_a.get("number", 0),
        "variant_b": variant_b.get("number", 0),
        "similarity": diff.similarity,
        "summary": summary,
        "total_changes": len(diff.blocks),
        "blocks": [
            {
                "category": b.category,
                "source": b.source_text,
                "variant": b.variant_text,
                "description": b.description,
            }
            for b in diff.blocks[:10]  # Limit to first 10 for readability
        ],
        "answer_a": variant_a.get("answer"),
        "answer_b": variant_b.get("answer"),
    }
