# -------------------------------------------------------------------
# Application  : personalDocAgent
# Script       : cli.py
# Version      : 0.14.0
# Date         : 2026-12-10
# Design       : TSC + Mistral Vibe
# Build        : Mistral Vibe
# -------------------------------------------------------------------
"""Command-line interface of personalDocAgent."""

import argparse
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    """Entry point of the personaldocagent CLI."""
    parser = argparse.ArgumentParser(
        prog="personaldocagent",
        description="Personal document agent: indexing, classification and querying of a personal document collection.",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Directory of the YAML configuration files (default: ./config; refused when"
        " PERSONALDOCAGENT_CONFIG is set, T8.4).",
    )
    parser.add_argument(
        "--base",
        type=Path,
        default=Path("data") / "personaldocagent.db",
        help="Path of the SQLite database (default: data/personaldocagent.db).",
    )
    subcommands = parser.add_subparsers(dest="command", required=True)
    subcommands.add_parser("init-db", help="Create the SQLite database from the schema (T1.2).")
    subcommands.add_parser("load-tree", help="Load the YAML seed of the classification tree (T1.3).")
    pipeline_parser = subcommands.add_parser(
        "pipeline", help="Run the indexing pipeline (steps 0-1; add --analyze for step 2)."
    )
    pipeline_parser.add_argument(
        "--analyze",
        action="store_true",
        help="Also run step 2 (agent-driven content analysis) on the persisted texts.",
    )
    query_parser = subcommands.add_parser("query", help="Query the collection in natural language.")
    query_parser.add_argument(
        "--ask",
        type=str,
        default=None,
        help="One-shot question; without it, an interactive REPL is started.",
    )
    reclassify_parser = subcommands.add_parser(
        "reclassify", help="Mass reclassification: move all documents of a category to another (T8.2)."
    )
    reclassify_parser.add_argument("--from", dest="from_label", required=True, help="Source category label.")
    reclassify_parser.add_argument("--to", dest="to_label", required=True, help="Target category label.")
    reclassify_parser.add_argument(
        "--deactivate-source",
        action="store_true",
        help="Also mark the source category inactive (fusion; history kept via valid_to).",
    )
    reclassify_doc_parser = subcommands.add_parser(
        "reclassify-document",
        help="Unit reclassification: move a single document to a target category (T8.5).",
    )
    reclassify_doc_parser.add_argument("--doc-id", type=int, required=True, help="Document id to reclassify.")
    reclassify_doc_parser.add_argument("--to", dest="to_label", required=True, help="Target category label.")
    subcommands.add_parser(
        "review", help="Targeted rework (E6, T8.3): re-analyze only the documents flagged by pending_review."
    )
    subcommands.add_parser(
        "reset-query",
        help="Clear the query conversation memory (history + usage sidecar) (T7.4).",
    )
    forget_parser = subcommands.add_parser(
        "forget", help="Forget a document by doc_id: purge it from the database and exclude its file (T7.6)."
    )
    forget_parser.add_argument("--doc-id", type=int, required=True, help="Document id to forget.")
    ui_parser = subcommands.add_parser("ui", help="Launch the local Streamlit UI, bound to 127.0.0.1 only (T9.1).")
    ui_parser.add_argument(
        "--server.address",
        dest="server_address",
        default="127.0.0.1",
        choices=["127.0.0.1"],
        help="Only 127.0.0.1 is accepted (local use, no network exposure).",
    )

    args = parser.parse_args(argv)

    from .config import log_config_usage, resolve_config_dir

    try:
        args.config = resolve_config_dir(args.config)
    except ValueError as exc:
        parser.error(str(exc))
    log_config_usage(args.config)

    if args.command == "init-db":
        from .db.connection import init_db

        init_db(args.base)
        print(f"Database initialized: {args.base}")
        return 0

    if args.command == "load-tree":
        from .classification import load_tree
        from .db.connection import connect

        seed = args.config / "classification.yaml"
        conn = connect(args.base)
        try:
            n = load_tree(conn, seed)
        finally:
            conn.close()
        print(f"{n} categories loaded from {seed}")
        return 0

    if args.command == "reclassify":
        from .classification import reclassify, resolve_category
        from .db.connection import connect, init_db

        init_db(args.base)
        conn = connect(args.base)
        try:
            from_id, from_label = resolve_category(conn, args.from_label)
            to_id, to_label = resolve_category(conn, args.to_label)
            report = reclassify(conn, from_id, to_id, deactivate_source=args.deactivate_source)
        finally:
            conn.close()
        print(
            f"Reclassified {report['moved']} document(s) "
            f"from '{from_label}' (id {from_id}) to '{to_label}' (id {to_id})"
        )
        if report["deactivated"]:
            print(f"Source category '{from_label}' deactivated (active=0, valid_to set)")
        return 0

    if args.command == "reclassify-document":
        from .classification import reclassify_document, resolve_category
        from .db.connection import connect, init_db

        init_db(args.base)
        conn = connect(args.base)
        try:
            to_id, to_label = resolve_category(conn, args.to_label)
            report = reclassify_document(conn, args.doc_id, to_id)
        except ValueError as exc:
            print(f"Error: {exc}")
            return 1
        finally:
            conn.close()
        if report["moved"]:
            print(f"Document {report['doc_id']} reclassified to '{to_label}' (id {to_id})")
        else:
            print(f"Document {report['doc_id']} already in '{to_label}' (id {to_id}); nothing moved")
        return 0

    if args.command == "review":
        from .pipeline import review_base

        report = review_base(args.config, args.base)
        print(
            f"Review: {report['reviewed']} re-analyzed, "
            f"{report['still_pending']} still pending, {report['failed']} failed"
        )
        return 0

    if args.command == "pipeline":
        from .perimeter import DEFAULT_REJECTION_LOG
        from .pipeline import analyze_base, run

        results = run(args.config, args.base)
        written = sum(1 for r in results if r.written)
        duplicates = sum(1 for r in results if not r.written and r.reason == "duplicate")
        print(f"Step 0 acquisition: {len(results)} document(s) acquired")
        print(f"Step 1 persistence: {written} written, {duplicates} duplicate(s)")
        print(f"Rejections logged in {DEFAULT_REJECTION_LOG}")
        if args.analyze:
            records = analyze_base(args.config, args.base, with_issuers=True, persist=True)
            print(f"Step 2 analysis: {len(records)} analyzed")
            from .config import load_config
            from .db.connection import connect
            from .pipeline import quality_report

            conn = connect(args.base)
            try:
                known = conn.execute(
                    "SELECT COUNT(*) FROM document WHERE issuer_id IS NOT NULL"
                ).fetchone()[0]
                pending = conn.execute(
                    "SELECT COUNT(*) FROM document WHERE issuer_id IS NULL"
                ).fetchone()[0]
                report = quality_report(conn, load_config(args.config).policy)
            finally:
                conn.close()
            print(f"Issuers: {known} known, {pending} pending")
            print(
                f"Quality: {report['documents']} document(s), "
                f"{report['pending_issuers']} pending issuer(s), "
                f"{report['low_confidence']} low-confidence"
            )
        return 0

    if args.command == "reset-query":
        from .interrogation.agent import DEFAULT_HISTORY_PATH, DEFAULT_USAGE_PATH

        removed = []
        for path in (DEFAULT_HISTORY_PATH, DEFAULT_USAGE_PATH):
            if path.is_file():
                path.unlink()
                removed.append(str(path))
        if removed:
            print(f"Removed: {', '.join(removed)}")
        else:
            print("Nothing to remove: no query memory files found.")
        return 0

    if args.command == "forget":
        from .db.connection import connect
        from .interrogation.tools import forget_document

        conn = connect(args.base)
        try:
            report = forget_document(conn, args.doc_id, args.config)
        except ValueError as exc:
            print(f"Error: {exc}")
            return 1
        finally:
            conn.close()
        print(
            f"Forgot document {report['doc_id']} ({report['title']}); "
            f"source file excluded from future indexing: {report['source_file']}"
        )
        return 0

    if args.command == "query":
        from .config import load_config
        from .db.connection import connect
        from .interrogation.agent import DEFAULT_HISTORY_PATH, ask, load_history, save_history

        agents = load_config(args.config).agents
        conn = connect(args.base)
        history = load_history(DEFAULT_HISTORY_PATH)
        try:
            if args.ask is not None:
                print(ask(args.ask, history=history, conn=conn, agents=agents, config_dir=args.config))
            else:
                print("Interactive query mode (type 'exit' or 'quit', or Ctrl-D, to leave).")
                while True:
                    try:
                        question = input("Question> ").strip()
                    except (EOFError, KeyboardInterrupt):
                        print()
                        break
                    if not question:
                        continue
                    if question.lower() in ("exit", "quit"):
                        break
                    try:
                        print(ask(question, history=history, conn=conn, agents=agents, config_dir=args.config))
                    except Exception as exc:
                        print(f"Error: {exc}")
        finally:
            save_history(DEFAULT_HISTORY_PATH, history)
            conn.close()
        return 0

    if args.command == "ui":
        from .ui import launch_ui

        return launch_ui()

    raise NotImplementedError(f"Command '{args.command}' is not implemented.")
