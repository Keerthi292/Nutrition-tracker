"""Local SQLite persistence (stdlib sqlite3) for analyses (by analysis_id) and logged meals."""

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime

from .config import DB_PATH


def _init_db() -> None:
    with _connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS analyses (
                analysis_id TEXT PRIMARY KEY,
                patient_id TEXT,
                meal_type TEXT,
                kind TEXT NOT NULL,
                foods_json TEXT NOT NULL,
                needs_confirmation_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                before_analysis_id TEXT,
                status TEXT
            )
            """
        )
        existing_columns = {row[1] for row in conn.execute("PRAGMA table_info(analyses)")}
        if "before_analysis_id" not in existing_columns:
            conn.execute("ALTER TABLE analyses ADD COLUMN before_analysis_id TEXT")
        if "status" not in existing_columns:
            conn.execute("ALTER TABLE analyses ADD COLUMN status TEXT")
            conn.execute("UPDATE analyses SET status = 'pending' WHERE kind = 'meal' AND status IS NULL")
            conn.execute("UPDATE analyses SET status = 'completed' WHERE kind = 'completion' AND status IS NULL")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS meals (
                meal_id TEXT PRIMARY KEY,
                patient_id TEXT,
                timestamp TEXT,
                meal_type TEXT,
                foods_json TEXT NOT NULL,
                nutrition_json TEXT NOT NULL,
                logged_at TEXT NOT NULL
            )
            """
        )


@contextmanager
def _connect():
    """Every store function routes through here, so this is the one place a DB failure needs converting
    to ValueError — callers already catch (ValueError, FileNotFoundError) and turn that into tool_error(...);
    an uncaught sqlite3.Error would otherwise 500 the tool call instead."""
    conn = sqlite3.connect(DB_PATH)
    try:
        yield conn
        conn.commit()
    except sqlite3.Error as e:
        raise ValueError(f"Local database error: {e}") from e
    finally:
        conn.close()


_init_db()


def save_analysis(
    analysis_id: str,
    patient_id: str | None,
    meal_type: str | None,
    kind: str,
    foods: list[dict],
    needs_confirmation: dict,
    created_at: str,
    before_analysis_id: str | None = None,
    status: str | None = None,
) -> None:
    """kind is 'meal' (Tool 1) or 'completion' (Tool 2) — resolve_meal_clarification doesn't care which.
    `before_analysis_id` links a completion record back to the analysis_id of the BEFORE photo, when known.
    `status` defaults to 'pending' for a fresh 'meal' record (no after photo yet) and 'completed' for
    'completion' records — pass explicitly to override."""
    if status is None:
        status = "pending" if kind == "meal" else "completed"
    with _connect() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO analyses
                (analysis_id, patient_id, meal_type, kind, foods_json, needs_confirmation_json, created_at,
                 before_analysis_id, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                analysis_id,
                patient_id,
                meal_type,
                kind,
                json.dumps(foods),
                json.dumps(needs_confirmation),
                created_at,
                before_analysis_id,
                status,
            ),
        )


def update_status(analysis_id: str, status: str) -> None:
    with _connect() as conn:
        conn.execute("UPDATE analyses SET status = ? WHERE analysis_id = ?", (status, analysis_id))


def get_analysis(analysis_id: str) -> dict | None:
    with _connect() as conn:
        row = conn.execute(
            "SELECT patient_id, meal_type, kind, foods_json, needs_confirmation_json, created_at, "
            "before_analysis_id, status FROM analyses WHERE analysis_id = ?",
            (analysis_id,),
        ).fetchone()
    if row is None:
        return None
    patient_id, meal_type, kind, foods_json, needs_confirmation_json, created_at, before_analysis_id, status = row
    return {
        "analysis_id": analysis_id,
        "patient_id": patient_id,
        "meal_type": meal_type,
        "kind": kind,
        "foods": json.loads(foods_json),
        "needs_confirmation": json.loads(needs_confirmation_json),
        "created_at": created_at,
        "before_analysis_id": before_analysis_id,
        "status": status,
    }


def save_meal(
    meal_id: str,
    patient_id: str | None,
    timestamp: str | None,
    meal_type: str | None,
    foods: list[dict],
    nutrition: dict,
    logged_at: str,
) -> None:
    with _connect() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO meals
                (meal_id, patient_id, timestamp, meal_type, foods_json, nutrition_json, logged_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (meal_id, patient_id, timestamp, meal_type, json.dumps(foods), json.dumps(nutrition), logged_at),
        )


def log_meal_impl(patient_id: str, timestamp: str, meal_type: str, foods: list[dict], nutrition: dict) -> dict:
    """Tool 5 (log_meal): persists the meal and returns {meal_id, status}."""
    meal_id = uuid.uuid4().hex
    save_meal(
        meal_id=meal_id,
        patient_id=patient_id,
        timestamp=timestamp,
        meal_type=meal_type,
        foods=foods,
        nutrition=nutrition,
        logged_at=datetime.now(UTC).isoformat(),
    )
    return {"meal_id": meal_id, "status": "logged"}
