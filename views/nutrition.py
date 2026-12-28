import sqlite3

import streamlit as st

from fitness import db, ui

MACROS = ["kcal", "protein", "carbs", "fat", "fiber"]
MEALS = ["Breakfast", "Lunch", "Dinner", "Snack"]
goals = db.get_settings()
today = ui.today()

st.title("Nutrition")
day = st.date_input("Day", today, max_value=today).isoformat()
total = db.rows(
    "SELECT " + ", ".join(f"COALESCE(SUM({m}), 0) {m}" for m in MACROS) + " FROM food_log WHERE date = ?", [day]
)[0]
water = db.rows("SELECT COALESCE(SUM(ml), 0) ml FROM water WHERE date = ?", [day])[0]["ml"]
tiles = [
    ("Calories", total["kcal"], float(goals["kcal"]), ""), ("Protein", total["protein"], float(goals["protein"]), " g"),
    ("Carbs", total["carbs"], float(goals["carbs"]), " g"), ("Fat", total["fat"], float(goals["fat"]), " g"),
    ("Water", water, float(goals["water_ml"]), " mL"),
]
for column, (label, value, goal, suffix) in zip(st.columns(5), tiles):
    column.metric(label, f"{value:,.0f}{suffix}")
    column.progress(min(value / goal, 1.0) if goal else 0.0, text=f"of {goal:,.0f}{suffix}")

log, trends, library = st.tabs(["Log", "Trends", "Saved foods"])
number = lambda label, **kw: st.column_config.NumberColumn(label, format="%.1f", min_value=0, required=True, **kw)

with log:
    left, right = st.columns(2, gap="large")
    with left:
        st.subheader("From saved foods")
        foods = db.rows("SELECT * FROM foods ORDER BY name")
        with st.form("saved", clear_on_submit=True):
            food = st.selectbox("Food", foods, format_func=lambda f: f"{f['name']} ({f['serving']}, {f['kcal']:g} kcal)", index=None)
            a, b = st.columns(2)
            servings = a.number_input("Servings", min_value=0.0, value=1.0, step=0.25, format="%g", help="For a 100 g serving, 1.5 means 150 g.")
            meal = b.selectbox("Meal", MEALS)
            if st.form_submit_button("Add", type="primary"):
                if food and servings > 0:
                    db.insert(
                        "food_log", date=day, meal=meal, food=food["name"], servings=servings,
                        **{m: food[m] * servings for m in MACROS},
                    )
                    ui.saved(f"Added {food['name']}")
                st.error("Choose a food and a serving above zero.")
    with right:
        st.subheader("Something else")
        with st.form("custom", clear_on_submit=True):
            a, b = st.columns(2)
            name = a.text_input("Name")
            cmeal = b.selectbox("Meal", MEALS)
            values = {}
            for column, (m, label) in zip(st.columns(5), zip(MACROS, ["Calories", "Protein", "Carbs", "Fat", "Fiber"])):
                values[m] = column.number_input(label, min_value=0.0, value=None, format="%g") or 0.0
            keep = st.checkbox("Save this food for next time")
            if st.form_submit_button("Add", type="primary"):
                if not name.strip():
                    st.error("Enter a name.")
                else:
                    try:
                        if keep:
                            db.insert("foods", name=name.strip(), serving="1 serving", **values)
                        db.insert("food_log", date=day, meal=cmeal, food=name.strip(), servings=1, **values)
                    except sqlite3.Error as exc:
                        st.error(ui.explain(exc))
                    else:
                        ui.saved(f"Added {name.strip()}")
    st.subheader("Eaten")
    ui.history(
        "food_log",
        db.query("SELECT id, meal, food, servings, kcal, protein, carbs, fat, fiber FROM food_log WHERE date = ? ORDER BY id", [day]),
        {
            "meal": st.column_config.SelectboxColumn("Meal", options=MEALS, required=True),
            "food": st.column_config.TextColumn("Food", required=True),
            "servings": st.column_config.NumberColumn("Servings", format="%g"),
            "kcal": number("Calories"), "protein": number("Protein (g)"), "carbs": number("Carbs (g)"),
            "fat": number("Fat (g)"), "fiber": number("Fiber (g)"),
        },
        key="food-log", readonly=("servings",), empty="No food logged for this day.",
    )
    with st.expander("Water"):
        with st.form("water", clear_on_submit=True):
            ml = st.number_input("Amount (mL)", 1, 10000, 250)
            if st.form_submit_button("Add water"):
                db.insert("water", date=day, ml=ml)
                ui.saved(f"Added {ml} mL")
        ui.history(
            "water", db.query("SELECT id, ml FROM water WHERE date = ? ORDER BY id", [day]),
            {"ml": st.column_config.NumberColumn("mL", min_value=1, required=True)}, key="water-log",
        )

with trends:
    since = ui.range_filter("food-range").isoformat()
    daily = db.query(
        "SELECT date, SUM(kcal) kcal, SUM(protein) protein FROM food_log WHERE date >= ? GROUP BY date ORDER BY date", [since]
    )
    a, b = st.columns(2)
    with a:
        ui.chart(daily, "kcal", "Calories", kind="bar", target=("Target", float(goals["kcal"])), fmt=",.0f")
    with b:
        ui.chart(daily, "protein", "Protein (g)", kind="bar", target=("Target", float(goals["protein"])), fmt=",.0f")
    if not daily.empty:
        st.caption(f"Average over {len(daily)} logged days: {daily['kcal'].mean():,.0f} kcal, {daily['protein'].mean():,.0f} g protein.")

with library:
    st.caption("Starter foods use approximate generic values. Editing a food doesn't change past entries.")
    with st.form("food", clear_on_submit=True):
        a, b = st.columns(2)
        fname = a.text_input("Food name")
        serving = b.text_input("Serving size", "100 g")
        fvalues = {}
        for column, (m, label) in zip(st.columns(5), zip(MACROS, ["Calories", "Protein", "Carbs", "Fat", "Fiber"])):
            fvalues[m] = column.number_input(label, min_value=0.0, value=None, format="%g") or 0.0
        if st.form_submit_button("Save food", type="primary"):
            try:
                db.insert("foods", name=fname.strip(), serving=serving.strip() or "1 serving", **fvalues)
            except sqlite3.Error as exc:
                st.error("Enter a name." if not fname.strip() else ui.explain(exc))
            else:
                ui.saved(f"Saved {fname.strip()}")
    ui.history(
        "foods", db.query("SELECT * FROM foods ORDER BY name"),
        {
            "name": st.column_config.TextColumn("Food", required=True), "serving": st.column_config.TextColumn("Serving", required=True),
            "kcal": number("Calories"), "protein": number("Protein (g)"), "carbs": number("Carbs (g)"),
            "fat": number("Fat (g)"), "fiber": number("Fiber (g)"),
        },
        key="foods",
    )
