
import streamlit as st

from fitness import db, food_photo, hevy, ui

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

st.subheader("Connections")
st.write(("A Hevy key is set. " if hevy.connected() else "Hevy isn't connected. Add a `HEVY_API_KEY`, which needs Hevy Pro. ")
         + ("An Anthropic key is set, so photo estimates are on." if food_photo.connected() else "Photo estimates are off. Add an `ANTHROPIC_API_KEY`."))
if hevy.connected():
    if last := s.get("hevy_synced_at"):
        st.caption("Regular syncs only bring in changes. Use a full import if something looks missing.")
    if st.button("Import everything from Hevy again" if last else "Import from Hevy"):
        try:
            with st.spinner("Importing from Hevy. This can take a minute."):
                counts = hevy.sync(ui.timezone(), full=True)
        except hevy.HevyError as exc:
            st.error(str(exc))
        else:
            ui.saved(f"Imported {counts['workouts']} workouts and {counts['routines']} routines")

st.subheader("Backup")
if db.database_url():
    st.write("Your data is in your hosted database, so it survives app restarts. A backup is still worth keeping.")
else:
    st.write(
        "Everything is stored in one file on the machine running this app. If that is Streamlit Community Cloud, the "
        "file is erased whenever the app restarts. Set `DATABASE_URL` to use a hosted database instead."
    )
st.download_button("Download backup", db.export_backup(), f"fitness-backup-{ui.today()}.json", "application/json")
st.caption("The backup isn't encrypted and includes your compound and bloodwork history. Store it somewhere private.")

with st.expander("Restore from a backup"):
    upload = st.file_uploader("Backup file", type="json")
    sure = st.checkbox("Replace everything currently in the app")
    if st.button("Restore", disabled=not (upload and sure)):
        try:
            count = db.restore_backup(upload.getvalue())
        except (ValueError, *db.Error) as exc:
            st.error(f"Nothing was changed. {ui.explain(exc)}")
        else:
            ui.saved(f"Restored {count} records")

with st.expander("Export one table as CSV"):
    table = st.selectbox("Table", [t for t in db.TABLES if t != "settings"])
    st.download_button("Download CSV", db.query(f"SELECT * FROM {table}").to_csv(index=False), f"{table}.csv", "text/csv")
    st.caption("CSV values are in metric units.")
