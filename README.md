# Fitness tracker

A private, single-user Streamlit app for logging workouts, nutrition, sleep, PEDs, peptides, supplements, body measurements, blood pressure, bloodwork and side effects.

## Run it

```
pip install -r requirements.txt
streamlit run streamlit_app.py
```

On your own computer it opens without a password. From any other address it stays locked until you set `APP_PASSWORD`, either as an environment variable or in `.streamlit/secrets.toml` (Streamlit Community Cloud: app settings, Secrets):

```toml
APP_PASSWORD = "a long password"
```

## Your data

Everything is stored, unencrypted, in `data/fitness.db`, which git ignores. Set `FITNESS_DB_PATH` to put it elsewhere.

**Streamlit Community Cloud erases local files when the app restarts.** Run the app on your own computer or on a host with a persistent disk, or download a backup from **Settings and backup** after each session.

## What it doesn't do

It records what you enter. It never suggests compounds, doses or cycles. The calculators only convert a dose you supply into a volume, and the "amount remaining" chart is a simple decay estimate, not a blood level. It isn't medical advice.

## Code

| Path | Contents |
| --- | --- |
| `streamlit_app.py` | Access check and navigation |
| `views/` | One file per page |
| `fitness/compounds.py` | Shared page for PEDs, peptides and supplements |
| `fitness/calc.py` | Calculations, with no app or database code |
| `fitness/db.py` | SQLite schema, queries, backup and restore |
| `fitness/ui.py` | Units, local time, charts, editable tables |

Run the tests with `pip install pytest && python -m pytest`.
