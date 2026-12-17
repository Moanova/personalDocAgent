# -------------------------------------------------------------------
# Application  : personalDocAgent
# Script       : tests/unit/test_query_history.py
# Version      : 0.1.0
# Date         : 2026-12-10
# Design       : TSC + Mistral Vibe
# Build        : Mistral Vibe
# -------------------------------------------------------------------
"""Unit tests for the query context memory (task T7.4, TU-77 to TU-88 in tests/plan_tests.md)."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from personaldocagent.cli import main
from personaldocagent.config import AgentsConfig, load_config
from personaldocagent.db.connection import connect, init_db
from personaldocagent.interrogation.agent import (
    ask,
    compact_history,
    load_history,
    load_usage,
    save_history,
    save_usage,
    split_blocks,
)
from personaldocagent.prompts.query import SUMMARY_PREFIX, SUMMARY_PROMPT_VERSION, build_summary_prompt


def _response(content: str | None = None, tool_calls=None, prompt_tokens: int | None = None) -> SimpleNamespace:
    message = SimpleNamespace(content=content, tool_calls=tool_calls)
    usage = None
    if prompt_tokens is not None:
        usage = SimpleNamespace(prompt_tokens=prompt_tokens, completion_tokens=1, total_tokens=prompt_tokens + 1)
    return SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=usage)


class FakeClient:
    """Queued fake of the Mistral client; records calls (messages, tools, max_tokens)."""

    def __init__(self, responses: list):
        self.responses = list(responses)
        self.calls = []

        def complete(*, model, messages, tools=None, response_format=None, max_tokens=None):
            self.calls.append(
                {
                    "model": model,
                    "messages": [dict(m) for m in messages],
                    "tools": tools,
                    "max_tokens": max_tokens,
                }
            )
            assert self.responses, "fake client ran out of scripted responses"
            return self.responses.pop(0)

        self.chat = SimpleNamespace(complete=complete)


def _block(question: str, answer: str, with_tool: bool = False) -> list[dict]:
    msgs = [{"role": "user", "content": question}]
    if with_tool:
        msgs.append(
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "c1",
                        "type": "function",
                        "function": {"name": "search_documents", "arguments": "{}"},
                    }
                ],
            }
        )
        msgs.append({"role": "tool", "tool_call_id": "c1", "content": "[]"})
    msgs.append({"role": "assistant", "content": answer})
    return msgs


def _history(n_blocks: int, with_tool: bool = False) -> list[dict]:
    history = [{"role": "system", "content": "sys"}]
    for i in range(n_blocks):
        history.extend(_block(f"q{i}", f"a{i}", with_tool=with_tool and i == 0))
    return history


def _small_agents(**overrides) -> AgentsConfig:
    base = dict(
        query_model="test-model",
        query_history_max_blocks=3,
        query_history_max_prompt_tokens=64000,
        query_history_keep_blocks=1,
        summary_max_tokens=64,
    )
    base.update(overrides)
    return AgentsConfig(**base)


def _assert_valid_tool_payload(messages: list) -> None:
    pending = set()
    for m in messages:
        if m.get("role") == "assistant" and m.get("tool_calls"):
            for tc in m["tool_calls"]:
                pending.add(tc["id"])
        elif m.get("role") == "tool":
            assert m["tool_call_id"] in pending, "tool message without its assistant tool_call"
            pending.discard(m["tool_call_id"])
    assert not pending, "assistant tool_call without its tool result"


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
    c.commit()
    yield c
    c.close()


def test_split_blocks_counts_exchange_blocks(conn):
    """TU-77: a block = user + (assistant tool_calls + tool)* + assistant final; a block with
    tool calls counts as one block."""
    messages = _history(3, with_tool=True)[1:]
    blocks = split_blocks(messages)
    assert len(blocks) == 3
    assert blocks[0][0]["content"] == "q0"
    assert [m["role"] for m in blocks[0]] == ["user", "assistant", "tool", "assistant"]


def test_compaction_triggers_on_block_count(conn, tmp_path, monkeypatch):
    """TU-78: history above query_history_max_blocks -> one summary call (no tools, max_tokens)
    before the normal call; summary stored as marked assistant message at position 1."""
    monkeypatch.chdir(tmp_path)
    agents = _small_agents()
    history = _history(4)
    client = FakeClient(
        [
            _response(content="Résumé thématique.", prompt_tokens=100),
            _response(content="réponse finale", prompt_tokens=200),
        ]
    )
    answer = ask("nouvelle question", history=history, conn=conn, client=client, agents=agents)
    assert answer == "réponse finale"
    assert len(client.calls) == 2
    summary_call, normal_call = client.calls
    assert summary_call["tools"] is None and summary_call["max_tokens"] == 64
    assert normal_call["tools"] is not None
    assert history[0]["role"] == "system"
    assert history[1]["role"] == "assistant"
    assert history[1]["content"].startswith(SUMMARY_PREFIX)
    assert "Résumé thématique." in history[1]["content"]
    assert normal_call["messages"][1]["content"] == history[1]["content"]


def test_compaction_triggers_on_prompt_tokens_sidecar(conn, tmp_path, monkeypatch):
    """TU-79: usage sidecar above query_history_max_prompt_tokens -> compaction on the next
    ask() even with few blocks (a posteriori criterion)."""
    monkeypatch.chdir(tmp_path)
    agents = _small_agents(query_history_max_blocks=100, query_history_max_prompt_tokens=50)
    save_usage(1000, tmp_path / "usage.json")
    history = _history(3)
    client = FakeClient(
        [
            _response(content="Résumé.", prompt_tokens=60),
            _response(content="ok", prompt_tokens=70),
        ]
    )
    ask("question", history=history, conn=conn, client=client, agents=agents, usage_path=tmp_path / "usage.json")
    assert client.calls[0]["tools"] is None
    assert history[1]["content"].startswith(SUMMARY_PREFIX)


def test_no_compaction_below_bounds(conn, tmp_path, monkeypatch):
    """TU-80: below both bounds -> no summary call, history untouched (no summary inserted)."""
    monkeypatch.chdir(tmp_path)
    agents = _small_agents(query_history_max_blocks=100)
    history = _history(2)
    client = FakeClient([_response(content="ok", prompt_tokens=10)])
    ask("question", history=history, conn=conn, client=client, agents=agents, usage_path=tmp_path / "usage.json")
    assert len(client.calls) == 1 and client.calls[0]["tools"] is not None
    assert history[1]["role"] == "user"


def test_compact_history_keeps_last_blocks_verbatim(conn, tmp_path, monkeypatch):
    """TU-81: after compaction, [system][marked summary][K last blocks verbatim]; the summary
    call received the previous summary and the older blocks."""
    monkeypatch.chdir(tmp_path)
    agents = _small_agents(query_history_max_blocks=3, query_history_keep_blocks=2)
    old_summary = {"role": "assistant", "content": f"{SUMMARY_PREFIX}\nAncien résumé"}
    blocks = [_block(f"q{i}", f"a{i}") for i in range(5)]
    messages = [{"role": "system", "content": "sys"}, old_summary] + [m for b in blocks for m in b]
    client = FakeClient([_response(content=f"{SUMMARY_PREFIX}\nNouveau résumé")])
    compact_history(messages, client, agents)
    assert messages[0]["role"] == "system"
    assert messages[1] == {"role": "assistant", "content": f"{SUMMARY_PREFIX}\nNouveau résumé"}
    kept = [m for b in blocks[-2:] for m in b]
    assert messages[2:] == kept
    summary_input = client.calls[0]["messages"][1]["content"]
    assert "PREVIOUS SUMMARY:" in summary_input and "Ancien résumé" in summary_input
    assert "q0" in summary_input and "q2" in summary_input and "q3" not in summary_input


def test_second_compaction_resummarizes_previous_summary(conn, tmp_path, monkeypatch):
    """TU-82: a second compaction re-ingests the previous summary (R + tranche -> R')."""
    monkeypatch.chdir(tmp_path)
    agents = _small_agents(query_history_max_blocks=2, query_history_keep_blocks=1)
    history = _history(3)
    client = FakeClient(
        [
            _response(content=f"{SUMMARY_PREFIX}\nRésumé 1"),
            _response(content="ok"),
            _response(content=f"{SUMMARY_PREFIX}\nRésumé 2"),
            _response(content="ok"),
        ]
    )
    usage = tmp_path / "usage.json"
    ask("qA", history=history, conn=conn, client=client, agents=agents, usage_path=usage)
    assert history[1]["content"] == f"{SUMMARY_PREFIX}\nRésumé 1"
    history.extend(_block("qB", "aB"))  # grow the history again
    history.extend(_block("qC", "aC"))
    ask("qD", history=history, conn=conn, client=client, agents=agents, usage_path=usage)
    second_summary_call = client.calls[2]
    assert second_summary_call["tools"] is None
    summary_input = second_summary_call["messages"][1]["content"]
    assert "Résumé 1" in summary_input
    assert history[1]["content"] == f"{SUMMARY_PREFIX}\nRésumé 2"


def test_compaction_never_splits_a_tool_sequence(conn, tmp_path, monkeypatch):
    """TU-83: blocks containing tool calls are kept whole; the payload sent to the API and the
    persisted history contain no orphan tool message or dangling tool_call."""
    monkeypatch.chdir(tmp_path)
    agents = _small_agents(query_history_max_blocks=3, query_history_keep_blocks=2)
    history = _history(5, with_tool=True)
    client = FakeClient(
        [
            _response(content="Résumé."),
            _response(content="ok"),
        ]
    )
    ask("question", history=history, conn=conn, client=client, agents=agents, usage_path=tmp_path / "u.json")
    _assert_valid_tool_payload(history)
    _assert_valid_tool_payload(client.calls[-1]["messages"])


def test_usage_sidecar_written_and_reloaded(conn, tmp_path, monkeypatch):
    """TU-84: response.usage.prompt_tokens is persisted in the sidecar after each call and
    load_usage reads it back (absent file -> empty dict)."""
    monkeypatch.chdir(tmp_path)
    usage_path = tmp_path / "data" / "query_usage.json"
    assert load_usage(usage_path) == {}
    agents = _small_agents(query_history_max_blocks=100)
    client = FakeClient([_response(content="ok", prompt_tokens=321)])
    ask("question", history=[], conn=conn, client=client, agents=agents, usage_path=usage_path)
    assert load_usage(usage_path)["prompt_tokens"] == 321
    save_usage(42, usage_path)
    assert load_usage(usage_path)["prompt_tokens"] == 42


def test_reset_query_command_removes_memory_files(tmp_path, monkeypatch, capsys):
    """TU-85: reset-query removes query_history.json + query_usage.json, idempotent."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "query_history.json").write_text("[]", encoding="utf-8")
    (tmp_path / "data" / "query_usage.json").write_text("{}", encoding="utf-8")
    rc = main(["reset-query"])
    assert rc == 0
    assert "Removed:" in capsys.readouterr().out
    assert not (tmp_path / "data" / "query_history.json").exists()
    assert not (tmp_path / "data" / "query_usage.json").exists()
    rc = main(["reset-query"])
    assert rc == 0
    assert "Nothing to remove" in capsys.readouterr().out


def test_compacted_history_stays_json_persistable(conn, tmp_path, monkeypatch):
    """TU-86: save_history/load_history roundtrip on a compacted history."""
    monkeypatch.chdir(tmp_path)
    agents = _small_agents()
    history = _history(4)
    client = FakeClient([_response(content="Résumé."), _response(content="ok")])
    ask("question", history=history, conn=conn, client=client, agents=agents, usage_path=tmp_path / "u.json")
    path = tmp_path / "h.json"
    save_history(path, history)
    assert load_history(path) == history
    json.dumps(history)


def test_agents_config_memory_fields(tmp_path):
    """TU-87: memory bounds come from agents.yaml; dataclass defaults match the shipped YAML."""
    defaults = AgentsConfig()
    assert (defaults.query_history_max_blocks, defaults.query_history_max_prompt_tokens) == (25, 64000)
    assert (defaults.query_history_keep_blocks, defaults.summary_max_tokens) == (5, 1024)
    cfg = tmp_path / "config"
    cfg.mkdir()
    (cfg / "perimeter_access.yaml").write_text(
        "allowed_roots: []\nexclusions: []\nfollow_symlinks: false\n", encoding="utf-8"
    )
    (cfg / "routing.yaml").write_text("default_route: reject\nformats: {}\n", encoding="utf-8")
    (cfg / "analysis_policy.yaml").write_text(
        "max_keywords: 10\njson_naming_convention: snake_case\nauto_confidence_threshold: 0.9\n",
        encoding="utf-8",
    )
    (cfg / "agents.yaml").write_text(
        "query_history_max_blocks: 7\nquery_history_max_prompt_tokens: 999\n"
        "query_history_keep_blocks: 2\nsummary_max_tokens: 128\n",
        encoding="utf-8",
    )
    agents = load_config(cfg).agents
    assert agents.query_history_max_blocks == 7
    assert agents.query_history_max_prompt_tokens == 999
    assert agents.query_history_keep_blocks == 2
    assert agents.summary_max_tokens == 128


def test_summary_prompt_is_versioned_and_localized():
    """TU-88: build_summary_prompt carries the marker, the language and a length bound."""
    prompt = build_summary_prompt("French")
    assert SUMMARY_PROMPT_VERSION == "1.0.0"
    assert SUMMARY_PREFIX in prompt
    assert "French" in prompt
    assert "300 words" in prompt
    assert "English" in build_summary_prompt("English")
