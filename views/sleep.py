import sqlite3
from datetime import time

import streamlit as st

from fitness import calc, db, ui

today = ui.today()
goal = float(db.get_settings()["sleep_h"])

st.title("Sleep")
with st.form("sleep"):
    a, b, c, d = st.columns(4)
    day = a.date_input("Morning of", today, max_value=today)
    bed = b.time_input("Asleep at", time(23, 0), step=300)
    wake = c.time_input("Woke at", time(7, 0), step=300)
    awake = d.number_input("Minutes awake overnight", 0, 720, 0)
    a, b, c = st.columns(3)
    quality = a.select_slider("Quality", [1, 2, 3, 4, 5], 3, help="1 is poor, 5 is great.")
    hrv = b.number_input("HRV (ms)", 1, 300, None, help="Optional, from a wearable.")
    notes = c.text_input("Notes")
    if st.form_submit_button("Save night", type="primary"):
        if calc.sleep_hours(bed, wake, awake) <= 0:
            st.error("Time awake is longer than the time in bed.")
        else:
            try:
                db.insert(
                    "sleep", date=day.isoformat(), bedtime=bed.isoformat("minutes"), wake_time=wake.isoformat("minutes"),
                    awake_min=awake, quality=quality, hrv=hrv, notes=notes or None,
                )
            except sqlite3.IntegrityError:
                st.error("That night is already logged. Edit it in the table below.")
            else:
                ui.saved("Night saved")

nights = db.query("SELECT * FROM sleep ORDER BY date DESC")
if not nights.empty:
    nights["hours"] = [
        calc.sleep_hours(time.fromisoformat(b), time.fromisoformat(w), a)
        for b, w, a in zip(nights["bedtime"], nights["wake_time"], nights["awake_min"])
    ]
    since = ui.range_filter("sleep-range").isoformat()
    shown = nights[nights["date"] >= since]
    if not shown.empty:
        a, b, c = st.columns(3)
        a.metric("Average sleep", f"{shown['hours'].mean():.1f} h", f"goal {goal:g} h", delta_color="off", delta_arrow="off")
        b.metric("Average quality", f"{shown['quality'].mean():.1f} of 5")
        c.metric("Nights at goal", f"{(shown['hours'] >= goal).sum()} of {len(shown)}")
    a, b = st.columns(2)
    with a:
        ui.chart(shown, "hours", "Hours asleep", kind="bar", target=("Goal", goal))
    with b:
        ui.chart(shown, "hrv", "HRV (ms)", fmt=",.0f")

st.subheader("History")
ui.history(
    "sleep", nights[["id", "date", "bedtime", "wake_time", "awake_min", "quality", "hrv", "notes"]],
    {
        "date": st.column_config.DateColumn("Morning of", required=True),
        "bedtime": st.column_config.TimeColumn("Asleep", format="HH:mm", required=True),
        "wake_time": st.column_config.TimeColumn("Woke", format="HH:mm", required=True),
        "awake_min": st.column_config.NumberColumn("Awake (min)", min_value=0, required=True),
        "quality": st.column_config.NumberColumn("Quality", min_value=1, max_value=5, step=1, required=True),
        "hrv": "HRV", "notes": "Notes",
    },
    key="sleep-history",
)
