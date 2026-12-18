# -------------------------------------------------------------------
# Application  : personalDocAgent
# Script       : pipeline.py
# Version      : 0.9.0
# Date         : 2026-12-08
# Design       : TSC + Mistral Vibe
# Build        : Mistral Vibe
# -------------------------------------------------------------------
"""Deterministic orchestration of the pipeline (steps 0-2: acquisition, persistence, analysis)."""

import json
import sqlite3
import sys
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

from .acquisition import ocr
from .acquisition.direct_read import read_direct
from .analysis import analyze
from .classification import export_flat, load_tree
from .config import AnalysisPolicy, Config, load_config
from .contracts import AcquisitionResult, AnalysisRecord, WriteResult
from .db.connection import connect, init_db
from .issuers import match_issuer, resolve_issuer
from .journal import log_command
from .perimeter import DEFAULT_REJECTION_LOG, iter_allowed_files, log_rejection
from .routing import run_step0_checks

DEFAULT_CHUNK_CHARS = 8000

_MIME_BY_EXT = {
    ".pdf": "application/pdf",
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".html": "text/html",
    ".htm": "text/html",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".odt": "application/vnd.oasis.opendocument.text",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
    ".webp": "image/webp",
}


def persist(conn: sqlite3.Connection, result: AcquisitionResult, dc_rights: str | None = None) -> WriteResult:
    """Step 1: persist the formal record of an acquired document (idempotent on source_file)."""
    source_file = result.source_file
    existing = conn.execute(
        "SELECT doc_id FROM document WHERE source_file = ?", (source_file,)
    ).fetchone()
    if existing:
        return WriteResult(doc_id=existing[0], written=False, reason="duplicate")
    suffix = Path(source_file).suffix.lower()
    try:
        cursor = conn.execute(
            "INSERT INTO document (source_file, date_added, status, dc_format, dc_rights) VALUES (?, ?, 'active', ?, ?)",
            (
                source_file,
                datetime.now(timezone.utc).isoformat(),
                _MIME_BY_EXT.get(suffix, "application/octet-stream"),
                dc_rights,
            ),
        )
        doc_id = cursor.lastrowid
        ocr.save_conversion(conn, doc_id, replace(result, model=result.model or result.route))
        return WriteResult(doc_id=doc_id, written=True)
    except sqlite3.IntegrityError:
        conn.rollback()
        row = conn.execute(
            "SELECT doc_id FROM document WHERE source_file = ?", (source_file,)
        ).fetchone()
        return WriteResult(doc_id=row[0] if row else -1, written=False, reason="duplicate")


def chunk_text(text: str, max_chars: int = DEFAULT_CHUNK_CHARS) -> list[str]:
    """Split a long text into segments of at most max_chars, preferring paragraph boundaries."""
    if not text:
        return []
    if len(text) <= max_chars:
        return [text]
    chunks = []
    current = ""
    for paragraph in text.split("\n\n"):
        if len(paragraph) > max_chars:
            if current:
                chunks.append(current)
                current = ""
            for start in range(0, len(paragraph), max_chars):
                chunks.append(paragraph[start : start + max_chars])
        elif current and len(current) + 2 + len(paragraph) > max_chars:
            chunks.append(current)
            current = paragraph
        else:
            current = f"{current}\n\n{paragraph}" if current else paragraph
    if current:
        chunks.append(current)
    return chunks


def acquire(
    config: Config,
    root: Path,
    conn: sqlite3.Connection,
    journal: Path = DEFAULT_REJECTION_LOG,
    ocr_convert: Callable[[Path], AcquisitionResult] | None = None,
) -> list[AcquisitionResult]:
    """Step 0 acquisition over an allowed root: checks, route dispatch, rejections journalled."""
    if ocr_convert is None:
        ocr_convert = lambda path: ocr.convert(path, config.agents)
    results = []
    for path in iter_allowed_files(root, config.perimeter):
        step0 = run_step0_checks(path, config, conn, journal)
        if not step0.accepted:
            continue
        try:
            if step0.route == "direct_read":
                results.append(read_direct(path))
            elif step0.route == "ocr":
                results.append(ocr_convert(path))
            else:
                log_rejection(path, f"unknown_route:{step0.route}", journal)
        except ValueError:
            log_rejection(path, "conversion_failed", journal)
    return results


def run_step0(config_dir: Path, base: Path) -> list[AcquisitionResult]:
    """Run step 0 acquisition over every allowed root of the configuration."""
    config = load_config(Path(config_dir))
    init_db(base)
    conn = connect(base)
    try:
        results = []
        for root in config.perimeter.allowed_roots:
            results.extend(acquire(config, Path(root), conn))
    finally:
        conn.close()
    return results


def write_record(conn: sqlite3.Connection, doc_id: int, record: AnalysisRecord) -> WriteResult:
    """Step 4: write the full record of an analyzed document (idempotent child rows)."""
    row = conn.execute(
        "SELECT source_file, dc_title FROM document WHERE doc_id = ?", (doc_id,)
    ).fetchone()
    if row is None:
        return WriteResult(doc_id=doc_id, written=False, reason="missing_document")
    title = row["dc_title"] or Path(row["source_file"]).stem
    conn.execute(
        "UPDATE document SET dc_title = ?, dc_date = ?, dc_type = ?, dc_identifier = ?, dc_language = ?,"
        " attributes = ?, confidence = ? WHERE doc_id = ?",
        (
            title,
            record.dc_date,
            record.dc_type,
            record.dc_identifier,
            record.dc_language,
            json.dumps(record.attributes, ensure_ascii=False),
            record.confidence,
            doc_id,
        ),
    )
    for role, value in record.agents:
        conn.execute(
            "INSERT OR IGNORE INTO document_agent (doc_id, role, value) VALUES (?, ?, ?)",
            (doc_id, role, value),
        )
    for keyword in record.keywords:
        conn.execute(
            "INSERT OR IGNORE INTO document_subject (doc_id, value) VALUES (?, ?)",
            (doc_id, keyword),
        )
    conn.execute(
        "INSERT OR IGNORE INTO document_description (doc_id, value) VALUES (?, ?)",
        (doc_id, record.summary),
    )
    current_cat = conn.execute(
        "SELECT 1 FROM document_category WHERE doc_id = ? AND category_id = ? AND valid_to IS NULL",
        (doc_id, record.category_id),
    ).fetchone()
    if current_cat is None:
        conn.execute(
            "INSERT INTO document_category (doc_id, category_id, is_primary, classification_date, valid_to)"
            " VALUES (?, ?, 1, ?, NULL)",
            (doc_id, record.category_id, datetime.now(timezone.utc).isoformat()),
        )
    conn.commit()
    return WriteResult(doc_id=doc_id, written=True)


def quality_report(conn: sqlite3.Connection, policy: AnalysisPolicy) -> dict:
    """Control step: counts by status, primary category, pending issuers, low-confidence documents."""
    total = conn.execute("SELECT COUNT(*) FROM document").fetchone()[0]
    by_status = {
        row[0]: row[1]
        for row in conn.execute("SELECT status, COUNT(*) FROM document GROUP BY status").fetchall()
    }
    by_category = {
        row[0]: row[1]
        for row in conn.execute(
            """
            SELECT c.label, COUNT(*) FROM document_category dc
            JOIN category c ON c.category_id = dc.category_id
            WHERE dc.is_primary = 1 GROUP BY c.label ORDER BY c.label
            """
        ).fetchall()
    }
    pending_issuers = conn.execute(
        "SELECT COUNT(*) FROM document WHERE issuer_id IS NULL"
    ).fetchone()[0]
    low_confidence = conn.execute(
        "SELECT COUNT(*) FROM document WHERE confidence IS NOT NULL AND confidence < ?",
        (policy.auto_confidence_threshold,),
    ).fetchone()[0]
    return {
        "documents": total,
        "by_status": by_status,
        "by_category": by_category,
        "pending_issuers": pending_issuers,
        "low_confidence": low_confidence,
    }


def pending_review(conn: sqlite3.Connection, policy: AnalysisPolicy) -> list[int]:
    """Targeted rework: doc_ids with unknown issuer or confidence below the threshold."""
    rows = conn.execute(
        """
        SELECT doc_id FROM document
        WHERE issuer_id IS NULL OR (confidence IS NOT NULL AND confidence < ?)
        ORDER BY doc_id
        """,
        (policy.auto_confidence_threshold,),
    ).fetchall()
    return [row[0] for row in rows]


def analyze_base(
    config_dir: Path, base: Path, client=None, with_issuers: bool = False, persist: bool = False
) -> list[AnalysisRecord]:
    """Step 2: analyze every persisted document text (first chunk) into AnalysisRecords.

    With with_issuers=True, also resolve the issuer of each record (match + confidence rule)
    and set document.issuer_id when known. With persist=True, also write the full record
    (step 4) via write_record in the same pass.
    """
    log_command(f"analyze start | config={Path(config_dir)} | base={Path(base)}")
    config = load_config(Path(config_dir))
    init_db(base)
    conn = connect(base)
    skipped = 0
    try:
        if conn.execute("SELECT COUNT(*) FROM category").fetchone()[0] == 0:
            load_tree(conn, Path(config_dir) / "classification.yaml")
        categories = export_flat(conn)
        rows = conn.execute(
            """
            SELECT d.doc_id, c.extracted_text FROM document d
            JOIN conversion c ON c.doc_id = d.doc_id
            WHERE c.conversion_date = (
                SELECT MAX(conversion_date) FROM conversion WHERE doc_id = d.doc_id
            )
            ORDER BY d.doc_id
            """
        ).fetchall()
        records = []
        for row in rows:
            segments = chunk_text(row["extracted_text"])
            try:
                record = analyze(
                    segments[0] if segments else "",
                    categories,
                    config.policy,
                    config.agents,
                    client,
                    fields=config.document_fields,
                )
                if with_issuers and record.issuer_candidate:
                    match = match_issuer(conn, record.issuer_candidate)
                    resolved = resolve_issuer(
                        conn, match, record.issuer_candidate, record.confidence, config.policy
                    )
                    if resolved.status == "known" and resolved.issuer_id is not None:
                        conn.execute(
                            "UPDATE document SET issuer_id = ? WHERE doc_id = ?",
                            (resolved.issuer_id, row["doc_id"]),
                        )
                        conn.commit()
                if persist:
                    write_record(conn, row["doc_id"], record)
                records.append(record)
            except ValueError as exc:
                skipped += 1
                print(f"Step 2 analysis: doc_id={row['doc_id']} skipped ({exc})", file=sys.stderr)
    except Exception as exc:
        log_command(f"analyze failed | base={Path(base)} | {exc}")
        raise
    finally:
        conn.close()
    log_command(f"analyze done | base={Path(base)} | analyzed={len(records)} skipped={skipped}")
    return records


def run(config_dir: Path, base: Path) -> list[WriteResult]:
    """Run steps 0-1 (acquisition + formal persistence) over every allowed root of the configuration."""
    log_command(f"pipeline start | config={Path(config_dir)} | base={Path(base)}")
    config = load_config(Path(config_dir))
    init_db(base)
    conn = connect(base)
    try:
        results = []
        for root in config.perimeter.allowed_roots:
            for acquired in acquire(config, Path(root), conn):
                results.append(persist(conn, acquired, config.document_fields.dc_rights_default))
    except Exception as exc:
        log_command(f"pipeline failed | base={Path(base)} | {exc}")
        raise
    finally:
        conn.close()
    written = sum(1 for r in results if r.written)
    duplicates = sum(1 for r in results if not r.written and r.reason == "duplicate")
    log_command(
        f"pipeline done | base={Path(base)} | acquired={len(results)} written={written} duplicates={duplicates}"
    )
    return results


def review_base(config_dir: Path, base: Path, client=None) -> dict:
    """Targeted rework (E6, T8.3): re-analyze only the documents flagged by pending_review.

    For each flagged document: step 2 analyze, issuer resolution if issuer_id is NULL (E3A-E3C),
    then step 4 write_record. Returns counters {reviewed, failed, still_pending}.
    """
    log_command(f"review start | config={Path(config_dir)} | base={Path(base)}")
    config = load_config(Path(config_dir))
    init_db(base)
    conn = connect(base)
    reviewed = 0
    failed = 0
    try:
        if conn.execute("SELECT COUNT(*) FROM category").fetchone()[0] == 0:
            load_tree(conn, Path(config_dir) / "classification.yaml")
        categories = export_flat(conn)
        for doc_id in pending_review(conn, config.policy):
            row = conn.execute(
                """
                SELECT d.doc_id, d.issuer_id, c.extracted_text FROM document d
                JOIN conversion c ON c.doc_id = d.doc_id
                WHERE d.doc_id = ? AND c.conversion_date = (
                    SELECT MAX(conversion_date) FROM conversion WHERE doc_id = d.doc_id
                )
                """,
                (doc_id,),
            ).fetchone()
            if row is None:
                failed += 1
                print(f"Review: doc_id={doc_id} skipped (no conversion)", file=sys.stderr)
                continue
            segments = chunk_text(row["extracted_text"])
            try:
                record = analyze(
                    segments[0] if segments else "",
                    categories,
                    config.policy,
                    config.agents,
                    client,
                    fields=config.document_fields,
                )
                if row["issuer_id"] is None and record.issuer_candidate:
                    match = match_issuer(conn, record.issuer_candidate)
                    resolved = resolve_issuer(
                        conn, match, record.issuer_candidate, record.confidence, config.policy
                    )
                    if resolved.status == "known" and resolved.issuer_id is not None:
                        conn.execute(
                            "UPDATE document SET issuer_id = ? WHERE doc_id = ?",
                            (resolved.issuer_id, doc_id),
                        )
                        conn.commit()
                write_record(conn, doc_id, record)
                reviewed += 1
            except ValueError as exc:
                failed += 1
                print(f"Review: doc_id={doc_id} skipped ({exc})", file=sys.stderr)
        still_pending = len(pending_review(conn, config.policy))
        report = {"reviewed": reviewed, "failed": failed, "still_pending": still_pending}
    except Exception as exc:
        log_command(f"review failed | base={Path(base)} | {exc}")
        raise
    finally:
        conn.close()
    log_command(f"review done | base={Path(base)} | {report}")
    return report
