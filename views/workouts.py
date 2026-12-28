from datetime import timedelta

import pandas as pd
import streamlit as st

from fitness import calc, db, hevy, library, training, ui

today = ui.today()
wlabel, wfactor = ui.unit("weight")
dlabel, dfactor = ui.unit("distance")
exercises = db.rows("SELECT * FROM exercises ORDER BY name")
routines = db.rows("SELECT * FROM routines ORDER BY name")
active = training.current()


def describe(s: dict) -> str:
    return training.describe(s, (wlabel, wfactor), (dlabel, dfactor))


def pick_exercise(key: str) -> dict | None:
    """Choose a body part, then an exercise. The list can also be searched by typing."""
    parts = [p for p in library.BODY_PARTS if any(e["muscle_group"] == p for e in exercises)]
    part = st.pills("Body part", parts, key=f"{key}-part")
    options = [e for e in exercises if part in (None, e["muscle_group"])]
    return st.selectbox(
        "Exercise", options, index=None, format_func=lambda e: e["name"], key=f"{key}-exercise-{part}",
        placeholder=f"Choose from {len(options)}, or type to search",
    )


def sync_button(key: str, full: bool = False) -> None:
    if st.button("Sync with Hevy", icon=":material/sync:", key=key):
        try:
            with st.spinner("Syncing with Hevy. The first time can take a minute."):
                counts = hevy.sync(ui.timezone(), full)
        except hevy.HevyError as exc:
            st.error(str(exc))
        else:
            ui.saved(f"Synced: {counts['workouts']} new or changed workouts, {counts['routines']} routines")


def show_exercise(workout: dict, item: dict, done: list[dict], last: list[dict], is_open: bool) -> None:
    timed = item["kind"] == "time"
    count = sum(not s["warmup"] for s in done)
    mark = ":material/check_circle: " if count >= item["target_sets"] else ""
    with st.expander(f"{mark}{item['name']} ({count} of {item['target_sets']})", expanded=is_open):
        if last:
            st.caption(f"Last time ({last[0]['date']}): " + ", ".join(describe(s) for s in last))
        for number, s in enumerate(done, 1):
            st.markdown(f"{number}. {describe(s)}" + (f", RPE {s['rpe']:g}" if s["rpe"] else ""))
        # Suggest the set just done, or the same set from last time, or the routine's target.
        previous = next((s for s in reversed(done) if not s["warmup"]), None) or (last[min(count, len(last) - 1)] if last else None)
        weight = (previous or item)["weight_kg"] or 0
        with st.form(f"set-{item['id']}-{len(done)}", border=False):
            with st.container(horizontal=True, vertical_alignment="bottom"):
                w = st.number_input(
                    f"Assistance ({wlabel})" if item["kind"] == "assisted" else f"Weight ({wlabel})", min_value=0.0,
                    value=round(weight * wfactor, 1), step=5.0 if wlabel == "lb" else 2.5, format="%g", width=145,
                )
                if timed:
                    minutes = st.number_input("Minutes", min_value=0.0, value=((previous or {}).get("duration_s") or 0) / 60, step=1.0, format="%g", width=145)
                    distance = st.number_input(f"Distance ({dlabel})", min_value=0.0, value=None, format="%g", width=145)
                    reps = None
                else:
                    reps = st.number_input("Reps", 1, 1000, (previous or {}).get("reps") or item["target_reps"] or 10, width=145)
                    minutes = distance = None
                rpe = st.number_input("RPE (optional)", 1.0, 10.0, None, step=0.5, format="%g", width=145)
            warmup = st.checkbox("Warm-up set")
            if st.form_submit_button("Log set", type="primary", width="stretch"):
                if timed and not minutes and not distance:
                    st.error("Enter the time or distance.")
                else:
                    db.insert(
                        "sets", workout_id=workout["id"], exercise_id=item["exercise_id"], weight_kg=w / wfactor, reps=reps,
                        duration_s=round(minutes * 60) or None if minutes else None,
                        distance_m=distance / dfactor * 1000 if distance else None, rpe=rpe, warmup=int(warmup),
                    )
                    finished = not warmup and count + 1 >= item["target_sets"]
                    st.session_state["open-exercise"] = None if finished else item["id"]
                    st.rerun()
        with st.container(horizontal=True):
            if done and st.button("Undo last set", key=f"undo-{item['id']}"):
                db.apply_changes("sets", {}, [done[-1]["id"]])
                st.session_state["open-exercise"] = item["id"]
                st.rerun()
            if not done and st.button("Remove exercise", key=f"remove-{item['id']}"):
                db.apply_changes("workout_exercises", {}, [item["id"]])
                st.rerun()


def live_workout(workout: dict) -> None:
    st.subheader(workout["name"])
    items = training.plan("workout", workout["id"])
    logged = db.rows("SELECT * FROM sets WHERE workout_id = ? ORDER BY id", [workout["id"]])
    last = training.last_sets(list({i["exercise_id"] for i in items}), workout["id"])
    done = {i["id"]: [s for s in logged if s["exercise_id"] == i["exercise_id"]] for i in items}
    chosen = st.session_state.get("open-exercise")
    if chosen not in done:
        chosen = next(
            (i["id"] for i in items if sum(not s["warmup"] for s in done[i["id"]]) < i["target_sets"]), None
        )
    for item in items:
        show_exercise(workout, item, done[item["id"]], last.get(item["exercise_id"], []), item["id"] == chosen)
    with st.container(border=True):
        st.markdown("**Add an exercise**")
        extra = pick_exercise(f"live-{len(items)}")
        sets = st.number_input("Sets", 1, 20, 3, width=145)
        if st.button("Add to workout", disabled=extra is None):
            if any(i["exercise_id"] == extra["id"] for i in items):
                st.error("That exercise is already in this workout.")
            else:
                training.add_exercise("workout", workout["id"], extra["id"], sets)
                st.rerun()
    with st.container(border=True):
        st.markdown("**Finish**")
        name = st.text_input("Name", workout["name"])
        notes = st.text_input("Notes", placeholder="Optional", key="finish-notes")
        keep = st.checkbox("Save as a routine to repeat")
        post = hevy.connected() and st.checkbox("Send to Hevy as a private workout", value=True)
        with st.container(horizontal=True):
            if st.button("Finish workout", type="primary", disabled=not logged):
                name = name.strip() or "Workout"
                training.finish(workout, name, notes or None)
                message = f"Workout saved: {len(logged)} sets"
                if keep:
                    training.routine_from_workout(workout["id"], name)
                if post:
                    try:
                        with st.spinner("Sending to Hevy"):
                            hevy.send(workout["id"])
                        message += ", sent to Hevy"
                    except hevy.HevyError as exc:
                        st.session_state["hevy-problem"] = f"Your workout is saved here, but not in Hevy. {exc}"
                ui.saved(message)
            with st.popover("Discard"):
                st.write("Delete this workout and its sets?")
                if st.button("Delete it"):
                    db.apply_changes("workouts", {}, [workout["id"]])
                    ui.saved("Workout discarded")


def start_screen() -> None:
    if problem := st.session_state.pop("hevy-problem", None):
        st.warning(problem)
    with st.container(horizontal=True):
        if st.button("Start an empty workout", type="primary", icon=":material/add:"):
            training.start("Workout", today)
            st.rerun()
        if hevy.connected():
            sync_button("sync-train")
    st.subheader("Your routines")
    if not routines:
        st.caption("Build one under Routines, or finish a workout and save it as a routine.")
    for routine in routines:
        with st.container(border=True, horizontal=True, vertical_alignment="center"):
            names = [i["name"] for i in training.plan("routine", routine["id"])]
            st.markdown(f"**{routine['name']}**  \n{', '.join(names) or 'No exercises yet'}")
            if st.button("Start", key=f"start-{routine['id']}", disabled=not names):
                training.start(routine["name"], today, routine["id"])
                st.session_state.pop("open-exercise", None)
                st.rerun()


def routine_builder() -> None:
    with st.form("new-routine", clear_on_submit=True):
        name = st.text_input("New routine", placeholder="Push day")
        if st.form_submit_button("Create", type="primary"):
            if name.strip():
                st.session_state["routine"] = db.insert("routines", name=name.strip())
                ui.saved(f"Created {name.strip()}. Now add exercises.")
            st.error("Enter a name.")
    if not routines:
        return
    ids = [r["id"] for r in routines]
    wanted = st.session_state.get("routine")
    routine = st.selectbox(
        "Edit routine", routines, index=ids.index(wanted) if wanted in ids else 0, format_func=lambda r: r["name"],
        key=f"routine-pick-{wanted}",
    )
    if routine["hevy_id"]:
        st.caption("This routine comes from Hevy, so the next sync replaces changes made here. Edit it in Hevy instead.")
    items = db.query(
        "SELECT p.id, p.position, e.name, p.target_sets, p.target_reps, p.weight_kg FROM routine_exercises p"
        " JOIN exercises e ON e.id = p.exercise_id WHERE p.routine_id = ? ORDER BY p.position, p.id", [routine["id"]],
    )
    ui.history(
        "routine_exercises", items,
        {
            "position": st.column_config.NumberColumn("Order", min_value=1, step=1, required=True, width="small"),
            "name": "Exercise",
            "target_sets": st.column_config.NumberColumn("Sets", min_value=1, step=1, required=True),
            "target_reps": st.column_config.NumberColumn("Reps", min_value=1, step=1),
            "weight_kg": st.column_config.NumberColumn(f"Weight ({wlabel})", min_value=0, format="%g"),
        },
        key="routine-items", scale={"weight_kg": wfactor}, readonly=("name",), empty="No exercises yet. Add the first one below.",
    )
    with st.container(border=True):
        st.markdown("**Add an exercise**")
        extra = pick_exercise(f"routine-{routine['id']}-{len(items)}")
        with st.container(horizontal=True):
            sets = st.number_input("Sets", 1, 20, 3, width=145, key="r-sets")
            reps = st.number_input("Reps", 1, 1000, 10, width=145, key="r-reps")
        if st.button("Add to routine", type="primary", disabled=extra is None):
            if extra["name"] in list(items["name"]):
                st.error("That exercise is already in this routine.")
            else:
                training.add_exercise("routine", routine["id"], extra["id"], sets, None if extra["kind"] == "time" else reps)
                st.session_state["routine"] = routine["id"]
                ui.saved(f"Added {extra['name']}")
    with st.popover("Delete routine"):
        st.write(f"Delete **{routine['name']}**? Workouts you've done stay.")
        if st.button("Delete permanently", key=f"delete-routine-{routine['id']}"):
            db.apply_changes("routines", {}, [routine["id"]])
            ui.saved("Routine deleted")


def show_progress() -> None:
    working = db.query(
        "SELECT w.date, e.name, e.muscle_group, e.kind, s.weight_kg, s.reps, s.duration_s FROM sets s"
        " JOIN workouts w ON w.id = s.workout_id JOIN exercises e ON e.id = s.exercise_id"
        " WHERE s.warmup = 0 ORDER BY w.date"
    )
    if working.empty:
        st.caption("Log a workout to see your progress.")
        return
    since = ui.range_filter("workout-range").isoformat()
    # Most often trained first
    exercise = st.selectbox("Exercise", list(working["name"].value_counts().index))
    chosen = working[working["name"] == exercise].copy()
    kind = chosen["kind"].iloc[0]
    chosen["weight"] = pd.to_numeric(chosen["weight_kg"]) * wfactor
    with st.container(horizontal=True):
        if kind == "time":
            chosen["best"] = pd.to_numeric(chosen["duration_s"]) / 60
            chosen = chosen.dropna(subset=["best"])
            measure = "longest set (minutes)"
            if not chosen.empty:
                st.metric("Longest", f"{chosen['best'].max():.1f} min", width=170)
        else:
            chosen = chosen.dropna(subset=["reps"])
            loaded = kind == "reps" and bool((chosen["weight"] > 0).any())
            chosen["best"] = [calc.e1rm(w, int(r)) if loaded else float(r) for w, r in zip(chosen["weight"], chosen["reps"])]
            measure = f"best estimated 1RM ({wlabel})" if loaded else "most reps"
            if not chosen.empty:
                top = chosen.loc[chosen["best"].idxmax()]
                if loaded:
                    st.metric("Best estimated 1RM", f"{top['best']:.0f} {wlabel}", width=170)
                    st.metric("From", f"{round(top['weight'], 1):g} x {top['reps']:.0f}", width=170)
                    st.metric("Heaviest set", f"{round(chosen['weight'].max(), 1):g} {wlabel}", width=170)
                else:
                    st.metric("Most reps", f"{top['best']:.0f}", width=170)
        st.metric("Sessions", chosen["date"].nunique(), width=170)
    recent = chosen[chosen["date"] >= since].copy()
    ui.chart(recent.groupby("date", as_index=False)["best"].max(), "best", f"{exercise}: {measure}", fmt=",.1f")
    if kind == "reps" and (recent["weight"] > 0).any():
        recent["volume"] = recent["weight"] * recent["reps"].astype(float)
        ui.chart(recent.groupby("date", as_index=False)["volume"].sum(), "volume", f"{exercise}: total weight lifted ({wlabel})", kind="bar", fmt=",.0f")
    monday = (today - timedelta(days=today.weekday())).isoformat()
    week = working[(working["date"] >= monday) & (working["kind"] != "time")]
    week = week.groupby("muscle_group").size().sort_values(ascending=False)
    st.markdown("**Working sets this week**")
    if week.empty:
        st.caption("None yet this week.")
    else:
        st.dataframe(
            week.rename_axis("Body part").reset_index(name="Sets"), hide_index=True,
            column_config={"Sets": st.column_config.ProgressColumn(format="%d", min_value=0, max_value=int(week.max()))},
        )


def past_workouts() -> None:
    ui.history(
        "workouts",
        db.query("SELECT id, date, name, duration_min, notes FROM workouts WHERE in_progress = 0 ORDER BY date DESC, id DESC"),
        {
            "date": st.column_config.DateColumn("Date", required=True), "name": st.column_config.TextColumn("Name", required=True),
            "duration_min": st.column_config.NumberColumn("Minutes", min_value=0), "notes": "Notes",
        },
        key="workouts",
    )
    finished = db.rows("SELECT * FROM workouts WHERE in_progress = 0 ORDER BY date DESC, id DESC")
    if not finished:
        return
    workout = st.selectbox("Workout", finished, format_func=lambda w: f"{w['name']} ({w['date']})")
    if workout["hevy_id"]:
        st.caption("This workout is in Hevy. If it changes there, the next sync replaces edits made here.")
    ui.history(
        "sets",
        db.query(
            "SELECT s.id, e.name, s.weight_kg, s.reps, s.duration_s, s.distance_m, s.rpe, s.warmup FROM sets s"
            " JOIN exercises e ON e.id = s.exercise_id WHERE s.workout_id = ? ORDER BY s.id", [workout["id"]],
        ),
        {
            "name": "Exercise",
            "weight_kg": st.column_config.NumberColumn(f"Weight ({wlabel})", min_value=0, format="%g", required=True),
            "reps": st.column_config.NumberColumn("Reps", min_value=1, step=1),
            "duration_s": st.column_config.NumberColumn("Seconds", min_value=1, step=1),
            "distance_m": st.column_config.NumberColumn("Meters", min_value=1, format="%g"),
            "rpe": st.column_config.NumberColumn("RPE", min_value=1, max_value=10, step=0.5),
            "warmup": st.column_config.CheckboxColumn("Warm-up"),
        },
        key="sets", scale={"weight_kg": wfactor}, readonly=("name",),
    )
    with st.container(horizontal=True):
        if st.button("Save as routine"):
            training.routine_from_workout(workout["id"], workout["name"])
            ui.saved(f"Saved {workout['name']} as a routine")
        if hevy.connected() and workout["started_at"] and not workout["hevy_id"] and st.button("Send to Hevy"):
            try:
                hevy.send(workout["id"])
            except hevy.HevyError as exc:
                st.error(str(exc))
            else:
                ui.saved("Sent to Hevy")
    with st.expander("Add a workout you didn't track live"):
        log_past()


def log_past() -> None:
    by_name = {e["name"]: e["id"] for e in exercises if e["kind"] != "time"}
    version = st.session_state.setdefault("past-version", 0)
    a, b, c = st.columns(3)
    day = a.date_input("Date", today, max_value=today, key=f"p-date-{version}")
    name = b.text_input("Name", placeholder="Push day", key=f"p-name-{version}")
    minutes = c.number_input("Duration (min)", 0, 1440, None, key=f"p-min-{version}")
    blank = pd.DataFrame(columns=["Exercise", "Weight", "Reps"]).astype({"Exercise": "object", "Weight": "float", "Reps": "Int64"})
    grid = st.data_editor(
        blank, key=f"p-grid-{version}", num_rows="dynamic", hide_index=True, width="stretch",
        column_config={
            "Exercise": st.column_config.SelectboxColumn(options=list(by_name), required=True, width="large"),
            "Weight": st.column_config.NumberColumn(f"Weight ({wlabel})", min_value=0, format="%g", help="Leave empty for bodyweight."),
            "Reps": st.column_config.NumberColumn(min_value=1, step=1, required=True),
        },
    )
    if st.button("Save workout", type="primary"):
        complete = grid.dropna(subset=["Exercise", "Reps"])
        if complete.empty:
            st.error("Add at least one set, with an exercise and reps.")
        elif len(complete) < len(grid):
            st.error("Some sets are missing an exercise or reps. Fill them in or delete them.")
        else:
            db.save_workout(
                {"date": day.isoformat(), "name": name.strip() or "Workout", "duration_min": minutes},
                [
                    {
                        "exercise_id": by_name[row["Exercise"]], "reps": int(row["Reps"]),
                        "weight_kg": 0.0 if pd.isna(row["Weight"]) else float(row["Weight"]) / wfactor,
                    }
                    for _, row in complete.iterrows()
                ],
            )
            st.session_state["past-version"] += 1
            ui.saved("Workout saved")


def cardio() -> None:
    with st.form("cardio", clear_on_submit=True):
        a, b, c = st.columns(3)
        day = a.date_input("Date", today, max_value=today)
        activity = b.selectbox("Activity", ["Run", "Walk", "Cycle", "Row", "Swim", "Elliptical", "Stairs", "Sport", "Other"])
        minutes = c.number_input("Duration (min)", min_value=0.0, value=None, format="%g")
        a, b, c = st.columns(3)
        distance = a.number_input(f"Distance ({dlabel})", min_value=0.0, value=None, format="%g")
        hr = b.number_input("Average heart rate", 30, 250, None)
        notes = c.text_input("Notes")
        if st.form_submit_button("Save cardio", type="primary"):
            if minutes:
                db.insert(
                    "cardio", date=day.isoformat(), activity=activity, duration_min=minutes,
                    distance_km=ui.to_metric(distance, "distance"), avg_hr=hr, notes=notes or None,
                )
                ui.saved("Cardio saved")
            st.error("Enter a duration.")
    ui.history(
        "cardio",
        db.query("SELECT id, date, activity, duration_min, distance_km, avg_hr, notes FROM cardio ORDER BY date DESC, id DESC"),
        {
            "date": st.column_config.DateColumn("Date", required=True), "activity": st.column_config.TextColumn("Activity", required=True),
            "duration_min": st.column_config.NumberColumn("Minutes", format="%g", required=True),
            "distance_km": st.column_config.NumberColumn(f"Distance ({dlabel})", format="%g"), "avg_hr": "Avg HR", "notes": "Notes",
        },
        key="cardio-history", scale={"distance_km": dfactor},
    )


def exercise_library() -> None:
    part = st.pills("Body part", library.BODY_PARTS, key="library-part")
    ui.history(
        "exercises",
        db.query(
            "SELECT id, name, muscle_group, kind FROM exercises" + (" WHERE muscle_group = ?" if part else "") + " ORDER BY name",
            [part] if part else [],
        ),
        {
            "name": st.column_config.TextColumn("Exercise", required=True, width="large"),
            "muscle_group": st.column_config.SelectboxColumn("Body part", options=library.BODY_PARTS, required=True),
            "kind": st.column_config.SelectboxColumn(
                "Logged as", options=["reps", "assisted", "time"], required=True,
                help="assisted: the weight helps you. time: minutes and distance.",
            ),
        },
        key="exercises",
    )
    with st.form("exercise", clear_on_submit=True):
        a, b, c = st.columns(3)
        name = a.text_input("New exercise")
        group = b.selectbox("Body part", library.BODY_PARTS)
        kind = c.selectbox("Logged as", ["reps", "assisted", "time"])
        if st.form_submit_button("Add exercise", type="primary"):
            try:
                db.insert("exercises", name=name.strip(), muscle_group=group, kind=kind)
            except db.Error as exc:
                st.error("Enter a name." if not name.strip() else ui.explain(exc))
            else:
                ui.saved(f"Added {name.strip()}")


st.title("Workouts")
names = ["Train", "Routines", "Progress", "History", "Cardio", "Exercises"]
train, build, progress, past, cardio_tab, exercise_tab = st.tabs(names)
with train:
    if active:
        live_workout(active)
    else:
        start_screen()
with build:
    routine_builder()
with progress:
    show_progress()
with past:
    past_workouts()
with cardio_tab:
    cardio()
with exercise_tab:
    exercise_library()
