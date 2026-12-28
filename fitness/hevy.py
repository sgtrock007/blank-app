"""Two-way sync with Hevy (https://developers.hevy.com). Needs a key from a Hevy Pro account.

Hevy is the source of truth for anything that came from it: a later sync overwrites local edits
to those workouts and removes ones deleted in Hevy.
"""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone, tzinfo
from typing import Any, Iterator

import requests

from fitness import config, db

URL = "https://api.hevyapp.com"
MUSCLES = {
    "abdominals": "Core", "shoulders": "Shoulders", "biceps": "Biceps", "triceps": "Triceps", "forearms": "Forearms",
    "quadriceps": "Quads", "hamstrings": "Hamstrings", "calves": "Calves", "glutes": "Glutes", "abductors": "Hips",
    "adductors": "Hips", "lats": "Back", "upper_back": "Back", "traps": "Back", "lower_back": "Back", "chest": "Chest",
    "cardio": "Cardio", "full_body": "Full body",
}
KINDS = {"weight_reps": "reps", "reps_only": "reps", "bodyweight_reps": "reps", "bodyweight_assisted_reps": "assisted"}
RPE = {6, 7, 7.5, 8, 8.5, 9, 9.5, 10}  # The only values Hevy accepts


class HevyError(Exception):
    """A problem to show to the user as is."""


def connected() -> bool:
    return bool(config.secret("HEVY_API_KEY"))


def _request(method: str, path: str, **kwargs: Any) -> Any:
    headers = {"api-key": config.secret("HEVY_API_KEY") or ""}
    for attempt in range(3):
        try:
            response = requests.request(method, URL + path, headers=headers, timeout=30, **kwargs)
        except requests.RequestException as exc:
            raise HevyError("Couldn't reach Hevy. Check your connection and try again.") from exc
        # Only rate limits are retried: repeating another failed upload could post it twice.
        if response.status_code != 429 or attempt == 2:
            break
        time.sleep(2 * (attempt + 1))
    if response.status_code in (401, 403):
        raise HevyError("Hevy refused the request. Check that HEVY_API_KEY is right and Hevy Pro is active.")
    if response.status_code == 429:
        raise HevyError("Hevy is limiting requests. Wait a few minutes and try again.")
    if not response.ok:
        raise HevyError(f"Hevy returned an error ({response.status_code}): {response.text[:200]}")
    try:
        return response.json()
    except ValueError:
        return None


def _pages(path: str, key: str, size: int, **params: Any) -> Iterator[dict[str, Any]]:
    page = 1
    while True:
        data = _request("GET", path, params={"page": page, "pageSize": size, **params}) or {}
        yield from data.get(key) or []
        if page >= (data.get("page_count") or 1):
            return
        page += 1


def utc(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


class _Exercises:
    """Finds the local exercise for a Hevy one, by id, then by name, creating it if needed."""

    def __init__(self, conn: db.Connection):
        self.conn = conn
        found = conn.execute("SELECT id, name, hevy_id FROM exercises").fetchall()
        self.by_hevy = {r["hevy_id"]: r["id"] for r in found if r["hevy_id"]}
        self.by_name = {r["name"].lower(): (r["id"], r["hevy_id"]) for r in found}

    def find(self, hevy_id: str, title: str, muscle: str = "Other", kind: str = "reps") -> int:
        if hevy_id in self.by_hevy:
            return self.by_hevy[hevy_id]
        title = title.strip() or "Unnamed exercise"
        if title.lower() in self.by_name:
            local, linked = self.by_name[title.lower()]
            if not linked:
                self.conn.execute(
                    "UPDATE exercises SET hevy_id = ?, muscle_group = ?, kind = ? WHERE id = ?",
                    [hevy_id, muscle, kind, local],
                )
        else:
            local = db.insert_row(
                self.conn, "exercises", {"name": title, "muscle_group": muscle, "kind": kind, "hevy_id": hevy_id}
            )
        self.by_name[title.lower()] = (local, hevy_id)
        self.by_hevy[hevy_id] = local
        return local


def _set(s: dict[str, Any]) -> dict[str, Any] | None:
    values = {
        "weight_kg": max(s.get("weight_kg") or 0, 0),
        "reps": int(s.get("reps") or 0) or None,
        "duration_s": int(s.get("duration_seconds") or 0) or None,
        "distance_m": s.get("distance_meters") or None,
        "rpe": s.get("rpe") or None,
        "warmup": int(s.get("type") == "warmup"),
    }
    return values if values["reps"] or values["duration_s"] or values["distance_m"] else None


def _save_workout(conn: db.Connection, exercises: _Exercises, w: dict[str, Any], tz: tzinfo) -> None:
    start, end = _parse(w["start_time"]), _parse(w["end_time"])
    values = {
        "date": start.astimezone(tz).date().isoformat(),
        "name": w.get("title") or "Workout",
        "duration_min": max(round((end - start).total_seconds() / 60), 0),
        "notes": w.get("description") or None,
        "started_at": utc(start),
        "hevy_id": w["id"],
    }
    # The start time matches workouts sent from this app whose Hevy id we never received.
    row = conn.execute(
        "SELECT id FROM workouts WHERE hevy_id = ? OR (hevy_id IS NULL AND in_progress = 0 AND started_at = ?)"
        " ORDER BY hevy_id IS NULL LIMIT 1", [w["id"], values["started_at"]],
    ).fetchone()
    if row:
        workout_id = row["id"]
        conn.execute(
            f"UPDATE workouts SET {', '.join(f'{c} = ?' for c in values)} WHERE id = ?", [*values.values(), workout_id]
        )
        conn.execute("DELETE FROM sets WHERE workout_id = ?", [workout_id])
    else:
        workout_id = db.insert_row(conn, "workouts", values)
    rows = []
    for exercise in w.get("exercises") or []:
        local = exercises.find(exercise["exercise_template_id"], exercise.get("title") or "")
        rows += [
            {"workout_id": workout_id, "exercise_id": local, **s} for s in map(_set, exercise.get("sets") or []) if s
        ]
    db.insert_rows(conn, "sets", rows)


def _save_routine(conn: db.Connection, exercises: _Exercises, r: dict[str, Any]) -> None:
    name = r.get("title") or "Routine"
    row = conn.execute("SELECT id FROM routines WHERE hevy_id = ?", [r["id"]]).fetchone()
    if row:
        routine_id = row["id"]
        conn.execute("UPDATE routines SET name = ? WHERE id = ?", [name, routine_id])
        conn.execute("DELETE FROM routine_exercises WHERE routine_id = ?", [routine_id])
    else:
        routine_id = db.insert_row(conn, "routines", {"name": name, "hevy_id": r["id"]})
    rows: dict[int, dict[str, Any]] = {}
    for exercise in r.get("exercises") or []:
        sets = [s for s in exercise.get("sets") or [] if s.get("type") != "warmup"]
        first = sets[0] if sets else {}
        reps = first.get("reps") or (first.get("rep_range") or {}).get("start")
        local = exercises.find(exercise["exercise_template_id"], exercise.get("title") or "")
        if local in rows:  # Listed twice in Hevy: live workouts count sets per exercise, so combine them
            rows[local]["target_sets"] += max(len(sets), 1)
            continue
        rows[local] = {
            "routine_id": routine_id, "exercise_id": local, "position": len(rows) + 1, "target_sets": max(len(sets), 1),
            "target_reps": int(reps) if reps else None, "weight_kg": first.get("weight_kg"),
        }
    db.insert_rows(conn, "routine_exercises", list(rows.values()))


def sync(tz: tzinfo, full: bool = False) -> dict[str, int]:
    """Bring in exercises, routines and workouts. After the first time, only changed workouts."""
    began = datetime.now(timezone.utc)
    since = None if full else db.get_settings().get("hevy_synced_at")
    # Download everything first, so a network failure leaves the database untouched.
    templates = list(_pages("/v1/exercise_templates", "exercise_templates", 100))
    routines = list(_pages("/v1/routines", "routines", 10))
    deleted: set[str] = set()
    if since:
        events = list(_pages("/v1/workouts/events", "events", 10, since=since))
        deleted = {e["id"] for e in events if e["type"] == "deleted"}
        workouts = [e["workout"] for e in events if e["type"] == "updated"]
    else:
        workouts = list(_pages("/v1/workouts", "workouts", 10))
    workouts = list({w["id"]: w for w in workouts if w["id"] not in deleted}.values())
    with db.connect() as conn:
        exercises = _Exercises(conn)
        for t in templates:
            exercises.find(
                t["id"], t["title"], MUSCLES.get(t.get("primary_muscle_group"), "Other"), KINDS.get(t.get("type"), "time")
            )
        for r in routines:
            _save_routine(conn, exercises, r)
        for w in workouts:
            _save_workout(conn, exercises, w, tz)
        conn.executemany("DELETE FROM workouts WHERE hevy_id = ?", [[i] for i in deleted])
        # Overlap the next check a little in case the clocks differ.
        db.set_settings(conn, {"hevy_synced_at": utc(began - timedelta(minutes=10))})
    return {"workouts": len(workouts), "routines": len(routines), "exercises": len(templates)}


def send(workout_id: int) -> None:
    """Post a finished workout to Hevy as a private workout."""
    workout = db.rows("SELECT * FROM workouts WHERE id = ?", [workout_id])[0]
    if workout["hevy_id"] or not workout["started_at"]:
        raise HevyError("Only workouts tracked live here, and not already in Hevy, can be sent.")
    sets = db.rows(
        "SELECT s.*, e.name, e.hevy_id AS template FROM sets s JOIN exercises e ON e.id = s.exercise_id"
        " WHERE s.workout_id = ? ORDER BY s.id", [workout_id],
    )
    unknown = sorted({s["name"] for s in sets if not s["template"]})
    if unknown:
        raise HevyError("Not sent, because Hevy doesn't have: " + ", ".join(unknown) + ". Sync first, or create it in Hevy.")
    exercises: dict[str, dict[str, Any]] = {}
    for s in sets:
        entry = exercises.setdefault(s["template"], {"exercise_template_id": s["template"], "sets": []})
        entry["sets"].append(
            {
                "type": "warmup" if s["warmup"] else "normal",
                "weight_kg": s["weight_kg"] or None,
                "reps": s["reps"],
                "duration_seconds": s["duration_s"],
                "distance_meters": round(s["distance_m"]) if s["distance_m"] else None,
                "rpe": s["rpe"] if s["rpe"] in RPE else None,
            }
        )
    start = _parse(workout["started_at"])
    body = {
        "title": workout["name"],
        "description": workout["notes"] or "",
        "start_time": utc(start),
        "end_time": utc(start + timedelta(minutes=max(workout["duration_min"] or 0, 1))),
        "is_private": True,
        "exercises": list(exercises.values()),
    }
    reply = _request("POST", "/v1/workouts", json={"workout": body})
    # The reply's shape isn't documented. If there's no id, the next sync links it by start time.
    reply = reply.get("workout", reply) if isinstance(reply, dict) else reply
    reply = reply[0] if isinstance(reply, list) and reply else reply
    if isinstance(reply, dict) and isinstance(reply.get("id"), str):
        db.apply_changes("workouts", {workout_id: {"hevy_id": reply["id"]}})
