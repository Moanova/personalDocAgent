# -------------------------------------------------------------------
# Application  : personalDocAgent
# Script       : tests/unit/test_classification.py
# Version      : 0.1.0
# Date         : 2026-11-11
# Design       : TSC + Mistral Vibe
# Build        : Mistral Vibe
# -------------------------------------------------------------------
"""Unit tests for the classification tree loading and flat export."""

import pytest

from personaldocagent.classification import export_flat, load_tree
from personaldocagent.db.connection import connect, init_db

MINIMAL_SEED = """
- label: Finances
  children:
    - label: Banque
      children:
        - label: Relevés de compte
- label: Non classé
"""


@pytest.fixture
def conn(tmp_path):
    init_db(tmp_path / "test.db")
    c = connect(tmp_path / "test.db")
    yield c
    c.close()


@pytest.fixture
def seed(tmp_path):
    p = tmp_path / "seed.yaml"
    p.write_text(MINIMAL_SEED, encoding="utf-8")
    return p


def test_loads_tree_with_depths_and_parents(conn, seed):
    n = load_tree(conn, seed)
    assert n == 4
    rows = {r["label"]: r for r in conn.execute("SELECT * FROM category")}
    assert rows["Finances"]["depth"] == 1
    assert rows["Finances"]["parent_id"] is None
    assert rows["Banque"]["depth"] == 2
    assert rows["Banque"]["parent_id"] == rows["Finances"]["category_id"]
    assert rows["Relevés de compte"]["depth"] == 3
    assert rows["Non classé"]["depth"] == 1
    assert all(r["active"] == 1 for r in rows.values())


def test_reload_is_idempotent(conn, seed):
    load_tree(conn, seed)
    n = load_tree(conn, seed)
    assert n == 4
    assert conn.execute("SELECT count(*) FROM category").fetchone()[0] == 4


def test_loads_repo_seed(conn, config_dir):
    n = load_tree(conn, config_dir / "classification.yaml")
    assert n >= 50
    row = conn.execute(
        "SELECT depth FROM category WHERE parent_id IS NULL AND label = 'Non classé'"
    ).fetchone()
    assert row is not None and row["depth"] == 1
    assert conn.execute("SELECT max(depth) FROM category").fetchone()[0] == 3


def test_invalid_seed_raises_value_error(conn, tmp_path):
    p = tmp_path / "seed.yaml"
    p.write_text("just_a_string\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_tree(conn, p)


def test_export_flat_indents_and_filters_inactive(conn, seed):
    load_tree(conn, seed)
    conn.execute("UPDATE category SET active = 0 WHERE label = 'Non classé'")
    conn.commit()
    export = export_flat(conn)
    lines = export.splitlines()
    assert any(l.endswith(": Finances") and not l.startswith(" ") for l in lines)
    assert any(l.startswith("  ") and l.endswith(": Banque") for l in lines)
    assert any(l.startswith("    ") and l.endswith(": Relevés de compte") for l in lines)
    assert "Non classé" not in export
    for line in lines:
        category_id = int(line.strip().split(":")[0])
        assert str(category_id) in line


def _doc(conn, name):
    conn.execute(
        "INSERT INTO document (source_file, date_added, status) VALUES (?, '2026-01-01', 'active')",
        (f"/c/{name}",),
    )
    conn.commit()
    return conn.execute("SELECT last_insert_rowid()").fetchone()[0]


def _classify(conn, doc_id, label, is_primary=1, date="2026-01-01"):
    cid = conn.execute("SELECT category_id FROM category WHERE label = ?", (label,)).fetchone()[0]
    conn.execute(
        "INSERT INTO document_category (doc_id, category_id, is_primary, classification_date, valid_to)"
        " VALUES (?, ?, ?, ?, NULL)",
        (doc_id, cid, is_primary, date),
    )
    conn.commit()
    return cid


def test_resolve_category_normalized_exact(conn, seed):
    """TU-62 (T8.2): label résolu après normalisation casse/espaces ; inconnu/ambigu/vide -> ValueError."""
    from personaldocagent.classification import resolve_category

    load_tree(conn, seed)
    cid, label = resolve_category(conn, "  relevés  DE COMPTE ")
    assert label == "Relevés de compte"
    assert cid == conn.execute(
        "SELECT category_id FROM category WHERE label = 'Relevés de compte'"
    ).fetchone()[0]
    with pytest.raises(ValueError, match="Unknown category label"):
        resolve_category(conn, "Nulle part")
    with pytest.raises(ValueError, match="Empty category label"):
        resolve_category(conn, "   ")
    conn.execute(
        "INSERT INTO category (parent_id, label, depth, active) VALUES (1, 'Banque', 2, 1)"
    )
    conn.commit()
    with pytest.raises(ValueError, match="Ambiguous category label"):
        resolve_category(conn, "banque")


def test_resolve_category_unknown_label_suggests_close_matches(conn, seed):
    """TU-109 (T9.2, C.2.3): libellé inconnu -> ValueError avec suggestions de libellés actifs
    proches (ou le nombre de catégories actives si aucune suggestion)."""
    from personaldocagent.classification import resolve_category

    load_tree(conn, seed)
    with pytest.raises(ValueError, match=r"Unknown category label: 'Relevés de compt'.*did you mean:.*Relevés de compte"):
        resolve_category(conn, "Relevés de compt")
    with pytest.raises(ValueError, match=r"Unknown category label: 'zzz'.*\(\d+ active categories\)"):
        resolve_category(conn, "zzz")


def test_reclassify_moves_all_rows_and_keeps_history(conn, seed):
    """TU-63 (T8.2): toutes les lignes de la source déplacées, is_primary propagé, valid_to clôturé."""
    from personaldocagent.classification import reclassify

    load_tree(conn, seed)
    d1 = _doc(conn, "a.pdf")
    d2 = _doc(conn, "b.pdf")
    _classify(conn, d1, "Relevés de compte", is_primary=1)
    _classify(conn, d2, "Relevés de compte", is_primary=1)
    _classify(conn, d2, "Finances", is_primary=0)
    src = conn.execute("SELECT category_id FROM category WHERE label = 'Relevés de compte'").fetchone()[0]
    dst = conn.execute("SELECT category_id FROM category WHERE label = 'Banque'").fetchone()[0]
    report = reclassify(conn, src, dst, now="2026-06-01T00:00:00+00:00")
    assert report == {"from": src, "to": dst, "moved": 2, "deactivated": False}
    old = conn.execute(
        "SELECT valid_to FROM document_category WHERE doc_id = ? AND category_id = ?", (d1, src)
    ).fetchone()
    assert old["valid_to"] == "2026-06-01T00:00:00+00:00"
    new = conn.execute(
        "SELECT is_primary, valid_to, classification_date FROM document_category"
        " WHERE doc_id = ? AND category_id = ?",
        (d1, dst),
    ).fetchone()
    assert new["is_primary"] == 1 and new["valid_to"] is None
    assert new["classification_date"] == "2026-06-01T00:00:00+00:00"
    secondary = conn.execute(
        "SELECT category_id FROM document_category WHERE doc_id = ? AND valid_to IS NULL AND is_primary = 0",
        (d2,),
    ).fetchone()
    assert secondary["category_id"] == conn.execute(
        "SELECT category_id FROM category WHERE label = 'Finances'"
    ).fetchone()[0]


def test_reclassify_is_idempotent(conn, seed):
    """TU-64 (T8.2): 2e reclassify -> moved=0, aucune ligne ajoutée."""
    from personaldocagent.classification import reclassify

    load_tree(conn, seed)
    d1 = _doc(conn, "a.pdf")
    _classify(conn, d1, "Relevés de compte")
    src = conn.execute("SELECT category_id FROM category WHERE label = 'Relevés de compte'").fetchone()[0]
    dst = conn.execute("SELECT category_id FROM category WHERE label = 'Banque'").fetchone()[0]
    first = reclassify(conn, src, dst, now="2026-06-01T00:00:00+00:00")
    second = reclassify(conn, src, dst, now="2026-06-02T00:00:00+00:00")
    assert first["moved"] == 1
    assert second["moved"] == 0
    assert conn.execute("SELECT COUNT(*) FROM document_category").fetchone()[0] == 2


def test_reclassify_guards_and_deactivate_source(conn, seed):
    """TU-65 (T8.2): from==to, source/cible inconnue, cible inactive -> ValueError; --deactivate-source."""
    from personaldocagent.classification import reclassify

    load_tree(conn, seed)
    _doc(conn, "a.pdf")
    _classify(conn, 1, "Relevés de compte")
    src = conn.execute("SELECT category_id FROM category WHERE label = 'Relevés de compte'").fetchone()[0]
    dst = conn.execute("SELECT category_id FROM category WHERE label = 'Banque'").fetchone()[0]
    with pytest.raises(ValueError, match="same"):
        reclassify(conn, src, src)
    with pytest.raises(ValueError, match="Unknown target"):
        reclassify(conn, src, 999)
    conn.execute("UPDATE category SET active = 0 WHERE category_id = ?", (dst,))
    conn.commit()
    with pytest.raises(ValueError, match="inactive"):
        reclassify(conn, src, dst)
    conn.execute("UPDATE category SET active = 1 WHERE category_id = ?", (dst,))
    conn.commit()
    report = reclassify(conn, src, dst, deactivate_source=True, now="2026-06-01T00:00:00+00:00")
    assert report["deactivated"] is True
    row = conn.execute(
        "SELECT active, valid_to FROM category WHERE category_id = ?", (src,)
    ).fetchone()
    assert row["active"] == 0 and row["valid_to"] == "2026-06-01T00:00:00+00:00"


def test_init_db_migrates_category_validity_and_widened_pk(tmp_path):
    """TU-66 (T8.2): init_db ajoute valid_from/valid_to à category et recrée document_category (PK élargie)."""
    db = tmp_path / "old.db"
    init_db(db)
    conn = connect(db)
    conn.execute("DROP TABLE document_category")
    conn.execute(
        "CREATE TABLE document_category (doc_id INTEGER NOT NULL, category_id INTEGER NOT NULL,"
        " is_primary INTEGER NOT NULL, classification_date TEXT NOT NULL, PRIMARY KEY (doc_id, category_id))"
    )
    conn.execute("ALTER TABLE category DROP COLUMN valid_from")
    conn.execute("ALTER TABLE category DROP COLUMN valid_to")
    conn.execute("INSERT INTO category (label, depth, active) VALUES ('Divers', 1, 1)")
    conn.execute(
        "INSERT INTO document (source_file, date_added, status) VALUES ('/c/a.pdf', '2026-01-01', 'active')"
    )
    conn.execute(
        "INSERT INTO document_category VALUES (1, 1, 1, '2026-01-01')"
    )
    conn.commit()
    conn.close()
    init_db(db)
    conn = connect(db)
    try:
        cat_cols = {r[1] for r in conn.execute("PRAGMA table_info(category)").fetchall()}
        assert {"valid_from", "valid_to"} <= cat_cols
        info = conn.execute("PRAGMA table_info(document_category)").fetchall()
        assert "valid_to" in {r[1] for r in info}
        pk = [r[1] for r in sorted(info, key=lambda r: r[5]) if r[5] > 0]
        assert pk == ["doc_id", "category_id", "classification_date"]
        row = conn.execute("SELECT valid_to FROM document_category").fetchone()
        assert row["valid_to"] is None
    finally:
        conn.close()


def test_reclassify_document_moves_and_keeps_history(conn, seed):
    """TU-121 (T8.5): déplacement unitaire — anciennes lignes courantes clôturées (valid_to),
    nouvelle ligne insérée, is_primary hérité de l'ancien primaire, rapport minimal."""
    from personaldocagent.classification import reclassify_document

    load_tree(conn, seed)
    d1 = _doc(conn, "a.pdf")
    rel = _classify(conn, d1, "Relevés de compte", is_primary=1)
    _classify(conn, d1, "Finances", is_primary=0, date="2026-01-02")
    banque = conn.execute("SELECT category_id FROM category WHERE label = 'Banque'").fetchone()[0]
    finances = conn.execute("SELECT category_id FROM category WHERE label = 'Finances'").fetchone()[0]
    report = reclassify_document(conn, d1, banque, now="2026-06-01T00:00:00+00:00")
    assert report["moved"] == 1 and report["doc_id"] == d1 and report["to"] == banque
    assert sorted(report["from"]) == sorted([rel, finances])
    old_rows = conn.execute(
        "SELECT category_id, valid_to FROM document_category WHERE doc_id = ? AND valid_to IS NOT NULL ORDER BY category_id",
        (d1,),
    ).fetchall()
    assert {r["category_id"] for r in old_rows} == {rel, finances}
    assert all(r["valid_to"] == "2026-06-01T00:00:00+00:00" for r in old_rows)
    new = conn.execute(
        "SELECT is_primary, valid_to, classification_date FROM document_category"
        " WHERE doc_id = ? AND category_id = ? AND valid_to IS NULL",
        (d1, banque),
    ).fetchone()
    assert new["is_primary"] == 1
    assert new["classification_date"] == "2026-06-01T00:00:00+00:00"
    assert conn.execute(
        "SELECT COUNT(*) FROM document_category WHERE doc_id = ? AND valid_to IS NULL", (d1,)
    ).fetchone()[0] == 1


def test_reclassify_document_is_idempotent_noop(conn, seed):
    """TU-122 (T8.5): document déjà dans la cible -> moved=0, aucune écriture."""
    from personaldocagent.classification import reclassify_document

    load_tree(conn, seed)
    d1 = _doc(conn, "a.pdf")
    banque = _classify(conn, d1, "Banque", is_primary=1)
    report = reclassify_document(conn, d1, banque, now="2026-06-01T00:00:00+00:00")
    assert report["moved"] == 0 and report["from"] == [banque]
    assert conn.execute("SELECT COUNT(*) FROM document_category").fetchone()[0] == 1
    assert conn.execute(
        "SELECT valid_to FROM document_category WHERE doc_id = ? AND category_id = ?", (d1, banque)
    ).fetchone()["valid_to"] is None


def test_reclassify_document_uncategorized_gets_primary(conn, seed):
    """TU-123 (T8.5): document sans classement courant -> insertion directe, is_primary=1, from=[]."""
    from personaldocagent.classification import reclassify_document

    load_tree(conn, seed)
    d1 = _doc(conn, "a.pdf")
    banque = conn.execute("SELECT category_id FROM category WHERE label = 'Banque'").fetchone()[0]
    report = reclassify_document(conn, d1, banque, now="2026-06-01T00:00:00+00:00")
    assert report["moved"] == 1 and report["from"] == []
    new = conn.execute(
        "SELECT is_primary, valid_to FROM document_category WHERE doc_id = ? AND category_id = ?",
        (d1, banque),
    ).fetchone()
    assert new["is_primary"] == 1 and new["valid_to"] is None


def test_reclassify_document_guards(conn, seed):
    """TU-124 (T8.5): doc_id inconnu, cible inconnue, cible inactive -> ValueError."""
    from personaldocagent.classification import reclassify_document

    load_tree(conn, seed)
    d1 = _doc(conn, "a.pdf")
    _classify(conn, d1, "Banque")
    banque = conn.execute("SELECT category_id FROM category WHERE label = 'Banque'").fetchone()[0]
    with pytest.raises(ValueError, match="unknown doc_id: 999"):
        reclassify_document(conn, 999, banque)
    with pytest.raises(ValueError, match="Unknown target category id: 999"):
        reclassify_document(conn, d1, 999)
    conn.execute("UPDATE category SET active = 0 WHERE category_id = ?", (banque,))
    conn.commit()
    with pytest.raises(ValueError, match="inactive"):
        reclassify_document(conn, d1, banque)


def test_reclassify_demotes_other_current_primaries(conn, seed):
    """TU-127 (T8.6): reclassify déplace une ligne primaire -> les autres primaires courants
    du document sont rétrogradés (is_primary=0), un seul primaire courant reste."""
    from personaldocagent.classification import reclassify

    load_tree(conn, seed)
    d1 = _doc(conn, "a.pdf")
    rel = _classify(conn, d1, "Relevés de compte", is_primary=1)
    _classify(conn, d1, "Finances", is_primary=1, date="2026-01-02")
    banque = conn.execute("SELECT category_id FROM category WHERE label = 'Banque'").fetchone()[0]
    reclassify(conn, rel, banque, now="2026-06-01T00:00:00+00:00")
    rows = conn.execute(
        "SELECT category_id, is_primary, valid_to FROM document_category WHERE doc_id = ? AND valid_to IS NULL",
        (d1,),
    ).fetchall()
    primaries = [r for r in rows if r["is_primary"] == 1]
    assert len(primaries) == 1 and primaries[0]["category_id"] == banque
    other = next(r for r in rows if r["category_id"] != banque)
    assert other["is_primary"] == 0


def test_reclassify_document_leaves_single_current_primary_and_history_untouched(conn, seed):
    """TU-128 (T8.6): reclassify_document sur un document en multi-primaires (état legacy) ->
    une seule ligne courante, primaire ; les lignes historiques (valid_to) gardent leur is_primary."""
    from personaldocagent.classification import reclassify_document

    load_tree(conn, seed)
    d1 = _doc(conn, "a.pdf")
    rel = _classify(conn, d1, "Relevés de compte", is_primary=1)
    fin = _classify(conn, d1, "Finances", is_primary=1, date="2026-01-02")
    conn.execute(
        "UPDATE document_category SET valid_to = '2025-12-01' WHERE doc_id = ? AND category_id = ? AND classification_date = '2026-01-01'",
        (d1, rel),
    )
    conn.execute(
        "INSERT INTO document_category (doc_id, category_id, is_primary, classification_date, valid_to)"
        " VALUES (?, ?, 1, '2025-11-01', '2025-12-01')",
        (d1, rel),
    )
    conn.commit()
    banque = conn.execute("SELECT category_id FROM category WHERE label = 'Banque'").fetchone()[0]
    report = reclassify_document(conn, d1, banque, now="2026-06-01T00:00:00+00:00")
    assert report["moved"] == 1
    current = conn.execute(
        "SELECT category_id, is_primary FROM document_category WHERE doc_id = ? AND valid_to IS NULL",
        (d1,),
    ).fetchall()
    assert len(current) == 1 and current[0]["category_id"] == banque and current[0]["is_primary"] == 1
    hist = conn.execute(
        "SELECT is_primary FROM document_category WHERE doc_id = ? AND valid_to IS NOT NULL AND classification_date = '2025-11-01'",
        (d1,),
    ).fetchone()
    assert hist["is_primary"] == 1
    assert report["from"] == [fin]
