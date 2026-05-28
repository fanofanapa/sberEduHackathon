import json
import os
import tempfile
import uuid
import asyncio
from concurrent.futures import ThreadPoolExecutor, TimeoutError as CFTimeoutError
from contextlib import asynccontextmanager, closing

from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from io import BytesIO

from fastapi.responses import StreamingResponse

from app.config import get_settings
from app.database import (
    count_generations,
    delete_generation,
    delete_library_task,
    get_connection,
    get_generation,
    get_library_subjects,
    get_library_task,
    get_library_tasks_by_subject,
    init_db,
    list_generations,
    save_generation,
    save_library_task,
    search_library_tasks,
    update_variant_in_generation,
)
from app.file_parser import (
    IMAGE_EXTENSIONS, MAX_FILE_SIZE, PARSING_TIMEOUT, SUPPORTED_EXTENSIONS,
    _detect_subject_hint, _is_ocr_available, parse_file,
)
from app.llm_client import generate_task_variants, regenerate_single_variant
from app.schemas import (
    ComparisonMatrixResponse,
    GenerateRequest,
    GenerateResponse,
    GenerationDetailResponse,
    GenerationFilter,
    GenerationListItem,
    LibrarySubjectItem,
    LibraryTaskCreate,
    LibraryTaskDetail,
    LibraryTaskItem,
    ParseFileResponse,
    RegenerateVariantResponse,
    SourceComparisonItem,
    TaskVariant,
    UpdateVariantRequest,
    UpdateVariantResponse,
    ValidationResponse,
    ValidationWarning,
    VariantPairComparison,
)
from app.export_service import generate_docx, generate_pdf
from app.validator import validate_variants, heuristic_validate
from app.comparison import build_comparison_matrix


settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title=settings.app_name, lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/ocr-status")
def ocr_status() -> dict:
    """Check if Tesseract OCR is available for image parsing."""
    available = _is_ocr_available()
    return {
        "available": available,
        "message": "OCR готов к работе" if available
            else "Tesseract OCR не установлен. Установка: sudo apt-get install tesseract-ocr tesseract-ocr-rus",
    }


_executor = ThreadPoolExecutor(max_workers=4)


def _sync_parse_file(file_path, content_type):
    """Synchronous wrapper for parse_file."""
    return parse_file(file_path=file_path, content_type=content_type)


async def _parse_single_file(filename: str, content_type: str, data: bytes) -> dict:
    """Parse a single file's bytes and return ParseFileResponse data."""
    ext = os.path.splitext(filename)[1].lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise ValueError(f"Unsupported file type: '{ext}'. Supported: {', '.join(sorted(SUPPORTED_EXTENSIONS))}")

    if len(data) > MAX_FILE_SIZE:
        raise ValueError(f"File too large. Maximum size is {MAX_FILE_SIZE // 1024 // 1024} MB.")

    safe_name = f"{uuid.uuid4().hex}{ext}"
    temp_path = os.path.join(tempfile.gettempdir(), safe_name)
    try:
        with open(temp_path, "wb") as f:
            f.write(data)

        loop = asyncio.get_event_loop()
        parsed_text, detected_subject = await asyncio.wait_for(
            loop.run_in_executor(_executor, _sync_parse_file,
                                 __import__("pathlib").Path(temp_path),
                                 content_type or ""),
            timeout=PARSING_TIMEOUT,
        )
        return {
            "extracted_text": parsed_text,
            "detected_subject": detected_subject,
            "file_name": filename,
            "content_type": content_type or "",
        }
    except FileNotFoundError:
        raise ValueError("File not found")
    except asyncio.TimeoutError:
        raise ValueError(f"Превышен таймаут обработки файла ({PARSING_TIMEOUT} сек).")
    except CFTimeoutError:
        raise ValueError(f"Превышен таймаут обработки файла ({PARSING_TIMEOUT} сек).")
    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)


@app.post("/api/parse-file", response_model=ParseFileResponse)
async def parse_file_endpoint(file: UploadFile):
    """Upload and parse a single text-based file (PDF, DOCX, TXT)."""
    if not file.filename:
        raise HTTPException(status_code=400, detail="File name is required")

    content = await file.read()
    try:
        result = await _parse_single_file(file.filename, file.content_type or "", content)
        return ParseFileResponse(**result)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except RuntimeError as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/parse-files")
async def parse_files_endpoint(files: list[UploadFile]):
    """Upload and parse multiple text-based files in a single request.
    
    Returns a list of ParseFileResponse objects, one per file.
    If any file fails, its entry will contain an error instead.
    """
    results = []
    
    for file in files:
        entry = {"file_name": file.filename or "unknown"}
        if not file.filename:
            entry["error"] = "File name is required"
            results.append(entry)
            continue

        try:
            content = await file.read()
            parsed = await _parse_single_file(file.filename, file.content_type or "", content)
            results.append(parsed)
        except ValueError as e:
            entry["error"] = str(e)
            results.append(entry)
        except Exception as e:
            entry["error"] = f"Unexpected error: {str(e)}"
            results.append(entry)

    return results


@app.post("/api/generate", response_model=GenerateResponse)
async def generate(request: GenerateRequest) -> GenerateResponse:
    # Auto-detect subject if not provided
    subject = request.subject.strip() if request.subject else ""
    if not subject:
        subject = _detect_subject_hint(request.source_task)
        if not subject:
            subject = "Общий"  # Fallback if detection fails

    try:
        # Update the request object with detected subject
        request.subject = subject

        result = await generate_task_variants(request)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    result_json = json.dumps(
        {
            "analysis": result.analysis,
            "variants": [variant.model_dump() for variant in result.variants],
        },
        ensure_ascii=False,
    )

    token_usage_dict = None
    if result.token_usage is not None:
        token_usage_dict = {
            "prompt_tokens": result.token_usage.prompt_tokens,
            "completion_tokens": result.token_usage.completion_tokens,
            "total_tokens": result.token_usage.total_tokens,
        }

    generation_id = save_generation(
        source_task=request.source_task,
        subject=request.subject,
        grade_level=request.grade_level,
        variants_count=request.variants_count,
        with_answers=request.with_answers,
        result_json=result_json,
        raw_text=result.raw_text,
        model_name=result.model_name,
        variation_types=request.variation_types,
        token_usage=token_usage_dict,
    )

    # Auto-save the source task to library (deduplicate by subject + source_task)
    title = request.source_task[:60].strip()
    if len(request.source_task) > 60:
        title += "..."

    existing_tasks = get_library_tasks_by_subject(request.subject)
    already_exists = any(
        t["source_task_preview"] == request.source_task[:100]
        for t in existing_tasks
    )
    if not already_exists:
        save_library_task(
            subject=request.subject,
            title=title,
            grade_level=request.grade_level,
            source_task=request.source_task,
            with_answers=request.with_answers,
        )

    result.id = generation_id

    # Add token usage summary to response for frontend display
    if result.token_usage is not None:
        result.token_usage = result.token_usage

    return result


@app.get("/api/generations", response_model=list[GenerationListItem])
def get_generations(
    subject: str | None = None,
    grade_level: str | None = None,
    search: str | None = None,
    limit: int = 20,
    offset: int = 0,
) -> list[GenerationListItem]:
    return [
        GenerationListItem(**generation)
        for generation in list_generations(
            subject=subject,
            grade_level=grade_level,
            search=search,
            limit=limit,
            offset=offset,
        )
    ]


@app.get("/api/generations/count")
def get_generations_count(
    subject: str | None = None,
    grade_level: str | None = None,
    search: str | None = None,
) -> dict[str, int]:
    return {"count": count_generations(
        subject=subject,
        grade_level=grade_level,
        search=search,
    )}


@app.delete("/api/generations/{generation_id}")
def delete_generation_by_id(generation_id: int) -> dict:
    if not delete_generation(generation_id):
        raise HTTPException(status_code=404, detail="Generation not found")
    return {"message": "Generation deleted successfully"}


@app.get("/api/generations/{generation_id}", response_model=GenerationDetailResponse)
def get_generation_by_id(generation_id: int) -> GenerationDetailResponse:
    generation = get_generation(generation_id)

    if generation is None:
        raise HTTPException(status_code=404, detail="Generation not found")

    try:
        result = json.loads(generation["result_json"])
    except json.JSONDecodeError as error:
        raise HTTPException(
            status_code=500,
            detail="Saved generation result is corrupted",
        ) from error

    return GenerationDetailResponse(
        id=generation["id"],
        created_at=generation["created_at"],
        source_task=generation["source_task"],
        subject=generation["subject"],
        grade_level=generation["grade_level"],
        variants_count=generation["variants_count"],
        with_answers=bool(generation["with_answers"]),
        variation_types=generation.get("variation_types", []),
        result=result,
        raw_text=generation["raw_text"],
        model_name=generation["model_name"],
    )


@app.post(
    "/api/generations/{generation_id}/variants/{variant_number}/regenerate",
    response_model=RegenerateVariantResponse,
)
async def regenerate_variant(
    generation_id: int, variant_number: int
) -> RegenerateVariantResponse:
    generation = get_generation(generation_id)

    if generation is None:
        raise HTTPException(status_code=404, detail="Generation not found")

    try:
        result_data = json.loads(generation["result_json"])
    except json.JSONDecodeError as error:
        raise HTTPException(
            status_code=500,
            detail="Saved generation result is corrupted",
        ) from error

    existing_variants = result_data.get("variants", [])

    # Validate variant_number exists
    variant_found = any(v.get("number") == variant_number for v in existing_variants)
    if not variant_found:
        raise HTTPException(
            status_code=404,
            detail=f"Variant number {variant_number} not found in this generation",
        )

    try:
        variation_types = generation.get("variation_types", [])
        new_variant = await regenerate_single_variant(
            generation_id=generation_id,
            variant_number=variant_number,
            source_task=generation["source_task"],
            subject=generation["subject"],
            grade_level=generation["grade_level"],
            existing_variants=existing_variants,
            with_answers=bool(generation["with_answers"]),
            variation_types=variation_types,
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    settings = get_settings()
    model_name = (
        settings.llm_model
        if settings.llm_provider != "mock"
        else "mock"
    )

    updated_generation = update_variant_in_generation(
        generation_id=generation_id,
        variant_number=variant_number,
        new_variant=new_variant.model_dump(),
        model_name=model_name,
    )

    if updated_generation is None:
        raise HTTPException(
            status_code=500,
            detail="Failed to update variant in database",
        )

    return RegenerateVariantResponse(
        id=generation_id,
        variant=new_variant,
        updated_at=updated_generation["created_at"],
        model_name=model_name,
    )


@app.put(
    "/api/generations/{generation_id}/variants/{variant_number}",
    response_model=UpdateVariantResponse,
)
def update_variant(
    generation_id: int,
    variant_number: int,
    payload: UpdateVariantRequest,
) -> UpdateVariantResponse:
    """Update a single variant's task text, answer, or difficulty comment."""
    generation = get_generation(generation_id)

    if generation is None:
        raise HTTPException(status_code=404, detail="Generation not found")

    try:
        result_data = json.loads(generation["result_json"])
    except json.JSONDecodeError as error:
        raise HTTPException(
            status_code=500,
            detail="Saved generation result is corrupted",
        ) from error

    variants = result_data.get("variants", [])

    # Find and update the variant with the matching number
    updated = False
    for i, variant in enumerate(variants):
        if variant.get("number") == variant_number:
            variants[i]["task"] = payload.task
            if payload.answer is not None:
                variants[i]["answer"] = payload.answer
            variants[i]["edited"] = True
            updated = True
            break

    if not updated:
        raise HTTPException(
            status_code=404,
            detail=f"Variant number {variant_number} not found in this generation",
        )

    result_data["variants"] = variants
    updated_result_json = json.dumps(result_data, ensure_ascii=False)

    with closing(get_connection()) as connection:
        connection.execute(
            """
            UPDATE generations
            SET result_json = ?
            WHERE id = ?
            """,
            (updated_result_json, generation_id),
        )
        connection.commit()

    # Use the already-updated variants list from result_data
    variant_data = None
    for v in variants:
        if v.get("number") == variant_number:
            variant_data = v
            break

    return UpdateVariantResponse(
        id=generation_id,
        variant=TaskVariant(
            number=variant_data["number"],
            task=variant_data["task"],
            answer=variant_data.get("answer"),
        ),
        updated_at=generation["created_at"],
        edited=True,
    )


# ============================================================
# Library endpoints
# ============================================================


@app.get("/api/library/subjects", response_model=list[LibrarySubjectItem])
def get_library_subjects_list() -> list[LibrarySubjectItem]:
    try:
        subjects = get_library_subjects()
        return [LibrarySubjectItem(**s) for s in subjects]
    except Exception:
        return []


@app.get("/api/library/subjects/{subject}", response_model=list[LibraryTaskItem])
def get_library_tasks_for_subject(subject: str) -> list[LibraryTaskItem]:
    try:
        tasks = get_library_tasks_by_subject(subject)
        return [LibraryTaskItem(**t) for t in tasks]
    except Exception:
        return []


@app.get("/api/library/tasks", response_model=list[LibraryTaskItem])
def search_library(search: str | None = None) -> list[LibraryTaskItem]:
    try:
        tasks = search_library_tasks(search=search)
        return [LibraryTaskItem(**t) for t in tasks]
    except Exception:
        return []


@app.get("/api/library/tasks/{task_id}", response_model=LibraryTaskDetail)
def get_library_task_detail(task_id: int) -> LibraryTaskDetail:
    try:
        task = get_library_task(task_id)
        if task is None:
            raise HTTPException(status_code=404, detail="Task not found")
        return LibraryTaskDetail(**task)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=500, detail="Failed to load task")


@app.post("/api/library/tasks", response_model=LibraryTaskDetail)
def create_library_task_endpoint(payload: LibraryTaskCreate) -> LibraryTaskDetail:
    task_id = save_library_task(
        subject=payload.subject,
        title=payload.title,
        grade_level=payload.grade_level,
        source_task=payload.source_task,
        with_answers=payload.with_answers,
    )
    task = get_library_task(task_id)
    if task is None:
        raise HTTPException(status_code=500, detail="Failed to save task")
    return LibraryTaskDetail(**task)


@app.delete("/api/library/tasks/{task_id}")
def delete_task_from_library(task_id: int) -> dict:
    try:
        if not delete_library_task(task_id):
            raise HTTPException(status_code=404, detail="Task not found")
        return {"message": "Task deleted successfully"}
    except HTTPException:
        raise
    except Exception:
        return {"message": "Task not found or already deleted"}


# ============================================================
# Export endpoints
# ============================================================


@app.get("/api/generations/{generation_id}/export/docx")
def export_docx(
    generation_id: int,
    mode: str = "student",
) -> StreamingResponse:
    """
    Export a generation to DOCX format.

    Args:
        generation_id: ID of the generation to export
        mode: "student" (variants without answers) or "teacher" (with answers + keys)
    """
    if mode not in ("student", "teacher"):
        raise HTTPException(status_code=400, detail="mode must be 'student' or 'teacher'")

    generation = get_generation(generation_id)
    if generation is None:
        raise HTTPException(status_code=404, detail="Generation not found")

    try:
        buf = generate_docx(generation, mode=mode)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Export failed: {str(e)}") from e

    subject = generation.get("subject", "task")
    grade = generation.get("grade_level", "")
    filename = f"variants_{subject}_{grade}_{mode}.docx"
    # RFC 5987: URL-encode filename to support non-ASCII (Cyrillic) characters
    encoded_filename = filename.replace(" ", "_")
    from urllib.parse import quote
    encoded_filename = quote(encoded_filename, safe="")

    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={
            "Content-Disposition": f'attachment; filename="export.docx"; filename*=UTF-8\'\'{encoded_filename}'
        },
    )


@app.get("/api/generations/{generation_id}/export/pdf")
def export_pdf(
    generation_id: int,
    mode: str = "student",
) -> StreamingResponse:
    """
    Export a generation to PDF format.

    Args:
        generation_id: ID of the generation to export
        mode: "student" (variants without answers) or "teacher" (with answers + keys)
    """
    if mode not in ("student", "teacher"):
        raise HTTPException(status_code=400, detail="mode must be 'student' or 'teacher'")

    generation = get_generation(generation_id)
    if generation is None:
        raise HTTPException(status_code=404, detail="Generation not found")

    try:
        buf = generate_pdf(generation, mode=mode)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Export failed: {str(e)}") from e

    subject = generation.get("subject", "task")
    grade = generation.get("grade_level", "")
    filename = f"variants_{subject}_{grade}_{mode}.pdf"
    from urllib.parse import quote
    encoded_filename = quote(filename.replace(" ", "_"), safe="")

    return StreamingResponse(
        buf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="export.pdf"; filename*=UTF-8\'\'{encoded_filename}'
        },
    )


# ============================================================
# Validation endpoints
# ============================================================


@app.post(
    "/api/generations/{generation_id}/validate",
    response_model=ValidationResponse,
)
async def validate_generation(
    generation_id: int,
    use_llm: bool = False,
) -> ValidationResponse:
    """
    Validate the quality of generated variants.

    Checks:
    - Solvability: each variant has a meaningful answer
    - Difficulty consistency: variants match original complexity
    - Uniqueness: variants are not too similar to each other
    - Structural integrity: no broken LaTeX, empty fields, etc.

    Args:
        generation_id: ID of the generation to validate
        use_llm: If True, use LLM-based validation (slower but more accurate).
                 If False, use fast heuristic validation.
    """
    generation = get_generation(generation_id)
    if generation is None:
        raise HTTPException(status_code=404, detail="Generation not found")

    try:
        result_data = json.loads(generation["result_json"])
    except json.JSONDecodeError as error:
        raise HTTPException(
            status_code=500,
            detail="Saved generation result is corrupted",
        ) from error

    variants = result_data.get("variants", [])
    source_task = generation["source_task"]
    with_answers = bool(generation.get("with_answers", True))

    if not variants:
        raise HTTPException(status_code=400, detail="No variants to validate")

    validation_result = await validate_variants(
        source_task=source_task,
        variants=variants,
        with_answers=with_answers,
        use_llm=use_llm,
    )

    # Normalize warnings: can be dicts (heuristic) or strings (LLM)
    normalized_warnings = []
    for w in validation_result.get("warnings", []):
        if isinstance(w, dict):
            normalized_warnings.append(
                ValidationWarning(
                    variant_numbers=w.get("variant_numbers", []),
                    issue=w.get("issue", ""),
                    severity=w.get("severity", "warning"),
                )
            )
        elif isinstance(w, str):
            normalized_warnings.append(
                ValidationWarning(variant_numbers=[], issue=w, severity="warning")
            )

    return ValidationResponse(
        generation_id=generation_id,
        passed=validation_result["passed"],
        overall_score=validation_result["overall_score"],
        checks=validation_result["checks"],
        warnings=normalized_warnings,
        recommendations=validation_result.get("recommendations", []),
        mode=validation_result["mode"],
    )


# ============================================================
# Comparison matrix endpoint
# ============================================================


@app.get(
    "/api/generations/{generation_id}/comparison-matrix",
    response_model=ComparisonMatrixResponse,
)
def get_comparison_matrix(
    generation_id: int,
) -> ComparisonMatrixResponse:
    """
    Build a comparison matrix showing differences between all variant pairs.

    Returns similarity scores, changed concepts, and warnings for each pair.
    """
    generation = get_generation(generation_id)
    if generation is None:
        raise HTTPException(status_code=404, detail="Generation not found")

    try:
        result_data = json.loads(generation["result_json"])
    except json.JSONDecodeError as error:
        raise HTTPException(
            status_code=500,
            detail="Saved generation result is corrupted",
        ) from error

    variants = result_data.get("variants", [])
    source_task = generation["source_task"]

    if len(variants) < 2:
        raise HTTPException(status_code=400, detail="Need at least 2 variants for comparison")

    matrix = build_comparison_matrix(source_task, variants)

    return ComparisonMatrixResponse(
        generation_id=generation_id,
        variants_count=len(variants),
        pairs=matrix["pairs"],
        average_similarity=matrix["average_similarity"],
        max_similarity=matrix["max_similarity"],
        min_similarity=matrix["min_similarity"],
        has_warnings=matrix["has_warnings"],
        warnings=matrix["warnings"],
        source_comparison=[
            SourceComparisonItem(**sc) for sc in matrix.get("source_comparison", [])
        ],
    )