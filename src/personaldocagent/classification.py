# -------------------------------------------------------------------
# Application  : personalDocAgent
# Script       : classification.py
# Version      : 0.2.0
# Date         : 2026-12-08
# Design       : TSC + Mistral Vibe
# Build        : Mistral Vibe
# -------------------------------------------------------------------
"""Classification tree: YAML seed loading, flat export, mass reclassification (T8.2)."""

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
        "SELECT doc_id, is_primary, classification_date FROM document_category"
        " WHERE category_id = ? AND valid_to IS NULL",
        (from_id,),
    ).fetchall()
    for row in rows:
        already = conn.execute(
            "SELECT 1 FROM document_category WHERE doc_id = ? AND category_id = ? AND valid_to IS NULL",
            (row["doc_id"], to_id),
        ).fetchone()
        if already:
            continue
        conn.execute(
            "UPDATE document_category SET valid_to = ? WHERE doc_id = ? AND category_id = ? AND classification_date = ?",
            (now, row["doc_id"], from_id, row["classification_date"]),
        )
        conn.execute(
            "INSERT INTO document_category (doc_id, category_id, is_primary, classification_date, valid_to)"
            " VALUES (?, ?, ?, ?, NULL)",
            (row["doc_id"], to_id, row["is_primary"], now),
        )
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
