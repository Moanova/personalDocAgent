# -------------------------------------------------------------------
# Application  : personalDocAgent
# Script       : classification.py
# Version      : 0.2.0
# Date         : 2026-12-08
# Design       : TSC + Mistral Vibe
# Build        : Mistral Vibe
# -------------------------------------------------------------------
"""Classification tree: YAML seed loading, flat export, mass (T8.2) and unit (T8.5) reclassification."""

import difflib
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import yaml

from .journal import log_command


def load_tree(conn: sqlite3.Connection, seed: Path) -> int:
    """Load the YAML seed into the category table (idempotent). Return the number of active categories."""
    with Path(seed).open("r", encoding="utf-8") as f:
        roots = yaml.safe_load(f)
    if not isinstance(roots, list):
        raise ValueError(f"Invalid seed (list of nodes expected): {seed}")
    total = 0
    for node in roots:
        total += _load_node(conn, node, parent_id=None, depth=1)
    conn.commit()
    return total


def _load_node(conn: sqlite3.Connection, node: dict, parent_id: int | None, depth: int) -> int:
    """Recursively load one seed node and its children; return the number of active categories touched."""
    category_id = _find_or_create(conn, parent_id, node["label"], depth)
    total = 1
    for child in node.get("children") or []:
        total += _load_node(conn, child, category_id, depth + 1)
    return total


def _find_or_create(conn: sqlite3.Connection, parent_id: int | None, label: str, depth: int) -> int:
    """Find a category by (parent_id, label) and reactivate it, or insert it; return its category_id."""
    if parent_id is None:
        row = conn.execute(
            "SELECT category_id FROM category WHERE parent_id IS NULL AND label = ?",
            (label,),
        ).fetchone()
    else:
        row = conn.execute(
            "SELECT category_id FROM category WHERE parent_id = ? AND label = ?",
            (parent_id, label),
        ).fetchone()
    now = datetime.now(timezone.utc).isoformat()
    if row is not None:
        conn.execute(
            "UPDATE category SET depth = ?, active = 1, valid_to = NULL,"
            " valid_from = COALESCE(valid_from, ?) WHERE category_id = ?",
            (depth, now, row[0]),
        )
        return row[0]
    cur = conn.execute(
        "INSERT INTO category (parent_id, label, depth, active, valid_from, valid_to) VALUES (?, ?, ?, 1, ?, NULL)",
        (parent_id, label, depth, now),
    )
    return cur.lastrowid


def export_flat(conn: sqlite3.Connection) -> str:
    """Flat export of active categories (id: label, indented by depth) for the analysis agent context."""
    lines = []
    for row in conn.execute(
        "SELECT category_id, label, depth FROM category WHERE active = 1 ORDER BY category_id"
    ):
        lines.append(f"{'  ' * (row['depth'] - 1)}{row['category_id']}: {row['label']}")
    return "\n".join(lines)


def _normalize_label(label: str) -> str:
    """Normalize a category label for matching: lowercase, collapsed whitespace."""
    return re.sub(r"\s+", " ", label.strip().lower())


def resolve_category(conn: sqlite3.Connection, label: str) -> tuple[int, str]:
    """Resolve a user-supplied category label to (category_id, label) among active categories.

    Matching is exact after normalization (case/whitespace); unknown or ambiguous labels are rejected.
    """
    needle = _normalize_label(label)
    if not needle:
        raise ValueError("Empty category label")
    matches = [
        (row["category_id"], row["label"])
        for row in conn.execute(
            "SELECT category_id, label FROM category WHERE active = 1"
        ).fetchall()
        if _normalize_label(row["label"]) == needle
    ]
    if not matches:
        active = [
            row["label"]
            for row in conn.execute("SELECT label FROM category WHERE active = 1").fetchall()
        ]
        by_norm = {_normalize_label(l): l for l in active}
        close = difflib.get_close_matches(needle, list(by_norm), n=3, cutoff=0.6)
        if close:
            hint = f"; did you mean: {', '.join(by_norm[c] for c in close)}?"
        else:
            hint = f" ({len(active)} active categories)"
        raise ValueError(f"Unknown category label: {label!r}{hint}")
    if len(matches) > 1:
        raise ValueError(f"Ambiguous category label: {label!r} matches {len(matches)} categories")
    return matches[0]


def _close_current_row(conn: sqlite3.Connection, doc_id: int, category_id: int, classification_date: str, now: str) -> None:
    """Close one current classification row (valid_to=now), keeping the history."""
    conn.execute(
        "UPDATE document_category SET valid_to = ? WHERE doc_id = ? AND category_id = ? AND classification_date = ?",
        (now, doc_id, category_id, classification_date),
    )


def _demote_current_primaries(conn: sqlite3.Connection, doc_id: int) -> None:
    """T8.6: demote every current primary classification of the document (is_primary=0, valid_to
    IS NULL), so that at most one current row stays primary. Historical rows are untouched."""
    conn.execute(
        "UPDATE document_category SET is_primary = 0 WHERE doc_id = ? AND is_primary = 1 AND valid_to IS NULL",
        (doc_id,),
    )


def _insert_current_row(conn: sqlite3.Connection, doc_id: int, category_id: int, is_primary: int, now: str) -> None:
    """Insert a new current classification row (valid_to NULL, classification_date=now).
    A primary insert first demotes the other current primaries of the document (T8.6 unicity)."""
    if is_primary:
        _demote_current_primaries(conn, doc_id)
    conn.execute(
        "INSERT INTO document_category (doc_id, category_id, is_primary, classification_date, valid_to)"
        " VALUES (?, ?, ?, ?, NULL)",
        (doc_id, category_id, is_primary, now),
    )


def _move_document(conn: sqlite3.Connection, doc_id: int, from_id: int, to_id: int, now: str) -> bool:
    """Move the current row of doc_id in from_id to to_id (history kept via valid_to, is_primary
    propagated). Returns False when there is no current row in from_id or the document is already
    current in to_id (idempotence)."""
    row = conn.execute(
        "SELECT is_primary, classification_date FROM document_category"
        " WHERE doc_id = ? AND category_id = ? AND valid_to IS NULL",
        (doc_id, from_id),
    ).fetchone()
    if row is None:
        return False
    already = conn.execute(
        "SELECT 1 FROM document_category WHERE doc_id = ? AND category_id = ? AND valid_to IS NULL",
        (doc_id, to_id),
    ).fetchone()
    if already:
        return False
    _close_current_row(conn, doc_id, from_id, row["classification_date"], now)
    _insert_current_row(conn, doc_id, to_id, row["is_primary"], now)
    return True


def reclassify(
    conn: sqlite3.Connection,
    from_id: int,
    to_id: int,
    deactivate_source: bool = False,
    now: str | None = None,
) -> dict:
    """Mass reclassification (T8.2): move every current document_category row of from_id to to_id.

    The old row is closed (valid_to=now) and a new current row is inserted (valid_to NULL), keeping the
    history; is_primary is propagated as-is. Idempotent: documents already classified in to_id are skipped.
    With deactivate_source=True, the source category is marked inactive (active=0, valid_to=now).
    """
    now = now or datetime.now(timezone.utc).isoformat()
    if from_id == to_id:
        raise ValueError("Source and target categories are the same")
    source = conn.execute(
        "SELECT label FROM category WHERE category_id = ?", (from_id,)
    ).fetchone()
    if source is None:
        raise ValueError(f"Unknown source category id: {from_id}")
    target = conn.execute(
        "SELECT label, active FROM category WHERE category_id = ?", (to_id,)
    ).fetchone()
    if target is None:
        raise ValueError(f"Unknown target category id: {to_id}")
    if not target["active"]:
        raise ValueError(f"Target category {target['label']!r} is inactive")
    moved = 0
    rows = conn.execute(
        "SELECT doc_id FROM document_category WHERE category_id = ? AND valid_to IS NULL",
        (from_id,),
    ).fetchall()
    for row in rows:
        if _move_document(conn, row["doc_id"], from_id, to_id, now):
            moved += 1
    deactivated = False
    if deactivate_source:
        conn.execute(
            "UPDATE category SET active = 0, valid_to = ? WHERE category_id = ?",
            (now, from_id),
        )
        deactivated = True
    conn.commit()
    log_command(f"reclassify done | from={from_id} to={to_id} moved={moved} deactivated={deactivated}")
    return {"from": from_id, "to": to_id, "moved": moved, "deactivated": deactivated}


def reclassify_document(
    conn: sqlite3.Connection,
    doc_id: int,
    to_id: int,
    now: str | None = None,
) -> dict:
    """Unit reclassification (T8.5): move a single document (doc_id) to a target category.

    All current classification rows of the document (valid_to IS NULL) are closed (valid_to=now) and one
    new current row is inserted in the target category, keeping the history. is_primary of the new row is
    inherited from the previous primary row (a first classification is primary). Idempotent: already current
    in the target -> moved=0 and no write. Generic: no filter on document.status, and a document without any
    current classification is simply classified. Unknown doc_id or target, or inactive target -> ValueError.
    """
    now = now or datetime.now(timezone.utc).isoformat()
    if conn.execute("SELECT 1 FROM document WHERE doc_id = ?", (doc_id,)).fetchone() is None:
        raise ValueError(f"unknown doc_id: {doc_id}")
    target = conn.execute(
        "SELECT label, active FROM category WHERE category_id = ?", (to_id,)
    ).fetchone()
    if target is None:
        raise ValueError(f"Unknown target category id: {to_id}")
    if not target["active"]:
        raise ValueError(f"Target category {target['label']!r} is inactive")
    current = conn.execute(
        "SELECT category_id, is_primary, classification_date FROM document_category"
        " WHERE doc_id = ? AND valid_to IS NULL",
        (doc_id,),
    ).fetchall()
    if any(r["category_id"] == to_id for r in current):
        log_command(f"reclassify_document noop | doc_id={doc_id} to={to_id}")
        return {"doc_id": doc_id, "to": to_id, "moved": 0, "from": [to_id]}
    primary = next((r for r in current if r["is_primary"]), None)
    new_primary = primary["is_primary"] if primary is not None else 1
    from_ids = [r["category_id"] for r in current]
    for r in current:
        _close_current_row(conn, doc_id, r["category_id"], r["classification_date"], now)
    _insert_current_row(conn, doc_id, to_id, new_primary, now)
    conn.commit()
    log_command(f"reclassify_document done | doc_id={doc_id} from={from_ids} to={to_id} moved=1")
    return {"doc_id": doc_id, "to": to_id, "moved": 1, "from": from_ids}
