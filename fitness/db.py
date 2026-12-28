"""SQLite or Postgres storage. Every measurement is stored in metric; the UI converts for display."""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable

import pandas as pd
import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from fitness import config, library

Error = (sqlite3.Error, psycopg.Error)
DEFAULT_PATH = Path(__file__).resolve().parent.parent / "data" / "fitness.db"
BACKUP_FORMAT = 2

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY, value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS exercises (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE CHECK (trim(name) <> ''),
    muscle_group TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'reps',
    hevy_id TEXT
);
CREATE TABLE IF NOT EXISTS workouts (
    id INTEGER PRIMARY KEY,
    date TEXT NOT NULL,
    name TEXT NOT NULL,
    duration_min INTEGER CHECK (duration_min >= 0),
    notes TEXT,
    started_at TEXT,
    in_progress INTEGER NOT NULL DEFAULT 0,
    hevy_id TEXT
);
CREATE TABLE IF NOT EXISTS sets (
    id INTEGER PRIMARY KEY,
    workout_id INTEGER NOT NULL REFERENCES workouts(id) ON DELETE CASCADE,
    exercise_id INTEGER NOT NULL REFERENCES exercises(id),
    weight_kg REAL NOT NULL DEFAULT 0 CHECK (weight_kg >= 0),
    reps INTEGER CHECK (reps > 0),
    duration_s INTEGER CHECK (duration_s > 0),
    distance_m REAL CHECK (distance_m > 0),
    rpe REAL CHECK (rpe BETWEEN 1 AND 10),
    warmup INTEGER NOT NULL DEFAULT 0,
    CHECK (reps IS NOT NULL OR duration_s IS NOT NULL OR distance_m IS NOT NULL)
);
CREATE TABLE IF NOT EXISTS routines (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL CHECK (trim(name) <> ''),
    hevy_id TEXT
);
CREATE TABLE IF NOT EXISTS routine_exercises (
    id INTEGER PRIMARY KEY,
    routine_id INTEGER NOT NULL REFERENCES routines(id) ON DELETE CASCADE,
    exercise_id INTEGER NOT NULL REFERENCES exercises(id),
    position INTEGER NOT NULL,
    target_sets INTEGER NOT NULL DEFAULT 3 CHECK (target_sets > 0),
    target_reps INTEGER CHECK (target_reps > 0),
    weight_kg REAL CHECK (weight_kg >= 0)
);
-- The exercises planned for the workout in progress, copied so the routine isn't changed.
CREATE TABLE IF NOT EXISTS workout_exercises (
    id INTEGER PRIMARY KEY,
    workout_id INTEGER NOT NULL REFERENCES workouts(id) ON DELETE CASCADE,
    exercise_id INTEGER NOT NULL REFERENCES exercises(id),
    position INTEGER NOT NULL,
    target_sets INTEGER NOT NULL DEFAULT 3 CHECK (target_sets > 0),
    target_reps INTEGER CHECK (target_reps > 0),
    weight_kg REAL CHECK (weight_kg >= 0)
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
CREATE TABLE IF NOT EXISTS meals (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE CHECK (trim(name) <> '')
);
CREATE TABLE IF NOT EXISTS meal_items (
    id INTEGER PRIMARY KEY,
    meal_id INTEGER NOT NULL REFERENCES meals(id) ON DELETE CASCADE,
    food TEXT NOT NULL,
    servings REAL NOT NULL DEFAULT 1 CHECK (servings > 0),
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
CREATE INDEX IF NOT EXISTS idx_sets_exercise ON sets(exercise_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_exercises_hevy ON exercises(hevy_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_workouts_hevy ON workouts(hevy_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_routines_hevy ON routines(hevy_id);
CREATE INDEX IF NOT EXISTS idx_food_log_date ON food_log(date);
CREATE INDEX IF NOT EXISTS idx_doses_compound ON doses(compound_id, taken_at);
"""

# Parents come before children so a restore satisfies foreign keys.
TABLES = [
    "settings", "exercises", "workouts", "sets", "routines", "routine_exercises", "workout_exercises",
    "cardio", "foods", "food_log", "meals", "meal_items", "water", "sleep", "compounds", "doses", "measurements", "labs", "symptoms",
]

# Tables that backups in the first format don't have.
ADDED_IN_FORMAT_2 = {"routines", "routine_exercises", "workout_exercises", "meals", "meal_items"}

DEFAULT_SETTINGS = {
    "units": "imperial",
    "kcal": "2500",
    "protein": "180",
    "carbs": "250",
    "fat": "80",
    "water_ml": "3000",
    "sleep_h": "8",
}

_pools: dict[str, Any] = {}
_columns: dict[tuple[str, str], set[str]] = {}
_ready: set[str] = set()


def database_url() -> str | None:
    """A Postgres address, for hosts that don't keep local files. Otherwise SQLite is used."""
    return config.secret("DATABASE_URL")


def db_path() -> Path:
    return Path(os.environ.get("FITNESS_DB_PATH") or DEFAULT_PATH)


def _target() -> str:
    return database_url() or str(db_path())


class Connection:
    """The small part of the SQLite and Postgres drivers this app uses, with '?' parameters."""

    def __init__(self, raw: Any, postgres: bool):
        self.raw, self.postgres = raw, postgres

    def _sql(self, sql: str) -> str:
        return sql.replace("?", "%s") if self.postgres else sql

    def execute(self, sql: str, params: Iterable[Any] = ()) -> Any:
        return self.raw.execute(self._sql(sql), tuple(params))

    def executemany(self, sql: str, params: Iterable[Iterable[Any]]) -> None:
        params = [tuple(p) for p in params]
        if params:
            self.raw.cursor().executemany(self._sql(sql), params)

    def columns(self, table: str) -> set[str]:
        if self.postgres:
            found = self.execute(
                "SELECT column_name AS name FROM information_schema.columns"
                " WHERE table_schema = current_schema() AND table_name = ?", [table],
            )
        else:
            found = self.execute(f"PRAGMA table_info({table})")
        return {r["name"] for r in found}


def _pool(url: str) -> Any:
    if url not in _pools:
        _pools[url] = ConnectionPool(
            url,
            open=True,
            min_size=1,
            max_size=5,
            timeout=15,
            check=ConnectionPool.check_connection,
            # Hosted connection poolers don't support prepared statements.
            kwargs={"row_factory": dict_row, "prepare_threshold": None},
        )
    return _pools[url]


@contextmanager
def connect():
    """One transaction: commits on success, rolls back on any exception."""
    if url := database_url():
        with _pool(url).connection() as raw:
            yield Connection(raw, True)
        return
    raw = sqlite3.connect(db_path(), timeout=10)
    raw.row_factory = sqlite3.Row
    raw.execute("PRAGMA foreign_keys = ON")
    try:
        with raw:
            yield Connection(raw, False)
    finally:
        raw.close()


def _schema(postgres: bool) -> list[str]:
    sql = "\n".join(line for line in SCHEMA.splitlines() if not line.startswith("--"))
    if postgres:
        for old, new in {
            "id INTEGER PRIMARY KEY": "id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY",
            "_id INTEGER": "_id BIGINT",
            " REAL": " DOUBLE PRECISION",
            " COLLATE NOCASE": "",
        }.items():
            sql = sql.replace(old, new)
        # Postgres has no NOCASE, so these keep names unique regardless of case.
        sql += """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_exercises_name ON exercises (lower(name));
            CREATE UNIQUE INDEX IF NOT EXISTS idx_foods_name ON foods (lower(name));
            CREATE UNIQUE INDEX IF NOT EXISTS idx_meals_name ON meals (lower(name));
            CREATE UNIQUE INDEX IF NOT EXISTS idx_compounds_name ON compounds (category, lower(name));
        """
    return [s for s in sql.split(";") if s.strip()]


def _upgrade_sqlite(conn: Connection) -> None:
    """Bring a file made by the first version up to date."""
    old_sets = conn.columns("sets")
    if not old_sets or "duration_s" in old_sets:
        return
    conn.execute("ALTER TABLE exercises ADD COLUMN kind TEXT NOT NULL DEFAULT 'reps'")
    conn.execute("ALTER TABLE exercises ADD COLUMN hevy_id TEXT")
    conn.execute("ALTER TABLE workouts ADD COLUMN started_at TEXT")
    conn.execute("ALTER TABLE workouts ADD COLUMN in_progress INTEGER NOT NULL DEFAULT 0")
    conn.execute("ALTER TABLE workouts ADD COLUMN hevy_id TEXT")
    # SQLite can't relax a NOT NULL, so the table is rebuilt.
    conn.execute("ALTER TABLE sets RENAME TO sets_old")
    conn.execute(next(s for s in _schema(False) if "EXISTS sets (" in s))
    columns = "id, workout_id, exercise_id, weight_kg, reps, rpe, warmup"
    conn.execute(f"INSERT INTO sets ({columns}) SELECT {columns} FROM sets_old")
    conn.execute("DROP TABLE sets_old")


def init() -> None:
    target = _target()
    if target in _ready and (database_url() or db_path().exists()):
        return
    if not database_url():
        db_path().parent.mkdir(parents=True, exist_ok=True)
    with connect() as conn:
        if conn.postgres:
            # Two sessions starting at once would otherwise race to create tables.
            conn.execute("SELECT pg_advisory_xact_lock(7203114)")
        else:
            conn.execute("BEGIN")
            _upgrade_sqlite(conn)
        for statement in _schema(conn.postgres):
            conn.raw.execute(statement)
        # Seed once per version, so deleted starter rows stay deleted.
        row = conn.execute("SELECT value FROM settings WHERE key = 'seeded'").fetchone()
        seeded = int(row["value"]) if row else 0
        if seeded < 1:
            conn.executemany(
                "INSERT INTO foods (name, serving, kcal, protein, carbs, fat, fiber)"
                " VALUES (?, '100 g', ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING",
                library.FOODS,
            )
        if seeded < 2:
            conn.executemany(
                "INSERT INTO exercises (name, muscle_group, kind) VALUES (?, ?, ?) ON CONFLICT DO NOTHING",
                [(n, part, library.kind(n)) for part, names in library.EXERCISES.items() for n in names],
            )
            set_settings(conn, {"seeded": 2})
    _ready.add(target)


def query(sql: str, params: Iterable[Any] = ()) -> pd.DataFrame:
    with connect() as conn:
        cursor = conn.execute(sql, tuple(params))
        columns = [c[0] for c in cursor.description]
        return pd.DataFrame([[r[c] for c in columns] for r in cursor.fetchall()], columns=columns)


def rows(sql: str, params: Iterable[Any] = ()) -> list[dict[str, Any]]:
    with connect() as conn:
        return [dict(r) for r in conn.execute(sql, tuple(params))]


def _check(table: str, columns: Iterable[str], conn: Connection) -> None:
    """Identifiers can't be bound as parameters, so only accept ones in the schema."""
    if table not in TABLES:
        raise ValueError(f"Unknown table: {table}")
    key = (_target(), table)
    if key not in _columns:
        _columns[key] = conn.columns(table)
    unknown = set(columns) - _columns[key]
    if unknown:
        raise ValueError(f"Unknown columns for {table}: {', '.join(sorted(map(str, unknown)))}")


def insert_row(conn: Connection, table: str, values: dict[str, Any]) -> int:
    _check(table, values, conn)
    marks = ", ".join("?" * len(values))
    cursor = conn.execute(
        f"INSERT INTO {table} ({', '.join(values)}) VALUES ({marks}) RETURNING id", values.values()
    )
    return cursor.fetchone()["id"]


def insert_rows(conn: Connection, table: str, items: list[dict[str, Any]]) -> None:
    """Insert rows that all have the same columns, in one batch."""
    if not items:
        return
    _check(table, items[0], conn)
    columns = list(items[0])
    conn.executemany(
        f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})",
        [[item[c] for c in columns] for item in items],
    )


def insert(table: str, **values: Any) -> int:
    with connect() as conn:
        return insert_row(conn, table, values)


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
        workout_id = insert_row(conn, "workouts", workout)
        insert_rows(conn, "sets", [{**s, "workout_id": workout_id} for s in sets])
        return workout_id


def get_settings() -> dict[str, str]:
    stored = {r["key"]: r["value"] for r in rows("SELECT key, value FROM settings")}
    return {**DEFAULT_SETTINGS, **stored}


def set_settings(conn: Connection, values: dict[str, Any]) -> None:
    conn.executemany(
        "INSERT INTO settings (key, value) VALUES (?, ?) "
        "ON CONFLICT (key) DO UPDATE SET value = excluded.value",
        [(k, str(v)) for k, v in values.items()],
    )


def save_settings(values: dict[str, Any]) -> None:
    with connect() as conn:
        set_settings(conn, values)


def export_backup() -> str:
    with connect() as conn:
        tables = {t: [dict(r) for r in conn.execute(f"SELECT * FROM {t}").fetchall()] for t in TABLES}
    return json.dumps({"format": BACKUP_FORMAT, "tables": tables}, indent=1)


def restore_backup(text: str | bytes) -> int:
    """Replace all data with a backup. On any problem the existing data is left as it was."""
    try:
        backup = json.loads(text)
    except ValueError as exc:
        raise ValueError("That file is not valid JSON") from exc
    if not isinstance(backup, dict) or backup.get("format") not in (1, BACKUP_FORMAT):
        raise ValueError("That file is not a backup from this app")
    tables = backup.get("tables")
    expected = set(TABLES) - (ADDED_IN_FORMAT_2 if backup["format"] == 1 else set())
    if not isinstance(tables, dict) or set(tables) != expected:
        raise ValueError("The backup is incomplete")
    count = 0
    with connect() as conn:
        for table in reversed(TABLES):
            conn.execute(f"DELETE FROM {table}")
        for table in TABLES:
            for row in tables.get(table, []):
                if not isinstance(row, dict):
                    raise ValueError(f"The backup has a malformed row in {table}")
                _check(table, row, conn)
                conn.execute(
                    f"INSERT INTO {table} ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", row.values()
                )
                count += 1
            if conn.postgres and table != "settings":
                # Restored rows keep their ids, so move the counter past them.
                conn.execute(
                    f"SELECT setval(pg_get_serial_sequence('{table}', 'id'),"
                    f" (SELECT COALESCE(MAX(id), 0) + 1 FROM {table}), false)"
                )
    return count
