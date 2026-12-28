"""Live workouts and routines. Every set is saved as it is logged, so a locked phone loses nothing."""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from fitness import db, hevy

PLAN = "exercise_id, position, target_sets, target_reps, weight_kg"


def current() -> dict[str, Any] | None:
    found = db.rows("SELECT * FROM workouts WHERE in_progress = 1 ORDER BY id DESC LIMIT 1")
    return found[0] if found else None


def start(name: str, day: date, routine_id: int | None = None) -> int:
    with db.connect() as conn:
        workout_id = db.insert_row(
            conn, "workouts",
            {"date": day.isoformat(), "name": name, "started_at": hevy.utc(datetime.now(timezone.utc)), "in_progress": 1},
        )
        if routine_id:
            conn.execute(
                f"INSERT INTO workout_exercises (workout_id, {PLAN})"
                f" SELECT CAST(? AS INTEGER), {PLAN} FROM routine_exercises WHERE routine_id = ? ORDER BY position, id",
                [workout_id, routine_id],
            )
    return workout_id


def plan(table: str, owner_id: int) -> list[dict[str, Any]]:
    """Exercises in a routine ('routine') or a workout ('workout'), in order."""
    assert table in ("routine", "workout")
    return db.rows(
        f"SELECT p.*, e.name, e.muscle_group, e.kind FROM {table}_exercises p JOIN exercises e ON e.id = p.exercise_id"
        f" WHERE p.{table}_id = ? ORDER BY p.position, p.id", [owner_id],
    )


def add_exercise(table: str, owner_id: int, exercise_id: int, sets: int = 3, reps: int | None = None) -> None:
    items = plan(table, owner_id)
    db.insert(
        f"{table}_exercises",
        **{
            f"{table}_id": owner_id, "exercise_id": exercise_id, "target_sets": sets, "target_reps": reps,
            "position": max((i["position"] for i in items), default=0) + 1,
        },
    )


def last_sets(exercise_ids: list[int], before: int) -> dict[int, list[dict[str, Any]]]:
    """Working sets from the latest finished workout for each exercise."""
    if not exercise_ids:
        return {}
    marks = ", ".join("?" * len(exercise_ids))
    result: dict[int, list[dict[str, Any]]] = {}
    chosen: dict[int, int] = {}
    for s in db.rows(
        "SELECT s.*, w.date FROM sets s JOIN workouts w ON w.id = s.workout_id"
        f" WHERE s.exercise_id IN ({marks}) AND w.id <> ? AND w.in_progress = 0 AND s.warmup = 0"
        " ORDER BY w.date DESC, w.id DESC, s.id", [*exercise_ids, before],
    ):
        if chosen.setdefault(s["exercise_id"], s["workout_id"]) == s["workout_id"]:
            result.setdefault(s["exercise_id"], []).append(s)
    return result


def finish(workout: dict[str, Any], name: str, notes: str | None) -> None:
    began = datetime.fromisoformat(workout["started_at"].replace("Z", "+00:00"))
    # The last set, not the button press, would be ideal, but sets carry no time; cap a forgotten session.
    minutes = min(round((datetime.now(timezone.utc) - began).total_seconds() / 60), 300)
    with db.connect() as conn:
        conn.execute(
            "UPDATE workouts SET in_progress = 0, name = ?, notes = ?, duration_min = ? WHERE id = ?",
            [name, notes, max(minutes, 1), workout["id"]],
        )
        conn.execute("DELETE FROM workout_exercises WHERE workout_id = ?", [workout["id"]])


def routine_from_workout(workout_id: int, name: str) -> int:
    """Save what was done as a routine: same exercises, set counts, first reps and top weight."""
    sets = db.rows(
        "SELECT * FROM sets WHERE workout_id = ? AND warmup = 0 ORDER BY id", [workout_id]
    )
    grouped: dict[int, list[dict[str, Any]]] = {}
    for s in sets:
        grouped.setdefault(s["exercise_id"], []).append(s)
    with db.connect() as conn:
        routine_id = db.insert_row(conn, "routines", {"name": name})
        db.insert_rows(
            conn, "routine_exercises",
            [
                {
                    "routine_id": routine_id, "exercise_id": exercise_id, "position": n, "target_sets": len(done),
                    "target_reps": done[0]["reps"], "weight_kg": max(s["weight_kg"] for s in done) or None,
                }
                for n, (exercise_id, done) in enumerate(grouped.items(), 1)
            ],
        )
    return routine_id


def describe(s: dict[str, Any], weight_unit: tuple[str, float], distance_unit: tuple[str, float]) -> str:
    """One set in words, e.g. '175 lb x 10' or '20:00, 3.1 km'."""
    label, factor = weight_unit
    weight = f"{round(s['weight_kg'] * factor, 1):g} {label}" if s["weight_kg"] else ""
    if s["reps"]:
        text = f"{weight} x {s['reps']}" if weight else f"{s['reps']} reps"
    else:
        parts = [f"{s['duration_s'] // 60}:{s['duration_s'] % 60:02d}"] if s["duration_s"] else []
        if s["distance_m"]:
            parts.append(f"{s['distance_m'] / 1000 * distance_unit[1]:.2f} {distance_unit[0]}")
        text = ", ".join([*parts, *([weight] if weight else [])])
    return text + (" (warm-up)" if s["warmup"] else "")
