# -------------------------------------------------------------------
# Application  : personalDocAgent
# Script       : tests/integration/test_cli_reclassify.py
# Version      : 0.1.0
# Date         : 2026-12-08
# Design       : TSC + Mistral Vibe
# Build        : Mistral Vibe
# -------------------------------------------------------------------
"""End-to-end integration test for the reclassify CLI command (task T8.2, TI-11 in tests/plan_tests.md)."""

import pytest

from personaldocagent.cli import main
from personaldocagent.classification import load_tree
from personaldocagent.db.connection import connect, init_db

SEED = """
- label: Finances
  children:
    - label: Banque
      children:
        - label: Relevés de compte
- label: Non classé
"""


def _seed_base(tmp_path):
    base = tmp_path / "data" / "app.db"
    seed = tmp_path / "classification.yaml"
    seed.write_text(SEED, encoding="utf-8")
    init_db(base)
    conn = connect(base)
    load_tree(conn, seed)
    conn.execute(
        "INSERT INTO document (source_file, date_added, status) VALUES ('/c/a.pdf', '2026-01-01', 'active')"
    )
    rel = conn.execute("SELECT category_id FROM category WHERE label = 'Relevés de compte'").fetchone()[0]
    conn.execute(
        "INSERT INTO document_category (doc_id, category_id, is_primary, classification_date, valid_to)"
        " VALUES (1, ?, 1, '2026-01-01', NULL)",
        (rel,),
    )
    conn.commit()
    conn.close()
    return base


def test_cli_reclassify_moves_documents_and_is_idempotent(tmp_path, capsys):
    """TI-11 (T8.2): reclassify --from/--to déplace les documents (rapport), 2e run = 0 déplacé."""
    base = _seed_base(tmp_path)
    rc = main(["--base", str(base), "reclassify", "--from", "Relevés de compte", "--to", "Banque"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "Reclassified 1 document(s)" in out
    conn = connect(base)
    try:
        banque = conn.execute("SELECT category_id FROM category WHERE label = 'Banque'").fetchone()[0]
        rel = conn.execute("SELECT category_id FROM category WHERE label = 'Relevés de compte'").fetchone()[0]
        current = conn.execute(
            "SELECT category_id FROM document_category WHERE doc_id = 1 AND valid_to IS NULL"
        ).fetchone()
        assert current["category_id"] == banque
        old = conn.execute(
            "SELECT valid_to FROM document_category WHERE doc_id = 1 AND category_id = ?", (rel,)
        ).fetchone()
        assert old["valid_to"] is not None
        src = conn.execute("SELECT active FROM category WHERE category_id = ?", (rel,)).fetchone()
        assert src["active"] == 1
    finally:
        conn.close()
    rc = main(["--base", str(base), "reclassify", "--from", "relevés de compte", "--to", "banque"])
    assert rc == 0
    assert "Reclassified 0 document(s)" in capsys.readouterr().out


def test_cli_reclassify_unknown_label_rejected(tmp_path):
    """TI-11 (T8.2): label inconnu -> ValueError, aucun déplacement."""
    base = _seed_base(tmp_path)
    with pytest.raises(ValueError, match="Unknown category label"):
        main(["--base", str(base), "reclassify", "--from", "Nulle part", "--to", "Banque"])


def test_cli_reclassify_deactivate_source(tmp_path, capsys):
    """TI-11 (T8.2): --deactivate-source passe la source active=0 avec valid_to renseigné."""
    base = _seed_base(tmp_path)
    rc = main(
        ["--base", str(base), "reclassify", "--from", "Relevés de compte", "--to", "Banque", "--deactivate-source"]
    )
    assert rc == 0
    assert "deactivated" in capsys.readouterr().out
    conn = connect(base)
    try:
        rel = conn.execute("SELECT category_id FROM category WHERE label = 'Relevés de compte'").fetchone()[0]
        row = conn.execute("SELECT active, valid_to FROM category WHERE category_id = ?", (rel,)).fetchone()
        assert row["active"] == 0 and row["valid_to"] is not None
    finally:
        conn.close()
