"""SQLite storage. Every measurement is stored in metric; the UI converts for display."""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable

import pandas as pd

DEFAULT_PATH = Path(__file__).resolve().parent.parent / "data" / "fitness.db"
BACKUP_FORMAT = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY, value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS exercises (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE CHECK (trim(name) <> ''),
    muscle_group TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS workouts (
    id INTEGER PRIMARY KEY,
    date TEXT NOT NULL,
    name TEXT NOT NULL,
    duration_min INTEGER CHECK (duration_min >= 0),
    notes TEXT
);
CREATE TABLE IF NOT EXISTS sets (
    id INTEGER PRIMARY KEY,
    workout_id INTEGER NOT NULL REFERENCES workouts(id) ON DELETE CASCADE,
    exercise_id INTEGER NOT NULL REFERENCES exercises(id),
    weight_kg REAL NOT NULL CHECK (weight_kg >= 0),
    reps INTEGER NOT NULL CHECK (reps > 0),
    rpe REAL CHECK (rpe BETWEEN 1 AND 10),
    warmup INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS cardio (
    id INTEGER PRIMARY KEY,
    date TEXT NOT NULL,
    activity TEXT NOT NULL,
    duration_min REAL NOT NULL CHECK (duration_min > 0),
    distance_km REAL CHECK (distance_km >= 0),
    avg_hr INTEGER CHECK (avg_hr > 0),
    notes TEXT
);
CREATE TABLE IF NOT EXISTS foods (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE CHECK (trim(name) <> ''),
    serving TEXT NOT NULL,
    kcal REAL NOT NULL CHECK (kcal >= 0),
    protein REAL NOT NULL DEFAULT 0 CHECK (protein >= 0),
    carbs REAL NOT NULL DEFAULT 0 CHECK (carbs >= 0),
    fat REAL NOT NULL DEFAULT 0 CHECK (fat >= 0),
    fiber REAL NOT NULL DEFAULT 0 CHECK (fiber >= 0)
);
-- Macros are copied into each entry, so later edits to a food don't rewrite history.
CREATE TABLE IF NOT EXISTS food_log (
    id INTEGER PRIMARY KEY,
    date TEXT NOT NULL,
    meal TEXT NOT NULL,
    food TEXT NOT NULL,
    servings REAL NOT NULL CHECK (servings > 0),
    kcal REAL NOT NULL CHECK (kcal >= 0),
    protein REAL NOT NULL CHECK (protein >= 0),
    carbs REAL NOT NULL CHECK (carbs >= 0),
    fat REAL NOT NULL CHECK (fat >= 0),
    fiber REAL NOT NULL CHECK (fiber >= 0)
);
CREATE TABLE IF NOT EXISTS water (
    id INTEGER PRIMARY KEY, date TEXT NOT NULL, ml INTEGER NOT NULL CHECK (ml > 0)
);
CREATE TABLE IF NOT EXISTS sleep (
    id INTEGER PRIMARY KEY,
    date TEXT NOT NULL UNIQUE,
    bedtime TEXT NOT NULL,
    wake_time TEXT NOT NULL,
    awake_min INTEGER NOT NULL DEFAULT 0 CHECK (awake_min >= 0),
    quality INTEGER NOT NULL CHECK (quality BETWEEN 1 AND 5),
    hrv INTEGER CHECK (hrv > 0),
    notes TEXT
);
CREATE TABLE IF NOT EXISTS compounds (
    id INTEGER PRIMARY KEY,
    category TEXT NOT NULL CHECK (category IN ('ped', 'peptide', 'supplement')),
    name TEXT NOT NULL COLLATE NOCASE CHECK (trim(name) <> ''),
    route TEXT NOT NULL,
    unit TEXT NOT NULL,
    dose REAL NOT NULL CHECK (dose > 0),
    every_days INTEGER NOT NULL CHECK (every_days >= 0),
    times_per_day INTEGER NOT NULL DEFAULT 1 CHECK (times_per_day >= 1),
    start_date TEXT NOT NULL,
    end_date TEXT,
    half_life_h REAL CHECK (half_life_h > 0),
    stock REAL CHECK (stock >= 0),
    stock_at TEXT,
    active INTEGER NOT NULL DEFAULT 1,
    notes TEXT,
    UNIQUE (category, name)
);
CREATE TABLE IF NOT EXISTS doses (
    id INTEGER PRIMARY KEY,
    compound_id INTEGER NOT NULL REFERENCES compounds(id) ON DELETE CASCADE,
    taken_at TEXT NOT NULL,
    amount REAL NOT NULL CHECK (amount > 0),
    site TEXT,
    notes TEXT
);
CREATE TABLE IF NOT EXISTS measurements (
    id INTEGER PRIMARY KEY,
    date TEXT NOT NULL,
    weight_kg REAL CHECK (weight_kg > 0),
    body_fat REAL CHECK (body_fat BETWEEN 1 AND 75),
    waist_cm REAL CHECK (waist_cm > 0),
    systolic INTEGER CHECK (systolic > 0),
    diastolic INTEGER CHECK (diastolic > 0),
    resting_hr INTEGER CHECK (resting_hr > 0)
);
CREATE TABLE IF NOT EXISTS labs (
    id INTEGER PRIMARY KEY,
    date TEXT NOT NULL,
    marker TEXT NOT NULL CHECK (trim(marker) <> ''),
    value REAL NOT NULL,
    unit TEXT NOT NULL,
    ref_low REAL,
    ref_high REAL
);
CREATE TABLE IF NOT EXISTS symptoms (
    id INTEGER PRIMARY KEY,
    date TEXT NOT NULL,
    symptom TEXT NOT NULL CHECK (trim(symptom) <> ''),
    severity INTEGER NOT NULL CHECK (severity BETWEEN 1 AND 5),
    notes TEXT
);
CREATE INDEX IF NOT EXISTS idx_sets_workout ON sets(workout_id);
CREATE INDEX IF NOT EXISTS idx_food_log_date ON food_log(date);
CREATE INDEX IF NOT EXISTS idx_doses_compound ON doses(compound_id, taken_at);
"""

# Parents come before children so a restore satisfies foreign keys.
TABLES = [
    "settings", "exercises", "workouts", "sets", "cardio", "foods", "food_log", "water",
    "sleep", "compounds", "doses", "measurements", "labs", "symptoms",
]

DEFAULT_SETTINGS = {
    "units": "imperial",
    "kcal": "2500",
    "protein": "180",
    "carbs": "250",
    "fat": "80",
    "water_ml": "3000",
    "sleep_h": "8",
}

EXERCISES = {
    "Chest": ["Bench Press", "Incline Dumbbell Press", "Cable Fly", "Dip"],
    "Back": ["Deadlift", "Pull-Up", "Lat Pulldown", "Barbell Row", "Seated Cable Row"],
    "Quads": ["Back Squat", "Leg Press", "Leg Extension", "Bulgarian Split Squat"],
    "Hamstrings": ["Romanian Deadlift", "Leg Curl"],
    "Glutes": ["Hip Thrust"],
    "Shoulders": ["Overhead Press", "Lateral Raise", "Rear Delt Fly"],
    "Biceps": ["Barbell Curl", "Hammer Curl"],
    "Triceps": ["Triceps Pushdown", "Overhead Triceps Extension"],
    "Calves": ["Standing Calf Raise"],
    "Core": ["Hanging Leg Raise", "Cable Crunch"],
}

# Approximate generic values per 100 g; users can edit them on the Nutrition page.
FOODS = [
    ("Chicken breast, cooked", 165, 31, 0, 3.6, 0),
    ("Ground beef 90%, cooked", 217, 26, 0, 11.8, 0),
    ("Salmon, cooked", 206, 22, 0, 12.4, 0),
    ("Egg, whole", 143, 12.6, 0.7, 9.5, 0),
    ("Greek yogurt, nonfat", 59, 10.2, 3.6, 0.4, 0),
    ("Milk, whole", 61, 3.2, 4.8, 3.3, 0),
    ("White rice, cooked", 130, 2.7, 28.2, 0.3, 0.4),
    ("Oats, dry", 389, 16.9, 66.3, 6.9, 10.6),
    ("Sweet potato, baked", 90, 2, 20.7, 0.2, 3.3),
    ("Banana", 89, 1.1, 22.8, 0.3, 2.6),
    ("Broccoli", 34, 2.8, 6.6, 0.4, 2.6),
    ("Almonds", 579, 21.2, 21.6, 49.9, 12.5),
    ("Olive oil", 884, 0, 0, 100, 0),
]


def db_path() -> Path:
    return Path(os.environ.get("FITNESS_DB_PATH") or DEFAULT_PATH)


@contextmanager
def connect():
    """One transaction: commits on success, rolls back on any exception."""
    conn = sqlite3.connect(db_path(), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def init() -> None:
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with connect() as conn:
        conn.executescript(SCHEMA)
        # Seed once only, so deleted starter rows stay deleted.
        if conn.execute("SELECT 1 FROM settings WHERE key = 'seeded'").fetchone():
            return
        conn.executemany(
            "INSERT OR IGNORE INTO exercises (name, muscle_group) VALUES (?, ?)",
            [(name, group) for group, names in EXERCISES.items() for name in names],
        )
        conn.executemany(
            "INSERT OR IGNORE INTO foods (name, serving, kcal, protein, carbs, fat, fiber)"
            " VALUES (?, '100 g', ?, ?, ?, ?, ?)",
            FOODS,
        )
        conn.execute("INSERT INTO settings VALUES ('seeded', '1')")


def query(sql: str, params: Iterable[Any] = ()) -> pd.DataFrame:
    with connect() as conn:
        cursor = conn.execute(sql, tuple(params))
        columns = [c[0] for c in cursor.description]
        return pd.DataFrame([tuple(r) for r in cursor.fetchall()], columns=columns)


def rows(sql: str, params: Iterable[Any] = ()) -> list[dict[str, Any]]:
    with connect() as conn:
        return [dict(r) for r in conn.execute(sql, tuple(params))]


def _check(table: str, columns: Iterable[str], conn: sqlite3.Connection) -> None:
    """Identifiers can't be bound as parameters, so only accept ones in the schema."""
    if table not in TABLES:
        raise ValueError(f"Unknown table: {table}")
    known = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
    unknown = set(columns) - known
    if unknown:
        raise ValueError(f"Unknown columns for {table}: {', '.join(sorted(map(str, unknown)))}")


def _insert(conn: sqlite3.Connection, table: str, values: dict[str, Any]) -> int:
    _check(table, values, conn)
    marks = ", ".join("?" * len(values))
    cursor = conn.execute(
        f"INSERT INTO {table} ({', '.join(values)}) VALUES ({marks})", tuple(values.values())
    )
    return cursor.lastrowid


def insert(table: str, **values: Any) -> int:
    with connect() as conn:
        return _insert(conn, table, values)


def apply_changes(
    table: str, updates: dict[int, dict[str, Any]], deletes: Iterable[int] = ()
) -> None:
    """Apply edits and deletions together, or none of them."""
    with connect() as conn:
        for row_id, values in updates.items():
            if not values:
                continue
            _check(table, values, conn)
            assignments = ", ".join(f"{c} = ?" for c in values)
            conn.execute(
                f"UPDATE {table} SET {assignments} WHERE id = ?", (*values.values(), row_id)
            )
        _check(table, (), conn)
        conn.executemany(f"DELETE FROM {table} WHERE id = ?", [(i,) for i in deletes])


def save_workout(workout: dict[str, Any], sets: list[dict[str, Any]]) -> int:
    with connect() as conn:
        workout_id = _insert(conn, "workouts", workout)
        for s in sets:
            _insert(conn, "sets", {**s, "workout_id": workout_id})
        return workout_id


def get_settings() -> dict[str, str]:
    stored = {r["key"]: r["value"] for r in rows("SELECT key, value FROM settings")}
    return {**DEFAULT_SETTINGS, **stored}


def save_settings(values: dict[str, Any]) -> None:
    with connect() as conn:
        conn.executemany(
            "INSERT INTO settings VALUES (?, ?) "
            "ON CONFLICT (key) DO UPDATE SET value = excluded.value",
            [(k, str(v)) for k, v in values.items()],
        )


def export_backup() -> str:
    with connect() as conn:
        tables = {t: [dict(r) for r in conn.execute(f"SELECT * FROM {t}")] for t in TABLES}
    return json.dumps({"format": BACKUP_FORMAT, "tables": tables}, indent=1)


def restore_backup(text: str | bytes) -> int:
    """Replace all data with a backup. On any problem the existing data is left as it was."""
    try:
        backup = json.loads(text)
    except ValueError as exc:
        raise ValueError("That file is not valid JSON") from exc
    if not isinstance(backup, dict) or backup.get("format") != BACKUP_FORMAT:
        raise ValueError("That file is not a backup from this app")
    tables = backup.get("tables")
    if not isinstance(tables, dict) or set(tables) != set(TABLES):
        raise ValueError("The backup is incomplete")
    count = 0
    with connect() as conn:
        for table in reversed(TABLES):
            conn.execute(f"DELETE FROM {table}")
        for table in TABLES:
            for row in tables[table]:
                if not isinstance(row, dict):
                    raise ValueError(f"The backup has a malformed row in {table}")
                _insert(conn, table, row)
                count += 1
    return count
