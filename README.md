# Fitness tracker

A private, single-user Streamlit app for logging workouts, nutrition, sleep, PEDs, peptides, supplements, body measurements, blood pressure, bloodwork and side effects.

## Use it on your phone

You need the app on a web host and your data in a hosted database. Free tiers cover one person.

1. **Create a Postgres database**, for example at [Neon](https://neon.com) or [Supabase](https://supabase.com), and copy its connection string (`postgresql://...`).
2. **Deploy this repository** at [share.streamlit.io](https://share.streamlit.io) with `streamlit_app.py` as the main file.
3. **Add your secrets** in the app's settings, under Secrets:

   ```toml
   APP_PASSWORD = "a long password"
   DATABASE_URL = "postgresql://..."

   # Optional
   HEVY_API_KEY = "..."
   ANTHROPIC_API_KEY = "..."
   ```

4. Open the app's address on your phone and choose **Add to Home Screen**. Let your phone save the password.

Never commit these values. On your own computer they can go in `.streamlit/secrets.toml`, which git ignores, or in environment variables.

| Secret | Needed for | Where to get it |
| --- | --- | --- |
| `APP_PASSWORD` | Opening the app from anywhere but the computer it runs on | You choose it |
| `DATABASE_URL` | Keeping data on hosts that erase local files, such as Streamlit Community Cloud | Your database provider |
| `HEVY_API_KEY` | Syncing with Hevy (needs Hevy Pro) | [developers.hevy.com](https://developers.hevy.com) |
| `ANTHROPIC_API_KEY` | Estimating meals from photos (paid per use) | [platform.claude.com](https://platform.claude.com) |

## Run it on your computer

```
pip install -r requirements.txt
streamlit run streamlit_app.py
```

Without `DATABASE_URL`, data is stored in `data/fitness.db`. Set `FITNESS_DB_PATH` to put it elsewhere.

To move existing data to a hosted database, download a backup under **Settings and backup**, then restore it in the hosted app.

## Hevy

**Sync with Hevy** imports your exercises, routines and full workout history, then only what changed. Workouts you track here can be sent to Hevy, as private workouts, when you finish them. Hevy wins on conflicts: a sync replaces local edits to workouts and routines that are also in Hevy, and removes workouts you deleted there. Edits and deletions made here aren't sent to Hevy.

## Meal photos

The photo is resized, stripped of its location data and sent to Anthropic for an estimate. The app doesn't keep it. Estimates can be well off, because a photo can't show weight or hidden fat, so correct the grams when you know them.

## What it doesn't do

It records what you enter. It never suggests compounds, doses or cycles. The calculators only convert a dose you supply into a volume, and the "amount remaining" chart is a simple decay estimate, not a blood level. It isn't medical advice.

## Code

| Path | Contents |
| --- | --- |
| `streamlit_app.py` | Access check and navigation |
| `views/` | One file per page |
| `fitness/compounds.py` | Shared page for PEDs, peptides and supplements |
| `fitness/calc.py` | Calculations, with no app or database code |
| `fitness/training.py` | Live workouts and routines |
| `fitness/hevy.py` | Hevy sync |
| `fitness/food_photo.py` | Meal photo estimates |
| `fitness/library.py` | Starter exercises and foods |
| `fitness/db.py` | SQLite and Postgres schema, queries, backup and restore |
| `fitness/ui.py` | Units, local time, charts, editable tables |

Run the tests with `pip install pytest && python -m pytest`. Set `TEST_DATABASE_URL` to run them against Postgres; **that database is erased**.
