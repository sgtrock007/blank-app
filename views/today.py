from datetime import time, timedelta

import streamlit as st

from fitness import calc, compounds, db, training, ui

today = ui.today()
day = today.isoformat()
goals = db.get_settings()

st.title("Today")
st.caption(f"{today:%A, %B} {today.day}")

food = db.rows(
    "SELECT COALESCE(SUM(kcal), 0) kcal, COALESCE(SUM(protein), 0) protein FROM food_log WHERE date = ?", [day]
)[0]
water = db.rows("SELECT COALESCE(SUM(ml), 0) ml FROM water WHERE date = ?", [day])[0]["ml"]
night = db.rows("SELECT * FROM sleep WHERE date = ?", [day])
monday = today - timedelta(days=today.weekday())
sets = db.rows(
    "SELECT COUNT(*) n FROM sets s JOIN workouts w ON w.id = s.workout_id"
    " WHERE s.warmup = 0 AND s.reps IS NOT NULL AND w.date BETWEEN ? AND ?", [monday.isoformat(), day],
)[0]["n"]

slept = (
    calc.sleep_hours(
        time.fromisoformat(night[0]["bedtime"]), time.fromisoformat(night[0]["wake_time"]), night[0]["awake_min"]
    )
    if night else None
)
tiles = [
    ("Calories", f"{food['kcal']:,.0f}", f"of {float(goals['kcal']):,.0f}"),
    ("Protein", f"{food['protein']:,.0f} g", f"of {float(goals['protein']):,.0f} g"),
    ("Water", f"{water / 1000:.1f} L", f"of {float(goals['water_ml']) / 1000:.1f} L"),
    ("Sleep", f"{slept:.1f} h" if night else "–", f"of {float(goals['sleep_h']):g} h" if night else "not logged"),
    ("Working sets", str(sets), "this week"),
]
# A horizontal container stays side by side on a phone, where columns would stack.
with st.container(horizontal=True):
    for label, value, note in tiles:
        st.metric(label, value, note, delta_color="off", delta_arrow="off", width=145)

if training.current():
    st.page_link("views/workouts.py", label="Continue your workout", icon=":material/fitness_center:")

left, right = st.columns([3, 2], gap="large")
with left:
    st.subheader("Scheduled today")
    scheduled = compounds.due(today)
    if not scheduled:
        st.caption("Nothing scheduled. Add PEDs, peptides or supplements to see them here.")
    for item in scheduled:
        done = item["logged"] >= item["times_per_day"]
        with st.container(border=True):
            text, action = st.columns([3, 1], vertical_alignment="center")
            text.markdown(f"**{item['name']}**")
            text.caption(
                f"{item['dose']:g} {item['unit']}, {item['route'].lower()}. "
                f"{item['logged']} of {item['times_per_day']} logged."
            )
            if done:
                action.markdown(":material/check_circle: Done")
            elif action.button("Log now", key=f"log-{item['id']}", width="stretch"):
                db.insert(
                    "doses", compound_id=item["id"], amount=item["dose"],
                    taken_at=ui.now().isoformat(timespec="minutes"),
                )
                ui.saved(f"Logged {item['name']}")
    if any(i["route"] in compounds.INJECTED for i in scheduled):
        st.caption("To record an injection site, log the dose from its own page.")

with right:
    st.subheader("Quick add")
    x, y = st.columns(2)
    for column, ml in ((x, 250), (y, 500)):
        if column.button(f"Water, {ml} mL", width="stretch"):
            db.insert("water", date=day, ml=ml)
            ui.saved(f"Added {ml} mL")
    label, _ = ui.unit("weight")
    with st.form("weigh_in", clear_on_submit=True):
        weight = st.number_input(f"Body weight ({label})", min_value=0.0, value=None, format="%.1f")
        if st.form_submit_button("Save weight"):
            if weight:
                db.insert("measurements", date=day, weight_kg=ui.to_metric(weight, "weight"))
                ui.saved("Weight saved")
            st.error("Enter your weight.")
