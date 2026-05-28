"""
Comparison matrix module: builds a pairwise comparison of all generated variants.

For each pair (variant_i, variant_j), computes:
- Similarity score (0-1)
- Word-level differences
- Character-level differences  
- Changed concepts (numbers, names, context, etc.)
- Warnings if variants are too similar

This helps teachers verify that all variants are genuinely different
while maintaining the same difficulty level.
"""

from __future__ import annotations

import difflib
import re
from typing import Any


# ============================================================
# Text analysis helpers
# ============================================================


def _extract_numbers(text: str) -> list[str]:
    """Extract all numbers from text."""
    return re.findall(r'\d+(?:[.,]\d+)?', text)


def _extract_names(text: str) -> list[str]:
    """Extract proper names (capitalized words, typically Russian names)."""
    # Common Russian name patterns and capitalized words that aren't sentence starters
    name_pattern = r'(?<=[\s,;.!?—–])[А-ЯЁ][а-яё]{1,15}(?=\s)'
    return re.findall(name_pattern, text)


def _extract_context_words(text: str) -> set[str]:
    """Extract context-bearing words (nouns, excluding common function words)."""
    stop_words = {
        'задание', 'вариант', 'номер', 'ответ', 'решите', 'найдите',
        'вычислите', 'определите', 'докажите', 'the', 'a', 'an', 'is', 'are',
    }
    words = re.findall(r'[а-яёa-z]{4,}', text.lower())
    return set(w for w in words if w not in stop_words)


def _compute_word_diff(text1: str, text2: str) -> int:
    """Count word-level differences between two texts."""
    words1 = text1.split()
    words2 = text2.split()
    matcher = difflib.SequenceMatcher(None, words1, words2)
    return sum(size for tag, _, _, _, size in matcher.get_opcodes() if tag != 'equal')


def _compute_char_diff(text1: str, text2: str) -> int:
    """Count character-level differences between two texts."""
    return sum(1 for a, b in zip(text1, text2) if a != b) + abs(len(text1) - len(text2))


def _detect_changed_concepts(text1: str, text2: str) -> list[str]:
    """Detect what types of content were changed between two texts."""
    changes = []

    # Check for number changes
    numbers1 = set(_extract_numbers(text1))
    numbers2 = set(_extract_numbers(text2))
    if numbers1 != numbers2:
        changes.append("numbers")

    # Check for name changes
    names1 = set(_extract_names(text1))
    names2 = set(_extract_names(text2))
    if names1 != names2:
        changes.append("names")

    # Check for context changes
    context1 = _extract_context_words(text1)
    context2 = _extract_context_words(text2)
    context_diff = context1.symmetric_difference(context2)
    if len(context_diff) > len(context1) * 0.3:
        changes.append("context")

    # Check for structural changes (sentence order)
    sentences1 = [s.strip() for s in re.split(r'[.!?]+', text1) if len(s.strip()) > 10]
    sentences2 = [s.strip() for s in re.split(r'[.!?]+', text2) if len(s.strip()) > 10]
    if len(sentences1) >= 2 and len(sentences2) >= 2:
        set1 = set(sentences1)
        set2 = set(sentences2)
        # If most sentences are the same but in different order
        common = set1 & set2
        if len(common) > len(set1) * 0.5 and list(sentences1) != list(sentences2):
            changes.append("order")

    if not changes:
        changes.append("synonyms")  # If nothing specific changed, assume synonym replacement

    return changes


# ============================================================
# Pairwise comparison
# ============================================================


def compare_variant_pair(
    variant_i: dict[str, Any],
    variant_j: dict[str, Any],
    similarity_threshold: float = 0.85,
) -> dict[str, Any]:
    """
    Compare two variants and return detailed comparison data.

    Args:
        variant_i: First variant dict with 'number' and 'task' keys
        variant_j: Second variant dict with 'number' and 'task' keys
        similarity_threshold: Threshold above which variants are considered "too similar"

    Returns:
        Dict with similarity score, differences, changed concepts, and warnings.
    """
    text_i = variant_i.get("task", "")
    text_j = variant_j.get("task", "")

    # Compute similarity
    similarity = difflib.SequenceMatcher(None, text_i, text_j).ratio()

    # Compute differences
    word_diff = _compute_word_diff(text_i, text_j)
    char_diff = _compute_char_diff(text_i, text_j)

    # Detect changed concepts
    changed_concepts = _detect_changed_concepts(text_i, text_j)

    # Generate warning if too similar
    warning = None
    if similarity > similarity_threshold:
        warning = f"Варианты слишком похожи ({similarity * 100:.0f}% сходства)"

    return {
        "variant_i": variant_i.get("number", 0),
        "variant_j": variant_j.get("number", 0),
        "similarity_score": round(similarity, 3),
        "word_diff": word_diff,
        "char_diff": char_diff,
        "changed_concepts": changed_concepts,
        "warning": warning,
    }


# ============================================================
# Full comparison matrix
# ============================================================


def build_comparison_matrix(
    source_task: str,
    variants: list[dict[str, Any]],
    similarity_threshold: float = 0.85,
) -> dict[str, Any]:
    """
    Build a full comparison matrix for all variant pairs.

    Args:
        source_task: The original task text
        variants: List of variant dicts with 'number' and 'task' keys
        similarity_threshold: Threshold for "too similar" warning

    Returns:
        Dict with:
        - pairs: list of pairwise comparisons
        - average_similarity: mean similarity across all pairs
        - max_similarity: highest similarity score
        - min_similarity: lowest similarity score
        - has_warnings: bool indicating if any pair is too similar
        - warnings: list of warning strings
        - source_comparison: comparison of each variant vs source task
    """
    if len(variants) < 2:
        return {
            "pairs": [],
            "average_similarity": 1.0,
            "max_similarity": 1.0,
            "min_similarity": 1.0,
            "has_warnings": False,
            "warnings": [],
            "source_comparison": [],
        }

    pairs = []
    warnings = []

    # Compare each pair
    for i in range(len(variants)):
        for j in range(i + 1, len(variants)):
            comparison = compare_variant_pair(
                variants[i], variants[j], similarity_threshold
            )
            pairs.append(comparison)
            if comparison["warning"]:
                warnings.append(comparison["warning"])

    # Compute aggregate stats
    similarities = [p["similarity_score"] for p in pairs]
    average_similarity = sum(similarities) / len(similarities) if similarities else 0
    max_similarity = max(similarities) if similarities else 0
    min_similarity = min(similarities) if similarities else 0

    # Compare each variant vs source task
    source_comparison = []
    for variant in variants:
        text = variant.get("task", "")
        similarity = difflib.SequenceMatcher(None, source_task, text).ratio()
        source_comparison.append({
            "variant_number": variant.get("number", 0),
            "similarity_to_source": round(similarity, 3),
            "word_count": len(text.split()),
            "source_word_count": len(source_task.split()),
        })

    return {
        "pairs": pairs,
        "average_similarity": round(average_similarity, 3),
        "max_similarity": round(max_similarity, 3),
        "min_similarity": round(min_similarity, 3),
        "has_warnings": len(warnings) > 0,
        "warnings": warnings,
        "source_comparison": source_comparison,
    }
