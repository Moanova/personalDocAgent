# -------------------------------------------------------------------
# Application  : personalDocAgent
# Script       : journal.py
# Version      : 0.1.0
# Date         : 2026-12-18
# Design       : TSC + Mistral Vibe
# Build        : Mistral Vibe
# -------------------------------------------------------------------
"""Append-only command journal (T9.2): timestamped lines in data/commands.log, written by the
core operations so that CLI and UI launches produce the same log."""

from datetime import datetime, timezone
from pathlib import Path

DEFAULT_COMMAND_LOG = Path("data") / "commands.log"


def append_log(journal: Path, line: str) -> None:
    """Append one line to an append-only log: create the parent directory, prefix the UTC
    timestamp ("<stamp> | <line>"). Never raises (audit logs must not break the caller,
    including UI worker threads)."""
    try:
        journal = Path(journal)
        journal.parent.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with journal.open("a", encoding="utf-8") as f:
            f.write(f"{stamp} | {line}\n")
    except OSError:
        pass


def log_command(message: str, journal: Path = DEFAULT_COMMAND_LOG) -> None:
    """Append a timestamped line to the command log. Never raises (safe from UI worker threads)."""
    append_log(journal, message)
