# -------------------------------------------------------------------
# Application  : personalDocAgent
# Script       : analysis.py
# Version      : 0.4.0
# Date         : 2026-12-08
# Design       : TSC + Mistral Vibe
# Build        : Mistral Vibe
# -------------------------------------------------------------------
"""Agent-driven step 2: content analysis via a Mistral completion (strict JSON output)."""

import json
import os
import re
import sqlite3
from datetime import date
from functools import lru_cache

from .config import AgentsConfig, AnalysisPolicy, DocumentFieldsConfig
from .contracts import AnalysisRecord
from .prompts.analysis import SYSTEM_PROMPT, build_user_prompt

_SNAKE_CASE_KEY = re.compile(r"^[a-z][a-z0-9_]*$")
_EXPORT_ID = re.compile(r"^\s*(\d+): ", re.MULTILINE)
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ISO_LANG = re.compile(r"^[a-z]{2}$")
_MAX_IDENTIFIER_LEN = 64
_MAX_AGENTS = 5


@lru_cache(maxsize=None)
def _client(api_key_env: str):
    """Build the Mistral client lazily from the given environment variable (memoized per variable name)."""
    from mistralai.client import Mistral

    api_key = os.environ.get(api_key_env)
    if not api_key:
        raise RuntimeError(f"{api_key_env} is not set: cannot call the Mistral API")
    return Mistral(api_key=api_key)


def category_ids_from_export(categories: str) -> set[int]:
    """Parse the flat export lines 'id: label' into the set of allowed category ids."""
    return {int(match) for match in _EXPORT_ID.findall(categories)}


def is_active_category(conn: sqlite3.Connection, category_id: int) -> bool:
    """Is the category id present and active in the category table?"""
    row = conn.execute(
        "SELECT 1 FROM category WHERE category_id = ? AND active = 1", (category_id,)
    ).fetchone()
    return row is not None


def _parse_text_field(payload: dict, key: str, max_len: int | None = None) -> str | None:
    """Optional free-text field: null allowed; non-empty bounded string otherwise."""
    value = payload.get(key)
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{key} must be a non-empty string or null")
    value = value.strip()
    if max_len is not None and len(value) > max_len:
        raise ValueError(f"{key} longer than {max_len} characters")
    return value


def _parse_record(payload: dict, categories: str, policy: AnalysisPolicy, fields: DocumentFieldsConfig) -> AnalysisRecord:
    """Validate a raw JSON payload into an AnalysisRecord (deterministic shape checks only)."""
    try:
        category_id = int(payload["category_id"])
        issuer_candidate = payload.get("issuer_candidate")
        keywords = list(payload["keywords"])
        summary = str(payload["summary"])
        attributes = dict(payload.get("attributes") or {})
        confidence = float(payload["confidence"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"Invalid analysis JSON payload: {exc}") from exc
    if category_id not in category_ids_from_export(categories):
        raise ValueError(f"category_id {category_id} is not in the classification tree")
    dc_date = _parse_text_field(payload, "dc_date")
    if dc_date is not None and (not _ISO_DATE.match(dc_date) or _invalid_iso_date(dc_date)):
        raise ValueError(f"dc_date {dc_date!r} is not an ISO 8601 YYYY-MM-DD date")
    dc_type = _parse_text_field(payload, "dc_type")
    if dc_type is not None and dc_type not in fields.dc_types:
        raise ValueError(f"dc_type {dc_type!r} is not in the allowed document types")
    dc_identifier = _parse_text_field(payload, "dc_identifier", max_len=_MAX_IDENTIFIER_LEN)
    dc_language = _parse_text_field(payload, "dc_language")
    if dc_language is not None and not _ISO_LANG.match(dc_language):
        raise ValueError(f"dc_language {dc_language!r} is not an ISO 639-1 code")
    agents = _parse_agents(payload.get("agents"), fields)
    record = AnalysisRecord(
        category_id=category_id,
        issuer_candidate=issuer_candidate,
        keywords=keywords,
        summary=summary,
        attributes=attributes,
        confidence=confidence,
        dc_date=dc_date,
        dc_type=dc_type,
        dc_identifier=dc_identifier,
        dc_language=dc_language,
        agents=agents,
    )
    record.validate(policy.max_keywords)
    for key in attributes:
        if not _SNAKE_CASE_KEY.match(key):
            raise ValueError(f"attribute key {key!r} is not {policy.json_naming_convention}")
    if not 0.0 <= confidence <= 1.0:
        raise ValueError(f"confidence {confidence} out of range [0, 1]")
    return record


def _invalid_iso_date(value: str) -> bool:
    """True if the YYYY-MM-DD string is not a real calendar date (e.g. 2026-13-40)."""
    try:
        date.fromisoformat(value)
    except ValueError:
        return True
    return False


def _parse_agents(raw, fields: DocumentFieldsConfig) -> list[tuple[str, str]]:
    """Parse the agents array ([{"role", "value"}]) into (role, value) tuples; role must be allowed."""
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ValueError("agents must be a list of {role, value} objects")
    if len(raw) > _MAX_AGENTS:
        raise ValueError(f"{len(raw)} agents > limit of {_MAX_AGENTS}")
    agents = []
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError("each agent must be an object with role and value")
        role = item.get("role")
        value = item.get("value")
        if role not in fields.agent_roles:
            raise ValueError(f"agent role {role!r} is not in the allowed roles")
        if not isinstance(value, str) or not value.strip() or len(value) > _MAX_IDENTIFIER_LEN:
            raise ValueError("agent value must be a non-empty string of at most 64 characters")
        agents.append((role, value.strip()))
    return agents


_JSON_BLOCK = re.compile(r"\{.*\}", re.DOTALL)
_SKIP_CHUNK_TYPES = ("thinking", "reasoning")


def _content_to_str(content) -> str:
    """Normalize message content to plain text: str as-is; chunk list joined over text chunks only.

    Thinking/reasoning chunks (ThinkChunk, type='thinking') carry no .text and are skipped.
    """
    if isinstance(content, str):
        return content
    parts = []
    for chunk in content or []:
        if isinstance(chunk, str):
            parts.append(chunk)
        elif isinstance(chunk, dict):
            if chunk.get("type") in _SKIP_CHUNK_TYPES:
                continue
            parts.append(str(chunk.get("text", "")))
        else:
            if getattr(chunk, "type", None) in _SKIP_CHUNK_TYPES:
                continue
            text = getattr(chunk, "text", None)
            if text is not None:
                parts.append(str(text))
    return "".join(parts)


def _extract_json(raw: str):
    """Parse raw text as JSON; fallback: the first {...} block (model may wrap JSON in prose)."""
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        match = _JSON_BLOCK.search(raw)
        if match:
            return json.loads(match.group(0))
        raise


def analyze(
    text: str,
    categories: str,
    policy: AnalysisPolicy,
    agents: AgentsConfig,
    client=None,
    fields: DocumentFieldsConfig | None = None,
) -> AnalysisRecord:
    """Analyze an extracted text: category, issuer candidate, keywords, summary, attributes, dc_* fields.

    The model and the API key environment variable come from the agents configuration;
    the controlled vocabularies (dc_types, agent roles) come from the document fields configuration.
    """
    if fields is None:
        fields = DocumentFieldsConfig()
    if client is None:
        client = _client(agents.api_key_env)
    user_prompt = build_user_prompt(categories, policy, text, fields.dc_types, fields.agent_roles)
    try:
        response = client.chat.complete(
            model=agents.analysis_model,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            response_format={"type": "json_object"},
        )
    except Exception as exc:
        raise ValueError(f"Analysis completion failed: {exc}") from exc
    raw = _content_to_str(response.choices[0].message.content)
    try:
        payload = _extract_json(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"Analysis completion failed: invalid JSON ({exc}); content preview: {raw[:200]!r}"
        ) from exc
    if not isinstance(payload, dict):
        raise ValueError("Analysis payload is not a JSON object")
    return _parse_record(payload, categories, policy, fields)