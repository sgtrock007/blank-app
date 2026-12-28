"""Secrets, from environment variables or Streamlit secrets. Never stored in the database."""

import os

import streamlit as st


def secret(name: str) -> str | None:
    if os.environ.get(name):
        return os.environ[name]
    try:
        value = st.secrets.get(name)
    except FileNotFoundError:
        return None
    return str(value) if value else None
