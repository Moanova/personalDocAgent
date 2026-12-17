# -------------------------------------------------------------------
# Application  : personalDocAgent
# Script       : tests/unit/test_forget.py
# Version      : 0.1.0
# Date         : 2026-12-10
# Design       : TSC + Mistral Vibe
# Build        : Mistral Vibe
# -------------------------------------------------------------------
"""Unit tests for forget_document (task T7.6, TU-89 to TU-95 in tests/plan_tests.md)."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from personaldocagent.config import PerimeterConfig
from personaldocagent.db.connection import connect, init_db
from personaldocagent.interrogation import tools as query_tools
from personaldocagent.interrogation.agent import ask
from personaldocagent.interrogation.tools import _add_exclusion, forget_document, search_fulltext
from personaldocagent.perimeter import is_allowed


def _tool_call(tid: str, name: str, arguments: dict) -> SimpleNamespace:
    return SimpleNamespace(
        id=tid,
        function=SimpleNamespace(name=name, arguments=json.dumps(arguments)),
    )


def _response(content: str | None = None, tool_calls=None) -> SimpleNamespace:
    message = SimpleNamespace(content=content, tool_calls=tool_calls)
    return SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=None)


class FakeClient:
    def __init__(self, responses: list):
        self.responses = list(responses)
        self.calls = []

        def complete(*, model, messages, tools=None, response_format=None, max_tokens=None):
            self.calls.append({"messages": [dict(m) for m in messages], "tools": tools})
            assert self.responses, "fake client ran out of scripted responses"
            return self.responses.pop(0)

        self.chat = SimpleNamespace(complete=complete)


@pytest.fixture
def cfg(tmp_path):
    cfg = tmp_path / "config"
    cfg.mkdir()
    (cfg / "perimeter_access.yaml").write_text(
        "allowed_roots: ['/c']\nexclusions: []\nfollow_symlinks: false\n", encoding="utf-8"
    )
    (cfg / "routing.yaml").write_text("default_route: reject\nformats: {}\n", encoding="utf-8")
    (cfg / "analysis_policy.yaml").write_text(
        "max_keywords: 10\njson_naming_convention: snake_case\nauto_confidence_threshold: 0.9\n",
        encoding="utf-8",
    )
    (cfg / "agents.yaml").write_text("api_key_env: MISTRAL_API_KEY\n", encoding="utf-8")
    return cfg


@pytest.fixture
def conn(tmp_path):
    init_db(tmp_path / "test.db")
    c = connect(tmp_path / "test.db")
    c.execute("INSERT INTO issuer (label) VALUES ('EDF')")
    c.execute(
        "INSERT INTO document (doc_id, dc_title, dc_date, dc_type, status, issuer_id, source_file, date_added, attributes)"
        " VALUES (1, 'Facture EDF mars', '2026-03-15', 'Facture', 'active', 1, '/c/a.pdf', '2026-11-12', '{\"amount_eur\": 123.45}')"
    )
    c.execute(
        "INSERT INTO conversion (doc_id, extracted_text, model, conversion_date) VALUES"
        " (1, 'Facture EDF mars 2026, montant 123,45 EUR', 'direct_read', '2026-11-12T10:00:00+00:00')"
    )
    c.execute("INSERT INTO category (category_id, label, parent_id, depth, active) VALUES (1, 'Factures', NULL, 0, 1)")
    c.execute(
        "INSERT INTO document_category (doc_id, category_id, is_primary, classification_date) VALUES"
        " (1, 1, 1, '2026-11-12T10:00:00+00:00')"
    )
    c.execute("INSERT INTO document_subject (doc_id, value) VALUES (1, 'EDF')")
    c.execute("INSERT INTO document_description (doc_id, value) VALUES (1, 'Facture EDF mars 2026')")
    c.execute("INSERT INTO document_agent (doc_id, role, value) VALUES (1, 'emetteur', 'EDF')")
    c.commit()
    yield c
    c.close()


def test_forget_purges_cascade_including_fts(conn, cfg, tmp_path, monkeypatch):
    """TU-89: DELETE cascades to daughter tables and conversion (FTS updated by triggers)."""
    monkeypatch.chdir(tmp_path)
    report = forget_document(conn, 1, cfg)
    assert report["doc_id"] == 1 and report["title"] == "Facture EDF mars"
    assert report["source_file"] == "/c/a.pdf" and report["excluded"] is True
    for table in ("document", "conversion", "document_category", "document_subject", "document_description", "document_agent"):
        assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0
    assert search_fulltext(conn, "EDF") == []


def test_forget_writes_exclusion_and_journals_it(conn, cfg, tmp_path, monkeypatch):
    """TU-90: exclusion written in perimeter_access.yaml (reload validates), file no longer
    allowed, config usage journalled with the YAML fingerprint."""
    monkeypatch.chdir(tmp_path)
    forget_document(conn, 1, cfg)
    data = yaml.safe_load((cfg / "perimeter_access.yaml").read_text(encoding="utf-8"))
    assert data["exclusions"] == ["/c/a.pdf"]
    PerimeterConfig(**data)
    assert not is_allowed(Path("/c/a.pdf"), PerimeterConfig(**data))
    log = (tmp_path / "data" / "config_usage.log").read_text(encoding="utf-8")
    assert "perimeter_access.yaml:" in log


def test_forget_is_idempotent_and_unknown_doc_id_raises(conn, cfg, tmp_path, monkeypatch):
    """TU-91/TU-92: exclusion never duplicated; 2nd forget on the purged doc -> ValueError;
    unknown doc_id -> ValueError."""
    monkeypatch.chdir(tmp_path)
    assert _add_exclusion(cfg, "/c/a.pdf") is True
    assert _add_exclusion(cfg, "/c/a.pdf") is False
    data = yaml.safe_load((cfg / "perimeter_access.yaml").read_text(encoding="utf-8"))
    assert data["exclusions"].count("/c/a.pdf") == 1
    forget_document(conn, 1, cfg)
    with pytest.raises(ValueError, match="unknown doc_id: 1"):
        forget_document(conn, 1, cfg)
    with pytest.raises(ValueError, match="unknown doc_id: 999"):
        forget_document(conn, 999, cfg)


def test_forget_tool_guard_requires_user_mentioned_doc_id(conn, cfg, tmp_path, monkeypatch):
    """TU-93: via ask(), forget_document is refused unless the doc_id appears as a standalone
    integer in a user message; when mentioned, the purge happens."""
    monkeypatch.chdir(tmp_path)
    client = FakeClient(
        [
            _response(tool_calls=[_tool_call("c1", "forget_document", {"doc_id": 1})]),
            _response(content="Document 1 oublié."),
        ]
    )
    history: list = []
    answer = ask("oublie le document 1", history=history, conn=conn, client=client, config_dir=cfg)
    assert answer == "Document 1 oublié."
    tool_result = json.loads(history[3]["content"])
    assert tool_result["doc_id"] == 1 and tool_result["source_file"] == "/c/a.pdf"
    assert conn.execute("SELECT COUNT(*) FROM document").fetchone()[0] == 0

    client2 = FakeClient(
        [
            _response(tool_calls=[_tool_call("c1", "forget_document", {"doc_id": 1})]),
            _response(content="Précise le doc_id."),
        ]
    )
    history2: list = []
    ask("oublie un document", history=history2, conn=conn, client=client2, config_dir=cfg)
    error = json.loads(history2[3]["content"])
    assert "error" in error and "mentioned by the user" in error["error"]


def test_forget_audit_log_written(conn, cfg, tmp_path, monkeypatch):
    """TU-94: data/forget.log gets one audit line per forget (pattern of query.log)."""
    monkeypatch.chdir(tmp_path)
    forget_document(conn, 1, cfg, question="oublie le document 1")
    line = (tmp_path / "data" / "forget.log").read_text(encoding="utf-8").strip()
    assert "doc_id=1" in line and "Facture EDF mars" in line and "/c/a.pdf" in line
    assert "oublie le document 1" in line


def test_forget_tool_without_config_dir_is_a_clean_error(conn, tmp_path, monkeypatch):
    """TU-95: ask() without config_dir -> forget_document refused with {\"error\": ...}, no crash."""
    monkeypatch.chdir(tmp_path)
    client = FakeClient(
        [
            _response(tool_calls=[_tool_call("c1", "forget_document", {"doc_id": 1})]),
            _response(content="Précise le doc_id."),
        ]
    )
    history: list = []
    ask("oublie le document 1", history=history, conn=conn, client=client, config_dir=None)
    error = json.loads(history[3]["content"])
    assert "error" in error and "config_dir" in error["error"]
