# -------------------------------------------------------------------
# Application  : personalDocAgent
# Script       : tests/unit/test_analysis.py
# Version      : 0.1.0
# Date         : 2026-11-12
# Design       : TSC + Mistral Vibe
# Build        : Mistral Vibe
# -------------------------------------------------------------------
"""Unit tests for the step 2 analysis (tasks T4.1/T4.2, TU-28 to TU-33 in tests/plan_tests.md)."""

import json
from types import SimpleNamespace

import pytest

from personaldocagent.analysis import analyze, category_ids_from_export, is_active_category
from personaldocagent.config import AgentsConfig, AnalysisPolicy, DocumentFieldsConfig
from personaldocagent.db.connection import connect, init_db

CATEGORIES = "1: Identité et famille\n2: Administratif\n  3: Factures\n"
POLICY = AnalysisPolicy(max_keywords=10, json_naming_convention="snake_case", auto_confidence_threshold=0.9)
AGENTS = AgentsConfig()
FIELDS = DocumentFieldsConfig()

VALID_PAYLOAD = {
    "category_id": 3,
    "issuer_candidate": "EDF",
    "keywords": ["facture", "énergie"],
    "summary": "Facture EDF de mars 2026",
    "attributes": {"amount_eur": 123.45},
    "confidence": 0.95,
    "dc_date": "2026-03-12",
    "dc_type": "facture",
    "dc_identifier": "2026-03-1147",
    "dc_language": "fr",
    "agents": [{"role": "destinataire", "value": "Moi"}],
}


class _FakeClient:
    """Fake Mistral client: records the create() calls and returns a fixed JSON payload."""

    def __init__(self, payload):
        self.payload = payload
        self.calls = []

        def complete(*, model, messages, response_format=None):
            self.calls.append({"model": model, "messages": messages, "response_format": response_format})
            content = payload if isinstance(payload, (str, list)) else json.dumps(payload)
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])

        self.chat = SimpleNamespace(complete=complete)


def test_analyze_happy_path():
    """TU-28: valid JSON payload -> complete AnalysisRecord."""
    record = analyze("Facture EDF mars 2026, montant 123,45 EUR", CATEGORIES, POLICY, AGENTS, client=_FakeClient(VALID_PAYLOAD))
    assert record.category_id == 3
    assert record.issuer_candidate == "EDF"
    assert record.keywords == ["facture", "énergie"]
    assert record.summary == "Facture EDF de mars 2026"
    assert record.attributes == {"amount_eur": 123.45}
    assert record.confidence == 0.95


def test_analyze_too_many_keywords_rejected():
    """TU-29: more keywords than policy.max_keywords -> ValueError."""
    payload = {**VALID_PAYLOAD, "keywords": [f"k{i}" for i in range(11)]}
    with pytest.raises(ValueError, match="keywords"):
        analyze("texte", CATEGORIES, POLICY, AGENTS, client=_FakeClient(payload))


def test_analyze_unknown_category_rejected():
    """TU-30: category_id outside the tree export -> ValueError (constrained choice)."""
    payload = {**VALID_PAYLOAD, "category_id": 99}
    with pytest.raises(ValueError, match="not in the classification tree"):
        analyze("texte", CATEGORIES, POLICY, AGENTS, client=_FakeClient(payload))


def test_analyze_non_snake_case_attribute_rejected():
    """TU-31: attribute key not in snake_case -> ValueError."""
    payload = {**VALID_PAYLOAD, "attributes": {"Montant": 123.45}}
    with pytest.raises(ValueError, match="snake_case"):
        analyze("texte", CATEGORIES, POLICY, AGENTS, client=_FakeClient(payload))


def test_analyze_prompt_contains_tree_and_policy():
    """TU-32: the prompt sent to the model contains the flat tree, max_keywords and the convention."""
    client = _FakeClient(VALID_PAYLOAD)
    analyze("texte", CATEGORIES, POLICY, AGENTS, client=client)
    call = client.calls[0]
    assert call["model"] == "mistral-large-latest"
    assert call["response_format"] == {"type": "json_object"}
    system_msg, user_msg = call["messages"]
    assert system_msg["role"] == "system"
    assert "category_id" in system_msg["content"]
    assert user_msg["role"] == "user"
    assert "3: Factures" in user_msg["content"]
    assert "at most 10 keywords" in user_msg["content"]
    assert "snake_case" in user_msg["content"]


def test_analyze_bad_confidence_or_invalid_json_rejected():
    """TU-33: confidence out of [0,1] or invalid JSON -> ValueError."""
    with pytest.raises(ValueError, match="confidence"):
        analyze("texte", CATEGORIES, POLICY, AGENTS, client=_FakeClient({**VALID_PAYLOAD, "confidence": 1.5}))
    with pytest.raises(ValueError, match="content preview"):
        analyze("texte", CATEGORIES, POLICY, AGENTS, client=_FakeClient("not json at all"))


def test_analyze_accepts_chunked_content():
    """TU-39: model content as a list of chunks (SDK 3.x shape: dicts or TextChunk) is joined before json.loads."""
    payload_text = json.dumps(VALID_PAYLOAD)
    as_dicts = [{"type": "text", "text": payload_text[:20]}, {"type": "text", "text": payload_text[20:]}]
    record = analyze("texte", CATEGORIES, POLICY, AGENTS, client=_FakeClient(as_dicts))
    assert record.category_id == 3
    as_objects = [SimpleNamespace(type="text", text=payload_text)]
    record = analyze("texte", CATEGORIES, POLICY, AGENTS, client=_FakeClient(as_objects))
    assert record.issuer_candidate == "EDF"


def test_sdk_chat_api_shape():
    """Guard against SDK drift: the installed mistralai must expose Chat.complete (not chat.completions)."""
    from mistralai.client.chat import Chat

    assert hasattr(Chat, "complete")
    assert not hasattr(Chat, "completions")


def test_category_ids_from_export_and_active_check(tmp_path):
    """T4.2 helpers: export parsing and active-category check against the DB."""
    assert category_ids_from_export(CATEGORIES) == {1, 2, 3}
    init_db(tmp_path / "test.db")
    conn = connect(tmp_path / "test.db")
    try:
        conn.execute("INSERT INTO category (label, depth, active) VALUES ('Test', 1, 1)")
        conn.commit()
        assert is_active_category(conn, 1) is True
        assert is_active_category(conn, 42) is False
    finally:
        conn.close()


def test_analyze_dc_fields_happy_path():
    """TU-53 (T8.1): dc_date/dc_type/dc_identifier/dc_language/agents valides -> AnalysisRecord rempli."""
    record = analyze("Facture EDF", CATEGORIES, POLICY, AGENTS, client=_FakeClient(VALID_PAYLOAD), fields=FIELDS)
    assert record.dc_date == "2026-03-12"
    assert record.dc_type == "facture"
    assert record.dc_identifier == "2026-03-1147"
    assert record.dc_language == "fr"
    assert record.agents == [("destinataire", "Moi")]


def test_analyze_dc_date_validated():
    """TU-54 (T8.1): dc_date hors format ISO ou date calendrier invalide -> ValueError."""
    for bad in ("12/03/2026", "2026-13-40", "2026-3-12"):
        with pytest.raises(ValueError, match="dc_date"):
            analyze("t", CATEGORIES, POLICY, AGENTS, client=_FakeClient({**VALID_PAYLOAD, "dc_date": bad}), fields=FIELDS)


def test_analyze_dc_type_must_be_in_config_list():
    """TU-55 (T8.1): dc_type hors de la liste de config -> ValueError (choix contraint)."""
    with pytest.raises(ValueError, match="dc_type"):
        analyze("t", CATEGORIES, POLICY, AGENTS, client=_FakeClient({**VALID_PAYLOAD, "dc_type": "Facture"}), fields=FIELDS)


def test_analyze_dc_language_and_identifier_validated():
    """TU-56 (T8.1): dc_language non ISO 639-1 ou dc_identifier vide -> ValueError."""
    with pytest.raises(ValueError, match="dc_language"):
        analyze("t", CATEGORIES, POLICY, AGENTS, client=_FakeClient({**VALID_PAYLOAD, "dc_language": "français"}), fields=FIELDS)
    with pytest.raises(ValueError, match="dc_identifier"):
        analyze("t", CATEGORIES, POLICY, AGENTS, client=_FakeClient({**VALID_PAYLOAD, "dc_identifier": "  "}), fields=FIELDS)


def test_analyze_agents_validated():
    """TU-57 (T8.1): role agent hors liste ou plus de 5 agents -> ValueError."""
    with pytest.raises(ValueError, match="role"):
        analyze("t", CATEGORIES, POLICY, AGENTS, client=_FakeClient({**VALID_PAYLOAD, "agents": [{"role": "emetteur", "value": "EDF"}]}), fields=FIELDS)
    with pytest.raises(ValueError, match="agents"):
        analyze("t", CATEGORIES, POLICY, AGENTS, client=_FakeClient({**VALID_PAYLOAD, "agents": [{"role": "tiers", "value": f"X{i}"} for i in range(6)]}), fields=FIELDS)


def test_analyze_dc_fields_nullable():
    """TU-58 (T8.1): champs dc_* absents ou null -> None/[] (rétrocompatibilité des anciens payloads)."""
    payload = {k: v for k, v in VALID_PAYLOAD.items() if k not in ("dc_date", "dc_type", "dc_identifier", "dc_language", "agents")}
    record = analyze("t", CATEGORIES, POLICY, AGENTS, client=_FakeClient(payload), fields=FIELDS)
    assert record.dc_date is None and record.dc_type is None
    assert record.dc_identifier is None and record.dc_language is None
    assert record.agents == []


def test_analyze_prompt_contains_dc_types_and_roles():
    """TU-59 (T8.1): le prompt contient la liste dc_types et les rôles agents; le system prompt les déclare."""
    client = _FakeClient(VALID_PAYLOAD)
    analyze("texte", CATEGORIES, POLICY, AGENTS, client=client, fields=FIELDS)
    system_msg, user_msg = client.calls[0]["messages"]
    assert "dc_date" in system_msg["content"] and "agents" in system_msg["content"]
    assert "dc_type MUST be one of: facture, releve, contrat, courrier, avis_imposition, autre" in user_msg["content"]
    assert "destinataire, tiers, autre" in user_msg["content"]
