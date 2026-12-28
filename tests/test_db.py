import json
import sqlite3

import pytest

from fitness import db


def test_seed_runs_once():
    first = db.rows("SELECT id FROM foods LIMIT 1")[0]["id"]
    db.apply_changes("foods", {}, [first])
    db.init()
    assert len(db.rows("SELECT * FROM foods")) == len(db.FOODS) - 1


def test_workout_save_is_atomic():
    with pytest.raises(sqlite3.IntegrityError):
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
        with pytest.raises((ValueError, sqlite3.Error)):
            db.restore_backup(text)
        assert db.export_backup() == before
