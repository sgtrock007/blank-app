from datetime import timedelta

import pandas as pd
import streamlit as st

from fitness import calc, db, ui

today = ui.today()
wlabel, wfactor = ui.unit("weight")
dlabel, dfactor = ui.unit("distance")
exercises = db.rows("SELECT * FROM exercises ORDER BY name")
by_name = {e["name"]: e["id"] for e in exercises}

st.title("Workouts")
log, progress, past, cardio, library = st.tabs(["Log", "Progress", "History", "Cardio", "Exercises"])

with log:
    previous = db.rows("SELECT id, date, name FROM workouts ORDER BY date DESC, id DESC LIMIT 30")
    source = st.selectbox(
        "Start from", [None, *previous],
        format_func=lambda w: "Blank workout" if w is None else f"{w['name']} ({w['date']})",
        help="Copies the sets from an earlier workout so you only change what's different.",
    )
    columns = ["Exercise", "Weight", "Reps", "RPE", "Warm-up"]
    template = pd.DataFrame(
        [
            (s["name"], round(s["weight_kg"] * wfactor, 1), s["reps"], s["rpe"], bool(s["warmup"]))
            for s in db.rows(
                "SELECT e.name, s.* FROM sets s JOIN exercises e ON e.id = s.exercise_id"
                " WHERE s.workout_id = ? ORDER BY s.id", [source["id"]],
            )
        ] if source else [],
        columns=columns,
    ).astype({"Exercise": "object", "Weight": "float", "Reps": "Int64", "RPE": "float", "Warm-up": "bool"})
    version = st.session_state.setdefault("workout-version", 0)
    a, b, c = st.columns(3)
    day = a.date_input("Date", today, max_value=today, key=f"w-date-{version}")
    name = b.text_input("Name", source["name"] if source else "", placeholder="Push day", key=f"w-name-{version}-{source and source['id']}")
    minutes = c.number_input("Duration (min)", 0, 1440, None, key=f"w-min-{version}")
    grid = st.data_editor(
        template,
        key=f"w-grid-{version}-{source and source['id']}",
        num_rows="dynamic",
        hide_index=True,
        width="stretch",
        column_config={
            "Exercise": st.column_config.SelectboxColumn(options=list(by_name), required=True, width="large"),
            "Weight": st.column_config.NumberColumn(f"Weight ({wlabel})", min_value=0, format="%g", help="Leave empty for bodyweight."),
            "Reps": st.column_config.NumberColumn(min_value=1, step=1, required=True),
            "RPE": st.column_config.NumberColumn(min_value=1, max_value=10, step=0.5),
            "Warm-up": st.column_config.CheckboxColumn(default=False),
        },
    )
    notes = st.text_input("Notes", placeholder="Optional", key=f"w-notes-{version}")
    if st.button("Save workout", type="primary"):
        complete = grid.dropna(subset=["Exercise", "Reps"])
        if complete.empty:
            st.error("Add at least one set, with an exercise and reps.")
        elif len(complete) < len(grid):
            st.error("Some sets are missing an exercise or reps. Fill them in or delete them.")
        else:
            db.save_workout(
                {"date": day.isoformat(), "name": name.strip() or "Workout", "duration_min": minutes, "notes": notes or None},
                [
                    {
                        "exercise_id": by_name[row["Exercise"]],
                        "weight_kg": 0.0 if pd.isna(row["Weight"]) else float(row["Weight"]) / wfactor,
                        "reps": int(row["Reps"]),
                        "rpe": None if pd.isna(row["RPE"]) else float(row["RPE"]),
                        "warmup": int(not pd.isna(row["Warm-up"]) and bool(row["Warm-up"])),
                    }
                    for _, row in complete.iterrows()
                ],
            )
            st.session_state["workout-version"] += 1
            ui.saved("Workout saved")

with progress:
    working = db.query(
        "SELECT w.date, e.name, e.muscle_group, s.weight_kg, s.reps FROM sets s"
        " JOIN workouts w ON w.id = s.workout_id JOIN exercises e ON e.id = s.exercise_id"
        " WHERE s.warmup = 0 ORDER BY w.date"
    )
    if working.empty:
        st.caption("Log a workout to see your progress.")
    else:
        since = ui.range_filter("workout-range").isoformat()
        exercise = st.selectbox("Exercise", sorted(working["name"].unique()))
        chosen = working[working["name"] == exercise].copy()
        loaded = bool((chosen["weight_kg"] > 0).any())
        chosen["weight"] = chosen["weight_kg"] * wfactor
        chosen["best"] = (
            [calc.e1rm(w, r) for w, r in zip(chosen["weight"], chosen["reps"])] if loaded else chosen["reps"]
        )
        top = chosen.loc[chosen["best"].idxmax()]
        a, b, c = st.columns(3)
        if loaded:
            a.metric("Best estimated 1RM", f"{top['best']:.0f} {wlabel}", f"{round(top['weight'], 1):g} x {top['reps']} on {top['date']}", delta_color="off", delta_arrow="off")
            b.metric("Heaviest set", f"{chosen['weight'].max():.1f} {wlabel}")
        else:
            a.metric("Most reps", f"{top['best']:.0f}", top["date"], delta_color="off", delta_arrow="off")
        c.metric("Sessions", chosen["date"].nunique())
        daily = chosen[chosen["date"] >= since].groupby("date", as_index=False)["best"].max()
        ui.chart(daily, "best", f"{exercise}: " + (f"best estimated 1RM ({wlabel})" if loaded else "most reps"), fmt=",.0f")
        monday = (today - timedelta(days=today.weekday())).isoformat()
        week = working[working["date"] >= monday].groupby("muscle_group").size().sort_values(ascending=False)
        st.markdown("**Working sets this week**")
        if week.empty:
            st.caption("None yet this week.")
        else:
            st.dataframe(
                week.rename_axis("Muscle").reset_index(name="Sets"), hide_index=True,
                column_config={"Sets": st.column_config.ProgressColumn(format="%d", min_value=0, max_value=int(week.max()))},
            )

with past:
    ui.history(
        "workouts",
        db.query("SELECT id, date, name, duration_min, notes FROM workouts ORDER BY date DESC, id DESC"),
        {
            "date": st.column_config.DateColumn("Date", required=True),
            "name": st.column_config.TextColumn("Name", required=True),
            "duration_min": st.column_config.NumberColumn("Minutes", min_value=0),
            "notes": "Notes",
        },
        key="workouts",
    )
    if previous:
        workout = st.selectbox("Sets in", previous, format_func=lambda w: f"{w['name']} ({w['date']})")
        ui.history(
            "sets",
            db.query(
                "SELECT s.id, e.name, s.weight_kg, s.reps, s.rpe, s.warmup FROM sets s"
                " JOIN exercises e ON e.id = s.exercise_id WHERE s.workout_id = ? ORDER BY s.id", [workout["id"]],
            ),
            {
                "name": "Exercise",
                "weight_kg": st.column_config.NumberColumn(f"Weight ({wlabel})", min_value=0, format="%g", required=True),
                "reps": st.column_config.NumberColumn("Reps", min_value=1, step=1, required=True),
                "rpe": st.column_config.NumberColumn("RPE", min_value=1, max_value=10, step=0.5),
                "warmup": st.column_config.CheckboxColumn("Warm-up"),
            },
            key="sets", scale={"weight_kg": wfactor}, readonly=("name",),
        )

with cardio:
    with st.form("cardio", clear_on_submit=True):
        a, b, c = st.columns(3)
        cday = a.date_input("Date", today, max_value=today)
        activity = b.selectbox("Activity", ["Run", "Walk", "Cycle", "Row", "Swim", "Elliptical", "Stairs", "Sport", "Other"])
        cmin = c.number_input("Duration (min)", min_value=0.0, value=None, format="%g")
        a, b, c = st.columns(3)
        distance = a.number_input(f"Distance ({dlabel})", min_value=0.0, value=None, format="%g")
        hr = b.number_input("Average heart rate", 30, 250, None)
        cnotes = c.text_input("Notes")
        if st.form_submit_button("Save cardio", type="primary"):
            if cmin:
                db.insert(
                    "cardio", date=cday.isoformat(), activity=activity, duration_min=cmin,
                    distance_km=ui.to_metric(distance, "distance"), avg_hr=hr, notes=cnotes or None,
                )
                ui.saved("Cardio saved")
            st.error("Enter a duration.")
    ui.history(
        "cardio",
        db.query("SELECT id, date, activity, duration_min, distance_km, avg_hr, notes FROM cardio ORDER BY date DESC, id DESC"),
        {
            "date": st.column_config.DateColumn("Date", required=True),
            "activity": st.column_config.TextColumn("Activity", required=True),
            "duration_min": st.column_config.NumberColumn("Minutes", format="%g", required=True),
            "distance_km": st.column_config.NumberColumn(f"Distance ({dlabel})", format="%g"),
            "avg_hr": "Avg HR", "notes": "Notes",
        },
        key="cardio-history", scale={"distance_km": dfactor},
    )

with library:
    with st.form("exercise", clear_on_submit=True):
        a, b = st.columns(2)
        new = a.text_input("New exercise")
        group = b.selectbox("Muscle", list(db.EXERCISES))
        if st.form_submit_button("Add exercise", type="primary"):
            try:
                db.insert("exercises", name=new.strip(), muscle_group=group)
            except db.sqlite3.Error as exc:
                st.error("Enter a name." if not new.strip() else ui.explain(exc))
            else:
                ui.saved(f"Added {new.strip()}")
    ui.history(
        "exercises", db.query("SELECT id, name, muscle_group FROM exercises ORDER BY name"),
        {
            "name": st.column_config.TextColumn("Exercise", required=True),
            "muscle_group": st.column_config.SelectboxColumn("Muscle", options=list(db.EXERCISES), required=True),
        },
        key="exercises",
    )
