# -------------------------------------------------------------------
# Application  : personalDocAgent
# Script       : ui.py
# Version      : 0.1.0
# Date         : 2026-12-10
# Design       : TSC + Mistral Vibe
# Build        : Mistral Vibe
# -------------------------------------------------------------------
"""Launcher of the local Streamlit UI (T9.1): `personaldocagent ui` runs app.py bound to
127.0.0.1 only (Streamlit has no native authentication, so no network exposure)."""

import subprocess
import sys
from pathlib import Path


def launch_ui() -> int:
    """Run `streamlit run app.py --server.address 127.0.0.1`; returns the streamlit exit code."""
    package_root = Path(__file__).resolve().parents[1]
    app_path = package_root.parent / "app.py"
    if not app_path.is_file():
        app_path = Path.cwd() / "app.py"
    return subprocess.run(
        [sys.executable, "-m", "streamlit", "run", str(app_path), "--server.address", "127.0.0.1"],
        check=False,
    ).returncode
