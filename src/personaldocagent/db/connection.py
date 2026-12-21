# -------------------------------------------------------------------
# Application  : personalDocAgent
# Script       : db/connection.py
# Version      : 0.3.0
# Date         : 2026-12-08
# Design       : TSC + Mistral Vibe
# Build        : Mistral Vibe
# -------------------------------------------------------------------
"""SQLite connection and database initialization."""

import sqlite3
from pathlib import Path

SCHEMA = Path(__file__).with_name("schema.sql")


def connect(db_path: Path) -> sqlite3.Connection:
    """Open a connection to the SQLite database with foreign keys enabled."""
    conn = sqlite3.connect(Path(db_path))
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    return conn


def connect_ro(db_path: Path) -> sqlite3.Connection:
    """Open a read-only connection to the SQLite database (mode=ro URI), closed by the caller."""
    return sqlite3.connect(f"file:{Path(db_path)}?mode=ro", uri=True)


def _migrate_category_validity(conn: sqlite3.Connection) -> None:
    """Add valid_from/valid_to to category on older databases (idempotent)."""
    columns = {row[1] for row in conn.execute("PRAGMA table_info(category)").fetchall()}
    if "valid_from" not in columns:
        conn.execute("ALTER TABLE category ADD COLUMN valid_from TEXT")
    if "valid_to" not in columns:
        conn.execute("ALTER TABLE category ADD COLUMN valid_to TEXT")


def _migrate_document_category(conn: sqlite3.Connection) -> None:
    """Recreate document_category with the widened PK (doc_id, category_id, classification_date) + valid_to.

    SQLite cannot alter a primary key: the table is recreated and the rows copied (valid_to NULL = current).
    """
    info = conn.execute("PRAGMA table_info(document_category)").fetchall()
    columns = {row[1] for row in info}
    pk = [row[1] for row in sorted(info, key=lambda r: r[5]) if row[5] > 0]
    if "valid_to" in columns and pk == ["doc_id", "category_id", "classification_date"]:
        return
    conn.execute(
        """
        CREATE TABLE document_category_new (
            doc_id INTEGER NOT NULL REFERENCES document(doc_id) ON DELETE CASCADE,
            category_id INTEGER NOT NULL REFERENCES category(category_id),
            is_primary INTEGER NOT NULL DEFAULT 0 CHECK (is_primary IN (0, 1)),
            classification_date TEXT NOT NULL,
            valid_to TEXT,
            PRIMARY KEY (doc_id, category_id, classification_date)
        )
        """
    )
    conn.execute(
        """
        INSERT INTO document_category_new (doc_id, category_id, is_primary, classification_date, valid_to)
        SELECT doc_id, category_id, is_primary, classification_date, NULL FROM document_category
        """
    )
    conn.execute("DROP TABLE document_category")
    conn.execute("ALTER TABLE document_category_new RENAME TO document_category")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_document_category_category ON document_category(category_id)")


def init_db(db_path: Path) -> None:
    """Create the database from db/schema.sql (idempotent) and migrate older schemas (added columns, PK)."""
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = connect(db_path)
    try:
        conn.executescript(SCHEMA.read_text(encoding="utf-8"))
        columns = {row[1] for row in conn.execute("PRAGMA table_info(document)").fetchall()}
        if "confidence" not in columns:
            conn.execute("ALTER TABLE document ADD COLUMN confidence REAL")
        _migrate_category_validity(conn)
        _migrate_document_category(conn)
        conn.commit()
    finally:
        conn.close()
