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
