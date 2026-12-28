import base64
import hashlib

import streamlit as st

from fitness import db, food_photo, ui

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
with st.container(horizontal=True):
    for label, value, goal, suffix in tiles:
        with st.container(width=145):
            st.metric(label, f"{value:,.0f}{suffix}")
            st.progress(min(value / goal, 1.0) if goal else 0.0, text=f"of {goal:,.0f}{suffix}")

saved_meals = db.rows(
    "SELECT m.id, m.name, " + ", ".join(f"COALESCE(SUM(i.{m}), 0) {m}" for m in MACROS)
    + " FROM meals m LEFT JOIN meal_items i ON i.meal_id = m.id GROUP BY m.id, m.name ORDER BY m.name"
)


def macro_text(values: dict) -> str:
    return f"{values['kcal']:.0f} kcal, {values['protein']:.0f} g protein, {values['carbs']:.0f} g carbs, {values['fat']:.0f} g fat"


def save_meal(name: str, items: list[dict]) -> None:
    with db.connect() as conn:
        meal_id = db.insert_row(conn, "meals", {"name": name.strip()})
        db.insert_rows(
            conn, "meal_items", [{"meal_id": meal_id, **{k: i[k] for k in ("food", "servings", *MACROS)}} for i in items]
        )


def log_items(items: list[dict], meal: str, portion: float = 1.0) -> None:
    with db.connect() as conn:
        db.insert_rows(
            conn, "food_log",
            [
                {"date": day, "meal": meal, "food": i["food"], "servings": i["servings"] * portion, **{m: i[m] * portion for m in MACROS}}
                for i in items
            ],
        )


log, photo, meals_tab, trends, library = st.tabs(["Log", "Photo", "Saved meals", "Trends", "Foods"])
number = lambda label, **kw: st.column_config.NumberColumn(label, format="%.1f", min_value=0, required=True, **kw)

with log:
    if saved_meals:
        st.subheader("Saved meals")
        with st.form("log-meal"):
            chosen = st.selectbox("Saved meal", saved_meals, format_func=lambda m: f"{m['name']} ({m['kcal']:.0f} kcal)")
            with st.container(horizontal=True):
                portion = st.number_input("Portion", min_value=0.0, value=1.0, step=0.25, format="%g", width=145, help="0.5 logs half of it.")
                slot = st.selectbox("Eaten at", MEALS, width=170)
            if st.form_submit_button("Add meal", type="primary"):
                items = db.rows("SELECT * FROM meal_items WHERE meal_id = ? ORDER BY id", [chosen["id"]])
                if items and portion > 0:
                    log_items(items, slot, portion)
                    ui.saved(f"Added {chosen['name']}")
                st.error("That meal has no foods, or the portion is zero.")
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
                    except db.Error as exc:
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

with photo:
    if not food_photo.connected():
        st.info("To estimate meals from photos, add an `ANTHROPIC_API_KEY`. The README explains how. Each photo costs a few cents or less.")
    else:
        version = st.session_state.setdefault("photo-version", 0)
        upload = st.file_uploader(
            "Take or choose a photo of your food", type=["jpg", "jpeg", "png", "webp", "heic", "heif"], key=f"photo-{version}",
            help="The photo goes to Anthropic for the estimate. This app doesn't keep it.",
        )
        details = st.text_input(
            "Anything the photo doesn't show?", placeholder="8 oz chicken, cooked in butter", key=f"photo-details-{version}",
        )
        readable = False
        if upload:
            try:
                st.image(base64.b64decode(food_photo.prepare(upload.getvalue())), width=300)
                readable = True
            except food_photo.PhotoError as exc:
                st.error(str(exc))
            if readable and st.button("Estimate", type="primary", icon=":material/photo_camera:"):
                try:
                    with st.spinner("Looking at your food"):
                        st.session_state["estimate"] = food_photo.estimate(upload.getvalue(), details).model_dump()
                        st.session_state["estimate-photo"] = hashlib.sha256(upload.getvalue()).hexdigest()
                        st.session_state["estimate-run"] = st.session_state.get("estimate-run", 0) + 1
                except food_photo.PhotoError as exc:
                    st.error(str(exc))
        estimate = st.session_state.get("estimate")
        # An estimate only belongs with the photo it was made from.
        if estimate and upload and st.session_state["estimate-photo"] == hashlib.sha256(upload.getvalue()).hexdigest():
            run = st.session_state["estimate-run"]
            if not estimate["items"]:
                st.warning("No food found in that photo.")
            else:
                st.markdown(f"**Estimate, {estimate['confidence']} confidence.** {estimate['assumptions']}")
                st.caption("Photos can't show weight or hidden oil, so expect this to be off. Correct the grams if you know them.")
                kept = []
                for n, item in enumerate(estimate["items"]):
                    with st.container(border=True):
                        if not st.checkbox(f"**{item['name']}**", value=True, key=f"use-{run}-{n}"):
                            continue
                        grams = st.number_input("Grams", min_value=0.0, value=round(item["grams"]) * 1.0, step=10.0, format="%g", width=145, key=f"grams-{run}-{n}")
                        scale = grams / item["grams"] if item["grams"] and grams != round(item["grams"]) else 1.0
                        values = {m: round(item[m] * scale, 1) for m in MACROS}
                        st.caption(macro_text(values))
                        if grams > 0:
                            kept.append({"food": f"{item['name']} ({grams:g} g)", "servings": 1.0, **values})
                if kept:
                    st.markdown("**Total:** " + macro_text({m: sum(i[m] for i in kept) for m in MACROS}))
                slot = st.selectbox("Eaten at", MEALS, key=f"photo-meal-{run}")
                name = st.text_input("Save as a meal to reuse", placeholder="Optional name, such as Chicken bowl", key=f"photo-name-{run}")
                if st.button("Add to log", type="primary", disabled=not kept):
                    try:
                        if name.strip():
                            save_meal(name, kept)
                        log_items(kept, slot)
                    except db.Error as exc:
                        st.error(ui.explain(exc))
                    else:
                        st.session_state.pop("estimate")
                        st.session_state["photo-version"] += 1
                        ui.saved("Added your meal")

with meals_tab:
    eaten = db.rows("SELECT * FROM food_log WHERE date = ? ORDER BY id", [day])
    with st.form("save-meal", clear_on_submit=True):
        st.markdown("**Save what you ate on this day as a meal**")
        items = st.multiselect("Foods", eaten, format_func=lambda i: f"{i['food']} ({i['meal']}, {i['kcal']:.0f} kcal)", placeholder="Choose foods" if eaten else "Log some food first")
        name = st.text_input("Meal name", placeholder="Usual breakfast")
        if st.form_submit_button("Save meal", type="primary"):
            if not items or not name.strip():
                st.error("Choose at least one food and enter a name.")
            else:
                try:
                    save_meal(name, items)
                except db.Error as exc:
                    st.error(ui.explain(exc))
                else:
                    ui.saved(f"Saved {name.strip()}")
    if saved_meals:
        meal = st.selectbox("Edit meal", saved_meals, format_func=lambda m: m["name"])
        st.caption(macro_text(meal))
        with st.form(f"meal-food-{meal['id']}", clear_on_submit=True):
            food = st.selectbox("Add a saved food", foods, format_func=lambda f: f"{f['name']} ({f['serving']})", index=None)
            servings = st.number_input("Servings", min_value=0.0, value=1.0, step=0.25, format="%g", width=145)
            if st.form_submit_button("Add food"):
                if food and servings > 0:
                    db.insert("meal_items", meal_id=meal["id"], food=food["name"], servings=servings, **{m: food[m] * servings for m in MACROS})
                    ui.saved(f"Added {food['name']}")
                st.error("Choose a food and a serving above zero.")
        ui.history(
            "meal_items",
            db.query("SELECT id, food, kcal, protein, carbs, fat, fiber FROM meal_items WHERE meal_id = ? ORDER BY id", [meal["id"]]),
            {
                "food": st.column_config.TextColumn("Food", required=True), "kcal": number("Calories"), "protein": number("Protein (g)"),
                "carbs": number("Carbs (g)"), "fat": number("Fat (g)"), "fiber": number("Fiber (g)"),
            },
            key="meal-items", empty="No foods in this meal.",
        )
        with st.popover("Delete meal"):
            st.write(f"Delete **{meal['name']}**? Your food log stays as it is.")
            if st.button("Delete permanently", key=f"delete-meal-{meal['id']}"):
                db.apply_changes("meals", {}, [meal["id"]])
                ui.saved("Meal deleted")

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
            except db.Error as exc:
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
