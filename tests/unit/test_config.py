# -------------------------------------------------------------------
# Application  : personalDocAgent
# Script       : tests/unit/test_config.py
# Version      : 0.1.0
# Date         : 2026-11-11
# Design       : TSC + Mistral Vibe
# Build        : Mistral Vibe
# -------------------------------------------------------------------
"""Unit tests for the YAML configuration loading."""

import shutil
from pathlib import Path

import pytest

from personaldocagent.config import load_config


def test_loads_repo_config(config_dir, tmp_path):
    """The repository config loads with the expected routes and defaults."""
    for path in config_dir.glob("*.yaml"):
        shutil.copy(path, tmp_path / path.name)
    shutil.copy(config_dir / "perimeter_access.yaml.exemple", tmp_path / "perimeter_access.yaml")
    config = load_config(tmp_path)
    assert config.perimeter.follow_symlinks is False
    assert ".pdf" in config.routing.formats["ocr"]
    assert ".docx" in config.routing.formats["direct_read"]
    assert config.routing.default_route == "reject"
    assert config.policy.max_keywords > 0
    assert config.agents.api_key_env == "MISTRAL_API_KEY"
    assert config.agents.analysis_model
    assert config.agents.ocr_model
    assert config.agents.query_model
    assert config.agents.query_answer_language


def test_missing_files_raise_file_not_found(tmp_path):
    """An empty configuration directory raises FileNotFoundError."""
    with pytest.raises(FileNotFoundError):
        load_config(tmp_path)


def test_unknown_field_is_rejected(tmp_path):
    """An unknown YAML key raises TypeError (strict dataclass validation)."""
    (tmp_path / "perimeter_access.yaml").write_text("unknown_field: 1\n", encoding="utf-8")
    (tmp_path / "routing.yaml").write_text("{}\n", encoding="utf-8")
    (tmp_path / "analysis_policy.yaml").write_text("{}\n", encoding="utf-8")
    (tmp_path / "agents.yaml").write_text("{}\n", encoding="utf-8")
    with pytest.raises(TypeError):
        load_config(tmp_path)


def test_resolve_config_dir_env_wins(tmp_path):
    """TU-71 (T8.4): PERSONALDOCAGENT_CONFIG définie -> elle gagne sur l'absence de --config."""
    from personaldocagent.config import resolve_config_dir

    env = {"PERSONALDOCAGENT_CONFIG": str(tmp_path / "pinned")}
    assert resolve_config_dir(None, env=env) == tmp_path / "pinned"
    assert resolve_config_dir(Path("config"), env=env) == tmp_path / "pinned"


def test_resolve_config_dir_refuses_explicit_config_when_pinned():
    """TU-72 (T8.4): env définie + --config différent du défaut -> ValueError (refus)."""
    from personaldocagent.config import resolve_config_dir

    env = {"PERSONALDOCAGENT_CONFIG": "/pinned"}
    with pytest.raises(ValueError, match="refused"):
        resolve_config_dir(Path("other"), env=env)


def test_resolve_config_dir_without_env_unchanged():
    """TU-73 (T8.4): env absente -> --config si passé, sinon ./config (comportement inchangé)."""
    from personaldocagent.config import resolve_config_dir

    assert resolve_config_dir(Path("custom"), env={}) == Path("custom")
    assert resolve_config_dir(None, env={}) == Path("config")


def test_cli_refuses_config_when_env_pinned(tmp_path, monkeypatch, capsys):
    """TU-74 (T8.4): CLI avec env épinglée + --config explicite -> SystemExit(2) via parser.error."""
    from personaldocagent.cli import main

    monkeypatch.setenv("PERSONALDOCAGENT_CONFIG", str(tmp_path / "pinned"))
    with pytest.raises(SystemExit) as exc:
        main(["--config", str(tmp_path / "other"), "--base", str(tmp_path / "db.sqlite"), "init-db"])
    assert exc.value.code == 2
    assert "refused" in capsys.readouterr().err


def test_cli_env_pinned_writes_journal_with_pinned_dir(tmp_path, monkeypatch):
    """TU-75 (T8.4): env épinglée -> journal data/config_usage.log écrit avec le répertoire épinglé."""
    from personaldocagent.cli import main

    pinned = tmp_path / "pinned"
    pinned.mkdir()
    (pinned / "agents.yaml").write_text("api_key_env: MISTRAL_API_KEY\n", encoding="utf-8")
    monkeypatch.setenv("PERSONALDOCAGENT_CONFIG", str(pinned))
    monkeypatch.chdir(tmp_path)
    rc = main(["--base", str(tmp_path / "db.sqlite"), "init-db"])
    assert rc == 0
    journal = (tmp_path / "data" / "config_usage.log").read_text(encoding="utf-8")
    assert str(pinned) in journal
    assert "agents.yaml:" in journal
