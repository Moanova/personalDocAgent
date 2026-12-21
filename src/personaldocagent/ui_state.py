# -------------------------------------------------------------------
# Application  : personalDocAgent
# Script       : ui_state.py
# Version      : 0.1.0
# Date         : 2026-12-18
# Design       : TSC + Mistral Vibe
# Build        : Mistral Vibe
# -------------------------------------------------------------------
"""Shared UI state (T9.2): background-job state shared between the Streamlit main thread and
worker threads.

It MUST live in an imported module, not in app.py: Streamlit re-executes the script from the top
on every rerun in a fresh __main__ namespace, so app.py module-level globals are reset each rerun,
while imported modules are cached in sys.modules and keep their globals."""

JOB_STATE: dict[str, dict] = {}
