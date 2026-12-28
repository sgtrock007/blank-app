"""Pure calculations. No Streamlit or database access, so all of it is unit-testable."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

LB_PER_KG = 2.2046226218
KM_PER_MILE = 1.609344
CM_PER_INCH = 2.54

# Display units per system: (label, multiplier from the stored metric value).
UNITS = {
    "metric": {"weight": ("kg", 1.0), "distance": ("km", 1.0), "length": ("cm", 1.0)},
    "imperial": {
        "weight": ("lb", LB_PER_KG),
        "distance": ("mi", 1 / KM_PER_MILE),
        "length": ("in", 1 / CM_PER_INCH),
    },
}

MASS_IN_MCG = {"mcg": 1.0, "mg": 1000.0, "g": 1_000_000.0}


def e1rm(weight: float, reps: int) -> float:
    """Estimated one-rep max (Epley). A single is its own max."""
    if reps < 1 or weight <= 0:
        return 0.0
    return weight if reps == 1 else weight * (1 + reps / 30)


def sleep_hours(bed: time, wake: time, awake_min: int = 0) -> float:
    """Hours asleep, treating a wake time at or before bedtime as the next day."""
    minutes = (wake.hour * 60 + wake.minute) - (bed.hour * 60 + bed.minute)
    if minutes <= 0:
        minutes += 24 * 60
    return max(minutes - awake_min, 0) / 60


def convert_amount(amount: float, source: str, target: str) -> float:
    if source == target:
        return amount
    if source not in MASS_IN_MCG or target not in MASS_IN_MCG:
        raise ValueError(f"Cannot convert {source} to {target}")
    return amount * MASS_IN_MCG[source] / MASS_IN_MCG[target]


def reconstitution(
    vial_amount: float, vial_unit: str, diluent_ml: float, dose: float, dose_unit: str
) -> dict[str, float]:
    """Volume to draw for a dose from a reconstituted vial (U-100: 100 units = 1 mL)."""
    if min(vial_amount, diluent_ml, dose) <= 0:
        raise ValueError("Vial amount, diluent and dose must all be above zero")
    dose_in_vial_unit = convert_amount(dose, dose_unit, vial_unit)
    ml = dose_in_vial_unit / vial_amount * diluent_ml
    return {
        "concentration": vial_amount / diluent_ml,
        "ml": ml,
        "units": ml * 100,
        "doses_per_vial": vial_amount / dose_in_vial_unit,
    }


def amount_remaining(
    doses: list[tuple[datetime, float]], half_life_h: float, at: datetime
) -> float:
    """First-order decay summed over doses, assuming instant and full absorption."""
    if half_life_h <= 0:
        raise ValueError("Half-life must be above zero")
    return sum(
        amount * 0.5 ** ((at - taken).total_seconds() / 3600 / half_life_h)
        for taken, amount in doses
        if taken <= at
    )


def is_scheduled(day: date, every_days: int, start: date, end: date | None) -> bool:
    """every_days == 0 means 'as needed', which is never scheduled."""
    if every_days < 1 or day < start or (end and day > end):
        return False
    return (day - start).days % every_days == 0


def adherence(
    dose_days: list[date],
    every_days: int,
    times_per_day: int,
    start: date,
    end: date | None,
    window_start: date,
    window_end: date,
) -> tuple[int, int]:
    """(logged, expected) scheduled doses in the window. Extra doses don't offset missed ones."""
    logged = expected = 0
    day = max(window_start, start)
    while day <= window_end:
        if is_scheduled(day, every_days, start, end):
            expected += times_per_day
            logged += min(dose_days.count(day), times_per_day)
        day += timedelta(days=1)
    return logged, expected


def bp_category(systolic: int, diastolic: int) -> tuple[str, str]:
    """(status, label) using the ACC/AHA adult thresholds."""
    if systolic > 180 or diastolic > 120:
        return "critical", "Severely high"
    if systolic >= 140 or diastolic >= 90:
        return "serious", "High (stage 2)"
    if systolic >= 130 or diastolic >= 80:
        return "warning", "High (stage 1)"
    if systolic >= 120:
        return "warning", "Elevated"
    return "good", "Normal"


def lab_flag(value: float, low: float | None, high: float | None) -> str:
    if low is None and high is None:
        return "No range"
    if low is not None and value < low:
        return "Low"
    if high is not None and value > high:
        return "High"
    return "In range"
