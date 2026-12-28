import re
from datetime import timezone

import pytest

from fitness import db, hevy, training


def make_set(**values):
    return {
        "index": 0, "type": "normal", "weight_kg": None, "reps": None, "distance_meters": None,
        "duration_seconds": None, "rpe": None, "custom_metric": None, **values,
    }


def make_workout(id="w1", title="Pull", reps=10):
    return {
        "id": id, "title": title, "routine_id": "r1", "description": "", "start_time": "2026-09-11T21:43:46+00:00",
        "end_time": "2026-09-11T22:50:00+00:00",
        "exercises": [
            {"index": 0, "title": "Bent Over Row (Barbell)", "exercise_template_id": "55E6546F", "sets": [
                make_set(type="warmup", weight_kg=40, reps=10), make_set(weight_kg=79.4, reps=reps, rpe=8), make_set(weight_kg=79.4, reps=0),
            ]},
            {"index": 1, "title": "My Custom Move", "exercise_template_id": "gone", "sets": [make_set(duration_seconds=60)]},
        ],
    }


class FakeHevy:
    def __init__(self):
        self.templates = [
            {"id": "55E6546F", "title": "Bent Over Row (Barbell)", "type": "weight_reps", "primary_muscle_group": "upper_back"},
            {"id": "RUN", "title": "Running", "type": "distance_duration", "primary_muscle_group": "cardio"},
        ]
        self.workouts = [make_workout()]
        self.events, self.posted, self.calls, self.status = [], [], [], 200
        self.routines = [{"id": "r1", "title": "Pull", "exercises": [
            {"title": "Bent Over Row (Barbell)", "exercise_template_id": "55E6546F", "sets": [
                make_set(type="warmup", reps=10), make_set(weight_kg=80, rep_range={"start": 8, "end": 12}), make_set(weight_kg=80, reps=8)]},
        ]}]

    def __call__(self, method, url, headers, timeout, params=None, json=None):
        path = url.removeprefix(hevy.URL)
        self.calls.append((path, params))
        assert headers["api-key"] == "key"
        if method == "POST":
            self.posted.append(json)
            return Reply(201, {"id": "sent"})
        key = {"/v1/exercise_templates": "templates", "/v1/workouts/events": "events"}.get(path, path.rsplit("/", 1)[1])
        items = getattr(self, key)
        # One item a page, to exercise paging.
        page = params["page"]
        name = "exercise_templates" if key == "templates" else key
        return Reply(self.status, {"page": page, "page_count": len(items), name: items[page - 1:page]})


class Reply:
    def __init__(self, status, data):
        self.status_code, self.data, self.ok, self.text = status, data, status < 400, "problem"

    def json(self):
        return self.data


@pytest.fixture
def server(monkeypatch):
    monkeypatch.setenv("HEVY_API_KEY", "key")
    fake = FakeHevy()
    monkeypatch.setattr(hevy.requests, "request", fake)
    return fake


def test_import(server):
    before = len(db.rows("SELECT * FROM exercises"))
    assert hevy.sync(timezone.utc)["workouts"] == 1
    w = db.rows("SELECT * FROM workouts")[0]
    assert (w["date"], w["duration_min"], w["started_at"]) == ("2026-09-11", 66, "2026-09-11T21:43:46Z")
    sets = db.rows("SELECT s.*, e.name FROM sets s JOIN exercises e ON e.id = s.exercise_id ORDER BY s.id")
    assert [(s["name"], s["reps"], s["duration_s"], s["warmup"]) for s in sets] == [
        ("Bent Over Row (Barbell)", 10, None, 1), ("Bent Over Row (Barbell)", 10, None, 0), ("My Custom Move", None, 60, 0),
    ]
    # Known names were linked, and only the unknown one was added.
    assert len(db.rows("SELECT * FROM exercises")) == before + 1
    routine = db.rows("SELECT id FROM routines")[0]["id"]
    assert [(p["target_sets"], p["target_reps"], p["weight_kg"]) for p in training.plan("routine", routine)] == [(2, 8, 80)]


def test_later_sync_applies_only_changes(server):
    server.workouts.append(make_workout("w2"))
    hevy.sync(timezone.utc)
    server.calls.clear()
    server.events = [{"type": "updated", "workout": make_workout("w1", "Pull day", 12)}, {"type": "deleted", "id": "w2"}]
    hevy.sync(timezone.utc)
    assert "/v1/workouts" not in [path for path, _ in server.calls]
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", next(p["since"] for path, p in server.calls if path.endswith("events")))
    assert [w["name"] for w in db.rows("SELECT * FROM workouts")] == ["Pull day"]
    assert len(db.rows("SELECT * FROM sets")) == 3
    assert len(db.rows("SELECT * FROM routines")) == 1


def track_workout():
    row = db.rows("SELECT id FROM exercises WHERE name = 'Bent Over Row (Barbell)'")[0]["id"]
    training.start("Mine", hevy.datetime.now().date())
    workout = training.current()
    db.insert("sets", workout_id=workout["id"], exercise_id=row, weight_kg=80, reps=8, rpe=6.5)
    training.finish(workout, "Mine", None)
    return workout["id"]


def test_send_then_sync_does_not_duplicate(server):
    hevy.sync(timezone.utc)
    workout_id = track_workout()
    hevy.send(workout_id)
    sent = server.posted[0]["workout"]
    assert sent["is_private"] is True and sent["start_time"] < sent["end_time"]
    assert sent["exercises"][0]["sets"][0]["rpe"] is None  # 6.5 isn't a value Hevy accepts
    with pytest.raises(hevy.HevyError):
        hevy.send(workout_id)
    # Even if the id never came back, the start time links them.
    db.apply_changes("workouts", {workout_id: {"hevy_id": None}})
    server.events = [{"type": "updated", "workout": {**make_workout("sent", "Mine"), "start_time": sent["start_time"], "end_time": sent["end_time"]}}]
    hevy.sync(timezone.utc)
    assert db.rows("SELECT id FROM workouts WHERE hevy_id = 'sent'") == [{"id": workout_id}]
    assert len(db.rows("SELECT * FROM workouts")) == 2


def test_send_needs_known_exercises(server):
    with pytest.raises(hevy.HevyError, match="Bent Over Row"):
        hevy.send(track_workout())
    assert not server.posted


def test_failed_sync_changes_nothing(server):
    server.status = 401
    with pytest.raises(hevy.HevyError, match="HEVY_API_KEY"):
        hevy.sync(timezone.utc)
    assert "hevy_synced_at" not in db.get_settings()
