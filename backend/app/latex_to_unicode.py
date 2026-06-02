r"""
LaTeX → Unicode converter for DOCX/PDF export.

Converts simple LaTeX math expressions into readable Unicode text
that renders correctly in word processors and PDFs.

Supported:
- Greek letters: \alpha, \beta, \gamma, \pi, \Delta, etc.
- Operators: \times, \div, \pm, \leq, \geq, \neq, \approx, \cdot, \infty
- Relations: \sum, \int, \partial, \nabla, \sqrt
- Superscripts: x^2, x^{n+1}
- Subscripts: a_1, a_{n+1}, a_i
- Fractions: \frac{a}{b} → a⁄b
- Delimiters: \left( \right) → ( )
"""

from __future__ import annotations

import re


# ============================================================
# Unicode mappings
# ============================================================

GREEK_LETTERS: dict[str, str] = {
    "alpha": "α",
    "beta": "β",
    "gamma": "γ",
    "delta": "δ",
    "epsilon": "ε",
    "varepsilon": "ε",
    "zeta": "ζ",
    "eta": "η",
    "theta": "θ",
    "vartheta": "ϑ",
    "iota": "ι",
    "kappa": "κ",
    "lambda": "λ",
    "mu": "μ",
    "nu": "ν",
    "xi": "ξ",
    "pi": "π",
    "rho": "ρ",
    "sigma": "σ",
    "tau": "τ",
    "upsilon": "υ",
    "phi": "φ",
    "varphi": "φ",
    "chi": "χ",
    "psi": "ψ",
    "omega": "ω",
    "Gamma": "Γ",
    "Delta": "Δ",
    "Theta": "Θ",
    "Lambda": "Λ",
    "Xi": "Ξ",
    "Pi": "Π",
    "Sigma": "Σ",
    "Upsilon": "Υ",
    "Phi": "Φ",
    "Psi": "Ψ",
    "Omega": "Ω",
}

SUPERSCRIPTS: dict[str, str] = {
    "0": "⁰", "1": "¹", "2": "²", "3": "³",
    "4": "⁴", "5": "⁵", "6": "⁶", "7": "⁷",
    "8": "⁸", "9": "⁹",
    "+": "⁺", "-": "⁻", "=": "⁼",
    "(": "⁽", ")": "⁾",
    # Letters for common math notation
    "a": "ᵃ", "b": "ᵇ", "c": "ᶜ", "d": "ᵈ",
    "e": "ᵉ", "f": "ᶠ", "g": "ᵍ", "h": "ʰ",
    "i": "ⁱ", "j": "ʲ", "k": "ᵏ", "l": "ˡ",
    "m": "ᵐ", "n": "ⁿ", "o": "ᵒ", "p": "ᵖ",
    "q": "ᵠ", "r": "ʳ", "s": "ˢ", "t": "ᵗ",
    "u": "ᵘ", "v": "ᵛ", "w": "ʷ", "x": "ˣ",
    "y": "ʸ", "z": "ᶻ",
}

SUBSCRIPTS: dict[str, str] = {
    "0": "₀", "1": "₁", "2": "₂", "3": "₃",
    "4": "₄", "5": "₅", "6": "₆", "7": "₇",
    "8": "₈", "9": "₉",
    "+": "₊", "-": "₋", "=": "₌",
    "(": "₍", ")": "₎",
    "a": "ₐ", "b": "բ", "c": "꜀", "d": "ₔ",
    "e": "ₑ", "f": "բ", "g": "₉", "h": "ₕ",
    "i": "ᵢ", "j": "ⱼ", "k": "ₖ", "l": "ₗ",
    "m": "ₘ", "n": "ₙ", "o": "ₒ", "p": "ₚ",
    "q": "զ", "r": "ᵣ", "s": "ₛ", "t": "ₜ",
    "u": "ᵤ", "v": "ᵥ", "w": "w", "x": "ₓ",
}

MATH_SYMBOLS: dict[str, str] = {
    "times": "×", "div": "÷", "pm": "±", "mp": "∓",
    "cdot": "·",
    "leq": "≤", "le": "≤", "geq": "≥", "ge": "≥",
    "neq": "≠", "ne": "≠",
    "approx": "≈", "equiv": "≡", "sim": "∼", "simeq": "≃", "cong": "≅",
    "propto": "∝", "infty": "∞",
    "partial": "∂", "nabla": "∇",
    "forall": "∀", "exists": "∃", "nexists": "∄",
    "in": "∈", "notin": "∉", "ni": "∋",
    "subset": "⊂", "supset": "⊃", "subseteq": "⊆", "supseteq": "⊇",
    "cup": "∪", "cap": "∩",
    "emptyset": "∅", "varnothing": "∅",
    "rightarrow": "→", "to": "→",
    "leftarrow": "←", "from": "←",
    "Rightarrow": "⇒", "Leftarrow": "⇐",
    "leftrightarrow": "↔",
    "uparrow": "↑", "downarrow": "↓",
    "sum": "∑", "prod": "∏", "int": "∫", "oint": "∮",
    "sqrt": "√",
    "lim": "lim", "log": "log", "ln": "ln",
    "sin": "sin", "cos": "cos", "tan": "tan",
    "cot": "cot", "sec": "sec", "csc": "csc",
    "arcsin": "arcsin", "arccos": "arccos", "arctan": "arctan",
    "angle": "∠", "triangle": "△", "square": "□",
    "circ": "∘", "bullet": "•", "star": "⋆",
    "dots": "…", "cdots": "⋯", "ldots": "…",
    "vdots": "⋮", "ddots": "⋱",
    "prime": "′",
    "langle": "〈", "rangle": "〉",
    "lceil": "⌈", "rceil": "⌉", "lfloor": "⌊", "rfloor": "⌋",
    "deg": "°",
    "colon": ":", "mid": "∣", "parallel": "∥",
}


# ============================================================
# Helper functions
# ============================================================

def _to_superscript(text: str) -> str:
    """Convert text to superscript Unicode characters."""
    return "".join(SUPERSCRIPTS.get(ch, ch) for ch in text)


def _to_subscript(text: str) -> str:
    """Convert text to subscript Unicode characters."""
    return "".join(SUBSCRIPTS.get(ch, ch) for ch in text)


def _extract_braced(text: str, start: int) -> tuple[str, int]:
    """
    Extract content between matching braces starting at `start`.
    Returns (content, end_index) where end_index is the position of
    the closing brace.
    """
    depth = 1
    i = start
    while i < len(text) and depth > 0:
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
        i += 1
    return text[start : i - 1], i - 1


# ============================================================
# Formula conversion
# ============================================================

def _convert_formula(text: str) -> str:
    r"""
    Convert a LaTeX formula (without $ delimiters) to Unicode.

    Pipeline:
    1. \frac{a}{b} → a⁄b
    2. \sqrt{...} → √(...)
    3. \cmd → Unicode symbol
    4. x^{...} / x^n → superscripts
    5. x_{...} / x_n → subscripts
    """
    result = text

    # --- Step 1: Fractions ---
    result = _replace_fractions(result)

    # --- Step 2: Square roots ---
    result = _replace_sqrts(result)

    # --- Step 3: Math symbols & Greek letters ---
    result = _replace_symbols(result)

    # --- Step 4: Superscripts ---
    result = _replace_superscripts(result)

    # --- Step 5: Subscripts ---
    result = _replace_subscripts(result)

    # Clean up multiple spaces
    result = re.sub(r"  +", " ", result).strip()
    return result


def _replace_fractions(text: str) -> str:
    r"""Replace \frac{num}{den} with num⁄den (supports nesting)."""
    result = []
    i = 0
    while i < len(text):
        if text[i:i+6] == "\\frac{":
            num, num_end = _extract_braced(text, i + 6)
            if num_end + 1 < len(text) and text[num_end + 1] == "{":
                den, den_end = _extract_braced(text, num_end + 2)
                result.append(num + "\u2044" + den)
                i = den_end + 1
                continue
        result.append(text[i])
        i += 1
    return "".join(result)


def _replace_sqrts(text: str) -> str:
    r"""Replace \sqrt{...} with √(...)."""
    result = []
    i = 0
    while i < len(text):
        if text[i:i+6] == "\\sqrt{":
            content, end = _extract_braced(text, i + 6)
            # Wrap multi-char content in parens for clarity
            if len(content) > 1:
                result.append("√(" + content + ")")
            else:
                result.append("√" + content)
            i = end + 1
            continue
        # Check for \sqrt[n]{x} form
        if text[i:i+5] == "\\sqrt" and i + 5 < len(text) and text[i+5] == "{":
            # This is actually \sqrt{n}{x} which is unusual but handle it
            pass
        result.append(text[i])
        i += 1
    return "".join(result)


def _replace_symbols(text: str) -> str:
    """Replace LaTeX backslash commands with Unicode equivalents."""
    result = []
    i = 0
    while i < len(text):
        if text[i] == "\\" and i + 1 < len(text) and text[i+1].isalpha():
            j = i + 1
            while j < len(text) and text[j].isalpha():
                j += 1
            cmd = text[i+1:j]

            if cmd in GREEK_LETTERS:
                result.append(GREEK_LETTERS[cmd])
            elif cmd in MATH_SYMBOLS:
                result.append(MATH_SYMBOLS[cmd])
            elif cmd in ("left", "right", "big", "Big", "bigg", "Bigg"):
                # Sizing commands — skip the command itself
                pass
            elif cmd in (",", ";", " ", "!", "quad", "qquad"):
                result.append(" ")
            elif cmd == "text":
                if i + 4 < len(text) and text[i+4] == "{":
                    content, end = _extract_braced(text, i + 5)
                    result.append(content)
                    i = end
                else:
                    result.append("\\" + cmd)
            elif cmd in ("mathrm", "mathbf", "mathit", "mathsf",
                          "mathtt", "textrm", "textbf", "textit"):
                if j < len(text) and text[j] == "{":
                    content, end = _extract_braced(text, j + 1)
                    result.append(content)
                    i = end
                else:
                    result.append("\\" + cmd)
            else:
                # Unknown command — keep as-is
                result.append("\\" + cmd)

            i = j
        else:
            result.append(text[i])
            i += 1
    return "".join(result)


def _replace_superscripts(text: str) -> str:
    """
    Replace ^{...} and ^N patterns with Unicode superscripts.
    Processes iteratively to handle nesting like x^{a^{b}}.
    """
    max_iterations = 10
    for _ in range(max_iterations):
        new_text = re.sub(
            r"(\S?)\^\{([^{}]*)\}",
            lambda m: m.group(1) + _to_superscript(m.group(2)),
            text,
        )
        if new_text == text:
            break
        text = new_text

    # Handle simple ^digits (e.g. x^123)
    text = re.sub(
        r"([a-zA-Zа-яА-ЯёЁ0-9])\^(\d+)",
        lambda m: m.group(1) + _to_superscript(m.group(2)),
        text,
    )

    # Handle simple ^letter (e.g. x^n, x^m)
    text = re.sub(
        r"([a-zA-Zа-яА-ЯёЁ])\^([a-zA-Zа-яА-ЯёЁ])\b",
        lambda m: m.group(1) + _to_superscript(m.group(2)),
        text,
    )

    return text


def _replace_subscripts(text: str) -> str:
    """
    Replace _{...} and _N patterns with Unicode subscripts.
    """
    max_iterations = 10
    for _ in range(max_iterations):
        new_text = re.sub(
            r"(\S?)_\{([^{}]*)\}",
            lambda m: m.group(1) + _to_subscript(m.group(2)),
            text,
        )
        if new_text == text:
            break
        text = new_text

    # Handle simple _N (single digit or letter)
    text = re.sub(
        r"([a-zA-Zа-яА-ЯёЁ])_(\d+)",
        lambda m: m.group(1) + _to_subscript(m.group(2)),
        text,
    )

    # Handle single-letter subscript
    text = re.sub(
        r"([a-zA-Zа-яА-ЯёЁ])_([a-z])",
        lambda m: m.group(1) + _to_subscript(m.group(2)),
        text,
    )

    return text


# ============================================================
# Public API
# ============================================================

def convert_latex_to_unicode(text: str) -> str:
    """
    Convert all LaTeX math in text to Unicode.

    Handles:
    - Inline math: $...$
    - Display math: $$...$$
    - Raw LaTeX commands outside $...$ (left as-is for readability)

    Examples:
        convert_latex_to_unicode("Найдите $x^2 + 3$")
        → 'Найдите x² + 3'

        convert_latex_to_unicode("$\\frac{1}{2}$")
        → '1⁄2'

        convert_latex_to_unicode("$\\sqrt{a^2 + b^2}$")
        → '√(a² + b²)'

        convert_latex_to_unicode("$\\pi r^2$")
        → 'πr²'
    """
    if not text:
        return ""

    result = []
    i = 0

    while i < len(text):
        # Display math: $$...$$
        if text[i:i+2] == "$$":
            end = text.find("$$", i + 2)
            if end != -1:
                formula = text[i+2:end]
                result.append("\n" + _convert_formula(formula) + "\n")
                i = end + 2
                continue
            result.append(text[i])
            i += 1
            continue

        # Inline math: $...$
        if text[i] == "$":
            end = text.find("$", i + 1)
            if end != -1:
                formula = text[i+1:end]
                result.append(_convert_formula(formula))
                i = end + 1
                continue
            result.append(text[i])
            i += 1
            continue

        result.append(text[i])
        i += 1

    return "".join(result)


def strip_latex_delimiters(text: str) -> str:
    """
    Legacy function: just remove $ delimiters.
    Kept for backward compatibility.
    Use convert_latex_to_unicode() for pretty output.
    """
    if not text:
        return ""
    text = re.sub(r"\$\$([^$]+)\$\$", r"\1", text)
    text = re.sub(r"\$([^\$]*)\$", r"\1", text)
    return text
