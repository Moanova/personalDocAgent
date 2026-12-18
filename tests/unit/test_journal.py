# -------------------------------------------------------------------
# Application  : personalDocAgent
# Script       : tests/unit/test_journal.py
# Version      : 0.1.0
# Date         : 2026-12-18
# Design       : TSC + Mistral Vibe
# Build        : Mistral Vibe
# -------------------------------------------------------------------
"""Unit tests for the command journal (task T9.2, TU-104 to TU-106 in tests/plan_tests.md).

Core operations write to data/commands.log relative to the cwd, so tests chdir into tmp_path
(same pattern as the rejections.log integration tests)."""

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from personaldocagent.journal import log_command  # noqa: E402
from personaldocagent.pipeline import analyze_base, review_base, run  # noqa: E402


def _write_minimal_config(cfg: Path) -> None:
    cfg.mkdir(parents=True, exist_ok=True)
    (cfg / "perimeter_access.yaml").write_text(
        "allowed_roots: []\nexclusions: []\nfollow_symlinks: false\n", encoding="utf-8"
    )
    (cfg / "routing.yaml").write_text("default_route: reject\nformats: {}\n", encoding="utf-8")
    (cfg / "analysis_policy.yaml").write_text(
        "max_keywords: 10\njson_naming_convention: snake_case\nauto_confidence_threshold: 0.9\n",
        encoding="utf-8",
    )
    (cfg / "agents.yaml").write_text("api_key_env: MISTRAL_API_KEY\n", encoding="utf-8")
    shutil.copy(ROOT / "config" / "classification.yaml", cfg / "classification.yaml")


def test_log_command_appends_timestamped_lines(tmp_path):
    """TU-104: log_command appends one timestamped line per call and never raises on an
    unwritable path (safe from UI worker threads)."""
    journal = tmp_path / "data" / "commands.log"
    log_command("pipeline start | base=x", journal=journal)
    log_command("pipeline done", journal=journal)
    lines = journal.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    assert lines[0].endswith(" | pipeline start | base=x")
    assert "T" in lines[0].split(" | ")[0]
    assert lines[1].endswith(" | pipeline done")
    blocker = tmp_path / "blocker"
    blocker.write_text("not a dir", encoding="utf-8")
    log_command("boom", journal=blocker / "commands.log")


def test_run_logs_start_and_done(tmp_path, monkeypatch):
    """TU-105: pipeline.run journals start + done (acquired/written/duplicates) in data/commands.log."""
    monkeypatch.chdir(tmp_path)
    cfg = tmp_path / "config"
    _write_minimal_config(cfg)
    base = tmp_path / "data" / "test.db"
    assert run(cfg, base) == []
    log = (tmp_path / "data" / "commands.log").read_text(encoding="utf-8")
    assert "pipeline start" in log
    assert "pipeline done | " in log and "acquired=0 written=0 duplicates=0" in log


def test_analyze_and_review_log_done_on_empty_base(tmp_path, monkeypatch):
    """TU-106: analyze_base and review_base journal start + done on an empty base (no API call)."""
    monkeypatch.chdir(tmp_path)
    cfg = tmp_path / "config"
    _write_minimal_config(cfg)
    base = tmp_path / "data" / "test.db"
    assert analyze_base(cfg, base) == []
    report = review_base(cfg, base)
    assert report == {"reviewed": 0, "failed": 0, "still_pending": 0}
    log = (tmp_path / "data" / "commands.log").read_text(encoding="utf-8")
    assert "analyze start" in log and "analyze done | " in log and "analyzed=0 skipped=0" in log
    assert "review start" in log and "review done | " in log and "'reviewed': 0" in log
