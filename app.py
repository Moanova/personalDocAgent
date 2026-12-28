# -------------------------------------------------------------------
# Application  : personalDocAgent
# Script       : app.py
# Version      : 0.1.0
# Date         : 2026-12-10
# Design       : TSC + Mistral Vibe
# Build        : Mistral Vibe
# -------------------------------------------------------------------
"""Local Streamlit UI for personalDocAgent (T9.1).

Launch ONLY via: personaldocagent ui   (streamlit run app.py --server.address 127.0.0.1)

SQLite connections are opened and closed at each operation (no Streamlit cache, no global
connection between reruns). Mistral API calls run in a background thread with a progress
bar. Pure helper functions are importable for tests (UI runs under __main__).
"""

import json
import os
import sqlite3
import threading
import time
from pathlib import Path

import pandas as pd
import yaml

from personaldocagent.db.connection import connect_ro
from personaldocagent.ui_state import JOB_STATE

ROOT = Path(__file__).resolve().parent
DEFAULT_CONFIG_DIR = Path("config")
DEFAULT_BASE = Path("data") / "personaldocagent.db"
QUERIES_FILENAME = "predefined_queries.json"
QUERIES_DEFAULT_FILENAME = "predefined_queries.default.json"


def _validate_queries(data) -> list[dict]:
    """Validate the predefined-queries structure: list of {name, sql, columns}, sql SELECT-only."""
    if not isinstance(data, list) or not data:
        raise ValueError("predefined queries: expected a non-empty list")
    for entry in data:
        if not isinstance(entry, dict):
            raise ValueError("predefined queries: entry is not an object")
        name, sql, columns = entry.get("name"), entry.get("sql"), entry.get("columns")
        if not isinstance(name, str) or not name:
            raise ValueError("predefined queries: missing name")
        if not isinstance(sql, str) or not sql.strip().upper().startswith("SELECT"):
            raise ValueError(f"predefined queries: {name!r} is not a SELECT")
        if not isinstance(columns, list) or not all(isinstance(c, str) for c in columns):
            raise ValueError(f"predefined queries: {name!r} has invalid columns")
    return data


def load_predefined_queries(config_dir: Path) -> list[dict]:
    """Load the user predefined queries; initialize from the default file when absent.

    Fallback: user file absent -> copy of the default file; invalid -> default file read from
    disk (never hardcoded in this module)."""
    config_dir = Path(config_dir)
    user_path = config_dir / QUERIES_FILENAME
    default_path = config_dir / QUERIES_DEFAULT_FILENAME
    if not user_path.is_file():
        if default_path.is_file():
            user_path.write_text(default_path.read_text(encoding="utf-8"), encoding="utf-8")
        else:
            raise ValueError(f"default queries file not found: {default_path}")
    try:
        return _validate_queries(json.loads(user_path.read_text(encoding="utf-8")))
    except (ValueError, json.JSONDecodeError, OSError):
        return _validate_queries(json.loads(default_path.read_text(encoding="utf-8")))


def editable_config_files(config_dir: Path) -> list[str]:
    """Whitelist of config files editable in the UI: YAML files + the user queries JSON,
    excluding the non-editable default files (*.default.*)."""
    config_dir = Path(config_dir)
    if not config_dir.is_dir():
        return []
    files = [p.name for p in sorted(config_dir.iterdir()) if p.is_file() and not p.name.endswith((".exemple", ".example"))]
    return [
        name
        for name in files
        if (name.endswith(".yaml") or name == QUERIES_FILENAME) and ".default." not in name
    ]


def save_config_file(config_dir: Path, filename: str, content: str) -> None:
    """Validate then atomically write one config file (T9.1): YAML files are validated by loading
    the whole directory from a temp copy; the queries JSON by _validate_queries. On invalid input,
    nothing is written (ValueError)."""
    from personaldocagent.config import load_config, log_config_usage

    config_dir = Path(config_dir)
    target = config_dir / filename
    if filename.endswith(".yaml"):
        try:
            yaml.safe_load(content)
        except yaml.YAMLError as exc:
            raise ValueError(f"invalid YAML in {filename}: {exc}") from exc
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            for p in config_dir.iterdir():
                if p.is_file():
                    (tmp_dir / p.name).write_text(p.read_text(encoding="utf-8"), encoding="utf-8")
            (tmp_dir / filename).write_text(content, encoding="utf-8")
            load_config(tmp_dir)
    elif filename == QUERIES_FILENAME:
        _validate_queries(json.loads(content))
    else:
        raise ValueError(f"not an editable config file: {filename}")
    tmp_path = target.with_suffix(target.suffix + ".tmp")
    tmp_path.write_text(content, encoding="utf-8")
    os.replace(tmp_path, target)
    log_config_usage(config_dir)


def query_ro(base: Path, sql: str, params=()) -> list:
    """Run one read-only query on the base (connection opened and closed here) and return the
    rows. Raises sqlite3.Error on failure; callers decide how to handle it."""
    conn = connect_ro(base)
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


def base_initialized(base: Path) -> bool:
    """True when the base file exists and already has the schema (document table)."""
    base = Path(base)
    if not base.is_file():
        return False
    try:
        return query_ro(base, "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'document'") != []
    except sqlite3.Error:
        return False


def tree_loaded(base: Path) -> bool:
    """True when the base already contains at least one category."""
    base = Path(base)
    if not base.is_file():
        return False
    try:
        return query_ro(base, "SELECT COUNT(*) FROM category")[0][0] > 0
    except sqlite3.Error:
        return False


def active_category_labels(base: Path) -> list[str]:
    """Active category labels of the base, sorted (options for the UI pickers)."""
    base = Path(base)
    if not base.is_file():
        return []
    try:
        return [r[0] for r in query_ro(base, "SELECT label FROM category WHERE active = 1 ORDER BY label")]
    except sqlite3.Error:
        return []


def document_options(base: Path) -> list[tuple[int, str]]:
    """Documents of the base as (doc_id, display label) for the forget picker.

    Display label: "doc_id — dc_title (current category)"."""
    base = Path(base)
    if not base.is_file():
        return []
    try:
        rows = query_ro(
            base,
            """
            SELECT d.doc_id, d.dc_title, c.label FROM document d
            LEFT JOIN document_category dc ON dc.doc_id = d.doc_id AND dc.valid_to IS NULL
            LEFT JOIN category c ON c.category_id = dc.category_id
            ORDER BY d.doc_id
            """,
        )
        return [(r[0], f"{r[0]} — {r[1] or '(no title)'} ({r[2] or 'uncategorized'})") for r in rows]
    except sqlite3.Error:
        return []


def _current_category_row(base: Path, doc_id: int):
    """(category_id, label) of the document's current classification (valid_to IS NULL), primary
    row first; None when there is none or the base is missing/unreadable."""
    base = Path(base)
    if not base.is_file():
        return None
    try:
        rows = query_ro(
            base,
            """
            SELECT c.category_id, c.label FROM document_category dc
            JOIN category c ON c.category_id = dc.category_id
            WHERE dc.doc_id = ? AND dc.valid_to IS NULL
            ORDER BY dc.is_primary DESC, dc.classification_date DESC
            """,
            (doc_id,),
        )
        return (rows[0][0], rows[0][1]) if rows else None
    except sqlite3.Error:
        return None


def current_category_id(base: Path, doc_id: int) -> int | None:
    """category_id of the document's current classification (primary row first); None if none (T9.4)."""
    row = _current_category_row(base, doc_id)
    return row[0] if row else None


def current_category_label(base: Path, doc_id: int) -> str | None:
    """Label of the document's current classification (valid_to IS NULL), primary row first;
    None when the document has no current classification. Missing/unreadable base -> None."""
    row = _current_category_row(base, doc_id)
    return row[1] if row else None


def category_path_options(base: Path) -> list[tuple[str, int]]:
    """Active categories as (display option, category_id) with the full path materialized:
    "Root › … › Label" (separator " › "); a root category is its own label. A node whose parent
    is inactive is promoted to root (same rule as category_tree, T9.3). Sorted by display
    option. Resolution is by id via the option -> id map, so labels containing the separator
    stay unambiguous. Missing/unreadable base -> []."""
    base = Path(base)
    if not base.is_file():
        return []
    try:
        rows = query_ro(base, "SELECT category_id, parent_id, label FROM category WHERE active = 1")
    except sqlite3.Error:
        return []
    labels = {r[0]: r[2] for r in rows}
    parent = {r[0]: r[1] for r in rows}

    def path_of(cid: int) -> str:
        parts = []
        cur = cid
        while cur is not None and cur in labels:
            parts.append(labels[cur])
            cur = parent[cur]
        return " › ".join(reversed(parts))

    options = sorted(((path_of(r[0]), r[0]) for r in rows), key=lambda t: t[0])
    return options


def category_tree(base: Path) -> list[dict]:
    """Active categories of the base as a nested tree: [{id, label, count, children: [...]}],
    sorted by label at each level. count = documents at the current classification
    (document_category.valid_to IS NULL), CUMULATIVE over the descendants (node + children),
    so a parent shows the total of its branch. A node whose parent is inactive becomes a root.
    Missing/unreadable base -> []."""
    base = Path(base)
    if not base.is_file():
        return []
    try:
        rows = query_ro(
            base,
            """
            SELECT c.category_id, c.parent_id, c.label,
                   (SELECT COUNT(*) FROM document_category dc
                    WHERE dc.category_id = c.category_id AND dc.valid_to IS NULL) AS n
            FROM category c WHERE c.active = 1 ORDER BY c.label
            """,
        )
    except sqlite3.Error:
        return []
    nodes = {r[0]: {"id": r[0], "label": r[2], "count": r[3], "children": []} for r in rows}
    roots = []
    for r in rows:
        if r[1] is None or r[1] not in nodes:
            roots.append(nodes[r[0]])
        else:
            nodes[r[1]]["children"].append(nodes[r[0]])

    def aggregate(node: dict) -> None:
        """Make the node count cumulative: direct count + sum of the children counts."""
        for child in node["children"]:
            aggregate(child)
        node["count"] += sum(c["count"] for c in node["children"])

    for root in roots:
        aggregate(root)
    return roots


def documents_in_category(base: Path, category_id: int) -> list[tuple[int, str]]:
    """Documents currently classified in the category (valid_to IS NULL) as (doc_id, title),
    ordered by doc_id. Missing/unreadable base -> []."""
    base = Path(base)
    if not base.is_file():
        return []
    try:
        rows = query_ro(
            base,
            """
            SELECT d.doc_id, d.dc_title FROM document d
            JOIN document_category dc ON dc.doc_id = d.doc_id AND dc.valid_to IS NULL
            WHERE dc.category_id = ?
            ORDER BY d.doc_id
            """,
            (category_id,),
        )
        return [(r[0], r[1] or "(no title)") for r in rows]
    except sqlite3.Error:
        return []


def with_blank_option(options) -> list:
    """Prepend an explicit empty choice ("") so a picker can be set back to blank and STAY
    blank (a selectbox with index=None/placeholder does not keep a cleared state stable:
    clearing reverts to the previous value). "" is falsy, so existing truthiness guards hold."""
    return [""] + list(options)


def consume_chat_question(state, question, job_status) -> bool:
    """Decide whether a chat_input submission must be consumed (pure, testable with any
    mutable mapping). A submitted value is re-delivered on the rerun triggered in the same run
    (st.rerun() in _wait_thread), so a consumed marker makes the consumption idempotent; the
    marker is cleared as soon as an empty question is seen again. A running job also blocks."""
    if not question:
        state.pop("chat_consumed", None)
        return False
    if state.get("chat_consumed") or job_status == "running":
        return False
    state["chat_consumed"] = True
    return True


def chat_new_messages(full_history: list, prefix_ids: set, question: str) -> list:
    """Messages added by ask() beyond the pre-call history, by object identity (robust to the
    system-prompt insert at index 0 that ask() performs on a fresh history, which shifts
    index-based slices). The system message and the user echo of the submitted question are
    excluded: the session history already contains the question (displayed on submit)."""
    return [
        m
        for m in full_history
        if id(m) not in prefix_ids
        and m.get("role") != "system"
        and not (m.get("role") == "user" and m.get("content") == question)
    ]


def visible_messages(history: list) -> list[dict]:
    """Chat messages to display: user/assistant roles with non-empty content. Assistant messages
    carrying only tool_calls (content None/empty) and tool results are hidden (no empty bubbles)."""
    return [m for m in history if m.get("role") in ("user", "assistant") and m.get("content")]


def has_query_history(history_path: Path) -> bool:
    """True when the persisted query history file exists and is non-empty."""
    history_path = Path(history_path)
    if not history_path.is_file():
        return False
    try:
        return bool(json.loads(history_path.read_text(encoding="utf-8")))
    except (ValueError, OSError):
        return False


def load_category_tree(config_dir: Path, base: Path) -> int:
    """Load the classification seed into the base; returns the number of categories loaded."""
    from personaldocagent.classification import load_tree
    from personaldocagent.db.connection import connect

    conn = connect(base)
    try:
        return load_tree(conn, Path(config_dir) / "classification.yaml")
    finally:
        conn.close()


def reset_context_memory() -> None:
    """Delete the persisted query memory files (history + usage sidecar, T7.4 reset-query)."""
    from personaldocagent.interrogation import agent as query_agent

    for p in (query_agent.DEFAULT_HISTORY_PATH, query_agent.DEFAULT_USAGE_PATH):
        if p.is_file():
            p.unlink()


def resolve_dialog_choice(state, flag: str) -> str:
    """Resolve the outcome of a confirmation dialog (pure, testable with any mutable mapping).

    While state["confirm"] == flag the dialog is open and no choice is pending (""). Once a
    dialog button has stored the choice under a per-flag key and cleared the flag, returns
    "confirm"/"cancel" exactly once, then "" again. The key is per-flag so that the first
    _confirm_dialog call of the script never consumes another dialog's pending choice."""
    if state.get("confirm") == flag:
        return ""
    return state.pop(f"dialog_choice_{flag}", "")


def _confirm_dialog(st, flag: str, title: str, body: str) -> str:
    """Render a modal confirm dialog while st.session_state["confirm"] == flag.

    st.dialog is a fragment: clicking a button reruns only the dialog function, not the full
    script, so the choice is stored in session state and st.rerun() forces a full rerun;
    the outcome is then read back via resolve_dialog_choice on that rerun."""
    if st.session_state.get("confirm") == flag:

        @st.dialog(title)
        def _dialog():
            """Dialog fragment: Confirm/Cancel store the choice per flag and force a full rerun."""
            st.write(body)
            c1, c2 = st.columns(2)
            if c1.button("Confirm", width=250):
                st.session_state[f"dialog_choice_{flag}"] = "confirm"
                st.session_state.pop("confirm", None)
                st.rerun()
            if c2.button("Cancel", width=250):
                st.session_state[f"dialog_choice_{flag}"] = "cancel"
                st.session_state.pop("confirm", None)
                st.rerun()

        _dialog()
    return resolve_dialog_choice(st.session_state, flag)


def run_in_thread(state_key: str, fn) -> None:
    """Run fn() in a background thread; result/error land in JOB_STATE[state_key] (imported module: survives Streamlit reruns).

    Plain dict, not st.session_state: the worker thread must never touch Streamlit APIs
    (st is imported inside main(), and session state is main-thread only)."""
    JOB_STATE[state_key] = {"status": "running", "result": None, "error": None, "start": time.time()}

    def target():
        """Worker thread body: run fn() and store its result/error in JOB_STATE (never touches st)."""
        try:
            JOB_STATE[state_key]["result"] = fn()
        except Exception as exc:  # noqa: BLE001 - surfaced via st.error in the UI
            JOB_STATE[state_key]["error"] = str(exc)
        finally:
            JOB_STATE[state_key]["status"] = "done"

    threading.Thread(target=target, daemon=True).start()


def _wait_thread(st, state_key: str, label: str):
    """Poll a background job on every script rerun (main thread only, NOT inside the button
    branch: st.rerun() restarts the script from the top, where the button is no longer pressed).

    Returns (None, None) when no job was started; while the job runs, shows an inline st.status
    widget with the elapsed time (indeterminate, no computed percentage) and reruns; once done,
    shows a final complete/error status and returns (result, error)."""
    state = JOB_STATE.get(state_key)
    if state is None:
        return None, None
    elapsed = int(time.time() - state["start"])
    if state["status"] == "running":
        st.status(f"{label} running... ({elapsed} s)", state="running")
        time.sleep(0.2)
        st.rerun()
    if state["error"] is not None:
        st.status(f"{label} failed ({elapsed} s)", state="error")
    else:
        st.status(f"{label} done ({elapsed} s)", state="complete")
    return state["result"], state["error"]


def _resolve_paths(config_text: str, base_text: str):
    """Resolve config dir (with T8.4 pinning) and base path from the sidebar fields."""
    from personaldocagent.config import resolve_config_dir

    config_dir = resolve_config_dir(Path(config_text) if config_text else None)
    return config_dir, Path(base_text)


def main() -> None:
    """Streamlit UI entry point (run via: personaldocagent ui)."""
    import streamlit as st

    from personaldocagent.config import load_config
    from personaldocagent.db.connection import connect, init_db
    from personaldocagent.interrogation import agent as query_agent
    from personaldocagent.interrogation.tools import forget_document
    from personaldocagent.pipeline import analyze_base, quality_report, review_base, run

    st.set_page_config(page_title="Personal Document Agent", layout="wide")
    st.title("Personal Document Agent")

    with st.sidebar:
        st.header("Parameters")
        config_text = st.text_input(
            "Application Configuration File",
            value=str(DEFAULT_CONFIG_DIR),
            help="Enter the Application Configuration File and press Enter to apply",
        )
        base_text = st.text_input(
            "Application Database",
            value=str(DEFAULT_BASE),
            help="Enter the Application Database and press Enter to apply",
        )
        pinned = os.environ.get("PERSONALDOCAGENT_CONFIG")
        if pinned:
            st.warning(f"PERSONALDOCAGENT_CONFIG environment variable set to: {pinned}")
        else:
            st.info("PERSONALDOCAGENT_CONFIG environment variable not set")

    try:
        config_dir, base = _resolve_paths(config_text, base_text)
    except ValueError as exc:
        st.error(str(exc))
        st.stop()

    tab_admin, tab_ops, tab_query, tab_queries, tab_tree = st.tabs(
        ["Administration", "Operations", "Conversation", "Querying", "Category Tree"]
    )

    with tab_admin:
        st.subheader("Database")
        if st.button("Initialize the Application Database", width=250):
            if base_initialized(base):
                st.session_state["confirm"] = "init-db"
            else:
                init_db(base)
                st.success(f"Database initialized: {base}")
        choice = _confirm_dialog(
            st, "init-db", "Database already initialized",
            "The application database is already initialized. Re-initialize it? Existing data is kept.",
        )
        if choice == "confirm":
            init_db(base)
            st.success(f"Database initialized: {base}")

        if st.button("Reset Context Memory", width=250):
            st.session_state["confirm"] = "reset-query"
        choice = _confirm_dialog(
            st, "reset-query", "Reset conversation memory",
            "Delete the persisted conversation memory (query history)?",
        )
        if choice == "confirm":
            reset_context_memory()
            st.session_state.pop("chat_history", None)
            st.success("Conversation memory cleared.")

        if st.button("Load the Application's Category Tree", width=250):
            if tree_loaded(base):
                st.session_state["confirm"] = "load-tree"
            else:
                n = load_category_tree(config_dir, base)
                st.success(f"{n} categories loaded")
        choice = _confirm_dialog(
            st, "load-tree", "Category tree already loaded",
            "A category tree is already loaded. Reload it? Existing categories are kept (idempotent).",
        )
        if choice == "confirm":
            n = load_category_tree(config_dir, base)
            st.success(f"{n} categories loaded")

        st.divider()
        st.subheader("Configuration")
        files = editable_config_files(config_dir)
        if not files:
            st.info("No editable configuration file found.")
        selected = (
            st.selectbox("Configuration File", files, help="Select the configuration file to edit")
            if files
            else None
        )
        if selected:
            content = (config_dir / selected).read_text(encoding="utf-8")
            edited = st.text_area(selected, value=content, height=400)
            if st.button("Save File", width=250, help="Validate then save the file (atomic write)"):
                try:
                    save_config_file(config_dir, selected, edited)
                except (ValueError, OSError) as exc:
                    st.error(f"Save refused: {exc}")
                else:
                    st.success(f"{selected} saved and logged.")
                    if selected == "classification.yaml":
                        n = load_category_tree(config_dir, base)
                        st.info(f"Category tree reloaded: {n} categories.")

    with tab_ops:
        st.subheader("Pipeline")
        do_analyze = st.checkbox(
            "Include analysis (--analyze)",
            help="Also run the analysis step (pipeline --analyze) after acquisition",
        )
        key = "pipeline"
        if st.button(
            "Launch Pipeline",
            width=250,
            help="Run acquisition + persistence (and the analysis step if the checkbox is ticked)",
        ) and JOB_STATE.get(key, {}).get("status") != "running":

            def job():
                """Pipeline job body: acquisition + persistence (+ analysis when ticked)."""
                results = run(config_dir, base)
                out = {
                    "acquis": len(results),
                    "written": sum(1 for r in results if r.written),
                    "duplicates": sum(1 for r in results if not r.written and r.reason == "duplicate"),
                }
                if do_analyze:
                    records = analyze_base(config_dir, base, with_issuers=True, persist=True)
                    out["analyzed"] = len(records)
                    conn = connect(base)
                    try:
                        out["quality"] = quality_report(conn, load_config(config_dir).policy)
                    finally:
                        conn.close()
                return out

            run_in_thread(key, job)
        result, error = _wait_thread(st, key, "Pipeline")
        if error is not None:
            st.error(error)
        elif result is not None:
            cols = st.columns(4)
            cols[0].metric("Acquired", result["acquis"])
            cols[1].metric("Written", result["written"])
            cols[2].metric("Duplicates", result["duplicates"])
            if do_analyze:
                cols[3].metric("Analyzed", result.get("analyzed", 0))
                q = result.get("quality", {})
                st.write(f"Pending issuers: {q.get('pending_issuers', 0)} — low confidence: {q.get('low_confidence', 0)}")

        st.divider()
        st.subheader("Review")
        key = "review"
        if st.button(
            "Launch Review",
            width=250,
            help="Re-analyze only the documents flagged for review (low confidence or pending issuer)",
        ) and JOB_STATE.get(key, {}).get("status") != "running":
            run_in_thread(key, lambda: review_base(config_dir, base))
        result, error = _wait_thread(st, key, "Review")
        if error is not None:
            st.error(error)
        elif result is not None:
            st.write(f"Re-analyzed: {result['reviewed']} — still pending: {result['still_pending']} — failed: {result['failed']}")

        st.divider()

        st.subheader("Reclassify")
        cat_options = category_path_options(base)
        option_to_id = {opt: cid for opt, cid in cat_options}
        from_opt = (
            st.selectbox(
                "From", with_blank_option([o for o, _ in cat_options]), index=0, help="Source category (type to filter)"
            )
            if cat_options
            else None
        )
        to_opt = (
            st.selectbox(
                "To", with_blank_option([o for o, _ in cat_options]), index=0, help="Target category (type to filter)"
            )
            if cat_options
            else None
        )
        deactivate = st.checkbox(
            "Deactivate Original Category",
            help="Mark the source category inactive after moving its documents",
        )
        if (
            st.button(
                "Launch Reclassification",
                width=250,
                help="Move all documents of the source category to the target category",
            )
            and from_opt
            and to_opt
        ):
            from personaldocagent.classification import reclassify

            conn = connect(base)
            try:
                report = reclassify(
                    conn, option_to_id[from_opt], option_to_id[to_opt], deactivate_source=deactivate
                )
            except ValueError as exc:
                st.error(str(exc))
            else:
                st.success(f"{report['moved']} document(s) moved from '{from_opt}' to '{to_opt}'")
            finally:
                conn.close()

        st.divider()

        st.subheader("Reclassify Document")
        doc_options = document_options(base)
        doc_label_to_id = {label: doc_id for doc_id, label in doc_options}
        doc_choice = (
            st.selectbox(
                "Document to reclassify",
                with_blank_option(list(doc_label_to_id)),
                index=0,
                help="Documents of the application database (type to filter)",
            )
            if doc_options
            else None
        )
        cat_options = category_path_options(base)
        cat_option_to_id = {opt: cid for opt, cid in cat_options}
        target_opt = (
            st.selectbox(
                "Target category",
                with_blank_option([o for o, _ in cat_options]),
                index=0,
                help="Active target category (type to filter)",
            )
            if cat_options
            else None
        )
        if (
            st.button(
                "Launch Reclassification",
                width=250,
                help="Move the selected document to the target category",
            )
            and doc_choice
            and target_opt
        ):
            st.session_state["confirm"] = "reclassify_document"
        current_id = current_category_id(base, doc_label_to_id[doc_choice]) if doc_choice else None
        current_label = current_category_label(base, doc_label_to_id[doc_choice]) if doc_choice else None
        if doc_choice and target_opt and current_id == cat_option_to_id[target_opt]:
            dialog_body = (
                f"The target category '{target_opt}' is already the current category of '{doc_choice}'"
                f" ('{current_label}'): no document will be moved (no-op)."
            )
        else:
            dialog_body = (
                f"Move '{doc_choice}' to '{target_opt}'?"
                " The current classification is closed (history kept) and a new one is created."
            )
        dialog_choice = _confirm_dialog(st, "reclassify_document", "Reclassify document?", dialog_body)
        if dialog_choice == "confirm" and doc_choice and target_opt:
            from personaldocagent.classification import reclassify_document

            conn = connect(base)
            try:
                report = reclassify_document(conn, doc_label_to_id[doc_choice], cat_option_to_id[target_opt])
            except ValueError as exc:
                st.error(str(exc))
            else:
                if report["moved"]:
                    st.success(f"Document {report['doc_id']} moved to '{target_opt}'")
                else:
                    st.info(f"Document {report['doc_id']} is already in '{target_opt}'; nothing moved")
            finally:
                conn.close()

        st.divider()

        st.subheader("Forget Document")
        options = document_options(base)
        label_to_id = {label: doc_id for doc_id, label in options}
        choice = (
            st.selectbox(
                "Document to forget",
                with_blank_option(list(label_to_id)),
                index=0,
                help="Documents of the application database (type to filter)",
            )
            if options
            else None
        )
        if st.button(
            "Forget Document",
            width=250,
            help="Purge the document from the database and exclude its source file from future indexing",
        ) and choice:
            st.session_state["confirm"] = "forget"
        dialog_choice = _confirm_dialog(
            st,
            "forget",
            "Forget document?",
            f"Purge '{choice}' from the database and exclude its source file from future indexing?"
            " The physical file is never touched.",
        )
        if dialog_choice == "confirm" and choice:
            conn = connect(base)
            try:
                report = forget_document(conn, label_to_id[choice], config_dir)
            except ValueError as exc:
                st.error(str(exc))
            else:
                st.success(f"Document {report['doc_id']} forgotten; source excluded: {report['source_file']}")
            finally:
                conn.close()

    with tab_query:
        st.markdown(
            '<style>div[data-testid="stChatInput"]{position:sticky;bottom:0;'
            "background:var(--background-color);padding:0.5rem 0;z-index:10;}</style>",
            unsafe_allow_html=True,
        )
        if "chat_history" not in st.session_state:
            st.session_state["chat_history"] = []
        session_history = st.session_state["chat_history"]
        for m in visible_messages(session_history):
            with st.chat_message(m["role"]):
                st.markdown(m["content"])
        question = st.chat_input("What would you like to do or know?")
        if consume_chat_question(st.session_state, question, JOB_STATE.get("chat", {}).get("status")):
            session_history.append({"role": "user", "content": question})
            agents = load_config(config_dir).agents
            snapshot = list(session_history)

            def chat_job():
                """Chat job body: ask the agent on disk history + session snapshot, persist, return the new messages."""
                conn = connect(base)
                try:
                    full_history = query_agent.load_history(query_agent.DEFAULT_HISTORY_PATH) + snapshot
                    prefix_ids = {id(m) for m in full_history}
                    answer = query_agent.ask(
                        question, history=full_history, conn=conn, agents=agents, config_dir=config_dir
                    )
                    query_agent.save_history(query_agent.DEFAULT_HISTORY_PATH, full_history)
                    return {"answer": answer, "new_messages": chat_new_messages(full_history, prefix_ids, question)}
                finally:
                    conn.close()

            run_in_thread("chat", chat_job)
        chat_result, chat_error = _wait_thread(st, "chat", "Agent")
        if chat_error is not None:
            JOB_STATE.pop("chat", None)
            st.error(chat_error)
        elif chat_result is not None:
            session_history.extend(chat_result["new_messages"])
            JOB_STATE.pop("chat", None)
            st.rerun()

    with tab_queries:
        st.subheader("Predefined Queries")
        try:
            queries = load_predefined_queries(config_dir)
        except ValueError as exc:
            st.error(str(exc))
        else:
            choice = st.selectbox(
                "Query", [q["name"] for q in queries], label_visibility="collapsed"
            )
            selected = next(q for q in queries if q["name"] == choice)
            conn = connect_ro(base)
            try:
                cursor = conn.execute(selected["sql"])
                rows = cursor.fetchall()
                col_names = [d[0] for d in cursor.description]
            finally:
                conn.close()
            df = pd.DataFrame(rows, columns=selected["columns"] if len(selected["columns"]) == len(col_names) else col_names)
            st.dataframe(df, width="stretch", hide_index=True)

    with tab_tree:
        st.markdown(
            '<style>div[data-testid="stExpander"] details, div[data-testid="stExpander"] summary'
            "{border:none !important;box-shadow:none !important;outline:none !important;}</style>",
            unsafe_allow_html=True,
        )
        st.subheader("Category Tree")
        tree = category_tree(base)
        if not tree:
            st.info("No active category. Initialize the database and load the category tree first.")
        else:

            def render_nodes(nodes) -> None:
                """Render the category tree as nested expanders; leaves list their documents."""
                for node in nodes:
                    label = f"{node['label']} ({node['count']})"
                    with st.expander(label):
                        if node["children"]:
                            render_nodes(node["children"])
                        else:
                            docs = documents_in_category(base, node["id"])
                            if docs:
                                for doc_id, title in docs:
                                    st.write(f"{doc_id} — {title}")
                            else:
                                st.write("No document in this category.")

            render_nodes(tree)


if __name__ == "__main__":
    main()
