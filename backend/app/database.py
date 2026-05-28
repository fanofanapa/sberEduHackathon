import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.config import get_settings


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

        # Migration: add variation_types_json column if it doesn't exist
        cursor = connection.execute("PRAGMA table_info(generations)")
        columns = [row["name"] for row in cursor.fetchall()]
        if "variation_types_json" not in columns:
            connection.execute(
                "ALTER TABLE generations ADD COLUMN variation_types_json TEXT NOT NULL DEFAULT '[]'"
            )

        # Migration: add token_usage_json column if it doesn't exist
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

        # Indexes for frequently filtered columns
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

        connection.commit()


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
                token_usage_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
) -> list[dict[str, Any]]:
    conditions = []
    params: list[Any] = []

    if subject:
        conditions.append("LOWER(subject) = LOWER(?)")
        params.append(subject)

    if grade_level:
        conditions.append("grade_level = ?")
        params.append(grade_level)

    if search:
        conditions.append("LOWER(source_task) LIKE LOWER(?)")
        params.append(f"%{search}%")

    where_clause = ""
    if conditions:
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
) -> int:
    conditions = []
    params: list[Any] = []

    if subject:
        conditions.append("LOWER(subject) = LOWER(?)")
        params.append(subject)

    if grade_level:
        conditions.append("grade_level = ?")
        params.append(grade_level)

    if search:
        conditions.append("LOWER(source_task) LIKE LOWER(?)")
        params.append(f"%{search}%")

    where_clause = ""
    if conditions:
        where_clause = "WHERE " + " AND ".join(conditions)

    query = f"SELECT COUNT(*) FROM generations {where_clause}"

    with closing(get_connection()) as connection:
        row = connection.execute(query, params).fetchone()
        return int(row[0])


def delete_generation(generation_id: int) -> bool:
    with closing(get_connection()) as connection:
        cursor = connection.execute(
            "DELETE FROM generations WHERE id = ?", (generation_id,)
        )
        connection.commit()
        return cursor.rowcount > 0


def get_generation(generation_id: int) -> dict[str, Any] | None:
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
            WHERE id = ?
            """,
            (generation_id,),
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
) -> dict[str, Any] | None:
    """Update a single variant within a generation and return the updated record."""
    generation = get_generation(generation_id)
    if generation is None:
        return None

    try:
        result_data = json.loads(generation["result_json"])
    except json.JSONDecodeError:
        return None

    variants = result_data.get("variants", [])

    # Find and replace the variant with the matching number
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
        # Preserve existing token_usage_json
        existing = connection.execute(
            "SELECT token_usage_json FROM generations WHERE id = ?",
            (generation_id,),
        ).fetchone()
        token_usage_json = existing["token_usage_json"] if existing else None

        connection.execute(
            """
            UPDATE generations
            SET result_json = ?, model_name = ?, token_usage_json = ?
            WHERE id = ?
            """,
            (updated_result_json, model_name, token_usage_json, generation_id),
        )
        connection.commit()

    # Return the updated generation record
    return get_generation(generation_id)


# ============================================================
# Library functions
# ============================================================


def save_library_task(
    subject: str,
    title: str,
    grade_level: str,
    source_task: str,
    with_answers: bool = True,
) -> int:
    """Save a task to the library. Returns the new task ID."""
    created_at = datetime.now(timezone.utc).isoformat()

    with closing(get_connection()) as connection:
        cursor = connection.execute(
            """
            INSERT INTO library_tasks (
                created_at,
                subject,
                title,
                grade_level,
                source_task,
                with_answers
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                created_at,
                subject,
                title,
                grade_level,
                source_task,
                int(with_answers),
            ),
        )
        connection.commit()
        return int(cursor.lastrowid)


def get_library_subjects() -> list[dict[str, Any]]:
    """Get all unique subjects from the library with their counts."""
    with closing(get_connection()) as connection:
        rows = connection.execute(
            """
            SELECT
                subject,
                COUNT(*) AS task_count,
                GROUP_CONCAT(DISTINCT grade_level) AS grade_levels
            FROM library_tasks
            GROUP BY LOWER(subject)
            ORDER BY subject ASC
            """
        ).fetchall()

    return [dict(row) for row in rows]


def get_library_tasks_by_subject(subject: str) -> list[dict[str, Any]]:
    """Get all tasks for a given subject, grouped by title."""
    with closing(get_connection()) as connection:
        rows = connection.execute(
            """
            SELECT
                id,
                subject,
                title,
                grade_level,
                substr(source_task, 1, 100) AS source_task_preview,
                created_at
            FROM library_tasks
            WHERE LOWER(subject) = LOWER(?)
            ORDER BY created_at DESC
            """,
            (subject,),
        ).fetchall()

    return [dict(row) for row in rows]


def get_library_task(task_id: int) -> dict[str, Any] | None:
    """Get a single library task by ID."""
    with closing(get_connection()) as connection:
        row = connection.execute(
            """
            SELECT
                id,
                created_at,
                subject,
                title,
                grade_level,
                source_task,
                with_answers
            FROM library_tasks
            WHERE id = ?
            """,
            (task_id,),
        ).fetchone()

    if row is None:
        return None

    return dict(row)


def delete_library_task(task_id: int) -> bool:
    """Delete a task from the library."""
    with closing(get_connection()) as connection:
        cursor = connection.execute(
            "DELETE FROM library_tasks WHERE id = ?", (task_id,)
        )
        connection.commit()
        return cursor.rowcount > 0


def search_library_tasks(search: str | None = None) -> list[dict[str, Any]]:
    """Search library tasks by title or source_task."""
    conditions = []
    params: list[Any] = []

    if search:
        conditions.append(
            "(LOWER(title) LIKE LOWER(?) OR LOWER(source_task) LIKE LOWER(?))"
        )
        params.extend([f"%{search}%", f"%{search}%"])

    where_clause = ""
    if conditions:
        where_clause = "WHERE " + " AND ".join(conditions)

    with closing(get_connection()) as connection:
        rows = connection.execute(
            f"""
            SELECT
                id,
                subject,
                title,
                grade_level,
                substr(source_task, 1, 100) AS source_task_preview,
                created_at
            FROM library_tasks
            {where_clause}
            ORDER BY created_at DESC
            LIMIT 50
            """,
            params,
        ).fetchall()

    return [dict(row) for row in rows]