import json
import os
import sqlite3

import pytest

from fitness import db


def test_seed_runs_once():
    first = db.rows("SELECT id FROM foods LIMIT 1")[0]["id"]
    db.apply_changes("foods", {}, [first])
    db._ready.clear()
    db.init()
    assert len(db.rows("SELECT * FROM foods")) == len(db.library.FOODS) - 1


def test_workout_save_is_atomic():
    with pytest.raises(db.Error):
        db.save_workout({"date": "2026-01-01", "name": "x"}, [{"exercise_id": 1, "weight_kg": 1, "reps": 0}])
    assert db.rows("SELECT * FROM workouts") == []


def test_unknown_identifiers_rejected():
    with pytest.raises(ValueError):
        db.insert("water", **{"ml) VALUES (1); --": 1})
    with pytest.raises(ValueError):
        db.apply_changes("sqlite_master", {}, [1])


def test_backup_round_trip():
    db.save_workout({"date": "2026-01-01", "name": "Push"}, [{"exercise_id": 1, "weight_kg": 100, "reps": 5}])
    backup = db.export_backup()
    db.apply_changes("workouts", {}, [1])
    assert db.rows("SELECT * FROM sets") == []  # cascades
    db.restore_backup(backup)
    assert db.export_backup() == backup


def test_failed_restore_keeps_data():
    db.insert("water", date="2026-01-01", ml=500)
    before = db.export_backup()
    bad = json.loads(before)
    bad["tables"]["water"].append({"id": 9, "date": "2026-01-01", "ml": -1})
    for text in (json.dumps(bad), "nope", "[]", '{"format": 1, "tables": {}}'):
        with pytest.raises((ValueError, *db.Error)):
            db.restore_backup(text)
        assert db.export_backup() == before


def test_new_rows_after_restore_get_new_ids():
    first = db.insert("water", date="2026-01-01", ml=500)
    db.restore_backup(db.export_backup())
    assert db.insert("water", date="2026-01-01", ml=500) > first


def test_names_are_unique_regardless_of_case():
    db.insert("meals", name="Breakfast")
    with pytest.raises(db.Error):
        db.insert("meals", name="breakfast")


def test_first_version_backup_restores():
    backup = json.loads(db.export_backup())
    backup["format"] = 1
    for table in db.ADDED_IN_FORMAT_2:
        del backup["tables"][table]
    assert db.restore_backup(json.dumps(backup)) > 0


@pytest.mark.skipif("TEST_DATABASE_URL" in os.environ, reason="SQLite only")
def test_first_version_file_is_upgraded(tmp_path, monkeypatch):
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        INSERT INTO settings VALUES ('seeded', '1');
        CREATE TABLE exercises (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE COLLATE NOCASE, muscle_group TEXT NOT NULL);
        INSERT INTO exercises VALUES (1, 'Bench Press', 'Chest');
        CREATE TABLE workouts (id INTEGER PRIMARY KEY, date TEXT NOT NULL, name TEXT NOT NULL, duration_min INTEGER, notes TEXT);
        INSERT INTO workouts VALUES (1, '2026-01-01', 'Push', 60, NULL);
        CREATE TABLE sets (id INTEGER PRIMARY KEY, workout_id INTEGER NOT NULL REFERENCES workouts(id) ON DELETE CASCADE,
            exercise_id INTEGER NOT NULL REFERENCES exercises(id), weight_kg REAL NOT NULL, reps INTEGER NOT NULL,
            rpe REAL, warmup INTEGER NOT NULL DEFAULT 0);
        CREATE INDEX idx_sets_workout ON sets(workout_id);
        INSERT INTO sets VALUES (7, 1, 1, 100, 5, 8, 0);
    """)
    conn.close()
    monkeypatch.setenv("FITNESS_DB_PATH", str(path))
    db._columns.clear()
    db.init()
    kept = db.rows("SELECT * FROM sets")[0]
    assert (kept["id"], kept["weight_kg"], kept["reps"], kept["duration_s"]) == (7, 100, 5, None)
    db.insert("sets", workout_id=1, exercise_id=1, duration_s=60)
    db.apply_changes("workouts", {}, [1])
    assert db.rows("SELECT * FROM sets") == []
    assert len(db.rows("SELECT * FROM exercises")) > 100
    assert db.rows("SELECT * FROM foods") == []  # Not seeded twice
