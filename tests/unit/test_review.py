# -------------------------------------------------------------------
# Application  : personalDocAgent
# Script       : tests/unit/test_review.py
# Version      : 0.1.0
# Date         : 2026-12-08
# Design       : TSC + Mistral Vibe
# Build        : Mistral Vibe
# -------------------------------------------------------------------
"""Unit tests for the targeted rework review_base (task T8.3, TU-67 to TU-70 in tests/plan_tests.md)."""

from pathlib import Path

import pytest

from personaldocagent.classification import load_tree
from personaldocagent.contracts import AnalysisRecord
from personaldocagent.db.connection import connect, init_db
from personaldocagent.pipeline import review_base

SEED = "- label: Finances\n- label: Non classé\n"

CONFIG_FILES = {
    "perimeter_access.yaml": "allowed_roots: []\nexclusions: []\nfollow_symlinks: false\n",
    "routing.yaml": "default_route: reject\nformats: {}\n",
    "analysis_policy.yaml": "max_keywords: 10\njson_naming_convention: snake_case\nauto_confidence_threshold: 0.9\n",
    "agents.yaml": "api_key_env: MISTRAL_API_KEY\nocr_model: mistral-ocr-latest\nanalysis_model: mistral-large-latest\nquery_model: mistral-large-latest\nquery_answer_language: French\n",
}


def _cfg(tmp_path: Path) -> Path:
    cfg = tmp_path / "config"
    cfg.mkdir(parents=True, exist_ok=True)
    for name, content in CONFIG_FILES.items():
        (cfg / name).write_text(content, encoding="utf-8")
    (cfg / "classification.yaml").write_text(SEED, encoding="utf-8")
    return cfg


def _seed_base(tmp_path):
    cfg = _cfg(tmp_path)
    base = tmp_path / "data" / "app.db"
    init_db(base)
    conn = connect(base)
    load_tree(conn, cfg / "classification.yaml")
    conn.execute("INSERT INTO issuer (label) VALUES ('EDF')")
    for doc_id, name, confidence, issuer_id in ((1, "a.pdf", 0.5, None), (2, "b.pdf", 0.95, 1)):
        conn.execute(
            "INSERT INTO document (source_file, date_added, status, dc_format, confidence, issuer_id)"
            " VALUES (?, '2026-01-01', 'active', 'application/pdf', ?, ?)",
            (f"/c/{name}", confidence, issuer_id),
        )
        conn.execute(
            "INSERT INTO conversion (doc_id, extracted_text, model, conversion_date) VALUES (?, 'texte', 'ocr', '2026-01-01')",
            (doc_id,),
        )
        conn.execute(
            "INSERT INTO document_category (doc_id, category_id, is_primary, classification_date, valid_to)"
            " VALUES (?, 1, 1, '2026-01-01', NULL)",
            (doc_id,),
        )
    conn.commit()
    conn.close()
    return cfg, base


def _fake_record(confidence=0.99):
    return AnalysisRecord(
        category_id=1,
        issuer_candidate="EDF",
        keywords=["facture"],
        summary="Facture EDF",
        attributes={"amount_eur": 10.0},
        confidence=confidence,
        dc_date="2026-03-12",
        dc_type="facture",
    )


def test_review_reanalyzes_only_pending_document(tmp_path, monkeypatch):
    """TU-67 (T8.3): seul le document signalé (confiance faible) est retraité ; l'autre est inchangé."""
    cfg, base = _seed_base(tmp_path)
    calls = []

    def fake_analyze(text, categories, policy, agents=None, client=None, fields=None):
        calls.append(text)
        return _fake_record()

    monkeypatch.setattr("personaldocagent.pipeline.analyze", fake_analyze)
    report = review_base(cfg, base)
    assert report == {"reviewed": 1, "failed": 0, "still_pending": 0}
    assert len(calls) == 1
    conn = connect(base)
    try:
        d1 = conn.execute("SELECT confidence, issuer_id FROM document WHERE doc_id = 1").fetchone()
        d2 = conn.execute("SELECT confidence, issuer_id FROM document WHERE doc_id = 2").fetchone()
        assert d1["confidence"] == 0.99
        assert d2["confidence"] == 0.95 and d2["issuer_id"] == 1
    finally:
        conn.close()


def test_review_resolves_issuer_when_null(tmp_path, monkeypatch):
    """TU-70 (T8.3): issuer_id NULL -> rapprochement émetteur rejoué pendant la reprise."""
    cfg, base = _seed_base(tmp_path)
    monkeypatch.setattr(
        "personaldocagent.pipeline.analyze",
        lambda *a, **k: _fake_record(),
    )
    review_base(cfg, base)
    conn = connect(base)
    try:
        row = conn.execute("SELECT issuer_id FROM document WHERE doc_id = 1").fetchone()
        assert row["issuer_id"] == 1
    finally:
        conn.close()


def test_review_is_idempotent(tmp_path, monkeypatch):
    """TU-68 (T8.3): 2e run -> reviewed=0, plus rien en attente."""
    cfg, base = _seed_base(tmp_path)
    monkeypatch.setattr("personaldocagent.pipeline.analyze", lambda *a, **k: _fake_record())
    first = review_base(cfg, base)
    second = review_base(cfg, base)
    assert first["reviewed"] == 1
    assert second == {"reviewed": 0, "failed": 0, "still_pending": 0}


def test_review_counts_failures(tmp_path, monkeypatch, capsys):
    """TU-69 (T8.3): échec d'analyse -> failed=1, document toujours en attente, message stderr."""
    cfg, base = _seed_base(tmp_path)

    def boom(*a, **k):
        raise ValueError("Analysis completion failed: invalid JSON")

    monkeypatch.setattr("personaldocagent.pipeline.analyze", boom)
    report = review_base(cfg, base)
    assert report == {"reviewed": 0, "failed": 1, "still_pending": 1}
    assert "skipped" in capsys.readouterr().err
