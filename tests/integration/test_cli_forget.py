# -------------------------------------------------------------------
# Application  : personalDocAgent
# Script       : tests/integration/test_cli_forget.py
# Version      : 0.1.0
# Date         : 2026-12-10
# Design       : TSC + Mistral Vibe
# Build        : Mistral Vibe
# -------------------------------------------------------------------
"""Integration test for the forget command (task T7.6, TI-14 in tests/plan_tests.md)."""

import shutil
from pathlib import Path

import yaml

from personaldocagent.cli import main
from personaldocagent.db.connection import connect

ROOT = Path(__file__).resolve().parents[2]


def _write_config(cfg: Path, docs: Path) -> None:
    cfg.mkdir(parents=True, exist_ok=True)
    (cfg / "perimeter_access.yaml").write_text(
        f"allowed_roots: ['{docs}']\nexclusions: []\nfollow_symlinks: false\n", encoding="utf-8"
    )
    shutil.copy(ROOT / "config" / "routing.yaml", cfg / "routing.yaml")
    shutil.copy(ROOT / "config" / "analysis_policy.yaml", cfg / "analysis_policy.yaml")
    shutil.copy(ROOT / "config" / "agents.yaml", cfg / "agents.yaml")


def test_forget_cli_end_to_end(tmp_path, monkeypatch, capsys):
    """TI-14: pipeline ingests a file, forget purges it and excludes the file, the next pipeline
    does not re-ingest it; unknown doc_id -> clean error, exit 1."""
    monkeypatch.chdir(tmp_path)
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "a.txt").write_text("Facture EDF mars 2026, montant 123,45 EUR", encoding="utf-8")
    cfg = tmp_path / "config"
    _write_config(cfg, docs)
    base = tmp_path / "data" / "app.db"

    rc = main(["--config", str(cfg), "--base", str(base), "pipeline"])
    assert rc == 0
    conn = connect(base)
    assert conn.execute("SELECT COUNT(*) FROM document").fetchone()[0] == 1
    conn.close()

    rc = main(["--config", str(cfg), "--base", str(base), "forget", "--doc-id", "1"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "Forgot document 1" in out and "/a.txt" in out.replace("\\", "/")
    conn = connect(base)
    assert conn.execute("SELECT COUNT(*) FROM document").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM conversion").fetchone()[0] == 0
    conn.close()
    data = yaml.safe_load((cfg / "perimeter_access.yaml").read_text(encoding="utf-8"))
    assert len(data["exclusions"]) == 1 and data["exclusions"][0].endswith("a.txt")

    rc = main(["--config", str(cfg), "--base", str(base), "pipeline"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "0 written" in out
    conn = connect(base)
    assert conn.execute("SELECT COUNT(*) FROM document").fetchone()[0] == 0
    conn.close()

    rc = main(["--config", str(cfg), "--base", str(base), "forget", "--doc-id", "99"])
    assert rc == 1
    assert "unknown doc_id: 99" in capsys.readouterr().out
