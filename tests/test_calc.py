from datetime import date, datetime, time, timedelta

import pytest

from fitness import calc


def test_e1rm():
    assert calc.e1rm(100, 1) == 100
    assert calc.e1rm(100, 10) == pytest.approx(133.33, abs=0.01)


def test_sleep_crosses_midnight():
    assert calc.sleep_hours(time(23), time(7), 30) == 7.5
    assert calc.sleep_hours(time(1), time(9)) == 8


@pytest.mark.parametrize("dose,unit", [(250, "mcg"), (0.25, "mg")])
def test_reconstitution(dose, unit):
    r = calc.reconstitution(5, "mg", 2, dose, unit)
    assert r["concentration"] == 2.5
    assert r["ml"] == pytest.approx(0.1)
    assert r["units"] == pytest.approx(10)
    assert r["doses_per_vial"] == pytest.approx(20)


def test_reconstitution_rejects_bad_input():
    with pytest.raises(ValueError):
        calc.reconstitution(5, "mg", 0, 250, "mcg")
    with pytest.raises(ValueError):
        calc.reconstitution(5, "mg", 2, 10, "IU")


def test_amount_remaining_ignores_future_doses():
    t = datetime(2026, 1, 1)
    doses = [(t, 100), (t + timedelta(hours=24), 100)]
    assert calc.amount_remaining(doses, 24, t + timedelta(hours=23)) < 100
    assert calc.amount_remaining(doses, 24, t + timedelta(hours=24)) == pytest.approx(150)


def test_schedule_and_adherence():
    start = date(2026, 1, 1)
    assert calc.is_scheduled(date(2026, 1, 4), 3, start, None)
    assert not calc.is_scheduled(date(2026, 1, 5), 3, start, None)
    assert not calc.is_scheduled(date(2026, 1, 4), 3, start, date(2026, 1, 3))
    assert not calc.is_scheduled(start, 0, start, None)
    # Two doses on one day don't cover the missed day.
    assert calc.adherence([start, start], 1, 1, start, None, date(2025, 12, 1), date(2026, 1, 2)) == (1, 2)


@pytest.mark.parametrize(
    "reading,status",
    [((118, 76), "good"), ((125, 70), "warning"), ((118, 82), "warning"), ((142, 80), "serious"), ((181, 90), "critical")],
)
def test_bp(reading, status):
    assert calc.bp_category(*reading)[0] == status


def test_lab_flag():
    assert calc.lab_flag(5, 6, None) == "Low"
    assert calc.lab_flag(5, 5, 5) == "In range"
    assert calc.lab_flag(5, None, None) == "No range"
