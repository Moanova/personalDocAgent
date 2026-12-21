# -------------------------------------------------------------------
# Application  : personalDocAgent
# Script       : clients.py
# Version      : 0.1.0
# Date         : 2026-12-18
# Design       : TSC + Mistral Vibe
# Build        : Mistral Vibe
# -------------------------------------------------------------------
"""Shared Mistral client factory (T10.1): a single memoized way to build the API client."""

import os
from functools import lru_cache


@lru_cache(maxsize=None)
def mistral_client(api_key_env: str):
    """Build the Mistral client lazily from the given environment variable (memoized per
    variable name, so one client per API key for the whole process)."""
    from mistralai.client import Mistral

    api_key = os.environ.get(api_key_env)
    if not api_key:
        raise RuntimeError(f"{api_key_env} is not set: cannot call the Mistral API")
    return Mistral(api_key=api_key)
