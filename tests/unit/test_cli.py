# -------------------------------------------------------------------
# Application  : personalDocAgent
# Script       : tests/unit/test_cli.py
# Version      : 0.1.0
# Date         : 2026-11-11
# Design       : TSC + Mistral Vibe
# Build        : Mistral Vibe
# -------------------------------------------------------------------
"""Unit tests for the CLI."""

import pytest

from personaldocagent.cli import main


def test_global_help_lists_commands(capsys):
    """--help exits 0 and lists the four subcommands."""
    with pytest.raises(SystemExit) as exc:
        main(["--help"])
    assert exc.value.code == 0
    out = capsys.readouterr().out
    for command in ("init-db", "load-tree", "pipeline", "query"):
        assert command in out


def test_unknown_command_is_rejected():
    """An unknown subcommand exits with a non-zero code."""
    with pytest.raises(SystemExit) as exc:
        main(["no-such-command"])
    assert exc.value.code != 0


def test_query_help_lists_ask_option(capsys):
    """query is implemented: --help exits 0 and documents the --ask option."""
    with pytest.raises(SystemExit) as exc:
        main(["query", "--help"])
    assert exc.value.code == 0
    assert "--ask" in capsys.readouterr().out


def test_init_db_creates_the_database(tmp_path):
    """init-db with --base creates the database file."""
    base = tmp_path / "sub" / "test.db"
    assert main(["--base", str(base), "init-db"]) == 0
    assert base.is_file()


def test_each_launch_logs_the_invoked_config(tmp_path, monkeypatch):
    """The invoked configuration directory and the SHA-256 of each YAML file are journalled at each launch."""
    monkeypatch.chdir(tmp_path)
    cfg = tmp_path / "cfg"
    cfg.mkdir()
    (cfg / "agents.yaml").write_text("api_key_env: MISTRAL_API_KEY\n", encoding="utf-8")
    base = tmp_path / "test.db"
    assert main(["--config", str(cfg), "--base", str(base), "init-db"]) == 0
    log = (tmp_path / "data" / "config_usage.log").read_text(encoding="utf-8")
    assert f"config={cfg.resolve()}" in log
    assert "agents.yaml:" in log


def test_config_log_never_breaks_the_command(tmp_path, monkeypatch):
    """A missing config directory is journalled as such and does not raise (audit must stay non-fatal)."""
    monkeypatch.chdir(tmp_path)
    base = tmp_path / "test.db"
    assert main(["--config", str(tmp_path / "absent"), "--base", str(base), "init-db"]) == 0
    log = (tmp_path / "data" / "config_usage.log").read_text(encoding="utf-8")
    assert "<no yaml file>" in log
