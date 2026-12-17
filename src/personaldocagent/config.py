# -------------------------------------------------------------------
# Application  : personalDocAgent
# Script       : config.py
# Version      : 0.5.0
# Date         : 2026-12-10
# Design       : TSC + Mistral Vibe
# Build        : Mistral Vibe
# -------------------------------------------------------------------
"""Loading and validation of the external YAML configuration files."""

import hashlib
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import yaml

DEFAULT_CONFIG_LOG = Path("data") / "config_usage.log"
CONFIG_ENV_VAR = "PERSONALDOCAGENT_CONFIG"
DEFAULT_CONFIG_DIR = Path("config")


@dataclass
class PerimeterConfig:
    """File-system access policy: allowed roots, exclusions, symlink handling."""

    allowed_roots: list[str] = field(default_factory=list)
    exclusions: list[str] = field(default_factory=list)
    follow_symlinks: bool = False


@dataclass
class RoutingConfig:
    """Routing table: file extension to processing route."""

    default_route: str = "reject"
    formats: dict[str, list[str]] = field(default_factory=dict)


@dataclass
class AnalysisPolicy:
    """Analysis policy: keyword cap, JSON naming convention, confidence threshold."""

    max_keywords: int = 10
    json_naming_convention: str = "snake_case"
    auto_confidence_threshold: float = 0.9


@dataclass
class AgentsConfig:
    """Agent settings: API key environment variable, model choices, query answer language,
    and the query conversation memory bounds (T7.4)."""

    api_key_env: str = "MISTRAL_API_KEY"
    ocr_model: str = "mistral-ocr-latest"
    analysis_model: str = "mistral-large-latest"
    query_model: str = "mistral-large-latest"
    query_answer_language: str = "French"
    query_history_max_blocks: int = 25
    query_history_max_prompt_tokens: int = 64000
    query_history_keep_blocks: int = 5
    summary_max_tokens: int = 1024


@dataclass
class DocumentFieldsConfig:
    """Controlled vocabularies for analyzed document fields and the default dc_rights (T8.1)."""

    dc_types: list[str] = field(
        default_factory=lambda: ["facture", "releve", "contrat", "courrier", "avis_imposition", "autre"]
    )
    agent_roles: list[str] = field(default_factory=lambda: ["destinataire", "tiers", "autre"])
    dc_rights_default: str = "privé — usage personnel"


@dataclass
class Config:
    """Aggregate of all external configuration sections."""

    perimeter: PerimeterConfig
    routing: RoutingConfig
    policy: AnalysisPolicy
    agents: AgentsConfig = field(default_factory=AgentsConfig)
    document_fields: DocumentFieldsConfig = field(default_factory=DocumentFieldsConfig)


def _load_yaml(path: Path) -> dict:
    """Read a YAML configuration file (empty dict if the file is empty); missing file is an error."""
    if not path.is_file():
        raise FileNotFoundError(f"Configuration file not found: {path}")
    with path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def log_config_usage(directory: Path, journal: Path = DEFAULT_CONFIG_LOG) -> None:
    """Append a timestamped line recording the invoked config directory and the SHA-256 of each YAML file.

    Audit trail for the file-system perimeter: the applied perimeter is the one of the loaded
    configuration, so every launch logs which configuration was invoked. Never raises.
    """
    try:
        directory = Path(directory).resolve()
        journal = Path(journal)
        journal.parent.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        files = sorted(directory.glob("*.yaml")) if directory.is_dir() else []
        entries = [f"{p.name}:{hashlib.sha256(p.read_bytes()).hexdigest()[:16]}" for p in files]
        with journal.open("a", encoding="utf-8") as f:
            f.write(f"{stamp} | config={directory} | {' '.join(entries) or '<no yaml file>'}\n")
    except OSError:
        pass


def resolve_config_dir(config_arg: Path | None, env: dict | None = None) -> Path:
    """Resolve the configuration directory: PERSONALDOCAGENT_CONFIG > --config > ./config (T8.4).

    When the environment variable is set, it wins; an explicit --config different from the default
    is refused (ValueError). A --config equal to the default is not refused.
    """
    env = os.environ if env is None else env
    pinned = env.get(CONFIG_ENV_VAR)
    if pinned:
        if config_arg is not None and Path(config_arg) != DEFAULT_CONFIG_DIR:
            raise ValueError(f"{CONFIG_ENV_VAR} is set: --config is refused (environment variable wins)")
        return Path(pinned)
    return Path(config_arg) if config_arg is not None else DEFAULT_CONFIG_DIR


def load_config(directory: Path) -> Config:
    """Load and validate the YAML files of the configuration directory."""
    directory = Path(directory)
    perimeter = _load_yaml(directory / "perimeter_access.yaml")
    routing = _load_yaml(directory / "routing.yaml")
    policy = _load_yaml(directory / "analysis_policy.yaml")
    agents = _load_yaml(directory / "agents.yaml")
    fields_path = directory / "document_fields.yaml"
    document_fields = _load_yaml(fields_path) if fields_path.is_file() else {}
    return Config(
        perimeter=PerimeterConfig(**perimeter),
        routing=RoutingConfig(**routing),
        policy=AnalysisPolicy(**policy),
        agents=AgentsConfig(**agents),
        document_fields=DocumentFieldsConfig(**document_fields),
    )
