import streamlit as st

from fitness import db, ui

st.set_page_config(page_title="Fitness tracker", page_icon="🏋️", layout="wide")

ui.require_access()
db.init()
ui.show_toast()

page = st.navigation(
    {
        "": [st.Page("views/today.py", title="Today", icon=":material/today:", default=True)],
        "Training": [
            st.Page("views/workouts.py", title="Workouts", icon=":material/fitness_center:"),
            st.Page("views/nutrition.py", title="Nutrition", icon=":material/restaurant:"),
            st.Page("views/sleep.py", title="Sleep", icon=":material/bedtime:"),
        ],
        "Compounds": [
            st.Page("views/peds.py", title="PEDs", icon=":material/syringe:"),
            st.Page("views/peptides.py", title="Peptides", icon=":material/science:"),
            st.Page("views/supplements.py", title="Supplements", icon=":material/pill:"),
        ],
        "Health": [
            st.Page("views/health.py", title="Body and bloodwork", icon=":material/monitor_heart:"),
        ],
        "App": [st.Page("views/settings.py", title="Settings and backup", icon=":material/settings:")],
    }
)
page.run()
