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

import yaml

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


def connect_ro(base: Path) -> sqlite3.Connection:
    """Read-only SQLite connection (mode=ro URI), opened and closed by the caller."""
    base = Path(base)
    return sqlite3.connect(f"file:{base}?mode=ro", uri=True)


def run_in_thread(state_key: str, fn) -> None:
    """Run fn() in a background thread; result/error land in JOB_STATE[state_key] (imported module: survives Streamlit reruns).

    Plain dict, not st.session_state: the worker thread must never touch Streamlit APIs
    (st is imported inside main(), and session state is main-thread only)."""
    JOB_STATE[state_key] = {"status": "running", "result": None, "error": None, "start": time.time()}

    def target():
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

    from personaldocagent.classification import load_tree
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

    tab_admin, tab_ops, tab_query = st.tabs(["Base & config", "Operations", "Interrogation"])

    with tab_admin:
        st.subheader("Base")
        if st.button("init-db", width=250):
            init_db(base)
            st.success(f"Base initialisée : {base}")
        if st.button("load-tree", width=250):
            conn = connect(base)
            try:
                n = load_tree(conn, config_dir / "classification.yaml")
            finally:
                conn.close()
            st.success(f"{n} catégories chargées")
        st.subheader("Configuration")
        files = editable_config_files(config_dir)
        if not files:
            st.info("Aucun fichier de configuration éditable trouvé.")
        selected = st.selectbox("Fichier", files) if files else None
        if selected:
            content = (config_dir / selected).read_text(encoding="utf-8")
            edited = st.text_area(selected, value=content, height=400)
            if st.button("Enregistrer", width=250):
                try:
                    save_config_file(config_dir, selected, edited)
                except (ValueError, OSError) as exc:
                    st.error(f"Enregistrement refusé : {exc}")
                else:
                    st.success(f"{selected} enregistré et journalisé.")
                    if selected == "classification.yaml":
                        conn = connect(base)
                        try:
                            n = load_tree(conn, config_dir / "classification.yaml")
                        finally:
                            conn.close()
                        st.info(f"Arbre rechargé : {n} catégories.")

    with tab_ops:
        st.subheader("Pipeline")
        do_analyze = st.checkbox("Inclure l'analyse (--analyze)")
        key = "pipeline"
        if st.button("Lancer pipeline", width=250) and JOB_STATE.get(key, {}).get("status") != "running":

            def job():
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
            cols[0].metric("Acquis", result["acquis"])
            cols[1].metric("Écrits", result["written"])
            cols[2].metric("Doublons", result["duplicates"])
            if do_analyze:
                cols[3].metric("Analysés", result.get("analyzed", 0))
                q = result.get("quality", {})
                st.write(f"Issuers en attente : {q.get('pending_issuers', 0)} — confiance < seuil : {q.get('low_confidence', 0)}")

        st.subheader("Review (reprise ciblée)")
        key = "review"
        if st.button("Lancer review", width=250) and JOB_STATE.get(key, {}).get("status") != "running":
            run_in_thread(key, lambda: review_base(config_dir, base))
        result, error = _wait_thread(st, key, "Review")
        if error is not None:
            st.error(error)
        elif result is not None:
            st.write(f"Retraités : {result['reviewed']} — encore en attente : {result['still_pending']} — échoués : {result['failed']}")

        st.subheader("Reclassify")
        from_label = st.text_input("Depuis (label)")
        to_label = st.text_input("Vers (label)")
        deactivate = st.checkbox("Désactiver la source")
        if st.button("Reclasser", width=250):
            from personaldocagent.classification import reclassify, resolve_category

            conn = connect(base)
            try:
                from_id, from_l = resolve_category(conn, from_label)
                to_id, to_l = resolve_category(conn, to_label)
                report = reclassify(conn, from_id, to_id, deactivate_source=deactivate)
            except ValueError as exc:
                st.error(str(exc))
            else:
                st.success(f"{report['moved']} document(s) de '{from_l}' vers '{to_l}'")
            finally:
                conn.close()

        st.subheader("Forget / reset-query")
        doc_id = st.number_input("doc_id à oublier", min_value=1, step=1)
        if st.button("Forget", width=250):
            conn = connect(base)
            try:
                report = forget_document(conn, int(doc_id), config_dir)
            except ValueError as exc:
                st.error(str(exc))
            else:
                st.success(f"Document {report['doc_id']} oublié ; source exclue : {report['source_file']}")
            finally:
                conn.close()
        if st.button("reset-query", width=250):
            for p in (query_agent.DEFAULT_HISTORY_PATH, query_agent.DEFAULT_USAGE_PATH):
                if p.is_file():
                    p.unlink()
            st.session_state.pop("chat_history", None)
            st.success("Mémoire de conversation vidée.")

    with tab_query:
        st.subheader("Chat")
        if "chat_history" not in st.session_state:
            st.session_state["chat_history"] = query_agent.load_history(query_agent.DEFAULT_HISTORY_PATH)
        history = st.session_state["chat_history"]
        for m in history:
            if m.get("role") in ("user", "assistant"):
                with st.chat_message(m["role"]):
                    st.markdown(m.get("content") or "")
        if not history:
            st.container(border=True).markdown("*Posez vos questions à l'agent.*")
        question = st.chat_input("Votre question")
        if question:
            agents = load_config(config_dir).agents
            conn = connect(base)
            try:
                answer = query_agent.ask(
                    question, history=history, conn=conn, agents=agents, config_dir=config_dir
                )
            except Exception as exc:  # noqa: BLE001 - surfaced via st.error
                st.error(str(exc))
            else:
                with st.chat_message("user"):
                    st.markdown(question)
                with st.chat_message("assistant"):
                    st.markdown(answer)
                query_agent.save_history(query_agent.DEFAULT_HISTORY_PATH, history)
            finally:
                conn.close()

        st.subheader("Requêtes SQL prédéfinies")
        try:
            queries = load_predefined_queries(config_dir)
        except ValueError as exc:
            st.error(str(exc))
        else:
            choice = st.selectbox("Requête", [q["name"] for q in queries])
            selected = next(q for q in queries if q["name"] == choice)
            conn = connect_ro(base)
            try:
                rows = conn.execute(selected["sql"]).fetchall()
                col_names = [d[0] for d in conn.execute(selected["sql"]).description]
            finally:
                conn.close()
            import pandas as pd

            df = pd.DataFrame(rows, columns=selected["columns"] if len(selected["columns"]) == len(col_names) else col_names)
            st.dataframe(df, width="stretch")


if __name__ == "__main__":
    main()
