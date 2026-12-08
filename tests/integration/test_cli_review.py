# -------------------------------------------------------------------
# Application  : personalDocAgent
# Script       : tests/integration/test_cli_review.py
# Version      : 0.1.0
# Date         : 2026-12-08
# Design       : TSC + Mistral Vibe
# Build        : Mistral Vibe
# -------------------------------------------------------------------
"""End-to-end integration test for the review CLI command (task T8.3, TI-12 in tests/plan_tests.md)."""

from personaldocagent.cli import main
from personaldocagent.classification import load_tree
from personaldocagent.contracts import AnalysisRecord
from personaldocagent.db.connection import connect, init_db

SEED = "- label: Finances\n- label: Non classé\n"

CONFIG_FILES = {
    "perimeter_access.yaml": "allowed_roots: []\nexclusions: []\nfollow_symlinks: false\n",
    "routing.yaml": "default_route: reject\nformats: {}\n",
    "analysis_policy.yaml": "max_keywords: 10\njson_naming_convention: snake_case\nauto_confidence_threshold: 0.9\n",
    "agents.yaml": "api_key_env: MISTRAL_API_KEY\nocr_model: mistral-ocr-latest\nanalysis_model: mistral-large-latest\nquery_model: mistral-large-latest\nquery_answer_language: French\n",
}


def _seed_base(tmp_path):
    cfg = tmp_path / "config"
    cfg.mkdir(parents=True, exist_ok=True)
    for name, content in CONFIG_FILES.items():
        (cfg / name).write_text(content, encoding="utf-8")
    (cfg / "classification.yaml").write_text(SEED, encoding="utf-8")
    base = tmp_path / "data" / "app.db"
    init_db(base)
    conn = connect(base)
    load_tree(conn, cfg / "classification.yaml")
    conn.execute("INSERT INTO issuer (label) VALUES ('EDF')")
    conn.execute(
        "INSERT INTO document (source_file, date_added, status, dc_format, confidence, issuer_id)"
        " VALUES ('/c/a.pdf', '2026-01-01', 'active', 'application/pdf', 0.5, NULL)"
    )
    conn.execute(
        "INSERT INTO conversion (doc_id, extracted_text, model, conversion_date) VALUES (1, 'Facture EDF', 'ocr', '2026-01-01')"
    )
    conn.execute(
        "INSERT INTO document_category (doc_id, category_id, is_primary, classification_date, valid_to)"
        " VALUES (1, 1, 1, '2026-01-01', NULL)"
    )
    conn.commit()
    conn.close()
    return cfg, base


def test_cli_review_reanalyzes_pending_document(tmp_path, monkeypatch, capsys):
    """TI-12 (T8.3): commande review -> 1 document retraité, plus rien en attente, fiche mise à jour."""
    cfg, base = _seed_base(tmp_path)
    monkeypatch.setattr(
        "personaldocagent.pipeline.analyze",
        lambda *a, **k: AnalysisRecord(
            category_id=1,
            issuer_candidate="EDF",
            keywords=["facture"],
            summary="Facture EDF",
            attributes={"amount_eur": 10.0},
            confidence=0.99,
        ),
    )
    rc = main(["--config", str(cfg), "--base", str(base), "review"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "Review: 1 re-analyzed, 0 still pending, 0 failed" in out
    conn = connect(base)
    try:
        row = conn.execute("SELECT confidence FROM document WHERE doc_id = 1").fetchone()
        assert row["confidence"] == 0.99
    finally:
        conn.close()
    rc = main(["--config", str(cfg), "--base", str(base), "review"])
    assert rc == 0
    assert "Review: 0 re-analyzed, 0 still pending, 0 failed" in capsys.readouterr().out
