# -------------------------------------------------------------------
# Application  : personalDocAgent
# Script       : interrogation/agent.py
# Version      : 0.5.0
# Date         : 2026-12-10
# Design       : TSC + Mistral Vibe
# Build        : Mistral Vibe
# -------------------------------------------------------------------
"""Query agent: chat.completions loop with function calling, history kept locally,
with bounded context memory (T7.4: compaction by summary + usage sidecar)."""

import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from ..clients import mistral_client as _client
from ..config import AgentsConfig
from ..journal import append_log
from ..prompts.query import SUMMARY_PREFIX, build_summary_prompt, build_system_prompt
from . import tools as query_tools

MAX_TURNS = 10
DEFAULT_HISTORY_PATH = Path("data") / "query_history.json"
DEFAULT_QUERY_LOG = Path("data") / "query.log"
DEFAULT_USAGE_PATH = Path("data") / "query_usage.json"

TOOL_SPECS = [
    {
        "type": "function",
        "function": {
            "name": "search_documents",
            "description": "Search documents on metadata: category, issuer, dates, type, status, keyword.",
            "parameters": {
                "type": "object",
                "properties": {
                    "filters": {
                        "type": "object",
                        "properties": {
                            key: {"type": "string"}
                            for key in (
                                "category_id",
                                "issuer_id",
                                "date_from",
                                "date_to",
                                "dc_type",
                                "status",
                                "keyword",
                            )
                        },
                    }
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_fulltext",
            "description": "Full-text (FTS5) search in the extracted document texts; returns doc_id, title, excerpt.",
            "parameters": {
                "type": "object",
                "properties": {"expression": {"type": "string"}},
                "required": ["expression"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_document",
            "description": "Read one document: extracted text (truncated if long) and description.",
            "parameters": {
                "type": "object",
                "properties": {"doc_id": {"type": "integer"}},
                "required": ["doc_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "aggregate",
            "description": "Count or sum over documents (optionally filtered); sums read a JSON attribute (e.g. amount_eur).",
            "parameters": {
                "type": "object",
                "properties": {
                    "restricted_query": {
                        "type": "object",
                        "properties": {
                            "op": {"type": "string", "enum": ["count", "sum"]},
                            "attribute": {"type": "string"},
                            "filters": {"type": "object"},
                        },
                        "required": ["op"],
                    }
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "forget_document",
            "description": (
                "Forget a document by doc_id: purge it from the database and exclude its source "
                "file from future indexing (the physical file is never touched). Only on explicit "
                "user request, with the doc_id the user mentioned in this conversation."
            ),
            "parameters": {
                "type": "object",
                "properties": {"doc_id": {"type": "integer"}},
                "required": ["doc_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "reclassify_document",
            "description": (
                "Reclassify a single document: move it to a target category (label of an active "
                "category), keeping the classification history. Only on explicit user request, with "
                "the doc_id the user mentioned in this conversation."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "doc_id": {"type": "integer"},
                    "to_label": {"type": "string"},
                },
                "required": ["doc_id", "to_label"],
            },
        },
    },
]

_TOOLS = {
    "search_documents": query_tools.search_documents,
    "search_fulltext": query_tools.search_fulltext,
    "read_document": query_tools.read_document,
    "aggregate": query_tools.aggregate,
}


def _doc_id_mentioned_by_user(doc_id: int, messages: list) -> bool:
    """Guard for the forget_document tool (T7.6): the doc_id must appear as a standalone
    integer in at least one user message of the current history."""
    pattern = re.compile(rf"\b{int(doc_id)}\b")
    return any(
        m.get("role") == "user" and pattern.search(str(m.get("content") or ""))
        for m in messages
    )


def _call_forget_document(conn, args: dict, messages: list, config_dir) -> dict:
    """Dispatch of the side-effect tool forget_document (T7.6), with its user-mention guard."""
    if config_dir is None:
        raise ValueError("forget_document requires the configuration directory (config_dir)")
    doc_id = args.get("doc_id")
    if not isinstance(doc_id, int) or not _doc_id_mentioned_by_user(doc_id, messages):
        return {
            "error": "forget_document requires the doc_id to have been mentioned by the user in this conversation"
        }
    question = next(
        (str(m.get("content") or "") for m in reversed(messages) if m.get("role") == "user"), ""
    )
    return query_tools.forget_document(conn, doc_id, Path(config_dir), question=question)


def _call_reclassify_document(conn, args: dict, messages: list) -> dict:
    """Dispatch of the side-effect tool reclassify_document (T8.5), with its user-mention guard:
    the doc_id must appear as a standalone integer in a user message (same guard as forget_document)."""
    doc_id = args.get("doc_id")
    to_label = args.get("to_label")
    if not isinstance(doc_id, int) or not _doc_id_mentioned_by_user(doc_id, messages):
        return {
            "error": "reclassify_document requires the doc_id to have been mentioned by the user in this conversation"
        }
    if not isinstance(to_label, str) or not to_label.strip():
        return {"error": "reclassify_document requires a target category label (to_label)"}
    return query_tools.reclassify_document(conn, doc_id, to_label)


def _content_to_text(content) -> str:
    """Normalize a message content (str, None or list of chunks) to plain text.

    The SDK may return a list of chunks (TextChunk, ThinkChunk, ...): only the textual
    parts are kept, so the history stays JSON-serializable and valid as an API payload.
    """
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(c.text for c in content if isinstance(getattr(c, "text", None), str))
    return str(content)


def save_history(path: Path, history: list) -> None:
    """Persist the message history as JSON."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(history, ensure_ascii=False, indent=2), encoding="utf-8")


def load_history(path: Path) -> list:
    """Load a persisted message history (empty list if absent)."""
    path = Path(path)
    if not path.is_file():
        return []
    return json.loads(path.read_text(encoding="utf-8"))


def load_usage(path: Path = DEFAULT_USAGE_PATH) -> dict:
    """Load the usage sidecar (prompt tokens of the last API call); empty dict if absent (T7.4)."""
    path = Path(path)
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def save_usage(prompt_tokens: int, path: Path = DEFAULT_USAGE_PATH) -> None:
    """Persist the usage sidecar so the token bound stays active across sessions (T7.4)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    path.write_text(
        json.dumps({"prompt_tokens": int(prompt_tokens), "updated_at": stamp}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _save_usage_from_response(response, path: Path) -> None:
    """Record response.usage.prompt_tokens in the sidecar when the API reports it."""
    usage = getattr(response, "usage", None)
    prompt_tokens = getattr(usage, "prompt_tokens", None) if usage is not None else None
    if prompt_tokens is not None:
        save_usage(prompt_tokens, path)


def split_blocks(messages: list) -> list[list[dict]]:
    """Split a message list into exchange blocks (T7.4): a block starts at a user message and
    runs through the following assistant/tool messages, up to the next user message."""
    blocks: list[list[dict]] = []
    current: list[dict] | None = None
    for m in messages:
        if m.get("role") == "user":
            if current:
                blocks.append(current)
            current = [m]
        elif current is not None:
            current.append(m)
    if current:
        blocks.append(current)
    return blocks


def _conversation_body(messages: list) -> list:
    """Message list without the leading system prompt and without a leading summary message."""
    body = messages[1:] if messages and messages[0].get("role") == "system" else list(messages)
    if (
        body
        and body[0].get("role") == "assistant"
        and str(body[0].get("content") or "").startswith(SUMMARY_PREFIX)
    ):
        body = body[1:]
    return body


def _summarize(previous_summary: str | None, tranche: list[list[dict]], client, agents: AgentsConfig) -> str:
    """One dedicated completion (no tools) that re-summarizes the previous summary plus the
    older blocks into a single cumulative thematic summary (T7.4)."""
    parts = []
    if previous_summary:
        parts.append(f"PREVIOUS SUMMARY:\n{previous_summary}")
    for block in tranche:
        for m in block:
            if m.get("role") in ("user", "assistant"):
                parts.append(f"{m['role']}: {_content_to_text(m.get('content'))}")
    response = client.chat.complete(
        model=agents.query_model,
        messages=[
            {
                "role": "system",
                "content": build_summary_prompt(agents.query_answer_language, SUMMARY_PREFIX),
            },
            {"role": "user", "content": "\n".join(parts)},
        ],
        max_tokens=agents.summary_max_tokens,
    )
    return _content_to_text(response.choices[0].message.content)


def compact_history(messages: list, client, agents: AgentsConfig) -> None:
    """Compaction in place (T7.4): keep the system prompt, regenerate one cumulative summary
    (previous summary + older blocks) and keep the last query_history_keep_blocks blocks verbatim.
    Never splits a block, so no tool sequence is ever cut in half."""
    head = []
    rest = list(messages)
    if rest and rest[0].get("role") == "system":
        head = [rest[0]]
        rest = rest[1:]
    previous_summary = None
    if (
        rest
        and rest[0].get("role") == "assistant"
        and str(rest[0].get("content") or "").startswith(SUMMARY_PREFIX)
    ):
        previous_summary = rest[0]["content"]
        rest = rest[1:]
    blocks = split_blocks(rest)
    keep = blocks[-agents.query_history_keep_blocks :] if agents.query_history_keep_blocks > 0 else []
    tranche = blocks[: len(blocks) - len(keep)] if keep else blocks
    if not tranche:
        return
    summary_text = _summarize(previous_summary, tranche, client, agents)
    if not summary_text.startswith(SUMMARY_PREFIX):
        summary_text = f"{SUMMARY_PREFIX}\n{summary_text}"
    summary_msg = {"role": "assistant", "content": summary_text}
    kept = [m for b in keep for m in b]
    messages[:] = head + [summary_msg] + kept


def maybe_compact(messages: list, client, agents: AgentsConfig, usage_path: Path = DEFAULT_USAGE_PATH) -> bool:
    """Compact the history in place when a bound is exceeded (T7.4): more than
    query_history_max_blocks exchange blocks, or a last API call above
    query_history_max_prompt_tokens prompt tokens. Returns True when compacted."""
    n_blocks = len(split_blocks(_conversation_body(messages)))
    last_tokens = int(load_usage(usage_path).get("prompt_tokens", 0))
    if n_blocks > agents.query_history_max_blocks or last_tokens > agents.query_history_max_prompt_tokens:
        compact_history(messages, client, agents)
        return True
    return False


def _log_query(question: str, answer: str, journal: Path = DEFAULT_QUERY_LOG) -> None:
    """Append the question/answer pair to the query journal (one timestamped line each)."""
    append_log(journal, f"Q: {question}")
    append_log(journal, f"A: {answer}")


def ask(
    question: str,
    history: list | None = None,
    conn: sqlite3.Connection | None = None,
    client=None,
    agents: AgentsConfig | None = None,
    usage_path: Path = DEFAULT_USAGE_PATH,
    config_dir: Path | None = None,
) -> str:
    """Answer a question about the collection by orchestrating the read-only tools.

    The message history (list of dicts) is updated in place when provided; persist it with
    save_history(). Before the API call, the history is compacted when a memory bound is
    exceeded (T7.4: blocks count or last prompt tokens from the usage sidecar); after each
    call, response.usage.prompt_tokens is recorded in the sidecar. The model, the API key
    environment variable and the answer language come from the agents configuration
    (defaults when not provided). Returns the final assistant answer (doc_id + title).
    """
    if conn is None:
        raise ValueError("ask() requires an open database connection (conn)")
    if agents is None:
        agents = AgentsConfig()
    if client is None:
        client = _client(agents.api_key_env)
    messages = history if history is not None else []
    maybe_compact(messages, client, agents, usage_path)
    system_message = {"role": "system", "content": build_system_prompt(agents.query_answer_language)}
    if messages and messages[0].get("role") == "system":
        messages[0] = system_message
    else:
        messages.insert(0, system_message)
    messages.append({"role": "user", "content": question})
    for _ in range(MAX_TURNS):
        response = client.chat.complete(model=agents.query_model, messages=messages, tools=TOOL_SPECS)
        _save_usage_from_response(response, usage_path)
        message = response.choices[0].message
        tool_calls = getattr(message, "tool_calls", None)
        messages.append(
            {
                "role": "assistant",
                "content": _content_to_text(message.content),
                "tool_calls": [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {"name": tc.function.name, "arguments": tc.function.arguments},
                    }
                    for tc in (tool_calls or [])
                ],
            }
        )
        if not tool_calls:
            answer = _content_to_text(message.content)
            _log_query(question, answer)
            return answer
        for tc in tool_calls:
            name = tc.function.name
            if name not in _TOOLS and name not in ("forget_document", "reclassify_document"):
                raise ValueError(f"unknown tool: {name}")
            args = json.loads(tc.function.arguments or "{}")
            try:
                if name == "forget_document":
                    result = _call_forget_document(conn, args, messages, config_dir)
                elif name == "reclassify_document":
                    result = _call_reclassify_document(conn, args, messages)
                else:
                    result = _TOOLS[name](conn, **args)
            except (ValueError, TypeError) as exc:
                result = {"error": str(exc)}
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": json.dumps(result, ensure_ascii=False, default=str),
                }
            )
    raise ValueError(f"query did not converge in {MAX_TURNS} turns")
