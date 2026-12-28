import io
from datetime import date, datetime, timedelta

import pytest
from PIL import Image
from streamlit.testing.v1 import AppTest

from fitness import compounds, db, food_photo, training

VIEWS = ["today", "workouts", "nutrition", "sleep", "peds", "peptides", "supplements", "health", "settings"]


def run(view):
    at = AppTest.from_file(f"../views/{view}.py", default_timeout=30).run()
    assert not at.exception, at.exception
    return at


def button(at, label):
    return next(b for b in at.button if b.label == label)


def number(at, label):
    return next(n for n in at.number_input if n.label.startswith(label))


def seed():
    for i in range(10):
        day = (date.today() - timedelta(days=i)).isoformat()
        db.save_workout({"date": day, "name": "Push"}, [{"exercise_id": 1, "weight_kg": 100 - i, "reps": 5}])
        db.insert("food_log", date=day, meal="Lunch", food="Rice", servings=1, kcal=2000, protein=150, carbs=1, fat=1, fiber=1)
        db.insert("sleep", date=day, bedtime="23:00", wake_time="07:00", quality=4, hrv=60 + i)
        db.insert("measurements", date=day, weight_kg=90, systolic=145, diastolic=85, resting_hr=60)
        db.insert("cardio", date=day, activity="Run", duration_min=30, distance_km=5)
    for category in ("ped", "peptide", "supplement"):
        cid = add_compound(category, half_life_h=48)
        db.insert("doses", compound_id=cid, taken_at=datetime.now().isoformat(timespec="minutes"), amount=10)
    db.insert("labs", date=day, marker="ALT", value=80, unit="U/L", ref_low=0, ref_high=40)
    db.insert("symptoms", date=date.today().isoformat(), symptom="Headache", severity=2)
    db.insert("water", date=day, ml=500)


def add_compound(category="peptide", **extra):
    return db.insert("compounds", **{
        "category": category, "name": f"Test {category}", "route": "Subcutaneous", "unit": "mg", "dose": 10,
        "every_days": 1, "start_date": date.today().isoformat(), **extra,
    })


@pytest.mark.parametrize("view", VIEWS)
def test_views_render_empty(view):
    run(view)


@pytest.mark.parametrize("view", VIEWS)
def test_views_render_with_data(view):
    seed()
    run(view)


def test_log_due_dose_from_today():
    add_compound()
    at = run("today")
    button(at, "Log now").click().run()
    assert not at.exception
    assert len(db.rows("SELECT * FROM doses")) == 1
    assert not [b for b in at.button if b.label == "Log now"]


def test_weight_is_converted_to_metric():
    at = run("today")
    number(at, "Body weight (lb)").set_value(200.0)
    button(at, "Save weight").click().run()
    assert db.rows("SELECT weight_kg FROM measurements")[0]["weight_kg"] == pytest.approx(90.72, abs=0.01)


def test_add_compound_and_log_dose():
    at = run("peptides")
    next(t for t in at.text_input if t.label == "Name").set_value("Example")
    number(at, "Dose you take").set_value(5.0)
    number(at, "Supply on hand").set_value(50.0)
    button(at, "Add").click().run()
    assert not at.exception
    button(at, "Log dose").click().run()
    assert not at.exception
    assert db.rows("SELECT amount FROM doses") == [{"amount": 5.0}]


def test_stock_counts_only_doses_after_the_count():
    cid = add_compound(stock=100, stock_at="2026-01-02T08:00:59")
    db.insert("doses", compound_id=cid, taken_at="2026-01-02T08:00", amount=10)
    db.insert("doses", compound_id=cid, taken_at="2026-01-02T08:01", amount=10)
    assert compounds.remaining_stock(db.rows("SELECT * FROM compounds")[0]) == 90


def test_calculator():
    at = run("peptides")
    number(at, "Amount in vial").set_value(5.0)
    number(at, "Water added").set_value(2.0)
    number(at, "Your dose").set_value(250.0).run()
    assert [m.value for m in at.metric] == ["0.100 mL", "10.0 units"]


def test_remote_access_requires_password(monkeypatch):
    # AppTest sends no Host header, so it counts as remote.
    at = AppTest.from_file("../streamlit_app.py", default_timeout=30).run()
    assert at.title[0].value == "Set a password first"
    monkeypatch.setenv("APP_PASSWORD", "correct")
    at = AppTest.from_file("../streamlit_app.py", default_timeout=30).run()
    at.text_input[0].set_value("wrong")
    at.button[0].click().run()
    assert at.error[0].value == "Wrong password."
    at.text_input[0].set_value("correct")
    at.button[0].click().run()
    assert at.title[0].value == "Today"


def start_routine():
    routine = db.insert("routines", name="Push")
    bench = db.rows("SELECT id FROM exercises WHERE name = 'Bench Press (Barbell)'")[0]["id"]
    plank = db.rows("SELECT id FROM exercises WHERE name = 'Plank'")[0]["id"]
    training.add_exercise("routine", routine, bench, 2, 8)
    training.add_exercise("routine", routine, plank, 1)
    at = run("workouts")
    button(at, "Start").click().run()
    assert not at.exception, at.exception
    return at


def test_live_workout_from_routine_to_progress():
    at = start_routine()
    number(at, "Weight (lb)").set_value(225.0)
    button(at, "Log set").click().run()
    # The set is stored at once, and suggested for the next one.
    assert db.rows("SELECT weight_kg, reps FROM sets") == [{"weight_kg": pytest.approx(102.06, abs=0.01), "reps": 8}]
    assert number(at, "Weight (lb)").value == 225
    button(at, "Log set").click().run()
    number(at, "Minutes").set_value(1.5)
    [b for b in at.button if b.label == "Log set"][1].click().run()
    assert db.rows("SELECT duration_s FROM sets ORDER BY id DESC LIMIT 1") == [{"duration_s": 90}]
    next(c for c in at.checkbox if c.label == "Save as a routine to repeat").check()
    button(at, "Finish workout").click().run()
    assert not at.exception, at.exception
    assert training.current() is None
    saved = db.rows("SELECT id FROM routines ORDER BY id DESC")
    assert len(saved) == 2
    assert [(i["name"], i["target_sets"], i["target_reps"]) for i in training.plan("routine", saved[0]["id"])] == [
        ("Bench Press (Barbell)", 2, 8), ("Plank", 1, None),
    ]
    # Repeating it shows what was done last time.
    at = run("workouts")
    button(at, "Start").click().run()
    assert any("225 lb x 8, 225 lb x 8" in c.value for c in at.caption)


def test_workout_survives_a_new_session():
    start_routine()
    at = run("workouts")
    assert [b.label for b in at.button if b.label == "Finish workout"]


def estimate():
    return food_photo.Estimate(
        items=[
            {"name": "Grilled chicken", "grams": 200, "kcal": 330, "protein": 62, "carbs": 0, "fat": 7, "fiber": 0},
            {"name": "Rice", "grams": 150, "kcal": 195, "protein": 4, "carbs": 42, "fat": 0.5, "fiber": 0.6},
        ],
        confidence="medium", assumptions="Assumed no added oil.",
    )


def photo_page(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    monkeypatch.setattr(food_photo, "estimate", lambda data, details: estimate())
    at = run("nutrition")
    at.file_uploader[0].upload("food.jpg", b"not a photo", "image/jpeg").run()
    assert not at.exception and "couldn't be read" in at.error[0].value
    out = io.BytesIO()
    Image.new("RGB", (60, 40), "green").save(out, "JPEG")
    at.file_uploader[0].upload("food.jpg", out.getvalue(), "image/jpeg").run()
    button(at, "Estimate").click().run()
    assert not at.exception, at.exception
    return at


def test_photo_to_log_and_saved_meal(monkeypatch):
    at = photo_page(monkeypatch)
    number(at, "Grams").set_value(100.0).run()
    next(t for t in at.text_input if t.label == "Save as a meal to reuse").set_value("Chicken bowl")
    button(at, "Add to log").click().run()
    assert not at.exception, at.exception
    assert [r["kcal"] for r in db.rows("SELECT kcal FROM food_log ORDER BY id")] == [165, 195]
    # Reuse half of the saved meal.
    number(at, "Portion").set_value(0.5)
    button(at, "Add meal").click().run()
    assert not at.exception, at.exception
    assert db.rows("SELECT SUM(kcal) k FROM food_log")[0]["k"] == 165 + 195 + 180
