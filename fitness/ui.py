"""Shared Streamlit helpers: local time, units, access control, charts, editable history."""

from __future__ import annotations

import hmac
import os
import sqlite3
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import altair as alt
import pandas as pd
import streamlit as st

from fitness import calc, db

LOCAL_HOSTS = {"localhost", "127.0.0.1", "[::1]"}


# --- Time: the server may be in another zone, so follow the browser ---------------------

def now() -> datetime:
    """The user's local wall-clock time, without tzinfo, to the minute."""
    try:
        current = datetime.now(ZoneInfo(st.context.timezone))
    except Exception:  # No browser timezone available (e.g. in tests)
        current = datetime.now()
    return current.replace(tzinfo=None, second=0, microsecond=0)


def today() -> date:
    return now().date()


# --- Access -----------------------------------------------------------------------------

def _password() -> str | None:
    if os.environ.get("APP_PASSWORD"):
        return os.environ["APP_PASSWORD"]
    try:
        return st.secrets.get("APP_PASSWORD")
    except FileNotFoundError:
        return None


def _is_local() -> bool:
    host = st.context.headers.get("Host", "")
    return host.rsplit(":", 1)[0] in LOCAL_HOSTS or host in LOCAL_HOSTS


def require_access() -> None:
    """Ask for the password if one is set. Without one, only serve this computer."""
    password = _password()
    if not password:
        if _is_local():
            return
        st.title("Set a password first")
        st.write(
            "This app stores private health data and is being opened from a web address, "
            "so it stays locked until you add an `APP_PASSWORD` secret or environment variable."
        )
        st.stop()
    if st.session_state.get("signed_in"):
        return
    st.title("Fitness tracker")
    with st.form("sign_in"):
        attempt = st.text_input("Password", type="password")
        if st.form_submit_button("Sign in", type="primary"):
            if hmac.compare_digest(attempt.encode(), str(password).encode()):
                st.session_state["signed_in"] = True
                st.rerun()
            st.error("Wrong password.")
    st.stop()


# --- Units ------------------------------------------------------------------------------

def unit(kind: str) -> tuple[str, float]:
    """(label, multiplier from stored metric) for 'weight', 'distance' or 'length'."""
    return calc.UNITS[db.get_settings()["units"]][kind]


def to_metric(value: float | None, kind: str) -> float | None:
    return None if value is None else value / unit(kind)[1]


# --- Saving -----------------------------------------------------------------------------

def saved(message: str) -> None:
    """Rerun so every total on the page updates, then show the confirmation."""
    st.session_state["_toast"] = message
    st.rerun()


def show_toast() -> None:
    if message := st.session_state.pop("_toast", None):
        st.toast(message, icon="✅")


def explain(exc: Exception) -> str:
    text = str(exc)
    if "UNIQUE" in text:
        return "An entry with that name or date already exists."
    if "FOREIGN KEY" in text:
        return "That item is used by other entries, so it can't be deleted."
    if "CHECK" in text or "NOT NULL" in text:
        return "A value is missing or out of range. Nothing was saved."
    return text


def _to_db(value: Any) -> Any:
    if value is None or (not isinstance(value, (list, dict)) and pd.isna(value)):
        return None
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, datetime):
        return value.isoformat(timespec="minutes")
    if isinstance(value, time):
        return value.isoformat(timespec="minutes")
    if isinstance(value, date):
        return value.isoformat()
    return value


def history(
    table: str,
    df: pd.DataFrame,
    config: dict[str, Any],
    *,
    key: str,
    scale: dict[str, float] | None = None,
    readonly: tuple[str, ...] = (),
    empty: str = "Nothing logged yet.",
) -> None:
    """Editable table. df needs an id column; `scale` maps columns to display multipliers.

    Edits come back by row position, so the widget key includes the ids: if the rows
    change underneath, pending edits are dropped instead of landing on the wrong row.
    """
    if df.empty:
        st.caption(empty)
        return
    scale = scale or {}
    ids = [int(i) for i in df["id"]]
    shown = df.drop(columns="id").copy()
    for column, factor in scale.items():
        shown[column] = (pd.to_numeric(shown[column]) * factor).round(1)
    for column in shown.columns:
        if column in ("date", "start_date", "end_date"):
            shown[column] = pd.to_datetime(shown[column]).dt.date
        elif column == "taken_at":
            shown[column] = pd.to_datetime(shown[column])
        elif column in ("bedtime", "wake_time"):
            shown[column] = [time.fromisoformat(v) for v in shown[column]]
        elif column in ("warmup", "active"):
            shown[column] = shown[column].astype(bool)

    widget = f"{key}-{hash(tuple(ids))}-{st.session_state.get(f'{key}-version', 0)}"
    st.data_editor(
        shown,
        key=widget,
        hide_index=True,
        num_rows="delete",
        width="stretch",
        column_config=config,
        disabled=list(readonly),
    )
    state = st.session_state.get(widget) or {}
    edited, deleted = state.get("edited_rows", {}), state.get("deleted_rows", [])
    if not edited and not deleted:
        st.caption("Edit a cell to change it, or select rows to delete them.")
        return
    if st.button(f"Save changes ({len(edited) + len(deleted)})", key=f"{key}-save", type="primary"):
        updates = {}
        for position, values in edited.items():
            values = {c: _to_db(v) for c, v in values.items()}
            for column, factor in scale.items():
                if values.get(column) is not None:
                    values[column] = values[column] / factor
            if values.get("taken_at"):
                values["taken_at"] = values["taken_at"][:16]
            for column in ("bedtime", "wake_time"):
                if values.get(column):
                    values[column] = values[column][:5]
            updates[ids[int(position)]] = values
        try:
            db.apply_changes(table, updates, [ids[int(p)] for p in deleted])
        except (sqlite3.Error, ValueError) as exc:
            st.error(explain(exc))
            return
        st.session_state[f"{key}-version"] = st.session_state.get(f"{key}-version", 0) + 1
        saved("Changes saved")


# --- Charts -----------------------------------------------------------------------------

def _colors() -> dict[str, str]:
    if st.context.theme.type == "dark":
        return {"mark": "#338ced", "surface": "#0e1117", "muted": "#9c9c9c"}
    return {"mark": "#257de0", "surface": "#ffffff", "muted": "#666666"}


def chart(
    df: pd.DataFrame,
    y: str,
    title: str,
    *,
    x: str = "date",
    kind: str = "line",
    target: tuple[str, float] | None = None,
    fmt: str = ",.1f",
) -> None:
    """Single-series time chart with tooltips and an optional labelled reference line."""
    data = df[[x, y]].dropna().copy()
    if data.empty:
        st.caption(f"{title}: no data yet.")
        return
    data[x] = pd.to_datetime(data[x])
    colors = _colors()
    hourly = kind == "area"
    tooltip = [
        alt.Tooltip(f"{x}:T", title="Date", format="%b %d, %Y %H:%M" if hourly else "%b %d, %Y"),
        alt.Tooltip(f"{y}:Q", title=title, format=fmt),
    ]
    # A lone day would otherwise make Altair label the axis in hours.
    span = max((data[x].max() - data[x].min()).days, 1)
    ticks: Any = {"format": "%b %d", "tickCount": min(span + 1, 6), "grid": False}
    if span < 6 and not hourly:
        ticks = {
            "format": "%b %d",
            "values": [alt.DateTime(year=d.year, month=d.month, date=d.day) for d in data[x]],
            "grid": False,
        }
    base = alt.Chart(data).encode(
        x=alt.X(f"{x}:T", title=None, axis=alt.Axis(**ticks)),
        y=alt.Y(
            f"{y}:Q", title=None, scale=alt.Scale(zero=kind != "line"), axis=alt.Axis(labelExpr="format(datum.value, ',.2~f')")
        ),
        tooltip=tooltip,
    )
    if kind == "bar":
        layers = [
            base.mark_bar(
                size=max(1, min(24, 230 / (span + 1))),  # Leaves a gap in half-width charts
                color=colors["mark"],
                cornerRadiusTopLeft=4,
                cornerRadiusTopRight=4,
            )
        ]
    elif kind == "area":
        layers = [
            base.mark_area(
                color=colors["mark"], opacity=0.1, line={"color": colors["mark"], "strokeWidth": 2}
            )
        ]
    else:
        layers = [
            base.mark_line(color=colors["mark"], strokeWidth=2, strokeJoin="round", strokeCap="round"),
            base.mark_point(
                filled=True, size=80, opacity=1, color=colors["mark"],
                stroke=colors["surface"], strokeWidth=2,
            ),
        ]
    heading = f"**{title}**"
    if target:
        label, value = target
        # Named in the heading because a label on the line would sit on top of the bars.
        heading += f" (dashed line: {label.lower()} {value:,g})"
        layers.append(
            alt.Chart(pd.DataFrame({"v": [value]}))
            .mark_rule(color=colors["muted"], strokeWidth=1.5, strokeDash=[6, 4])
            .encode(y="v:Q")
        )
    st.markdown(heading)
    st.altair_chart(alt.layer(*layers).properties(height=240), width="stretch")


def range_filter(key: str) -> date:
    """Start date of the chosen range."""
    options = {"30 days": 30, "90 days": 90, "1 year": 365, "All": 36500}
    choice = st.segmented_control(
        "Range", list(options), default="90 days", required=True, key=key, label_visibility="collapsed"
    )
    return today() - timedelta(days=options[choice] - 1)
