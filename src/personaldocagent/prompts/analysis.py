# -------------------------------------------------------------------
# Application  : personalDocAgent
# Script       : prompts/analysis.py
# Version      : 0.2.0
# Date         : 2026-12-08
# Design       : TSC + Mistral Vibe
# Build        : Mistral Vibe
# -------------------------------------------------------------------
"""Versioned prompts for the step 2 analysis agent (English, model-facing)."""

from ..config import AnalysisPolicy

PROMPT_VERSION = "2.0.0"

SYSTEM_PROMPT = """You are a document analysis agent for a personal document collection.
Analyze the document text and answer with a single strict JSON object (no markdown, no extra text) with exactly these keys:
- category_id: integer, MUST be one of the category ids listed in the user message (classification tree)
- issuer_candidate: string or null (the issuer/emitter of the document, e.g. a company name)
- keywords: list of strings, at most the maximum given in the user message
- summary: string, a short free-text summary containing the essential values (amounts, dates, parties)
- attributes: object with keys in the naming convention given in the user message (e.g. snake_case), holding any value of interest (amounts, references)
- confidence: float between 0 and 1, your confidence in the analysis
- dc_date: string or null, the document's own date in ISO 8601 YYYY-MM-DD (invoice date, statement date), NOT the file date; null if no date is explicitly stated
- dc_type: string or null, MUST be one of the document types listed in the user message; null if none fits
- dc_identifier: string or null, the document's own identifier (invoice number, contract number); null if none is explicitly stated
- dc_language: string or null, ISO 639-1 code of the content language (e.g. "fr", "en"); null if unsure
- agents: list of objects [{"role": string, "value": string}], the parties other than the issuer (recipient, mentioned third parties); role MUST be one of the roles listed in the user message; empty list if none
"""


def build_user_prompt(categories: str, policy: AnalysisPolicy, text: str, dc_types: list[str], agent_roles: list[str]) -> str:
    """Build the user prompt: flat classification tree (id: label), analysis policy, vocabularies, text."""
    return (
        "Classification tree (id: label, indented by depth). "
        "category_id MUST be one of these ids:\n"
        f"{categories}\n\n"
        f"Document types: dc_type MUST be one of: {', '.join(dc_types)} (or null).\n"
        f"Agent roles: each agents[].role MUST be one of: {', '.join(agent_roles)}.\n\n"
        f"Constraints: at most {policy.max_keywords} keywords; "
        f"attributes keys in {policy.json_naming_convention}; confidence between 0 and 1; "
        f"at most 5 agents.\n\n"
        f"Document text:\n{text}"
    )
