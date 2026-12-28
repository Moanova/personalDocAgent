# -------------------------------------------------------------------
# Application  : personalDocAgent
# Script       : tests/unit/test_app.py
# Version      : 0.1.0
# Date         : 2026-12-10
# Design       : TSC + Mistral Vibe
# Build        : Mistral Vibe
# -------------------------------------------------------------------
"""Unit tests for the Streamlit UI helpers (task T9.1, TU-96 to TU-101 in tests/plan_tests.md).

app.py is imported without launching the server (UI code runs under __main__ only)."""

import json
import shutil
import sqlite3
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import app  # noqa: E402
from app import (  # noqa: E402
    _validate_queries,
    connect_ro,
    editable_config_files,
    load_predefined_queries,
    save_config_file,
)


def _write_full_config(cfg: Path) -> None:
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
    shutil.copy(ROOT / "config" / "predefined_queries.default.json", cfg / "predefined_queries.default.json")


VALID_QUERIES = [{"name": "Tous", "sql": "SELECT 1 AS x", "columns": ["x"]}]


def test_validate_queries_accepts_and_rejects():
    """TU-96: valid structure accepted; non-list, non-SELECT sql, bad columns rejected."""
    assert _validate_queries(VALID_QUERIES) == VALID_QUERIES
    for bad in ([], {}, [{"name": "x", "sql": "DELETE FROM document", "columns": ["x"]}],
                [{"name": "x", "sql": "SELECT 1", "columns": "x"}], [{"sql": "SELECT 1", "columns": []}]):
        with pytest.raises(ValueError):
            _validate_queries(bad)


def test_load_predefined_queries_initializes_then_falls_back(tmp_path):
    """TU-97: user file absent -> created as a copy of the default; invalid user file ->
    default read from disk; valid user file -> used."""
    cfg = tmp_path / "config"
    _write_full_config(cfg)
    queries = load_predefined_queries(cfg)
    assert (cfg / "predefined_queries.json").is_file()
    assert queries == json.loads((cfg / "predefined_queries.default.json").read_text(encoding="utf-8"))
    (cfg / "predefined_queries.json").write_text("not json", encoding="utf-8")
    assert load_predefined_queries(cfg) == queries
    (cfg / "predefined_queries.json").write_text(json.dumps(VALID_QUERIES), encoding="utf-8")
    assert load_predefined_queries(cfg) == VALID_QUERIES


def test_editable_config_files_whitelist(tmp_path):
    """TU-98: YAML files + user queries JSON are editable; *.default.* and *.exemple excluded."""
    cfg = tmp_path / "config"
    _write_full_config(cfg)
    (cfg / "predefined_queries.json").write_text("[]", encoding="utf-8")
    (cfg / "perimeter_access.yaml.exemple").write_text("x: 1\n", encoding="utf-8")
    names = editable_config_files(cfg)
    assert "agents.yaml" in names and "predefined_queries.json" in names
    assert "predefined_queries.default.json" not in names
    assert "perimeter_access.yaml.exemple" not in names


def test_save_config_file_validates_and_writes_atomically(tmp_path, monkeypatch):
    """TU-99: invalid YAML -> ValueError, file unchanged, no .tmp left; valid YAML -> written
    atomically and config usage journalled; invalid queries JSON -> nothing written."""
    monkeypatch.chdir(tmp_path)
    cfg = tmp_path / "config"
    _write_full_config(cfg)
    target = cfg / "analysis_policy.yaml"
    before = target.read_text(encoding="utf-8")
    with pytest.raises(ValueError):
        save_config_file(cfg, "analysis_policy.yaml", "max_keywords: [not, valid")
    assert target.read_text(encoding="utf-8") == before
    assert not list(cfg.glob("*.tmp"))
    save_config_file(cfg, "analysis_policy.yaml", "max_keywords: 5\njson_naming_convention: snake_case\nauto_confidence_threshold: 0.9\n")
    assert "max_keywords: 5" in target.read_text(encoding="utf-8")
    assert not list(cfg.glob("*.tmp"))
    assert "analysis_policy.yaml:" in (tmp_path / "data" / "config_usage.log").read_text(encoding="utf-8")
    with pytest.raises(ValueError):
        save_config_file(cfg, "predefined_queries.json", json.dumps([{"name": "x", "sql": "DROP TABLE document", "columns": ["x"]}]))


def test_connect_ro_is_read_only(tmp_path):
    """TU-100: mode=ro connection reads but refuses any write."""
    from personaldocagent.db.connection import init_db

    base = tmp_path / "ro.db"
    init_db(base)
    conn = connect_ro(base)
    try:
        assert conn.execute("SELECT COUNT(*) FROM document").fetchone()[0] == 0
        with pytest.raises(sqlite3.OperationalError):
            conn.execute("INSERT INTO issuer (label) VALUES ('X')")
    finally:
        conn.close()


def test_app_imports_without_launching_server():
    """TU-101: importing app.py does not start Streamlit (UI code under __main__)."""
    assert callable(app.main)


def test_run_in_thread_reports_result_and_error():
    """TU-103 (T9.2, fix C.2.1/C.2.2): run_in_thread never references st (NameError fix) and
    stores result/error/status in app.JOB_STATE from the worker thread."""
    import time

    from app import JOB_STATE, run_in_thread

    def boom():
        raise ValueError("boom")

    run_in_thread("tu103_ok", lambda: 42)
    run_in_thread("tu103_ko", boom)
    deadline = time.time() + 5
    while time.time() < deadline and any(
        JOB_STATE[k]["status"] == "running" for k in ("tu103_ok", "tu103_ko")
    ):
        time.sleep(0.05)
    try:
        assert JOB_STATE["tu103_ok"]["status"] == "done"
        assert JOB_STATE["tu103_ok"]["result"] == 42
        assert JOB_STATE["tu103_ok"]["error"] is None
        assert "start" in JOB_STATE["tu103_ok"]
        assert JOB_STATE["tu103_ko"]["status"] == "done"
        assert JOB_STATE["tu103_ko"]["result"] is None
        assert JOB_STATE["tu103_ko"]["error"] == "boom"
    finally:
        JOB_STATE.pop("tu103_ok", None)
        JOB_STATE.pop("tu103_ko", None)


def test_active_category_labels(tmp_path):
    """TU-111 (T9.2, A.2.2.3): active category labels of the base, sorted; inactive excluded;
    missing base -> empty list."""
    from personaldocagent.db.connection import init_db

    from app import active_category_labels

    base = tmp_path / "t.db"
    assert active_category_labels(base) == []
    init_db(base)
    assert active_category_labels(base) == []
    conn = sqlite3.connect(base)
    conn.execute("INSERT INTO category (parent_id, label, depth, active) VALUES (NULL, 'Banque', 0, 1)")
    conn.execute("INSERT INTO category (parent_id, label, depth, active) VALUES (NULL, 'Archives', 0, 0)")
    conn.execute("INSERT INTO category (parent_id, label, depth, active) VALUES (NULL, 'Factures', 0, 1)")
    conn.commit()
    conn.close()
    assert active_category_labels(base) == ["Banque", "Factures"]


def test_document_options(tmp_path):
    """TU-112 (T9.2, A.2.2.4): document picker options 'doc_id — title (current category)',
    ordered by doc_id; document without category -> 'uncategorized'; missing base -> []."""
    from personaldocagent.db.connection import init_db

    from app import document_options

    base = tmp_path / "t.db"
    assert document_options(base) == []
    init_db(base)
    conn = sqlite3.connect(base)
    conn.execute("INSERT INTO category (parent_id, label, depth, active) VALUES (NULL, 'Finance', 0, 1)")
    conn.execute(
        "INSERT INTO document (dc_title, source_file, date_added, status) VALUES"
        " ('Facture EDF', '/tmp/a.pdf', '2026-01-01', 'active'),"
        " ('Note', '/tmp/b.txt', '2026-01-02', 'active')"
    )
    conn.execute(
        "INSERT INTO document_category (doc_id, category_id, is_primary, classification_date, valid_to)"
        " VALUES (1, 1, 1, '2026-01-01', NULL)"
    )
    conn.commit()
    conn.close()
    assert document_options(base) == [
        (1, "1 — Facture EDF (Finance)"),
        (2, "2 — Note (uncategorized)"),
    ]


def test_visible_messages_filters_tool_noise():
    """TU-113 (T9.2, A.2.3): only user/assistant messages with non-empty content are displayed —
    assistant tool-call messages (content None) and tool results produce no empty bubble."""
    from app import visible_messages

    history = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "How many invoices?"},
        {"role": "assistant", "content": None, "tool_calls": [{"id": "1"}]},
        {"role": "tool", "tool_call_id": "1", "content": "3 rows"},
        {"role": "assistant", "content": "There are 3 invoices."},
        {"role": "assistant", "content": ""},
    ]
    assert visible_messages(history) == [
        {"role": "user", "content": "How many invoices?"},
        {"role": "assistant", "content": "There are 3 invoices."},
    ]


def test_admin_state_helpers(tmp_path):
    """TU-110 (T9.2, A.2.1): base_initialized / tree_loaded / has_query_history detection helpers."""
    from personaldocagent.db.connection import init_db

    from app import base_initialized, has_query_history, tree_loaded

    base = tmp_path / "t.db"
    assert not base_initialized(base)
    assert not tree_loaded(base)
    init_db(base)
    assert base_initialized(base)
    assert not tree_loaded(base)
    conn = sqlite3.connect(base)
    conn.execute("INSERT INTO category (parent_id, label, depth, active) VALUES (NULL, 'X', 0, 1)")
    conn.commit()
    conn.close()
    assert tree_loaded(base)
    hist = tmp_path / "history.json"
    assert not has_query_history(hist)
    hist.write_text("[]", encoding="utf-8")
    assert not has_query_history(hist)
    hist.write_text('[{"role": "user", "content": "hi"}]', encoding="utf-8")
    assert has_query_history(hist)


def test_job_state_lives_in_imported_module():
    """TU-107 (T9.2, fix C.3): the job state must live in an imported module (cached in
    sys.modules), not in app.py's __main__ namespace, which Streamlit resets on every rerun."""
    import personaldocagent.ui_state as ui_state

    assert app.JOB_STATE is ui_state.JOB_STATE


def test_resolve_dialog_choice():
    """TU-114 (T9.2, retours v3 points 2/4, v5 point 1) : resolve_dialog_choice — dialog open
    (state["confirm"] == flag) -> "" ; once a dialog button stored the choice under the per-flag
    key and cleared the flag, the choice ("confirm"/"cancel") is returned exactly once, then "" ;
    no cross-talk between flags (a pending choice for one flag is NOT consumed by another
    flag's _confirm_dialog call)."""
    from app import resolve_dialog_choice

    state = {}
    assert resolve_dialog_choice(state, "init-db") == ""
    state["confirm"] = "init-db"
    assert resolve_dialog_choice(state, "init-db") == ""
    state["dialog_choice_init-db"] = "confirm"
    state.pop("confirm")
    assert resolve_dialog_choice(state, "init-db") == "confirm"
    assert resolve_dialog_choice(state, "init-db") == ""
    state["confirm"] = "reset-query"
    state["dialog_choice_reset-query"] = "cancel"
    state.pop("confirm")
    assert resolve_dialog_choice(state, "reset-query") == "cancel"
    assert resolve_dialog_choice(state, "reset-query") == ""
    state["dialog_choice_load-tree"] = "confirm"
    assert resolve_dialog_choice(state, "init-db") == ""
    assert resolve_dialog_choice(state, "reset-query") == ""
    assert resolve_dialog_choice(state, "load-tree") == "confirm"
    assert resolve_dialog_choice(state, "load-tree") == ""


def test_chat_new_messages_identity_delta():
    """TU-118 (T10.1, fix doublon chat) : chat_new_messages — delta by object identity, robust to
    ask() inserting the system prompt at index 0 on a fresh history (which shifts index-based
    slices and duplicated the user message) ; the system message and the user echo of the
    submitted question are excluded."""
    from app import chat_new_messages

    question = "How many invoices?"
    original_user = {"role": "user", "content": question}
    system = {"role": "system", "content": "sys"}
    echo_user = {"role": "user", "content": question}
    assistant = {"role": "assistant", "content": "There are 3 invoices."}

    # fresh history: ask() inserts system at 0 (shifting the original user message)
    before = [original_user]
    prefix = {id(m) for m in before}
    after = [system, original_user, echo_user, assistant]
    assert chat_new_messages(after, prefix, question) == [assistant]

    # existing history starting with a system message: replaced in place, no shift
    old_system = {"role": "system", "content": "old"}
    before2 = [old_system, {"role": "user", "content": "Q1"}, {"role": "assistant", "content": "A1"}]
    prefix2 = {id(m) for m in before2}
    echo2 = {"role": "user", "content": question}
    after2 = [system, before2[1], before2[2], echo2, assistant]
    assert chat_new_messages(after2, prefix2, question) == [assistant]

    assert chat_new_messages([], set(), question) == []


def test_with_blank_option():
    """TU-115 (T9.2, retours v4 point 2) : with_blank_option prépend une valeur vide explicite
    ("") afin qu'une selectbox puisse être remise à blanc de façon stable ; "" est falsy, les
    gardes de truthiness existantes restent valides."""
    from app import with_blank_option

    assert with_blank_option(["a", "b"]) == ["", "a", "b"]
    assert with_blank_option([]) == [""]
    assert not with_blank_option(["a"])[0]


def test_consume_chat_question_is_idempotent():
    """TU-117 (T9.2, retours v6 point 1) : consume_chat_question — a submitted question is
    consumed exactly once even if re-delivered on the next rerun (st.chat_input value survives
    a same-run st.rerun()), even when the job already finished (status done) ; the marker is
    cleared when an empty question is seen, so the next real submission is consumed again ;
    a running job blocks consumption."""
    from app import consume_chat_question

    state = {}
    assert consume_chat_question(state, "Q1", None) is True
    assert state["chat_consumed"] is True
    assert consume_chat_question(state, "Q1", "running") is False
    assert consume_chat_question(state, "Q1", "done") is False
    assert consume_chat_question(state, "", "done") is False
    assert "chat_consumed" not in state
    assert consume_chat_question(state, "Q2", None) is True
    assert consume_chat_question(state, "Q2", "done") is False
    assert consume_chat_question(state, "", None) is False
    assert "chat_consumed" not in state
    assert consume_chat_question(state, "Q3", "running") is False


def test_category_tree_nested_cumulative_counts_and_roots(tmp_path):
    """TU-119 (T9.3, revu séance 60) : category_tree — nested tree from the category table,
    sorted by label; count = documents at the current classification (valid_to IS NULL),
    CUMULATIVE over descendants (node + children); inactive category excluded and its child
    promoted to root; missing base -> []."""
    from personaldocagent.db.connection import init_db

    from app import category_tree

    base = tmp_path / "t.db"
    assert category_tree(base) == []
    init_db(base)
    assert category_tree(base) == []
    conn = sqlite3.connect(base)
    conn.execute("INSERT INTO category (category_id, parent_id, label, depth, active) VALUES (1, NULL, 'Finance', 0, 1)")
    conn.execute("INSERT INTO category (category_id, parent_id, label, depth, active) VALUES (2, 1, 'Banque', 1, 1)")
    conn.execute("INSERT INTO category (category_id, parent_id, label, depth, active) VALUES (3, 1, 'Factures', 1, 1)")
    conn.execute("INSERT INTO category (category_id, parent_id, label, depth, active) VALUES (4, NULL, 'Archives', 0, 0)")
    conn.execute("INSERT INTO category (category_id, parent_id, label, depth, active) VALUES (5, 4, 'Old', 1, 1)")
    conn.execute(
        "INSERT INTO document (doc_id, dc_title, source_file, date_added, status) VALUES"
        " (1, 'Releve', '/tmp/a.pdf', '2026-01-01', 'active'),"
        " (2, 'Facture', '/tmp/b.pdf', '2026-01-02', 'active'),"
        " (3, 'Perso', '/tmp/c.pdf', '2026-01-03', 'active')"
    )
    conn.execute(
        "INSERT INTO document_category (doc_id, category_id, is_primary, classification_date, valid_to)"
        " VALUES (1, 2, 1, '2026-01-01', NULL), (2, 2, 1, '2026-01-02', NULL),"
        " (2, 3, 0, '2026-01-01', '2026-01-02'), (3, 1, 1, '2026-01-03', NULL)"
    )
    conn.commit()
    conn.close()
    tree = category_tree(base)
    assert [n["label"] for n in tree] == ["Finance", "Old"]
    finance = tree[0]
    assert [c["label"] for c in finance["children"]] == ["Banque", "Factures"]
    banque = finance["children"][0]
    assert banque["count"] == 2 and banque["children"] == []
    factures = finance["children"][1]
    assert factures["count"] == 0
    assert finance["count"] == 3  # 1 direct + 2 in Banque (cumulative)
    old = tree[1]
    assert old["count"] == 0 and old["children"] == []


def test_documents_in_category_current_classification_only(tmp_path):
    """TU-120 (T9.3) : documents_in_category — (doc_id, title) of the current classification
    (valid_to IS NULL) ordered by doc_id; closed classifications excluded; title fallback
    '(no title)'; missing base -> []."""
    from personaldocagent.db.connection import init_db

    from app import documents_in_category

    base = tmp_path / "t.db"
    assert documents_in_category(base, 1) == []
    init_db(base)
    conn = sqlite3.connect(base)
    conn.execute("INSERT INTO category (category_id, parent_id, label, depth, active) VALUES (1, NULL, 'Finance', 0, 1)")
    conn.execute("INSERT INTO category (category_id, parent_id, label, depth, active) VALUES (2, NULL, 'Old', 0, 1)")
    conn.execute(
        "INSERT INTO document (doc_id, dc_title, source_file, date_added, status) VALUES"
        " (2, 'Facture', '/tmp/b.pdf', '2026-01-02', 'active'),"
        " (1, NULL, '/tmp/a.pdf', '2026-01-01', 'active')"
    )
    conn.execute(
        "INSERT INTO document_category (doc_id, category_id, is_primary, classification_date, valid_to)"
        " VALUES (1, 1, 1, '2026-01-01', NULL), (2, 1, 1, '2026-01-02', '2026-01-03'), (2, 2, 1, '2026-01-03', NULL)"
    )
    conn.commit()
    conn.close()
    assert documents_in_category(base, 1) == [(1, "(no title)")]
    assert documents_in_category(base, 2) == [(2, "Facture")]
    assert documents_in_category(base, 99) == []


def test_wait_thread_uses_inline_status_widget():
    """TU-108 (T9.2, C.3): while running, _wait_thread shows an inline st.status (state="running",
    elapsed seconds, no percentage) and reruns; once done it shows state="complete" (or
    "error") and returns (result, error); idle -> (None, None)."""
    import threading
    import time

    from app import JOB_STATE, _wait_thread, run_in_thread

    class FakeSt:
        def __init__(self):
            self.statuses = []

        def status(self, text, state):
            self.statuses.append((text, state))

        def rerun(self):
            raise RuntimeError("rerun")

    started = threading.Event()
    release = threading.Event()

    def job():
        started.set()
        release.wait(5)
        return {"ok": True}

    def boom():
        raise ValueError("boom")

    fake = FakeSt()
    assert _wait_thread(fake, "tu108_idle", "X") == (None, None)
    run_in_thread("tu108", job)
    run_in_thread("tu108_err", boom)
    assert started.wait(5)
    try:
        _wait_thread(fake, "tu108", "Pipeline")
        raise AssertionError("should have rerun while running")
    except RuntimeError:
        pass
    try:
        assert fake.statuses[-1][1] == "running"
        assert "Pipeline running..." in fake.statuses[-1][0]
        assert "%" not in fake.statuses[-1][0]
        assert " s)" in fake.statuses[-1][0]
        release.set()
        deadline = time.time() + 5
        while time.time() < deadline and any(
            JOB_STATE[k]["status"] == "running" for k in ("tu108", "tu108_err")
        ):
            time.sleep(0.05)
        assert _wait_thread(fake, "tu108", "Pipeline") == ({"ok": True}, None)
        assert fake.statuses[-1][1] == "complete" and "Pipeline done" in fake.statuses[-1][0]
        assert _wait_thread(fake, "tu108_err", "Review") == (None, "boom")
        assert fake.statuses[-1][1] == "error" and "Review failed" in fake.statuses[-1][0]
    finally:
        release.set()
        JOB_STATE.pop("tu108", None)
        JOB_STATE.pop("tu108_err", None)


def test_current_category_label(tmp_path):
    """TU-126 (T8.5): current_category_label — libellé du classement courant (ligne primaire
    d'abord) ; sans classement -> None ; base absente -> None."""
    from personaldocagent.db.connection import init_db

    from app import current_category_label

    base = tmp_path / "t.db"
    assert current_category_label(base, 1) is None
    init_db(base)
    conn = sqlite3.connect(base)
    conn.execute("INSERT INTO category (parent_id, label, depth, active) VALUES (NULL, 'Finance', 0, 1)")
    conn.execute("INSERT INTO category (parent_id, label, depth, active) VALUES (NULL, 'Banque', 0, 1)")
    conn.execute(
        "INSERT INTO document (dc_title, source_file, date_added, status) VALUES"
        " ('Facture EDF', '/tmp/a.pdf', '2026-01-01', 'active'),"
        " ('Note', '/tmp/b.txt', '2026-01-02', 'active')"
    )
    conn.execute(
        "INSERT INTO document_category (doc_id, category_id, is_primary, classification_date, valid_to)"
        " VALUES (1, 2, 0, '2026-01-01', NULL)"
    )
    conn.execute(
        "INSERT INTO document_category (doc_id, category_id, is_primary, classification_date, valid_to)"
        " VALUES (1, 1, 1, '2026-01-02', NULL)"
    )
    conn.execute(
        "INSERT INTO document_category (doc_id, category_id, is_primary, classification_date, valid_to)"
        " VALUES (1, 2, 0, '2025-12-01', '2026-01-01')"
    )
    conn.commit()
    conn.close()
    assert current_category_label(base, 1) == "Finance"
    assert current_category_label(base, 2) is None


def test_category_path_options_full_paths_and_root_promotion(tmp_path):
    """TU-130 (T9.4): category_path_options — chemin complet « Racine › … › Label », tri par chemin,
    catégorie racine = son libellé, parent inactif -> enfant promu racine, inactives exclues,
    base absente -> []."""
    from personaldocagent.db.connection import init_db

    from app import category_path_options

    base = tmp_path / "t.db"
    assert category_path_options(base) == []
    init_db(base)
    conn = sqlite3.connect(base)
    conn.execute("INSERT INTO category (category_id, parent_id, label, depth, active) VALUES (1, NULL, 'Santé', 1, 1)")
    conn.execute("INSERT INTO category (category_id, parent_id, label, depth, active) VALUES (2, 1, 'Hospitalisation', 2, 1)")
    conn.execute("INSERT INTO category (category_id, parent_id, label, depth, active) VALUES (3, 2, 'Radiologie', 3, 1)")
    conn.execute("INSERT INTO category (category_id, parent_id, label, depth, active) VALUES (4, NULL, 'Finances', 1, 1)")
    conn.execute("INSERT INTO category (category_id, parent_id, label, depth, active) VALUES (5, 4, 'Archives', 2, 0)")
    conn.execute("INSERT INTO category (category_id, parent_id, label, depth, active) VALUES (6, 5, 'Ancien', 3, 1)")
    conn.commit()
    conn.close()
    assert category_path_options(base) == [
        ("Ancien", 6),
        ("Finances", 4),
        ("Santé", 1),
        ("Santé › Hospitalisation", 2),
        ("Santé › Hospitalisation › Radiologie", 3),
    ]


def test_current_category_id(tmp_path):
    """TU-130 (T9.4): current_category_id — category_id du classement courant (primaire d'abord) ;
    sans classement -> None ; base absente -> None."""
    from personaldocagent.db.connection import init_db

    from app import current_category_id

    base = tmp_path / "t.db"
    assert current_category_id(base, 1) is None
    init_db(base)
    conn = sqlite3.connect(base)
    conn.execute("INSERT INTO category (category_id, parent_id, label, depth, active) VALUES (1, NULL, 'Finance', 1, 1)")
    conn.execute("INSERT INTO category (category_id, parent_id, label, depth, active) VALUES (2, NULL, 'Banque', 1, 1)")
    conn.execute(
        "INSERT INTO document (doc_id, dc_title, source_file, date_added, status) VALUES"
        " (1, 'Facture', '/tmp/a.pdf', '2026-01-01', 'active')"
    )
    conn.execute(
        "INSERT INTO document_category (doc_id, category_id, is_primary, classification_date, valid_to)"
        " VALUES (1, 2, 0, '2026-01-01', NULL)"
    )
    conn.execute(
        "INSERT INTO document_category (doc_id, category_id, is_primary, classification_date, valid_to)"
        " VALUES (1, 1, 1, '2026-01-02', NULL)"
    )
    conn.commit()
    conn.close()
    assert current_category_id(base, 1) == 1
