import json
import os
import tempfile
import uuid
import asyncio
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor, TimeoutError as CFTimeoutError
from contextlib import asynccontextmanager, closing

from fastapi import Depends, FastAPI, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from io import BytesIO

from fastapi.responses import StreamingResponse

from app.config import get_settings
from app.auth import create_access_token, get_current_user
from app.auth_schemas import RegisterRequest, LoginRequest, TokenResponse
from app.database import (
    add_token_usage,
    count_generations,
    count_library_tasks,
    count_library_tasks_by_subject,
    create_user,
    delete_generation,
    delete_library_task,
    get_connection,
    get_daily_token_limit,
    get_daily_token_usage,
    get_generation,
    get_library_subjects,
    get_library_task,
    get_library_task_with_variants,
    get_library_tasks_by_subject,
    init_db,
    link_generation_to_library,
    list_generations,
    save_generation,
    save_library_task,
    search_library_tasks,
    update_library_task,
    update_variant_in_generation,
    authenticate_user as db_authenticate_user,
)
from app.file_parser import (
    IMAGE_EXTENSIONS, MAX_FILE_SIZE, PARSING_TIMEOUT, SUPPORTED_EXTENSIONS,
    _detect_subject_hint, _is_ocr_available, parse_file,
)
from app.llm_client import generate_task_variants, regenerate_single_variant
from app.schemas import (
    ComparisonDashboardResponse,
    ComparisonMatrixResponse,
    DiffBlockItem,
    GenerateRequest,
    GenerateResponse,
    GenerationDetailResponse,
    GenerationFilter,
    GenerationListItem,
    LibrarySearchPage,
    LibrarySubjectItem,
    LibraryTaskCreate,
    LibraryTaskDetail,
    LibraryTaskItem,
    LibraryTaskUpdate,
    LibraryTasksPage,
    ParseFileResponse,
    RegenerateVariantResponse,
    SourceComparisonItem,
    TaskVariant,
    TokenUsageResponse,
    UpdateVariantRequest,
    UpdateVariantResponse,
    ValidationResponse,
    ValidationWarning,
    VariantCompliance,
    VariantComplianceItem,
    VariantPairComparison,
    VariantPairDetail,
    VariantSemanticDiff,
)
from app.export_service import generate_docx, generate_pdf
from app.validator import validate_variants, heuristic_validate
from app.comparison import build_comparison_matrix
from app.semantic_diff import (
    build_semantic_diff,
    check_variation_compliance,
    compare_two_variants as semantic_compare_pair,
)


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


# ============================================================
# Auth endpoints (public)
# ============================================================


@app.post("/api/auth/register", response_model=TokenResponse)
async def register(payload: RegisterRequest):
    user_id = create_user(payload.email, payload.password)
    if user_id is None:
        raise HTTPException(status_code=400, detail="Пользователь с таким email уже существует")
    token = create_access_token(user_id, payload.email)
    return TokenResponse(
        access_token=token,
        user={"id": user_id, "email": payload.email, "created_at": ""},
    )


@app.post("/api/auth/login", response_model=TokenResponse)
async def login(payload: LoginRequest):
    user = db_authenticate_user(payload.email.strip().lower(), payload.password)
    if user is None:
        raise HTTPException(status_code=401, detail="Неверный email или пароль")
    token = create_access_token(user["id"], user["email"])
    return TokenResponse(
        access_token=token,
        user={"id": user["id"], "email": user["email"], "created_at": user["created_at"]},
    )


@app.get("/api/auth/me")
async def auth_me(current_user: dict = Depends(get_current_user)):
    return {
        "id": current_user["id"],
        "email": current_user["email"],
        "created_at": current_user["created_at"],
    }


@app.get("/api/auth/usage", response_model=TokenUsageResponse)
async def get_usage(current_user: dict = Depends(get_current_user)):
    user_id = current_user["id"]
    used = get_daily_token_usage(user_id)
    limit = get_daily_token_limit()
    return TokenUsageResponse(used=used, limit=limit, remaining=max(0, limit - used))


# ============================================================
# Health / OCR (public)
# ============================================================


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/ocr-status")
def ocr_status() -> dict:
    available = _is_ocr_available()
    return {
        "available": available,
        "message": "OCR готов к работе" if available
            else "Tesseract OCR не установлен. Установка: sudo apt-get install tesseract-ocr tesseract-ocr-rus",
    }


# ============================================================
# File parsing (protected)
# ============================================================


_executor = ThreadPoolExecutor(max_workers=4)


def _sync_parse_file(file_path, content_type):
    return parse_file(file_path=file_path, content_type=content_type)


async def _parse_single_file(filename: str, content_type: str, data: bytes) -> dict:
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
async def parse_file_endpoint(
    file: UploadFile,
    current_user: dict = Depends(get_current_user),
):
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
async def parse_files_endpoint(
    files: list[UploadFile],
    current_user: dict = Depends(get_current_user),
):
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


# ============================================================
# Generation endpoints (protected)
# ============================================================


@app.post("/api/generate", response_model=GenerateResponse)
async def generate(
    request: GenerateRequest,
    current_user: dict = Depends(get_current_user),
) -> GenerateResponse:
    user_id = current_user["id"]

    # Check daily token limit before generating
    used = get_daily_token_usage(user_id)
    limit = get_daily_token_limit()
    if used >= limit:
        raise HTTPException(
            status_code=429,
            detail=f"Дневной лимит токенов исчерпан ({used}/{limit}). Попробуйте завтра.",
        )

    subject = request.subject.strip() if request.subject else ""
    if not subject:
        subject = _detect_subject_hint(request.source_task)
        if not subject:
            subject = "Общий"

    try:
        request.subject = subject
        result = await generate_task_variants(request)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    # Record token usage if we got real token usage data
    if result.token_usage is not None:
        add_token_usage(
            user_id=user_id,
            prompt_tokens=result.token_usage.prompt_tokens,
            completion_tokens=result.token_usage.completion_tokens,
            total_tokens=result.token_usage.total_tokens,
        )
    else:
        # Mock mode: estimate tokens based on text length
        prompt_tokens = max(500, len(request.source_task) // 4)
        completion_tokens = sum(len(v.task) for v in result.variants) // 4
        total_tokens = prompt_tokens + completion_tokens
        add_token_usage(
            user_id=user_id,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
        )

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
        user_id=user_id,
    )

    title = request.source_task[:60].strip()
    if len(request.source_task) > 60:
        title += "..."

    # Check for existing library task by hash (reliable dedup)
    from app.database import _compute_task_hash
    task_hash = _compute_task_hash(subject, request.source_task)
    existing_tasks = get_library_tasks_by_subject(subject, user_id=user_id)
    existing_task = next(
        (t for t in existing_tasks if t.get("source_task_preview", "")[:16] == request.source_task[:16]),
        None,
    )

    if existing_task:
        # Link this generation to the existing library task
        link_generation_to_library(existing_task["id"], generation_id, user_id=user_id)
        library_task_id = existing_task["id"]
    else:
        # Create new library task linked to this generation
        library_task_id = save_library_task(
            subject=subject,
            title=title,
            grade_level=request.grade_level,
            source_task=request.source_task,
            with_answers=request.with_answers,
            user_id=user_id,
            generation_id=generation_id,
        )

    result.id = generation_id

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
    current_user: dict = Depends(get_current_user),
) -> list[GenerationListItem]:
    user_id = current_user["id"]
    return [
        GenerationListItem(**generation)
        for generation in list_generations(
            subject=subject,
            grade_level=grade_level,
            search=search,
            limit=limit,
            offset=offset,
            user_id=user_id,
        )
    ]


@app.get("/api/generations/count")
def get_generations_count(
    subject: str | None = None,
    grade_level: str | None = None,
    search: str | None = None,
    current_user: dict = Depends(get_current_user),
) -> dict[str, int]:
    user_id = current_user["id"]
    return {"count": count_generations(
        subject=subject,
        grade_level=grade_level,
        search=search,
        user_id=user_id,
    )}


@app.delete("/api/generations/{generation_id}")
def delete_generation_by_id(
    generation_id: int,
    current_user: dict = Depends(get_current_user),
) -> dict:
    user_id = current_user["id"]
    if not delete_generation(generation_id, user_id=user_id):
        raise HTTPException(status_code=404, detail="Generation not found")
    return {"message": "Generation deleted successfully"}


@app.get("/api/generations/{generation_id}", response_model=GenerationDetailResponse)
def get_generation_by_id(
    generation_id: int,
    current_user: dict = Depends(get_current_user),
) -> GenerationDetailResponse:
    user_id = current_user["id"]
    generation = get_generation(generation_id, user_id=user_id)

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
    generation_id: int,
    variant_number: int,
    current_user: dict = Depends(get_current_user),
) -> RegenerateVariantResponse:
    user_id = current_user["id"]
    generation = get_generation(generation_id, user_id=user_id)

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
        user_id=user_id,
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
    current_user: dict = Depends(get_current_user),
) -> UpdateVariantResponse:
    user_id = current_user["id"]
    generation = get_generation(generation_id, user_id=user_id)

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
            WHERE id = ? AND user_id = ?
            """,
            (updated_result_json, generation_id, user_id),
        )
        connection.commit()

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
# Library endpoints (protected)
# ============================================================


@app.get("/api/library/subjects", response_model=list[LibrarySubjectItem])
def get_library_subjects_list(
    current_user: dict = Depends(get_current_user),
) -> list[LibrarySubjectItem]:
    user_id = current_user["id"]
    try:
        subjects = get_library_subjects(user_id=user_id)
        return [LibrarySubjectItem(**s) for s in subjects]
    except Exception:
        return []


@app.get("/api/library/subjects/{subject}", response_model=LibraryTasksPage)
def get_library_tasks_for_subject(
    subject: str,
    page: int = 1,
    per_page: int = 20,
    favorites_only: bool = False,
    sort_by: str = "created_at",
    current_user: dict = Depends(get_current_user),
) -> dict:
    """Get tasks for a subject with pagination and metadata."""
    user_id = current_user["id"]
    try:
        tasks = get_library_tasks_by_subject(
            subject, user_id=user_id,
            favorites_only=favorites_only, sort_by=sort_by,
            page=page, per_page=per_page,
        )
        total = count_library_tasks_by_subject(subject, user_id=user_id, favorites_only=favorites_only)
        return {
            "tasks": [LibraryTaskItem(**t) for t in tasks],
            "total": total,
            "page": page,
            "per_page": per_page,
        }
    except Exception:
        return {"tasks": [], "total": 0, "page": page, "per_page": per_page}


@app.get("/api/library/tasks", response_model=LibrarySearchPage)
def search_library(
    search: str | None = None,
    page: int = 1,
    per_page: int = 20,
    favorites_only: bool = False,
    subject: str | None = None,
    grade_level: str | None = None,
    current_user: dict = Depends(get_current_user),
) -> dict:
    """Search library tasks with full-text search and filters."""
    user_id = current_user["id"]
    try:
        tasks = search_library_tasks(
            search=search, user_id=user_id,
            favorites_only=favorites_only,
            subject=subject, grade_level=grade_level,
            page=page, per_page=per_page,
        )
        total = count_library_tasks(
            search=search, user_id=user_id,
            favorites_only=favorites_only,
            subject=subject, grade_level=grade_level,
        )
        return {
            "tasks": [LibraryTaskItem(**t) for t in tasks],
            "total": total,
            "page": page,
            "per_page": per_page,
        }
    except Exception:
        return {"tasks": [], "total": 0, "page": page, "per_page": per_page}


@app.get("/api/library/tasks/{task_id}", response_model=LibraryTaskDetail)
def get_library_task_detail(
    task_id: int,
    current_user: dict = Depends(get_current_user),
) -> LibraryTaskDetail:
    user_id = current_user["id"]
    try:
        task = get_library_task(task_id, user_id=user_id)
        if task is None:
            raise HTTPException(status_code=404, detail="Task not found")
        return LibraryTaskDetail(**task)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=500, detail="Failed to load task")


@app.get("/api/library/tasks/{task_id}/with-variants")
def get_library_task_with_variants_endpoint(
    task_id: int,
    current_user: dict = Depends(get_current_user),
):
    """Get a library task with its linked generation variants."""
    user_id = current_user["id"]
    task = get_library_task_with_variants(task_id, user_id=user_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return task


@app.post("/api/library/tasks", response_model=LibraryTaskDetail)
def create_library_task_endpoint(
    payload: LibraryTaskCreate,
    current_user: dict = Depends(get_current_user),
) -> LibraryTaskDetail:
    user_id = current_user["id"]
    task_id = save_library_task(
        subject=payload.subject,
        title=payload.title,
        grade_level=payload.grade_level,
        source_task=payload.source_task,
        with_answers=payload.with_answers,
        user_id=user_id,
        generation_id=payload.generation_id,
        note=payload.note,
        tags=payload.tags,
    )
    task = get_library_task(task_id, user_id=user_id)
    if task is None:
        raise HTTPException(status_code=500, detail="Failed to save task")
    return LibraryTaskDetail(**task)


@app.put("/api/library/tasks/{task_id}", response_model=LibraryTaskDetail)
def update_library_task_endpoint(
    task_id: int,
    payload: LibraryTaskUpdate,
    current_user: dict = Depends(get_current_user),
) -> LibraryTaskDetail:
    """Update a library task (title, note, tags, favorite)."""
    user_id = current_user["id"]
    task = update_library_task(
        task_id=task_id,
        user_id=user_id,
        title=payload.title,
        source_task=payload.source_task,
        note=payload.note,
        tags=payload.tags,
        is_favorite=payload.is_favorite,
    )
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return LibraryTaskDetail(**task)


@app.post("/api/library/tasks/{task_id}/favorite")
def toggle_favorite_task(
    task_id: int,
    current_user: dict = Depends(get_current_user),
):
    """Toggle favorite status of a library task."""
    user_id = current_user["id"]
    task = get_library_task(task_id, user_id=user_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    new_fav = not bool(task.get("is_favorite", False))
    update_library_task(task_id, user_id=user_id, is_favorite=new_fav)
    return {"is_favorite": new_fav}


@app.post("/api/library/tasks/{task_id}/regenerate")
async def regenerate_from_library(
    task_id: int,
    current_user: dict = Depends(get_current_user),
):
    """Regenerate variants from a saved library task.
    Creates a new generation, links it to the library task."""
    user_id = current_user["id"]
    task = get_library_task(task_id, user_id=user_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")

    # Use saved settings or defaults
    request = GenerateRequest(
        source_task=task["source_task"],
        subject=task["subject"],
        grade_level=task["grade_level"],
        variants_count=3,
        with_answers=bool(task.get("with_answers", True)),
        variation_types=[],
    )

    # Check token limit
    used = get_daily_token_usage(user_id)
    limit = get_daily_token_limit()
    if used >= limit:
        raise HTTPException(
            status_code=429,
            detail=f"Дневной лимит токенов исчерпан ({used}/{limit}). Попробуйте завтра.",
        )

    try:
        result = await generate_task_variants(request)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    # Record token usage
    if result.token_usage is not None:
        add_token_usage(
            user_id=user_id,
            prompt_tokens=result.token_usage.prompt_tokens,
            completion_tokens=result.token_usage.completion_tokens,
            total_tokens=result.token_usage.total_tokens,
        )
    else:
        prompt_tokens = max(500, len(request.source_task) // 4)
        completion_tokens = sum(len(v.task) for v in result.variants) // 4
        add_token_usage(
            user_id=user_id,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=prompt_tokens + completion_tokens,
        )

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
        user_id=user_id,
    )

    # Link this generation to the library task
    link_generation_to_library(task_id, generation_id, user_id=user_id)
    update_library_task(
        task_id, user_id=user_id,
        generation_id=generation_id,
        last_generated_at=datetime.now(timezone.utc).isoformat(),
    )

    result.id = generation_id
    return result


@app.delete("/api/library/tasks/{task_id}")
def delete_task_from_library(
    task_id: int,
    current_user: dict = Depends(get_current_user),
) -> dict:
    user_id = current_user["id"]
    try:
        if not delete_library_task(task_id, user_id=user_id):
            raise HTTPException(status_code=404, detail="Task not found")
        return {"message": "Task deleted successfully"}
    except HTTPException:
        raise
    except Exception:
        return {"message": "Task not found or already deleted"}


# ============================================================
# Export endpoints (protected)
# ============================================================


@app.get("/api/generations/{generation_id}/export/docx")
def export_docx(
    generation_id: int,
    mode: str = "student",
    current_user: dict = Depends(get_current_user),
) -> StreamingResponse:
    user_id = current_user["id"]
    if mode not in ("student", "teacher"):
        raise HTTPException(status_code=400, detail="mode must be 'student' or 'teacher'")

    generation = get_generation(generation_id, user_id=user_id)
    if generation is None:
        raise HTTPException(status_code=404, detail="Generation not found")

    try:
        buf = generate_docx(generation, mode=mode)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Export failed: {str(e)}") from e

    subject = generation.get("subject", "task")
    grade = generation.get("grade_level", "")
    filename = f"variants_{subject}_{grade}_{mode}.docx"
    from urllib.parse import quote
    encoded_filename = quote(filename.replace(" ", "_"), safe="")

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
    current_user: dict = Depends(get_current_user),
) -> StreamingResponse:
    user_id = current_user["id"]
    if mode not in ("student", "teacher"):
        raise HTTPException(status_code=400, detail="mode must be 'student' or 'teacher'")

    generation = get_generation(generation_id, user_id=user_id)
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
# Validation endpoint (protected)
# ============================================================


@app.post(
    "/api/generations/{generation_id}/validate",
    response_model=ValidationResponse,
)
async def validate_generation(
    generation_id: int,
    use_llm: bool = False,
    current_user: dict = Depends(get_current_user),
) -> ValidationResponse:
    user_id = current_user["id"]
    generation = get_generation(generation_id, user_id=user_id)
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
# Comparison matrix endpoint (protected)
# ============================================================


@app.get(
    "/api/generations/{generation_id}/comparison-matrix",
    response_model=ComparisonMatrixResponse,
)
def get_comparison_matrix(
    generation_id: int,
    current_user: dict = Depends(get_current_user),
) -> ComparisonMatrixResponse:
    user_id = current_user["id"]
    generation = get_generation(generation_id, user_id=user_id)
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


# ============================================================
# Unified Comparison Dashboard endpoint (protected)
# ============================================================


@app.get(
    "/api/generations/{generation_id}/compare",
    response_model=ComparisonDashboardResponse,
)
def get_comparison_dashboard(
    generation_id: int,
    current_user: dict = Depends(get_current_user),
) -> ComparisonDashboardResponse:
    """
    Unified comparison endpoint — powers the full dashboard.

    Returns:
      - Tab 1: semantic diff of each variant vs source task
      - Tab 2: pairwise matrix + expandable pair details
      - Tab 3: variation-type compliance check
    """
    user_id = current_user["id"]
    generation = get_generation(generation_id, user_id=user_id)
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
    variation_types = generation.get("variation_types", [])

    if len(variants) < 1:
        raise HTTPException(status_code=400, detail="No variants to compare")

    # --- Tab 1: Source vs each variant (semantic diff) ---
    source_diffs = []
    for variant in variants:
        text = variant.get("task", "")
        diff = build_semantic_diff(source_task, text)

        # Build human-readable summary
        category_counts = {}
        for block in diff.blocks:
            category_counts[block.category] = category_counts.get(block.category, 0) + 1
        cat_labels = {
            "numbers": "числа",
            "names": "имена",
            "context": "контекст",
            "instructions": "инструкции",
            "order": "порядок",
            "synonyms": "формулировки",
        }
        summary_parts = [
            f"{cnt} изм. {cat_labels.get(cat, cat)}"
            for cat, cnt in sorted(category_counts.items(), key=lambda x: -x[1])
        ]
        change_summary = ", ".join(summary_parts) if summary_parts else "Без изменений"

        source_diffs.append(
            VariantSemanticDiff(
                variant_number=variant.get("number", 0),
                similarity=diff.similarity,
                total_changes=len(diff.blocks),
                changed_words=diff.changed_words,
                total_words=diff.total_words_variant,
                blocks=[
                    DiffBlockItem(
                        category=b.category,
                        source_text=b.source_text,
                        variant_text=b.variant_text,
                        description=b.description,
                    )
                    for b in diff.blocks
                ],
                change_summary=change_summary,
            )
        )

    # --- Tab 2: Pairwise matrix + details ---
    pairs = []
    pair_details = []
    all_warnings = []

    if len(variants) >= 2:
        matrix = build_comparison_matrix(source_task, variants)
        pairs = [
            VariantPairComparison(
                variant_i=p["variant_i"],
                variant_j=p["variant_j"],
                similarity_score=p["similarity_score"],
                word_diff=p["word_diff"],
                char_diff=p["char_diff"],
                changed_concepts=p["changed_concepts"],
                warning=p.get("warning"),
            )
            for p in matrix["pairs"]
        ]
        all_warnings = matrix.get("warnings", [])
        average_similarity = matrix["average_similarity"]
        max_similarity = matrix["max_similarity"]
        min_similarity = matrix["min_similarity"]
        has_warnings = matrix["has_warnings"]
        source_comparison = [
            SourceComparisonItem(**sc) for sc in matrix.get("source_comparison", [])
        ]

        # Semantic detail for each pair
        for i in range(len(variants)):
            for j in range(i + 1, len(variants)):
                detail = semantic_compare_pair(variants[i], variants[j])
                pair_details.append(
                    VariantPairDetail(
                        variant_a=detail["variant_a"],
                        variant_b=detail["variant_b"],
                        similarity=detail["similarity"],
                        summary=detail["summary"],
                        total_changes=detail["total_changes"],
                        blocks=[
                            DiffBlockItem(
                                category=b["category"],
                                source_text=b["source"],
                                variant_text=b["variant"],
                                description=b["description"],
                            )
                            for b in detail["blocks"]
                        ],
                        answer_a=detail.get("answer_a"),
                        answer_b=detail.get("answer_b"),
                    )
                )
    else:
        average_similarity = 1.0
        max_similarity = 1.0
        min_similarity = 1.0
        has_warnings = False
        source_comparison = []

    # --- Tab 3: Variation type compliance ---
    variation_compliance = []
    if variation_types and len(variants) >= 1:
        for variant in variants:
            text = variant.get("task", "")
            compliance = check_variation_compliance(source_task, text, variation_types)
            variation_compliance.append(
                VariantCompliance(
                    requested=compliance["requested"],
                    detected=compliance["detected"],
                    compliance=[
                        VariantComplianceItem(
                            type=c["type"],
                            applied=c["applied"],
                            detail=c["detail"],
                        )
                        for c in compliance["compliance"]
                    ],
                    unexpected=compliance["unexpected"],
                    score=compliance["score"],
                )
            )

    # Overall compliance: average across all variants
    if variation_compliance:
        overall_compliance_score = round(
            sum(vc.score for vc in variation_compliance) / len(variation_compliance)
        )
    else:
        overall_compliance_score = 100

    return ComparisonDashboardResponse(
        generation_id=generation_id,
        variants_count=len(variants),
        source_diffs=source_diffs,
        pairs=pairs,
        pair_details=pair_details,
        average_similarity=average_similarity,
        max_similarity=max_similarity,
        min_similarity=min_similarity,
        has_warnings=has_warnings,
        warnings=all_warnings,
        source_comparison=source_comparison,
        variation_compliance=variation_compliance,
        overall_compliance_score=overall_compliance_score,
    )
