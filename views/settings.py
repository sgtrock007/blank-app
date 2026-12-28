import sqlite3

import streamlit as st

from fitness import db, ui

s = db.get_settings()
st.title("Settings and backup")

with st.form("settings"):
    units = st.radio("Units", ["imperial", "metric"], index=["imperial", "metric"].index(s["units"]),
                     format_func={"imperial": "Pounds, miles, inches", "metric": "Kilograms, kilometers, centimeters"}.get, horizontal=True)
    st.markdown("**Daily targets**")
    fields = {"kcal": "Calories", "protein": "Protein (g)", "carbs": "Carbs (g)", "fat": "Fat (g)", "water_ml": "Water (mL)", "sleep_h": "Sleep (hours)"}
    values = {
        key: column.number_input(label, min_value=0.0, value=float(s[key]), format="%g")
        for column, (key, label) in zip(st.columns(6), fields.items())
    }
    if st.form_submit_button("Save settings", type="primary"):
        db.save_settings({"units": units, **values})
        ui.saved("Settings saved")

st.subheader("Backup")
st.write(
    "Everything is stored in one file on the machine running this app. If that is Streamlit Community Cloud, "
    "the file is erased whenever the app restarts, so download a backup after each session."
)
st.download_button("Download backup", db.export_backup(), f"fitness-backup-{ui.today()}.json", "application/json")
st.caption("The backup isn't encrypted and includes your compound and bloodwork history. Store it somewhere private.")

with st.expander("Restore from a backup"):
    upload = st.file_uploader("Backup file", type="json")
    sure = st.checkbox("Replace everything currently in the app")
    if st.button("Restore", disabled=not (upload and sure)):
        try:
            count = db.restore_backup(upload.getvalue())
        except (ValueError, sqlite3.Error) as exc:
            st.error(f"Nothing was changed. {ui.explain(exc)}")
        else:
            ui.saved(f"Restored {count} records")

with st.expander("Export one table as CSV"):
    table = st.selectbox("Table", [t for t in db.TABLES if t != "settings"])
    st.download_button("Download CSV", db.query(f"SELECT * FROM {table}").to_csv(index=False), f"{table}.csv", "text/csv")
    st.caption("CSV values are in metric units.")
