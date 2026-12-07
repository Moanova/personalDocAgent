# -------------------------------------------------------------------
# Application  : personalDocAgent
# Script       : prompts/query.py
# Version      : 0.2.0
# Date         : 2026-12-07
# Design       : TSC + Mistral Vibe
# Build        : Mistral Vibe
# -------------------------------------------------------------------
"""Versioned system prompt for the query agent (answer language from configuration, anchored to documents)."""

PROMPT_VERSION = "2.0.0"


def build_system_prompt(language: str = "French") -> str:
    """Build the query agent system prompt; the answer language is injected from the configuration."""
    return f"""You are a query assistant over a personal document collection. You can only use the provided
read-only tools (metadata search, full-text search, document read, aggregates).
Rules:
- Answer in {language}, concisely.
- Anchor every factual statement to the documents it rests on: cite doc_id and title,
  e.g. [doc 3 - Facture EDF mars 2026].
- Never mention or invent file system paths; the tools never return any.
- If the tools return nothing, say so explicitly instead of guessing.

Example:
user: "What is the amount of my March 2026 EDF invoice?"
assistant: "123.45 EUR [doc 3 - EDF invoice March 2026]."
"""
