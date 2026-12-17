# -------------------------------------------------------------------
# Application  : personalDocAgent
# Script       : tests/integration/test_query_cli.py
# Version      : 0.1.0
# Date         : 2026-11-12
# Design       : TSC + Mistral Vibe
# Build        : Mistral Vibe
# -------------------------------------------------------------------
"""Integration test for the query CLI (task T7.3, TI-09 in tests/plan_tests.md)."""

import json
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

from personaldocagent.cli import main
from personaldocagent.db.connection import connect, init_db

ROOT = Path(__file__).resolve().parents[2]


def _write_config(cfg: Path) -> None:
    """Write the YAML configuration files required by the query command (copied from config/)."""
    cfg.mkdir(parents=True, exist_ok=True)
    (cfg / "perimeter_access.yaml").write_text(
        "allowed_roots: []\nexclusions: []\nfollow_symlinks: false\n", encoding="utf-8"
    )
    shutil.copy(ROOT / "config" / "routing.yaml", cfg / "routing.yaml")
    shutil.copy(ROOT / "config" / "analysis_policy.yaml", cfg / "analysis_policy.yaml")
    shutil.copy(ROOT / "config" / "agents.yaml", cfg / "agents.yaml")


def _tool_call(tid: str, name: str, arguments: dict) -> SimpleNamespace:
    return SimpleNamespace(
        id=tid,
        function=SimpleNamespace(name=name, arguments=json.dumps(arguments)),
    )


def _response(content: str | None = None, tool_calls=None, prompt_tokens: int | None = None) -> SimpleNamespace:
    message = SimpleNamespace(content=content, tool_calls=tool_calls)
    usage = None
    if prompt_tokens is not None:
        usage = SimpleNamespace(prompt_tokens=prompt_tokens, completion_tokens=1, total_tokens=prompt_tokens + 1)
    return SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=usage)


class _FakeClient:
    """Queued fake of the Mistral client injected into the query agent."""

    def __init__(self, responses: list):
        self.responses = list(responses)
        self.calls = []

        def complete(*, model, messages, tools=None, response_format=None, max_tokens=None):
            self.calls.append({"messages": [dict(m) for m in messages], "tools": tools})
            assert self.responses, "fake client ran out of scripted responses"
            return self.responses.pop(0)

        self.chat = SimpleNamespace(complete=complete)


@pytest.fixture
def seeded_base(tmp_path):
    base = tmp_path / "data" / "app.db"
    init_db(base)
    conn = connect(base)
    conn.execute("INSERT INTO issuer (label) VALUES ('EDF')")
    conn.execute(
        "INSERT INTO document (doc_id, dc_title, dc_date, dc_type, status, issuer_id, source_file, date_added, attributes)"
        " VALUES (1, 'Facture EDF mars', '2026-03-15', 'Facture', 'active', 1, '/c/a.pdf', '2026-11-12', '{\"amount_eur\": 123.45}')"
    )
    conn.execute(
        "INSERT INTO conversion (doc_id, extracted_text, model, conversion_date) VALUES"
        " (1, 'Facture EDF mars 2026, montant 123,45 EUR', 'direct_read', '2026-11-12T10:00:00+00:00')"
    )
    conn.commit()
    conn.close()
    return base


def test_query_one_shot_answers_with_doc_anchor(tmp_path, monkeypatch, capsys, seeded_base):
    """TI-09: query --ask on a seeded base, fake client -> anchored answer, history + journal written."""
    monkeypatch.chdir(tmp_path)
    cfg = tmp_path / "config"
    _write_config(cfg)
    client = _FakeClient(
        [
            _response(tool_calls=[_tool_call("c1", "search_fulltext", {"expression": "EDF"})]),
            _response(content="123,45 EUR [doc 1 - Facture EDF mars]."),
        ]
    )
    monkeypatch.setattr(
        "personaldocagent.interrogation.agent._client", lambda *args, **kwargs: client
    )
    rc = main(["--config", str(cfg), "--base", str(seeded_base), "query", "--ask", "Montant de la facture EDF ?"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "[doc 1 - Facture EDF mars]" in out
    history = json.loads((tmp_path / "data" / "query_history.json").read_text(encoding="utf-8"))
    assert history[0]["role"] == "system"
    assert history[-1]["role"] == "assistant"
    assert history[-1]["content"] == "123,45 EUR [doc 1 - Facture EDF mars]."
    journal = (tmp_path / "data" / "query.log").read_text(encoding="utf-8")
    assert "Montant de la facture EDF ?" in journal


def test_query_compacts_oversized_history(tmp_path, monkeypatch, capsys, seeded_base):
    """TI-13 (T7.4): a persisted history above query_history_max_blocks is compacted before the
    API call: summary call without tools, then the answer; the persisted history holds the marked
    summary at position 1 and the kept blocks verbatim."""
    monkeypatch.chdir(tmp_path)
    cfg = tmp_path / "config"
    _write_config(cfg)
    agents_yaml = (cfg / "agents.yaml").read_text(encoding="utf-8")
    agents_yaml += (
        "query_history_max_blocks: 1\nquery_history_max_prompt_tokens: 64000\n"
        "query_history_keep_blocks: 1\nsummary_max_tokens: 64\n"
    )
    (cfg / "agents.yaml").write_text(agents_yaml, encoding="utf-8")
    data = tmp_path / "data"
    data.mkdir(exist_ok=True)
    old_history = [{"role": "system", "content": "sys"}]
    for i in range(3):
        old_history.append({"role": "user", "content": f"q{i}"})
        old_history.append({"role": "assistant", "content": f"a{i}"})
    (data / "query_history.json").write_text(json.dumps(old_history), encoding="utf-8")
    client = _FakeClient(
        [
            _response(content="Résumé: sujets = factures.", prompt_tokens=100),
            _response(content="Réponse [doc 1 - Facture EDF mars].", prompt_tokens=200),
        ]
    )
    monkeypatch.setattr(
        "personaldocagent.interrogation.agent._client", lambda *args, **kwargs: client
    )
    rc = main(["--config", str(cfg), "--base", str(seeded_base), "query", "--ask", "Et le montant ?"])
    assert rc == 0
    assert "[doc 1 - Facture EDF mars]" in capsys.readouterr().out
    assert client.calls[0]["tools"] is None
    assert client.calls[1]["tools"] is not None
    history = json.loads((data / "query_history.json").read_text(encoding="utf-8"))
    assert history[0]["role"] == "system"
    assert history[1]["role"] == "assistant"
    assert history[1]["content"].startswith("[Conversation summary]")
    assert "Résumé: sujets = factures." in history[1]["content"]
    assert {"role": "user", "content": "q2"} in history
    usage = json.loads((data / "query_usage.json").read_text(encoding="utf-8"))
    assert usage["prompt_tokens"] == 200
