# -------------------------------------------------------------------
# Application  : personalDocAgent
# Script       : tests/integration/test_cli_reclassify_document.py
# Version      : 0.1.0
# Date         : 2026-12-28
# Design       : TSC + Mistral Vibe
# Build        : Mistral Vibe
# -------------------------------------------------------------------
"""End-to-end integration test for the reclassify-document CLI command (task T8.5, TI-15 in tests/plan_tests.md)."""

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


def test_cli_reclassify_document_moves_and_is_idempotent(tmp_path, capsys):
    """TI-15 (T8.5): reclassify-document --doc-id --to déplace le document (historique conservé),
    2e run = no-op."""
    base = _seed_base(tmp_path)
    rc = main(["--base", str(base), "reclassify-document", "--doc-id", "1", "--to", "Banque"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "Document 1 reclassified to 'Banque'" in out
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
    finally:
        conn.close()
    rc = main(["--base", str(base), "reclassify-document", "--doc-id", "1", "--to", "banque"])
    assert rc == 0
    assert "nothing moved" in capsys.readouterr().out


def test_cli_reclassify_document_unknown_label_or_doc(tmp_path, capsys):
    """TI-15 (T8.5): label inconnu (catégorie inactive comprise) ou doc_id inconnu -> rc 1, aucun déplacement."""
    base = _seed_base(tmp_path)
    rc = main(["--base", str(base), "reclassify-document", "--doc-id", "1", "--to", "Nulle part"])
    assert rc == 1
    assert "Unknown category label" in capsys.readouterr().out
    rc = main(["--base", str(base), "reclassify-document", "--doc-id", "999", "--to", "Banque"])
    assert rc == 1
    assert "unknown doc_id: 999" in capsys.readouterr().out
    conn = connect(base)
    try:
        rel = conn.execute("SELECT category_id FROM category WHERE label = 'Relevés de compte'").fetchone()[0]
        current = conn.execute(
            "SELECT category_id FROM document_category WHERE doc_id = 1 AND valid_to IS NULL"
        ).fetchone()
        assert current["category_id"] == rel
    finally:
        conn.close()
