# -------------------------------------------------------------------
# Application  : personalDocAgent
# Script       : interrogation/tools.py
# Version      : 0.3.0
# Date         : 2026-12-10
# Design       : TSC + Mistral Vibe
# Build        : Mistral Vibe
# -------------------------------------------------------------------
"""Tools exposed to the query agent: four read-only tools (never any file path) and two
side-effect tools: forget_document (T7.6: purge from the database + exclude the source file
from future indexing, never touching the physical file) and reclassify_document (T8.5: move
one document to a target category, history kept)."""

import re
import sqlite3
from pathlib import Path

import yaml

from ..classification import reclassify_document as _reclassify_document
from ..classification import resolve_category
from ..config import PerimeterConfig, log_config_usage
from ..journal import append_log, log_command
from ..contracts import SearchFilters

MAX_TEXT_CHARS = 4000
FTS_LIMIT = 20
DEFAULT_FORGET_LOG = Path("data") / "forget.log"

_SNAKE_KEY = re.compile(r"^[a-z][a-z0-9_]*$")


def _build_where(filters: dict) -> tuple[str, list]:
    """Build a parameterized WHERE clause from a filters dict (issuer, category, dates, type, status, keyword)."""
    clauses, params = [], []
    if filters.get("issuer_id") is not None:
        clauses.append("d.issuer_id = ?")
        params.append(filters["issuer_id"])
    if filters.get("category_id") is not None:
        clauses.append(
            "EXISTS (SELECT 1 FROM document_category dc"
            " WHERE dc.doc_id = d.doc_id AND dc.category_id = ? AND dc.valid_to IS NULL)"
        )
        params.append(filters["category_id"])
    if filters.get("date_from"):
        clauses.append("d.dc_date >= ?")
        params.append(filters["date_from"])
    if filters.get("date_to"):
        clauses.append("d.dc_date <= ?")
        params.append(filters["date_to"])
    if filters.get("dc_type"):
        clauses.append("d.dc_type = ?")
        params.append(filters["dc_type"])
    if filters.get("status"):
        clauses.append("d.status = ?")
        params.append(filters["status"])
    if filters.get("keyword"):
        clauses.append(
            "EXISTS (SELECT 1 FROM document_subject ds WHERE ds.doc_id = d.doc_id AND ds.value = ?)"
        )
        params.append(filters["keyword"])
    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    return where, params


def search_documents(conn: sqlite3.Connection, filters: SearchFilters | dict | None = None) -> list[dict]:
    """Search on metadata (category, issuer, dates, type, status, keywords).

    Accepts a SearchFilters dataclass or a plain dict (as sent by the agent's tool calls);
    no filters means all documents.
    """
    if filters is None:
        raw = {}
    elif isinstance(filters, dict):
        raw = filters
    else:
        raw = vars(filters)
    active = {k: v for k, v in raw.items() if v is not None}
    where, params = _build_where(active)
    rows = conn.execute(
        f"""
        SELECT d.doc_id, d.dc_title, d.dc_date, d.dc_type, d.status, i.label AS issuer
        FROM document d LEFT JOIN issuer i ON i.issuer_id = d.issuer_id
        {where}
        ORDER BY d.doc_id
        """,
        params,
    ).fetchall()
    return [dict(row) for row in rows]


def search_fulltext(conn: sqlite3.Connection, expression: str) -> list[dict]:
    """FTS5 search in the extracted texts (conversion table); returns doc_id, title and an excerpt."""
    try:
        rows = conn.execute(
            """
            SELECT c.doc_id, d.dc_title, snippet(conversion_fts, 0, '[', ']', '…', 12) AS excerpt
            FROM conversion_fts f
            JOIN conversion c ON c.rowid = f.rowid
            JOIN document d ON d.doc_id = c.doc_id
            WHERE conversion_fts MATCH ?
            ORDER BY rank
            LIMIT ?
            """,
            (expression, FTS_LIMIT),
        ).fetchall()
    except sqlite3.OperationalError as exc:
        raise ValueError(f"invalid fulltext expression: {exc}") from exc
    return [dict(row) for row in rows]


def read_document(conn: sqlite3.Connection, doc_id: int, max_chars: int = MAX_TEXT_CHARS) -> dict:
    """Extracted text and description of a document, with truncation of very long texts."""
    doc = conn.execute(
        "SELECT doc_id, dc_title, dc_date, dc_type, status, issuer_id FROM document WHERE doc_id = ?",
        (doc_id,),
    ).fetchone()
    if doc is None:
        raise ValueError(f"unknown doc_id: {doc_id}")
    conv = conn.execute(
        "SELECT extracted_text FROM conversion WHERE doc_id = ? ORDER BY conversion_date DESC LIMIT 1",
        (doc_id,),
    ).fetchone()
    text = conv["extracted_text"] if conv else ""
    truncated = len(text) > max_chars
    if truncated:
        text = text[:max_chars] + " […]"
    descriptions = [
        row[0]
        for row in conn.execute(
            "SELECT value FROM document_description WHERE doc_id = ?", (doc_id,)
        ).fetchall()
    ]
    return {
        "doc_id": doc["doc_id"],
        "title": doc["dc_title"],
        "dc_date": doc["dc_date"],
        "dc_type": doc["dc_type"],
        "status": doc["status"],
        "issuer_id": doc["issuer_id"],
        "descriptions": descriptions,
        "text": text,
        "truncated": truncated,
    }


def aggregate(conn: sqlite3.Connection, restricted_query: dict) -> dict:
    """Sums and counts on whitelisted fields only (amounts via json_extract on the attributes column)."""
    op = restricted_query.get("op")
    filters = restricted_query.get("filters") or {}
    where, params = _build_where(filters)
    if op == "count":
        value = conn.execute(f"SELECT COUNT(*) FROM document d {where}", params).fetchone()[0]
    elif op == "sum":
        key = restricted_query.get("attribute")
        if not key or not _SNAKE_KEY.match(key):
            raise ValueError(f"attribute not whitelisted: {key!r}")
        value = conn.execute(
            f"SELECT COALESCE(SUM(json_extract(d.attributes, ?)), 0) FROM document d {where}",
            [f"$.{key}", *params],
        ).fetchone()[0]
    else:
        raise ValueError(f"unsupported aggregate op: {op!r}")
    return {"op": op, "value": value, "filters": filters}


def _add_exclusion(config_dir: Path, source_file: str) -> bool:
    """Add source_file as an exact entry of exclusions: in perimeter_access.yaml (T7.6).

    Controlled write: load, modify, safe_dump, then reload + validate as a PerimeterConfig.
    Returns True when added, False when already present (idempotent, no duplicate)."""
    path = Path(config_dir) / "perimeter_access.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    exclusions = data.setdefault("exclusions", [])
    if source_file in exclusions:
        return False
    exclusions.append(source_file)
    path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
    reloaded = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    PerimeterConfig(**reloaded)
    return True


def reclassify_document(conn: sqlite3.Connection, doc_id: int, to_label: str) -> dict:
    """Reclassify a single document by doc_id into a target category label (T8.5, side-effect tool).

    The label is resolved among active categories (resolve_category: unknown/ambiguous -> ValueError);
    the move itself (history kept, idempotent) is the core reclassify_document of classification.py,
    journalisé via log_command. Unknown doc_id or inactive target -> ValueError.
    """
    to_id, resolved = resolve_category(conn, to_label)
    report = _reclassify_document(conn, doc_id, to_id)
    report["to_label"] = resolved
    return report


def _log_forget(doc_id: int, title: str, source_file: str, question: str, journal: Path = DEFAULT_FORGET_LOG) -> None:
    """Append one audit line to the forget journal (pattern of data/query.log)."""
    append_log(journal, f"doc_id={doc_id} | title={title} | source_file={source_file} | question={question}")


def forget_document(conn: sqlite3.Connection, doc_id: int, config_dir: Path, question: str = "-") -> dict:
    """Forget a document by doc_id (T7.6): exclude its source file, then purge it from the
    database (cascade; FTS5 updated by the AFTER DELETE triggers). The physical file is never
    touched. Exclusion is written BEFORE the deletion (no resurrection window). Idempotent:
    an already-present exclusion is not duplicated; an unknown doc_id raises ValueError."""
    row = conn.execute(
        "SELECT doc_id, dc_title, source_file FROM document WHERE doc_id = ?", (doc_id,)
    ).fetchone()
    if row is None:
        log_command(f"forget failed | doc_id={doc_id} | unknown doc_id")
        raise ValueError(f"unknown doc_id: {doc_id}")
    log_command(f"forget start | doc_id={doc_id}")
    source_file = row["source_file"]
    excluded = _add_exclusion(config_dir, source_file)
    if excluded:
        log_config_usage(Path(config_dir))
    conn.execute("DELETE FROM document WHERE doc_id = ?", (doc_id,))
    conn.commit()
    _log_forget(doc_id, row["dc_title"], source_file, question)
    log_command(f"forget done | doc_id={doc_id} | excluded={excluded}")
    return {
        "doc_id": doc_id,
        "title": row["dc_title"],
        "source_file": source_file,
        "excluded": excluded,
    }
