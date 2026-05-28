"""Utilities for parsing uploaded files (PDF, DOCX, TXT, images with OCR)."""

from __future__ import annotations

import logging
import mimetypes
import re
import zipfile
from pathlib import Path
from typing import Tuple

from PyPDF2 import PdfReader

logger = logging.getLogger(__name__)


# ============================================================
# Supported file types
# ============================================================

SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".txt", ".png", ".jpg", ".jpeg", ".webp", ".bmp"}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}

# Maximum file size: 10 MB
MAX_FILE_SIZE = 10 * 1024 * 1024

# Parsing timeout (seconds)
PARSING_TIMEOUT = 15

# OCR availability flag (checked once at import time)
_OCR_AVAILABLE: bool | None = None


def _is_ocr_available() -> bool:
    """Check if Tesseract OCR is installed and accessible."""
    global _OCR_AVAILABLE
    if _OCR_AVAILABLE is not None:
        return _OCR_AVAILABLE
    try:
        import pytesseract
        pytesseract.get_tesseract_version()
        _OCR_AVAILABLE = True
        return True
    except Exception:
        _OCR_AVAILABLE = False
        return False


def detect_content_type(filename: str) -> str:
    """Guess MIME type from filename extension."""
    ct, _ = mimetypes.guess_type(filename)
    return ct or ""


def _extract_from_pdf(file_path: Path) -> str:
    """Extract text from a PDF file."""
    reader = PdfReader(str(file_path))
    pages = []
    for page in reader.pages:
        text = page.extract_text()
        if text:
            pages.append(text)
    return "\n\n".join(pages)


def _extract_from_docx(file_path: Path) -> str:
    """
    Extract text from a DOCX file using zipfile (fast, no lxml dependency).

    DOCX is a ZIP archive. The main text is in word/document.xml.
    This approach is much faster and more resilient than python-docx for
    files with images, complex formatting, or corrupted metadata.
    """
    texts: list[str] = []

    try:
        with zipfile.ZipFile(str(file_path), "r") as z:
            # Main document text
            if "word/document.xml" in z.namelist():
                xml_data = z.read("word/document.xml").decode("utf-8", errors="replace")
                # Extract text between <w:t> tags
                for match in re.finditer(r"<w:t[^>]*>(.*?)</w:t>", xml_data, re.DOTALL):
                    text = match.group(1).strip()
                    if text:
                        texts.append(text)

            # Also try headers/footers
            for name in z.namelist():
                if name.startswith("word/") and name.endswith(".xml") and name != "word/document.xml":
                    try:
                        xml_data = z.read(name).decode("utf-8", errors="replace")
                        for match in re.finditer(r"<w:t[^>]*>(.*?)</w:t>", xml_data, re.DOTALL):
                            text = match.group(1).strip()
                            if text:
                                texts.append(text)
                    except Exception:
                        pass

    except zipfile.BadZipFile:
        raise ValueError("Файл не является корректным DOCX (повреждённый архив).")
    except Exception as e:
        logger.warning(f"DOCX extraction error: {e}")
        # Fallback to python-docx if zipfile method yields nothing
        from docx import Document
        doc = Document(str(file_path))
        paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]
        texts = paragraphs

    if not texts:
        raise ValueError("Не удалось извлечь текст из DOCX файла.")

    return "\n\n".join(texts)


def _extract_from_image(file_path: Path) -> str:
    """Extract text from an image using Tesseract OCR (Russian + English)."""
    if not _is_ocr_available():
        raise RuntimeError(
            "OCR недоступен. Установите системный пакет tesseract-ocr:\n"
            "  sudo apt-get install tesseract-ocr tesseract-ocr-rus"
        )

    import pytesseract
    from PIL import Image

    try:
        image = Image.open(str(file_path))
    except Exception as e:
        raise ValueError(f"Не удалось открыть изображение: {e}") from e

    # Russian + English language support
    try:
        text = pytesseract.image_to_string(image, lang="rus+eng")
    except pytesseract.TesseractError as e:
        raise RuntimeError(f"Ошибка OCR: {e}") from e

    if not text.strip():
        raise ValueError("Не удалось распознать текст в изображении (пустой результат).")

    return text.strip()


def _extract_from_txt(file_path: Path) -> str:
    """Read text from a plain TXT file (UTF-8 with fallback)."""
    for encoding in ("utf-8", "cp1251", "koi8-r"):
        try:
            return file_path.read_text(encoding=encoding)
        except (UnicodeDecodeError, LookupError):
            continue
    # Last resort: ignore errors
    return file_path.read_text(encoding="utf-8", errors="ignore")


def parse_file(file_path: Path, content_type: str = "") -> Tuple[str, str]:
    """
    Parse a file and return (extracted_text, detected_subject_hint).

    Args:
        file_path: Path to the uploaded file.
        content_type: MIME type hint (optional).

    Returns:
        Tuple of (extracted_text, subject_hint).
        subject_hint may be empty string if detection fails.

    Raises:
        ValueError: If the file type is not supported.
        FileNotFoundError: If the file does not exist.
        RuntimeError: If extraction fails.
    """
    if not file_path.exists():
        raise FileNotFoundError(f"File not found: {file_path}")

    if file_path.stat().st_size > MAX_FILE_SIZE:
        raise ValueError(
            f"File too large ({file_path.stat().st_size} bytes). "
            f"Maximum size is {MAX_FILE_SIZE} bytes ({MAX_FILE_SIZE // 1024 // 1024} MB)."
        )

    ext = file_path.suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise ValueError(
            f"Unsupported file type: '{ext}'. "
            f"Supported types: {', '.join(sorted(SUPPORTED_EXTENSIONS))}"
        )

    try:
        if ext == ".pdf":
            text = _extract_from_pdf(file_path)
        elif ext == ".docx":
            text = _extract_from_docx(file_path)
        elif ext == ".txt":
            text = _extract_from_txt(file_path)
        elif ext in IMAGE_EXTENSIONS:
            text = _extract_from_image(file_path)
        else:
            raise ValueError(f"Unsupported extension: {ext}")
    except (ValueError, FileNotFoundError, RuntimeError):
        # Let known exception types propagate as-is
        raise
    except Exception as e:
        raise RuntimeError(f"Failed to extract text from {file_path.name}: {e}") from e

    if not text.strip():
        raise ValueError("File appears to be empty — no text could be extracted.")

    # Simple subject detection hint based on keywords
    subject_hint = _detect_subject_hint(text)

    return text, subject_hint


# ---------- lightweight subject detection ----------

_SUBJECT_KEYWORDS: dict[str, list[str]] = {
    "Математика": [
        "уравнен", "неравенств", "производн", "интеграл",
        "матриц", "вектор", "функци", "график",
        "треугольник", "окружность", "площад", "объём",
        "арифметическ", "алгебраическ", "квадратн",
        "вычислит", "решит", "найди", "докаж",
    ],
    "Русский язык": [
        "орфограмм", "пунктуац", "морфологическ", "синтаксическ",
        "разбор", "причаст", "деепричаст", "нареч",
        "падеж", "склонен", "спряжен", "ударен",
        "правильн", "ошибк", "текст", "сочинен",
        "изложен", "диктан", "словосочетан",
    ],
    "Литература": [
        "произведен", "герой", "сюжет", "композиц",
        "тема", "идея", "образ", "эпитет",
        "метафора", "сравнен", "художественн",
        "автор", "писатель", "поэт", "стихотворен",
    ],
    "Физика": [
        "сил", "скорост", "ускорен", "масс",
        "энерг", "давлен", "температур", "ток",
        "напряжен", "сопротивлен", "закон",
        "формула", "физическ", "движен",
        "волн", "частот", "амплитуд",
    ],
    "Химия": [
        "реакц", "элемент", "веществ", "молекул",
        "атом", "ион", "раствор", "кислот",
        "основан", "оксид", "соль", "валентн",
        "химическ", "уравнен", "соединен",
    ],
    "Биология": [
        "клетк", "организм", "ген", "эволюц",
        "экосистем", "популяц", "вид", "ткан",
        "орган", "биологическ", "размножен",
        "наслед", "фотосинтез", "дыхан",
    ],
    "История": [
        "год", "век", "войн", "революц",
        "правитель", "государств", "общество",
        "историческ", "событ", "дат",
        "импер", "цар", "князь",
    ],
    "Обществознание": [
        "прав", "закон", "общество", "государств",
        "экономика", "политик", "морал", "этик",
        "конституц", "деятельност", "структур",
    ],
    "География": [
        "климат", "рельеф", "материк", "океан",
        "река", "гор", "равнина", "почв",
        "населен", "город", "стран", "карт",
    ],
    "Информатика": [
        "алгоритм", "программ", "код", "переменн",
        "цикл", "массив", "функц", "баз",
        "данны", "сеть", "компьютер", "логическ",
    ],
    "Английский язык": [
        "translate", "english", "grammar", "verb",
        "noun", "adjective", "sentence", "text",
        "перевед", "напиш", "составь",
    ],
}


def _detect_subject_hint(text: str) -> str:
    """Try to guess the school subject from text content."""
    text_lower = text.lower()
    best_score = 0
    best_subject = ""

    for subject, keywords in _SUBJECT_KEYWORDS.items():
        score = sum(1 for kw in keywords if kw in text_lower)
        if score > best_score:
            best_score = score
            best_subject = subject

    # Require at least 3 keyword matches to be confident
    return best_subject if best_score >= 3 else ""
