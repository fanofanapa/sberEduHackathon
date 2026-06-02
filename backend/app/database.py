import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.config import get_settings
from app.config import get_settings as _get_settings

# Password hashing (passlib)
from passlib.context import CryptContext

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain: str, hashed: str) -> bool:
    return pwd_context.verify(plain, hashed)


def get_connection() -> sqlite3.Connection:
    settings = get_settings()
    db_path = Path(settings.database_path)

    if db_path.parent != Path("."):
        db_path.parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(settings.database_path)
    connection.row_factory = sqlite3.Row

    return connection


def init_db() -> None:
    with closing(get_connection()) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS generations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                source_task TEXT NOT NULL,
                subject TEXT NOT NULL,
                grade_level TEXT NOT NULL,
                variants_count INTEGER NOT NULL,
                with_answers INTEGER NOT NULL,
                variation_types_json TEXT NOT NULL DEFAULT '[]',
                result_json TEXT NOT NULL,
                raw_text TEXT,
                model_name TEXT NOT NULL,
                token_usage_json TEXT
            )
            """
        )

        # Migration: add variation_types_json column
        cursor = connection.execute("PRAGMA table_info(generations)")
        columns = [row["name"] for row in cursor.fetchall()]
        if "variation_types_json" not in columns:
            connection.execute(
                "ALTER TABLE generations ADD COLUMN variation_types_json TEXT NOT NULL DEFAULT '[]'"
            )

        # Migration: add token_usage_json column
        cursor = connection.execute("PRAGMA table_info(generations)")
        columns = [row["name"] for row in cursor.fetchall()]
        if "token_usage_json" not in columns:
            connection.execute(
                "ALTER TABLE generations ADD COLUMN token_usage_json TEXT"
            )

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS library_tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                subject TEXT NOT NULL,
                title TEXT NOT NULL,
                grade_level TEXT NOT NULL,
                source_task TEXT NOT NULL,
                with_answers INTEGER NOT NULL DEFAULT 1
            )
            """
        )

        # Users table
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                hashed_password TEXT NOT NULL
            )
            """
        )

        # Migration: add user_id to generations
        cursor = connection.execute("PRAGMA table_info(generations)")
        columns = [row["name"] for row in cursor.fetchall()]
        if "user_id" not in columns:
            connection.execute(
                "ALTER TABLE generations ADD COLUMN user_id INTEGER DEFAULT 0"
            )

        # Migration: add user_id to library_tasks
        cursor = connection.execute("PRAGMA table_info(library_tasks)")
        columns = [row["name"] for row in cursor.fetchall()]
        if "user_id" not in columns:
            connection.execute(
                "ALTER TABLE library_tasks ADD COLUMN user_id INTEGER DEFAULT 0"
            )

        # ===== LIBRARY ENHANCEMENTS (v2) =====
        # generation_id — link library task to a specific generation result
        cursor = connection.execute("PRAGMA table_info(library_tasks)")
        columns = [row["name"] for row in cursor.fetchall()]
        if "generation_id" not in columns:
            connection.execute(
                "ALTER TABLE library_tasks ADD COLUMN generation_id INTEGER REFERENCES generations(id)"
            )

        # task_hash for reliable deduplication
        cursor = connection.execute("PRAGMA table_info(library_tasks)")
        columns = [row["name"] for row in cursor.fetchall()]
        if "task_hash" not in columns:
            connection.execute(
                "ALTER TABLE library_tasks ADD COLUMN task_hash TEXT"
            )

        # is_favorite flag
        cursor = connection.execute("PRAGMA table_info(library_tasks)")
        columns = [row["name"] for row in cursor.fetchall()]
        if "is_favorite" not in columns:
            connection.execute(
                "ALTER TABLE library_tasks ADD COLUMN is_favorite INTEGER NOT NULL DEFAULT 0"
            )

        # last_generated_at
        cursor = connection.execute("PRAGMA table_info(library_tasks)")
        columns = [row["name"] for row in cursor.fetchall()]
        if "last_generated_at" not in columns:
            connection.execute(
                "ALTER TABLE library_tasks ADD COLUMN last_generated_at TEXT"
            )

        # note (teacher comment)
        cursor = connection.execute("PRAGMA table_info(library_tasks)")
        columns = [row["name"] for row in cursor.fetchall()]
        if "note" not in columns:
            connection.execute(
                "ALTER TABLE library_tasks ADD COLUMN note TEXT"
            )

        # tags_json
        cursor = connection.execute("PRAGMA table_info(library_tasks)")
        columns = [row["name"] for row in cursor.fetchall()]
        if "tags_json" not in columns:
            connection.execute(
                "ALTER TABLE library_tasks ADD COLUMN tags_json TEXT DEFAULT '[]'"
            )

        # updated_at
        cursor = connection.execute("PRAGMA table_info(library_tasks)")
        columns = [row["name"] for row in cursor.fetchall()]
        if "updated_at" not in columns:
            connection.execute(
                "ALTER TABLE library_tasks ADD COLUMN updated_at TEXT"
            )

        # Daily token usage tracking
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS daily_token_usage (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                date TEXT NOT NULL,
                prompt_tokens INTEGER NOT NULL DEFAULT 0,
                completion_tokens INTEGER NOT NULL DEFAULT 0,
                total_tokens INTEGER NOT NULL DEFAULT 0,
                UNIQUE(user_id, date)
            )
            """
        )

        # Indexes
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_generations_subject ON generations(subject)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_generations_created_at ON generations(created_at DESC)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_library_subject ON library_tasks(subject)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_library_created_at ON library_tasks(created_at DESC)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_library_user_id ON library_tasks(user_id)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_library_generation_id ON library_tasks(generation_id)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_library_favorite ON library_tasks(user_id, is_favorite)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_library_hash ON library_tasks(task_hash)"
        )

        # FTS5 virtual table for full-text search
        connection.execute(
            """
            CREATE VIRTUAL TABLE IF NOT EXISTS library_tasks_fts USING fts5(
                title, source_task, content='library_tasks', content_rowid='id'
            )
            """
        )

        # Backfill FTS index for existing rows
        existing_count = connection.execute(
            "SELECT COUNT(*) FROM library_tasks"
        ).fetchone()[0]
        if existing_count > 0:
            fts_count = connection.execute(
                "SELECT COUNT(*) FROM library_tasks_fts"
            ).fetchone()[0]
            if fts_count == 0:
                connection.execute(
                    """
                    INSERT INTO library_tasks_fts(rowid, title, source_task)
                    SELECT id, title, source_task FROM library_tasks
                    """
                )

        connection.commit()


# ============================================================
# User / Auth functions
# ============================================================


def create_user(email: str, password: str) -> int | None:
    """Register a new user. Returns user id or None if email exists."""
    created_at = datetime.now(timezone.utc).isoformat()
    hashed = hash_password(password)

    with closing(get_connection()) as connection:
        try:
            cursor = connection.execute(
                """
                INSERT INTO users (created_at, email, hashed_password)
                VALUES (?, ?, ?)
                """,
                (created_at, email, hashed),
            )
            connection.commit()
            return int(cursor.lastrowid)
        except sqlite3.IntegrityError:
            return None


def authenticate_user(email: str, password: str) -> dict[str, Any] | None:
    """Verify email/password. Returns user dict or None."""
    user = get_user_by_email(email)
    if user is None:
        return None
    if not verify_password(password, user["hashed_password"]):
        return None
    return {"id": user["id"], "email": user["email"], "created_at": user["created_at"]}


def get_user_by_email(email: str) -> dict[str, Any] | None:
    """Get a user by email."""
    with closing(get_connection()) as connection:
        row = connection.execute(
            "SELECT id, created_at, email, hashed_password FROM users WHERE email = ?",
            (email,),
        ).fetchone()
    if row is None:
        return None
    return dict(row)


# ============================================================
# Generation functions
# ============================================================


def save_generation(
    source_task: str,
    subject: str,
    grade_level: str,
    variants_count: int,
    with_answers: bool,
    result_json: str | dict[str, Any],
    raw_text: str | None,
    model_name: str,
    variation_types: list[str] | None = None,
    token_usage: dict[str, int] | None = None,
    user_id: int = 0,
) -> int:
    if not isinstance(result_json, str):
        result_json = json.dumps(result_json, ensure_ascii=False)

    variation_types_json = json.dumps(variation_types or [])
    created_at = datetime.now(timezone.utc).isoformat()

    with closing(get_connection()) as connection:
        cursor = connection.execute(
            """
            INSERT INTO generations (
                created_at,
                source_task,
                subject,
                grade_level,
                variants_count,
                with_answers,
                variation_types_json,
                result_json,
                raw_text,
                model_name,
                token_usage_json,
                user_id
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                created_at,
                source_task,
                subject,
                grade_level,
                variants_count,
                int(with_answers),
                variation_types_json,
                result_json,
                raw_text,
                model_name,
                json.dumps(token_usage) if token_usage else None,
                user_id,
            ),
        )
        connection.commit()

        return int(cursor.lastrowid)


def list_generations(
    subject: str | None = None,
    grade_level: str | None = None,
    search: str | None = None,
    limit: int = 20,
    offset: int = 0,
    user_id: int = 0,
) -> list[dict[str, Any]]:
    conditions = ["user_id = ?"]
    params: list[Any] = [user_id]

    if subject:
        conditions.append("LOWER(subject) = LOWER(?)")
        params.append(subject)

    if grade_level:
        conditions.append("grade_level = ?")
        params.append(grade_level)

    if search:
        conditions.append("LOWER(source_task) LIKE LOWER(?)")
        params.append(f"%{search}%")

    where_clause = "WHERE " + " AND ".join(conditions)

    query = f"""
        SELECT
            id,
            created_at,
            subject,
            grade_level,
            variants_count,
            variation_types_json,
            substr(source_task, 1, 120) AS source_task_preview
        FROM generations
        {where_clause}
        ORDER BY id DESC
        LIMIT ? OFFSET ?
    """

    with closing(get_connection()) as connection:
        rows = connection.execute(
            query,
            params + [limit, offset],
        ).fetchall()

    result = []
    for row in rows:
        d = dict(row)
        d["variation_types"] = json.loads(d.pop("variation_types_json", "[]"))
        result.append(d)
    return result


def count_generations(
    subject: str | None = None,
    grade_level: str | None = None,
    search: str | None = None,
    user_id: int = 0,
) -> int:
    conditions = ["user_id = ?"]
    params: list[Any] = [user_id]

    if subject:
        conditions.append("LOWER(subject) = LOWER(?)")
        params.append(subject)

    if grade_level:
        conditions.append("grade_level = ?")
        params.append(grade_level)

    if search:
        conditions.append("LOWER(source_task) LIKE LOWER(?)")
        params.append(f"%{search}%")

    where_clause = "WHERE " + " AND ".join(conditions)

    query = f"SELECT COUNT(*) FROM generations {where_clause}"

    with closing(get_connection()) as connection:
        row = connection.execute(query, params).fetchone()
        return int(row[0])


def delete_generation(generation_id: int, user_id: int = 0) -> bool:
    with closing(get_connection()) as connection:
        cursor = connection.execute(
            "DELETE FROM generations WHERE id = ? AND user_id = ?",
            (generation_id, user_id),
        )
        connection.commit()
        return cursor.rowcount > 0


def get_generation(generation_id: int, user_id: int = 0) -> dict[str, Any] | None:
    with closing(get_connection()) as connection:
        row = connection.execute(
            """
            SELECT
                id,
                created_at,
                source_task,
                subject,
                grade_level,
                variants_count,
                with_answers,
                variation_types_json,
                result_json,
                raw_text,
                model_name
            FROM generations
            WHERE id = ? AND user_id = ?
            """,
            (generation_id, user_id),
        ).fetchone()

    if row is None:
        return None

    d = dict(row)
    d["variation_types"] = json.loads(d.pop("variation_types_json", "[]"))
    tu = d.pop("token_usage_json", None)
    d["token_usage"] = json.loads(tu) if tu else None
    return d


def update_variant_in_generation(
    generation_id: int,
    variant_number: int,
    new_variant: dict[str, Any],
    model_name: str,
    user_id: int = 0,
) -> dict[str, Any] | None:
    """Update a single variant within a generation and return the updated record."""
    generation = get_generation(generation_id, user_id)
    if generation is None:
        return None

    try:
        result_data = json.loads(generation["result_json"])
    except json.JSONDecodeError:
        return None

    variants = result_data.get("variants", [])

    replaced = False
    for i, variant in enumerate(variants):
        if variant.get("number") == variant_number:
            variants[i] = new_variant
            replaced = True
            break

    if not replaced:
        return None

    result_data["variants"] = variants
    updated_result_json = json.dumps(result_data, ensure_ascii=False)

    with closing(get_connection()) as connection:
        existing = connection.execute(
            "SELECT token_usage_json FROM generations WHERE id = ? AND user_id = ?",
            (generation_id, user_id),
        ).fetchone()
        token_usage_json = existing["token_usage_json"] if existing else None

        connection.execute(
            """
            UPDATE generations
            SET result_json = ?, model_name = ?, token_usage_json = ?
            WHERE id = ? AND user_id = ?
            """,
            (updated_result_json, model_name, token_usage_json, generation_id, user_id),
        )
        connection.commit()

    return get_generation(generation_id, user_id)


# ============================================================
# Library functions (enhanced v2)
# ============================================================


def _compute_task_hash(subject: str, source_task: str) -> str:
    """Compute a normalized hash for reliable deduplication."""
    normalized = f"{subject.strip().lower()}|{source_task.strip().lower().replace(chr(10), ' ')}"
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:16]


def _sync_fts(connection, task_id: int, title: str, source_task: str) -> None:
    """Insert/update FTS5 index for a library task."""
    try:
        connection.execute(
            "INSERT INTO library_tasks_fts(rowid, title, source_task) VALUES (?, ?, ?)",
            (task_id, title, source_task),
        )
    except Exception:
        pass  # FTS is optional


def _delete_fts(connection, task_id: int) -> None:
    """Remove a row from FTS5 index."""
    try:
        connection.execute(
            "DELETE FROM library_tasks_fts WHERE rowid = ?",
            (task_id,),
        )
    except Exception:
        pass


def save_library_task(
    subject: str,
    title: str,
    grade_level: str,
    source_task: str,
    with_answers: bool = True,
    user_id: int = 0,
    generation_id: int | None = None,
    note: str | None = None,
    tags: list[str] | None = None,
) -> int:
    """Save a task to the library. Returns the new task ID."""
    created_at = datetime.now(timezone.utc).isoformat()
    task_hash = _compute_task_hash(subject, source_task)
    tags_json = json.dumps(tags or [])

    with closing(get_connection()) as connection:
        cursor = connection.execute(
            """
            INSERT INTO library_tasks (
                created_at,
                subject,
                title,
                grade_level,
                source_task,
                with_answers,
                user_id,
                generation_id,
                task_hash,
                last_generated_at,
                note,
                tags_json,
                updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                created_at,
                subject,
                title,
                grade_level,
                source_task,
                int(with_answers),
                user_id,
                generation_id,
                task_hash,
                created_at,
                note,
                tags_json,
                created_at,
            ),
        )
        task_id = int(cursor.lastrowid)
        _sync_fts(connection, task_id, title, source_task)
        connection.commit()
        return task_id


def update_library_task(
    task_id: int,
    user_id: int = 0,
    title: str | None = None,
    source_task: str | None = None,
    note: str | None = None,
    tags: list[str] | None = None,
    is_favorite: bool | None = None,
    generation_id: int | None = None,
    last_generated_at: str | None = None,
) -> dict[str, Any] | None:
    """Update a library task. Returns updated task dict or None."""
    existing = get_library_task(task_id, user_id)
    if existing is None:
        return None

    now = datetime.now(timezone.utc).isoformat()
    updates = {"updated_at": now}
    needs_fts_update = False

    if title is not None:
        updates["title"] = title
        needs_fts_update = True
    if source_task is not None:
        updates["source_task"] = source_task
        updates["task_hash"] = _compute_task_hash(existing["subject"], source_task)
        needs_fts_update = True
    if note is not None:
        updates["note"] = note
    if tags is not None:
        updates["tags_json"] = json.dumps(tags)
    if is_favorite is not None:
        updates["is_favorite"] = int(is_favorite)
    if generation_id is not None:
        updates["generation_id"] = generation_id
    if last_generated_at is not None:
        updates["last_generated_at"] = last_generated_at

    if len(updates) == 1:  # Only updated_at
        return existing

    set_clause = ", ".join(f"{k} = ?" for k in updates)
    values = list(updates.values()) + [task_id, user_id]

    with closing(get_connection()) as connection:
        connection.execute(
            f"UPDATE library_tasks SET {set_clause} WHERE id = ? AND user_id = ?",
            values,
        )
        if needs_fts_update:
            _delete_fts(connection, task_id)
            _sync_fts(
                connection,
                task_id,
                title or existing["title"],
                source_task or existing["source_task"],
            )
        connection.commit()

    return get_library_task(task_id, user_id)


def link_generation_to_library(
    library_task_id: int,
    generation_id: int,
    user_id: int = 0,
) -> bool:
    """Link a library task to a generation result."""
    now = datetime.now(timezone.utc).isoformat()
    with closing(get_connection()) as connection:
        cursor = connection.execute(
            """
            UPDATE library_tasks
            SET generation_id = ?, last_generated_at = ?, updated_at = ?
            WHERE id = ? AND user_id = ?
            """,
            (generation_id, now, now, library_task_id, user_id),
        )
        connection.commit()
        return cursor.rowcount > 0


def get_library_task_with_variants(
    task_id: int,
    user_id: int = 0,
) -> dict[str, Any] | None:
    """Get a library task with its full generation variants (if linked)."""
    task = get_library_task(task_id, user_id)
    if task is None:
        return None

    gen_id = task.get("generation_id")
    if gen_id:
        generation = get_generation(gen_id, user_id)
        if generation:
            task["generation"] = generation
            task["variants"] = json.loads(generation.get("result_json", "{}"))

    return task


def get_library_subjects(user_id: int = 0) -> list[dict[str, Any]]:
    """Get all unique subjects from the library with their counts."""
    with closing(get_connection()) as connection:
        rows = connection.execute(
            """
            SELECT
                subject,
                COUNT(*) AS task_count,
                GROUP_CONCAT(DISTINCT grade_level) AS grade_levels,
                COALESCE(SUM(is_favorite), 0) AS favorite_count
            FROM library_tasks
            WHERE user_id = ?
            GROUP BY LOWER(subject)
            ORDER BY subject ASC
            """,
            (user_id,),
        ).fetchall()

    return [dict(row) for row in rows]


def get_library_tasks_by_subject(
    subject: str,
    user_id: int = 0,
    favorites_only: bool = False,
    sort_by: str = "created_at",
    page: int = 1,
    per_page: int = 20,
) -> list[dict[str, Any]]:
    """Get all tasks for a given subject with pagination."""
    conditions = ["user_id = ?", "LOWER(subject) = LOWER(?)"]
    params: list[Any] = [user_id, subject]

    if favorites_only:
        conditions.append("is_favorite = 1")

    where_clause = "WHERE " + " AND ".join(conditions)

    allowed_sort = {"created_at", "title", "last_generated_at", "subject"}
    order_col = sort_by if sort_by in allowed_sort else "created_at"
    offset = (page - 1) * per_page

    with closing(get_connection()) as connection:
        rows = connection.execute(
            f"""
            SELECT
                id,
                subject,
                title,
                grade_level,
                substr(source_task, 1, 100) AS source_task_preview,
                created_at,
                is_favorite,
                generation_id,
                last_generated_at,
                tags_json
            FROM library_tasks
            {where_clause}
            ORDER BY {order_col} DESC
            LIMIT ? OFFSET ?
            """,
            params + [per_page, offset],
        ).fetchall()

    result = []
    for row in rows:
        d = dict(row)
        d["tags"] = json.loads(d.pop("tags_json", "[]"))
        result.append(d)
    return result


def count_library_tasks_by_subject(
    subject: str,
    user_id: int = 0,
    favorites_only: bool = False,
) -> int:
    """Count tasks for a given subject."""
    conditions = ["user_id = ?", "LOWER(subject) = LOWER(?)"]
    params: list[Any] = [user_id, subject]
    if favorites_only:
        conditions.append("is_favorite = 1")
    where_clause = "WHERE " + " AND ".join(conditions)

    with closing(get_connection()) as connection:
        row = connection.execute(
            f"SELECT COUNT(*) FROM library_tasks {where_clause}", params
        ).fetchone()
        return int(row[0])


def get_library_task(task_id: int, user_id: int = 0) -> dict[str, Any] | None:
    """Get a single library task by ID."""
    with closing(get_connection()) as connection:
        row = connection.execute(
            """
            SELECT
                id,
                created_at,
                updated_at,
                subject,
                title,
                grade_level,
                source_task,
                with_answers,
                is_favorite,
                generation_id,
                task_hash,
                last_generated_at,
                note,
                tags_json
            FROM library_tasks
            WHERE id = ? AND user_id = ?
            """,
            (task_id, user_id),
        ).fetchone()

    if row is None:
        return None

    d = dict(row)
    d["tags"] = json.loads(d.pop("tags_json", "[]"))
    return d


def delete_library_task(task_id: int, user_id: int = 0) -> bool:
    """Delete a task from the library."""
    with closing(get_connection()) as connection:
        _delete_fts(connection, task_id)
        cursor = connection.execute(
            "DELETE FROM library_tasks WHERE id = ? AND user_id = ?",
            (task_id, user_id),
        )
        connection.commit()
        return cursor.rowcount > 0


def search_library_tasks(
    search: str | None = None,
    user_id: int = 0,
    favorites_only: bool = False,
    subject: str | None = None,
    grade_level: str | None = None,
    page: int = 1,
    per_page: int = 20,
) -> list[dict[str, Any]]:
    """Search library tasks using FTS5 with fallback to LIKE."""
    conditions = ["lt.user_id = ?"]
    params: list[Any] = [user_id]

    if favorites_only:
        conditions.append("lt.is_favorite = 1")
    if subject:
        conditions.append("LOWER(lt.subject) = LOWER(?)")
        params.append(subject)
    if grade_level:
        conditions.append("lt.grade_level = ?")
        params.append(grade_level)

    offset = (page - 1) * per_page
    use_fts = bool(search)

    select_cols = """
        lt.id,
        lt.subject,
        lt.title,
        lt.grade_level,
        substr(lt.source_task, 1, 100) AS source_task_preview,
        lt.created_at,
        lt.is_favorite,
        lt.generation_id,
        lt.last_generated_at,
        lt.tags_json
    """

    with closing(get_connection()) as connection:
        if use_fts:
            try:
                fts_join = """
                    INNER JOIN library_tasks_fts fts ON lt.rowid = fts.rowid
                """
                extra_conditions = list(conditions)
                extra_params = list(params)
                extra_conditions.append("fts MATCH ?")
                extra_params.append(search)

                where_clause = "WHERE " + " AND ".join(extra_conditions)

                rows = connection.execute(
                    f"""
                    SELECT {select_cols}
                    FROM library_tasks lt
                    {fts_join}
                    {where_clause}
                    ORDER BY rank
                    LIMIT ? OFFSET ?
                    """,
                    extra_params + [per_page, offset],
                ).fetchall()

                if rows:
                    result = []
                    for row in rows:
                        d = dict(row)
                        d["tags"] = json.loads(d.pop("tags_json", "[]"))
                        result.append(d)
                    return result
            except Exception:
                pass  # Fallback to LIKE

        # LIKE fallback (or no search term)
        if search:
            conditions.append(
                "(LOWER(lt.title) LIKE LOWER(?) OR LOWER(lt.source_task) LIKE LOWER(?))"
            )
            params.extend([f"%{search}%", f"%{search}%"])

        where_clause = "WHERE " + " AND ".join(conditions)

        rows = connection.execute(
            f"""
            SELECT {select_cols}
            FROM library_tasks lt
            {where_clause}
            ORDER BY lt.created_at DESC
            LIMIT ? OFFSET ?
            """,
            params + [per_page, offset],
        ).fetchall()

    result = []
    for row in rows:
        d = dict(row)
        d["tags"] = json.loads(d.pop("tags_json", "[]"))
        result.append(d)
    return result


def count_library_tasks(
    search: str | None = None,
    user_id: int = 0,
    favorites_only: bool = False,
    subject: str | None = None,
    grade_level: str | None = None,
) -> int:
    """Count library tasks matching filters."""
    conditions = ["user_id = ?"]
    params: list[Any] = [user_id]

    if favorites_only:
        conditions.append("is_favorite = 1")
    if subject:
        conditions.append("LOWER(subject) = LOWER(?)")
        params.append(subject)
    if grade_level:
        conditions.append("grade_level = ?")
        params.append(grade_level)
    if search:
        conditions.append(
            "(LOWER(title) LIKE LOWER(?) OR LOWER(source_task) LIKE LOWER(?))"
        )
        params.extend([f"%{search}%", f"%{search}%"])

    where_clause = "WHERE " + " AND ".join(conditions)
    query = f"SELECT COUNT(*) FROM library_tasks {where_clause}"

    with closing(get_connection()) as connection:
        row = connection.execute(query, params).fetchone()
        return int(row[0])


# ============================================================
# Token usage / Rate limiting functions
# ============================================================


def get_daily_token_usage(user_id: int) -> int:
    """Get total tokens used today by a user."""
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    with closing(get_connection()) as connection:
        row = connection.execute(
            "SELECT COALESCE(SUM(total_tokens), 0) as total FROM daily_token_usage WHERE user_id = ? AND date = ?",
            (user_id, today),
        ).fetchone()
    return row["total"] if row else 0


def get_daily_token_limit() -> int:
    """Get the daily token limit from settings."""
    return _get_settings().daily_token_limit


def add_token_usage(user_id: int, prompt_tokens: int, completion_tokens: int, total_tokens: int) -> None:
    """Add token usage for today. Upsert if row already exists."""
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    with closing(get_connection()) as connection:
        connection.execute(
            """
            INSERT INTO daily_token_usage (user_id, date, prompt_tokens, completion_tokens, total_tokens)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(user_id, date) DO UPDATE SET
                prompt_tokens = prompt_tokens + excluded.prompt_tokens,
                completion_tokens = completion_tokens + excluded.completion_tokens,
                total_tokens = total_tokens + excluded.total_tokens
            """,
            (user_id, today, prompt_tokens, completion_tokens, total_tokens),
        )
        connection.commit()
