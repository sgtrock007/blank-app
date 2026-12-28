"""Shared page for PEDs, peptides and supplements.

This is a log of what the user decides to take. It never suggests a compound, dose or cycle.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta
from typing import Any

import pandas as pd
import streamlit as st

from fitness import calc, db, ui

ROUTES = ["Oral", "Subcutaneous", "Intramuscular", "Topical", "Nasal", "Sublingual", "Other"]
INJECTED = {"Subcutaneous", "Intramuscular"}
UNITS = ["mg", "mcg", "g", "IU", "mL", "capsule", "tablet", "scoop"]
SITES = [
    f"{side} {place}"
    for place in ("abdomen", "thigh", "glute", "ventroglute", "deltoid")
    for side in ("Left", "Right")
]


def schedule_text(c: dict[str, Any]) -> str:
    if c["every_days"] == 0:
        return "as needed"
    days = "daily" if c["every_days"] == 1 else f"every {c['every_days']} days"
    return days if c["times_per_day"] == 1 else f"{c['times_per_day']}x {days}"


def _end(c: dict[str, Any]) -> date | None:
    return date.fromisoformat(c["end_date"]) if c["end_date"] else None


def due(day: date) -> list[dict[str, Any]]:
    """Active compounds scheduled for the day, each with the number of doses logged."""
    counts = {
        r["compound_id"]: r["n"]
        for r in db.rows(
            "SELECT compound_id, COUNT(*) n FROM doses WHERE substr(taken_at, 1, 10) = ?"
            " GROUP BY compound_id",
            [day.isoformat()],
        )
    }
    return [
        {**c, "logged": counts.get(c["id"], 0)}
        for c in db.rows("SELECT * FROM compounds WHERE active = 1 ORDER BY category, name")
        if calc.is_scheduled(day, c["every_days"], date.fromisoformat(c["start_date"]), _end(c))
    ]


def remaining_stock(c: dict[str, Any]) -> float | None:
    if c["stock"] is None:
        return None
    used = db.rows(
        "SELECT COALESCE(SUM(amount), 0) n FROM doses WHERE compound_id = ? AND taken_at >= ?",
        [c["id"], c["stock_at"]],
    )[0]["n"]
    return c["stock"] - used


def _log_form(compounds: list[dict[str, Any]], key: str) -> None:
    active = [c for c in compounds if c["active"]]
    if not active:
        st.info("Add something under **Manage** first, then log doses here.")
        return
    c = st.selectbox("What did you take?", active, format_func=lambda c: c["name"], key=f"{key}-pick")
    injected = c["route"] in INJECTED
    if injected:
        last = db.rows(
            "SELECT site, MAX(taken_at) t FROM doses WHERE site IS NOT NULL GROUP BY site ORDER BY t DESC"
        )
        if last:
            st.caption(
                "Recent sites: "
                + ", ".join(f"{r['site']} ({datetime.fromisoformat(r['t']):%b %d})" for r in last[:4])
            )
    now = ui.now()
    with st.form(f"{key}-dose-{c['id']}"):
        a, b, d = st.columns(3)
        amount = a.number_input(
            f"Amount ({c['unit']})", min_value=0.0, value=float(c["dose"]), format="%g"
        )
        day = b.date_input("Date", now.date(), max_value=now.date())
        at = d.time_input("Time", now.time(), step=300)
        site = st.selectbox("Injection site", SITES, index=None) if injected else None
        notes = st.text_input("Notes", placeholder="Optional")
        if st.form_submit_button("Log dose", type="primary"):
            if amount <= 0:
                st.error("Enter an amount above zero.")
            else:
                db.insert(
                    "doses",
                    compound_id=c["id"],
                    taken_at=datetime.combine(day, at).isoformat(timespec="minutes"),
                    amount=amount,
                    site=site,
                    notes=notes or None,
                )
                ui.saved(f"Logged {c['name']}")


def _summary(compounds: list[dict[str, Any]]) -> None:
    active = [c for c in compounds if c["active"]]
    if not active:
        return
    today = ui.today()
    table = []
    for c in active:
        taken = db.rows(
            "SELECT taken_at FROM doses WHERE compound_id = ? ORDER BY taken_at", [c["id"]]
        )
        days = [date.fromisoformat(r["taken_at"][:10]) for r in taken]
        # Today isn't over, so adherence covers the 30 days up to yesterday.
        logged, expected = calc.adherence(
            days, c["every_days"], c["times_per_day"], date.fromisoformat(c["start_date"]), _end(c),
            today - timedelta(days=30), today - timedelta(days=1),
        )
        stock = remaining_stock(c)
        table.append(
            {
                "Name": c["name"],
                "Your dose": f"{c['dose']:g} {c['unit']}, {schedule_text(c)}",
                "Last taken": datetime.fromisoformat(taken[-1]["taken_at"]).strftime("%b %d, %H:%M")
                if taken else "Never",
                "Last 30 days": f"{logged} of {expected}" if expected else "No doses scheduled",
                "Supply": "Not tracked" if stock is None
                else "Used up" if stock <= 0
                else f"{stock:g} {c['unit']} ({int(stock / c['dose'] + 1e-9)} doses)",
            }
        )
    st.dataframe(pd.DataFrame(table), hide_index=True, width="stretch")


def _manage(compounds: list[dict[str, Any]], category: str, key: str) -> None:
    c = st.selectbox(
        "Edit or add", [None, *compounds],
        format_func=lambda c: "Add new" if c is None else c["name"] + ("" if c["active"] else " (inactive)"),
        key=f"{key}-edit",
    )
    v = c or {}
    has_doses = bool(c and db.rows("SELECT 1 FROM doses WHERE compound_id = ? LIMIT 1", [c["id"]]))
    stock = remaining_stock(c) if c else None
    with st.form(f"{key}-manage-{v.get('id', 'new')}", clear_on_submit=c is None):
        x, y = st.columns(2)
        name = x.text_input("Name", v.get("name", ""))
        default_route = "Oral" if category == "supplement" else "Subcutaneous" if category == "peptide" else "Intramuscular"
        route = y.selectbox("Route", ROUTES, index=ROUTES.index(v.get("route", default_route)))
        x, y, z, w = st.columns(4)
        dose = x.number_input("Dose you take", min_value=0.0, value=v.get("dose"), format="%g")
        unit = y.selectbox(
            "Unit", UNITS, index=UNITS.index(v.get("unit", "mg")), disabled=has_doses,
            help="Fixed once doses are logged, so past amounts keep their meaning.",
        )
        every = z.number_input("Every how many days", 0, 365, v.get("every_days", 1), help="0 means as needed.")
        times = w.number_input("Times per day", 1, 12, v.get("times_per_day", 1))
        x, y, z, w = st.columns(4)
        start = x.date_input("Start", date.fromisoformat(v["start_date"]) if c else ui.today())
        end = y.date_input("End", _end(c) if c else None, help="Leave empty for ongoing.")
        half_life = z.number_input(
            "Half-life (hours)", min_value=0.0, value=v.get("half_life_h"), format="%g",
            help="Optional. You supply this; it draws the estimated amount remaining.",
        )
        new_stock = w.number_input(
            "Supply on hand", min_value=0.0, value=None if stock is None else max(round(stock, 4), 0.0),
            format="%g", help="Optional, in the unit above. Counts down as you log doses.",
        )
        notes = st.text_area("Notes", v.get("notes") or "", placeholder="Brand, batch, storage, prescriber")
        active = st.checkbox("Active", bool(v.get("active", 1)))
        if st.form_submit_button("Save" if c else "Add", type="primary"):
            if not name.strip() or not dose:
                st.error("Enter a name and a dose above zero.")
            elif end and end < start:
                st.error("The end date is before the start date.")
            else:
                values = {
                    "name": name.strip(), "route": route, "unit": unit, "dose": dose,
                    "every_days": every, "times_per_day": times, "start_date": start.isoformat(),
                    "end_date": end.isoformat() if end else None, "half_life_h": half_life or None,
                    "notes": notes or None, "active": int(active),
                }
                shown = None if stock is None else max(round(stock, 4), 0.0)
                if new_stock != shown:  # Recounted or refilled: count down from now
                    values["stock"] = new_stock
                    # Seconds put this after doses already logged in the current minute.
                    values["stock_at"] = f"{ui.now().isoformat(timespec='minutes')}:59"
                try:
                    if c:
                        db.apply_changes("compounds", {c["id"]: values})
                    else:
                        db.insert("compounds", category=category, **values)
                except sqlite3.Error as exc:
                    st.error(ui.explain(exc))
                else:
                    ui.saved(f"Saved {name.strip()}")
    if c:
        with st.popover("Delete"):
            st.write(f"Delete **{c['name']}** and every dose logged for it? This can't be undone.")
            st.caption("To keep the history, untick Active instead.")
            if st.button("Delete permanently", key=f"{key}-delete-{c['id']}"):
                db.apply_changes("compounds", {}, [c["id"]])
                ui.saved(f"Deleted {c['name']}")


def _history(compounds: list[dict[str, Any]], category: str, key: str) -> None:
    with_half_life = [c for c in compounds if c["half_life_h"]]
    if with_half_life:
        c = st.selectbox(
            "Estimated amount remaining", with_half_life, format_func=lambda c: c["name"], key=f"{key}-level"
        )
        doses = [
            (datetime.fromisoformat(r["taken_at"]), r["amount"])
            for r in db.rows("SELECT taken_at, amount FROM doses WHERE compound_id = ?", [c["id"]])
        ]
        if doses:
            end = ui.now() + timedelta(days=7)
            begin = max(min(t for t, _ in doses), ui.now() - timedelta(days=90))
            points = 400
            step = (end - begin) / points
            times = [begin + step * i for i in range(points + 1)]
            ui.chart(
                pd.DataFrame(
                    {"date": times, "level": [calc.amount_remaining(doses, c["half_life_h"], t) for t in times]}
                ),
                "level", f"{c['name']} remaining ({c['unit']})", kind="area", fmt=",.2f",
            )
            st.caption(
                f"Decay from your logged doses at the {c['half_life_h']:g}-hour half-life you entered, "
                "assuming instant, complete absorption and no doses after today. "
                "It is not a blood level and shouldn't guide dosing."
            )
        else:
            st.caption("No doses logged for this yet.")
    ui.history(
        "doses",
        db.query(
            "SELECT d.id, d.taken_at, c.name, d.amount, c.unit, d.site, d.notes FROM doses d"
            " JOIN compounds c ON c.id = d.compound_id WHERE c.category = ? ORDER BY d.taken_at DESC",
            [category],
        ),
        {
            "taken_at": st.column_config.DatetimeColumn("Taken", format="MMM D, YYYY HH:mm", required=True),
            "name": "Name",
            "amount": st.column_config.NumberColumn("Amount", format="%g", required=True),
            "unit": "Unit",
            "site": st.column_config.SelectboxColumn("Site", options=SITES),
            "notes": "Notes",
        },
        key=f"{key}-history",
        readonly=("name", "unit"),
        empty="No doses logged yet.",
    )


def _syringe_result(ml: float) -> None:
    a, b = st.columns(2)
    a.metric("Draw", f"{ml:.3f} mL")
    b.metric("On a U-100 insulin syringe", f"{ml * 100:.1f} units")
    if ml > 1:
        st.warning("That is more than a 1 mL syringe holds. Check the numbers.")
    elif ml < 0.05:
        st.warning("That is under 5 units, which is hard to measure accurately.")


def _peptide_calculator() -> None:
    st.write("Works out the volume for a dose you already have. It doesn't suggest doses.")
    a, b, c = st.columns(3)
    unit = a.selectbox("Vial labelled in", ["mg", "IU"])
    vial = a.number_input(f"Amount in vial ({unit})", min_value=0.0, value=None, format="%g")
    water = b.number_input("Water added (mL)", min_value=0.0, value=None, format="%g")
    dose_unit = c.selectbox("Dose unit", ["mcg", "mg"] if unit == "mg" else ["IU"])
    dose = c.number_input(f"Your dose ({dose_unit})", min_value=0.0, value=None, format="%g")
    if not (vial and water and dose):
        st.caption("Fill in all three amounts to see the result.")
        return
    result = calc.reconstitution(vial, unit, water, dose, dose_unit)
    if result["doses_per_vial"] < 1:
        st.error("That dose is larger than the whole vial. Check the units.")
        return
    _syringe_result(result["ml"])
    st.caption(
        f"{result['concentration']:g} {unit} per mL, {int(result['doses_per_vial'] + 1e-9)} full doses per vial."
    )


def _volume_calculator() -> None:
    st.write("Works out the volume for a dose you already have. It doesn't suggest doses.")
    a, b = st.columns(2)
    strength = a.number_input("Strength on label (mg per mL)", min_value=0.0, value=None, format="%g")
    dose = b.number_input("Your dose (mg)", min_value=0.0, value=None, format="%g")
    if strength and dose:
        st.metric("Draw", f"{dose / strength:.2f} mL")


def render(category: str, title: str) -> None:
    st.title(title)
    compounds = db.rows("SELECT * FROM compounds WHERE category = ? ORDER BY active DESC, name", [category])
    _summary(compounds)
    names = ["Log", "History", "Manage"]
    if category != "supplement":
        names.append("Calculator")
    tabs = st.tabs(names)
    with tabs[0]:
        _log_form(compounds, category)
    with tabs[1]:
        _history(compounds, category, category)
    with tabs[2]:
        _manage(compounds, category, category)
    if category != "supplement":
        with tabs[3]:
            _peptide_calculator() if category == "peptide" else _volume_calculator()
        st.caption(
            "Track blood pressure, bloodwork and side effects under Body and bloodwork. "
            "This app records what you enter and isn't medical advice."
        )
