from datetime import date, datetime, timedelta

import pytest
from streamlit.testing.v1 import AppTest

from fitness import compounds, db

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
