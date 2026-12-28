import pandas as pd
import streamlit as st

from fitness import calc, db, ui

today = ui.today()
wlabel, wfactor = ui.unit("weight")
llabel, lfactor = ui.unit("length")
MARKERS = [
    "Total testosterone", "Free testosterone", "Estradiol", "LH", "FSH", "Prolactin", "SHBG", "IGF-1", "TSH",
    "Hematocrit", "Hemoglobin", "ALT", "AST", "Creatinine", "eGFR", "LDL", "HDL", "Triglycerides", "ApoB",
    "Fasting glucose", "HbA1c", "PSA", "Vitamin D", "Ferritin",
]
ICONS = {"good": ":material/check_circle:", "warning": ":material/warning:", "serious": ":material/error:", "critical": ":material/emergency:"}

st.title("Body and bloodwork")
body, labs, symptoms = st.tabs(["Body and blood pressure", "Bloodwork", "Side effects"])

with body:
    with st.form("measure", clear_on_submit=True):
        a, b, c, d = st.columns(4)
        day = a.date_input("Date", today, max_value=today)
        weight = b.number_input(f"Weight ({wlabel})", min_value=0.0, value=None, format="%.1f")
        fat = c.number_input("Body fat (%)", 1.0, 75.0, None, format="%.1f")
        waist = d.number_input(f"Waist ({llabel})", min_value=0.0, value=None, format="%.1f")
        a, b, c = st.columns(3)
        systolic = a.number_input("Systolic (top)", 50, 300, None)
        diastolic = b.number_input("Diastolic (bottom)", 30, 200, None)
        pulse = c.number_input("Resting heart rate", 20, 220, None)
        if st.form_submit_button("Save", type="primary"):
            if not any((weight, fat, waist, systolic, diastolic, pulse)):
                st.error("Enter at least one measurement.")
            elif bool(systolic) != bool(diastolic):
                st.error("Enter both blood pressure numbers.")
            else:
                db.insert(
                    "measurements", date=day.isoformat(), weight_kg=ui.to_metric(weight or None, "weight"), body_fat=fat,
                    waist_cm=ui.to_metric(waist or None, "length"), systolic=systolic, diastolic=diastolic, resting_hr=pulse,
                )
                ui.saved("Measurements saved")
    data = db.query("SELECT * FROM measurements ORDER BY date DESC, id DESC")
    readings = data.dropna(subset=["systolic", "diastolic"])
    if not readings.empty:
        last = readings.iloc[0]
        status, label = calc.bp_category(int(last["systolic"]), int(last["diastolic"]))
        st.markdown(
            f"{ICONS[status]} **Latest blood pressure: {last['systolic']:.0f}/{last['diastolic']:.0f}, {label}** ({last['date']})"
        )
        if status == "critical":
            st.error(
                "Rest a few minutes and measure again. If it is still this high, contact a doctor now. With chest pain, "
                "shortness of breath, weakness, vision changes or trouble speaking, call emergency services."
            )
        elif status == "serious":
            st.warning("Repeat this on another day. If it stays in this range, talk to a doctor.")
    if not data.empty:
        since = ui.range_filter("body-range").isoformat()
        shown = data[data["date"] >= since].copy()
        shown["weight"] = pd.to_numeric(shown["weight_kg"]) * wfactor
        a, b = st.columns(2)
        with a:
            ui.chart(shown, "weight", f"Weight ({wlabel})")
            ui.chart(shown, "systolic", "Systolic (mmHg)", fmt=",.0f")
        with b:
            ui.chart(shown, "resting_hr", "Resting heart rate (bpm)", fmt=",.0f")
            ui.chart(shown, "diastolic", "Diastolic (mmHg)", fmt=",.0f")
    ui.history(
        "measurements", data,
        {
            "date": st.column_config.DateColumn("Date", required=True), "weight_kg": f"Weight ({wlabel})", "body_fat": "Body fat (%)",
            "waist_cm": f"Waist ({llabel})", "systolic": "Systolic", "diastolic": "Diastolic", "resting_hr": "Resting HR",
        },
        key="measurements", scale={"weight_kg": wfactor, "waist_cm": lfactor},
    )

with labs:
    st.caption("Use the reference range printed on your lab report. Ranges differ between labs.")
    earlier = [r["marker"] for r in db.rows("SELECT DISTINCT marker FROM labs")]
    marker = st.selectbox("Marker", sorted({*MARKERS, *earlier}), index=None, accept_new_options=True, placeholder="Choose or type one")
    if marker:
        prior = db.rows("SELECT * FROM labs WHERE marker = ? ORDER BY date DESC, id DESC LIMIT 1", [marker])
        prior = prior[0] if prior else {}
        with st.form(f"lab-{marker}", clear_on_submit=True):
            a, b, c, d, e = st.columns(5)
            lday = a.date_input("Date drawn", today, max_value=today)
            value = b.number_input("Result", value=None, format="%g")
            unit = c.text_input("Unit", prior.get("unit", ""))
            low = d.number_input("Range low", value=prior.get("ref_low"), format="%g")
            high = e.number_input("Range high", value=prior.get("ref_high"), format="%g")
            if st.form_submit_button("Save result", type="primary"):
                if value is None or not unit.strip():
                    st.error("Enter a result and its unit.")
                elif low is not None and high is not None and low > high:
                    st.error("The low end of the range is above the high end.")
                else:
                    db.insert("labs", date=lday.isoformat(), marker=marker.strip(), value=value, unit=unit.strip(), ref_low=low, ref_high=high)
                    ui.saved(f"Saved {marker}")
    results = db.query("SELECT * FROM labs ORDER BY date DESC, marker")
    if not results.empty:
        none = lambda v: None if pd.isna(v) else v
        results["flag"] = [calc.lab_flag(v, none(l), none(h)) for v, l, h in zip(results["value"], results["ref_low"], results["ref_high"])]
        latest = results.drop_duplicates("marker")
        off = latest[latest["flag"].isin(["Low", "High"])]
        if not off.empty:
            st.warning(
                "Outside range on the latest test: "
                + ", ".join(f"{r.marker} ({r.flag.lower()})" for r in off.itertuples()) + ". Go over these with a doctor."
            )
        # A unit change makes values incomparable, so each marker and unit is its own series.
        series = sorted({(r.marker, r.unit) for r in results.itertuples()})
        pick = st.selectbox("Trend", series, format_func=lambda s: f"{s[0]} ({s[1]})")
        ui.chart(results[(results["marker"] == pick[0]) & (results["unit"] == pick[1])], "value", f"{pick[0]} ({pick[1]})", fmt=",.2f")
    ui.history(
        "labs", results,
        {
            "date": st.column_config.DateColumn("Date", required=True), "marker": st.column_config.TextColumn("Marker", required=True),
            "value": st.column_config.NumberColumn("Result", format="%g", required=True), "unit": st.column_config.TextColumn("Unit", required=True),
            "ref_low": st.column_config.NumberColumn("Range low", format="%g"), "ref_high": st.column_config.NumberColumn("Range high", format="%g"),
            "flag": "Flag",
        },
        key="labs", readonly=("flag",),
    )

with symptoms:
    with st.form("symptom", clear_on_submit=True):
        a, b, c = st.columns(3)
        sday = a.date_input("Date", today, max_value=today)
        symptom = b.text_input("What did you notice?", placeholder="Headache, acne, poor sleep")
        severity = c.select_slider("Severity", [1, 2, 3, 4, 5], 2, help="1 is mild, 5 is severe.")
        snotes = st.text_input("Notes")
        if st.form_submit_button("Save", type="primary"):
            if symptom.strip():
                db.insert("symptoms", date=sday.isoformat(), symptom=symptom.strip(), severity=severity, notes=snotes or None)
                ui.saved("Side effect saved")
            st.error("Describe what you noticed.")
    logged = db.query("SELECT * FROM symptoms ORDER BY date DESC, id DESC")
    if not logged.empty:
        # What was taken in the week before each entry, to help spot patterns.
        doses = db.query("SELECT DISTINCT substr(d.taken_at, 1, 10) AS day, c.name FROM doses d JOIN compounds c ON c.id = d.compound_id")
        def taken_before(day: str) -> str:
            start = (pd.Timestamp(day) - pd.Timedelta(days=7)).date().isoformat()
            return ", ".join(sorted(doses[(doses["day"] >= start) & (doses["day"] <= day)]["name"].unique()))
        logged["taken"] = [taken_before(d) for d in logged["date"]]
    ui.history(
        "symptoms", logged,
        {
            "date": st.column_config.DateColumn("Date", required=True), "symptom": st.column_config.TextColumn("Side effect", required=True),
            "severity": st.column_config.NumberColumn("Severity", min_value=1, max_value=5, step=1, required=True), "notes": "Notes",
            "taken": "Taken in the week before",
        },
        key="symptoms", readonly=("taken",),
    )
