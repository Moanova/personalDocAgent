# personalDocAgent

> French version: [README.md](README.md)

Personal local agent for document classification and querying : Python application indexing the documents stored in a private individual or household space (administrative, intellectual and everyday documents) to find, describe and organize them.

Design principles (detailed in `docs/conception/conception.md`, in French): single-file SQLite database, no server; deterministic Python pipeline with agent-driven Mistral steps (OCR, content analysis); file-system access perimeter in deny by default; prompts versioned in the source code.

Coding standards: scripts, classes, methods and variables in English with docstrings and a standard header; project documentation in French; `AGENTS.md` and `README.md` in French, this file is the English README.

![Status: In development](https://img.shields.io/badge/Statut-En%20développement-orange)
![Python: 3.11+](https://img.shields.io/badge/Python-3.11+-blue.svg?logo=python)
![License: AGPL-3.0](https://img.shields.io/badge/License-AGPL--3.0-blue.svg)

## Installation

Prerequisite: [uv](https://docs.astral.sh/uv/) installed. The Python version is pinned in `.python-version` and dependencies are locked in `uv.lock`.

```bash
uv venv
uv sync --locked   # creates .venv/ and installs the project (editable) + the dev group (pytest, pyflakes)
```

After any change to `pyproject.toml`, regenerate the lock file: `uv lock`.

## Usage

Two execution modes: **pipeline** (batch indexing) and **query** (natural-language querying). Both are invoked either through the installed script (`personaldocagent ...`) or `python -m personaldocagent ...`.

### Prerequisites

- The `MISTRAL_API_KEY` environment variable must be set (agent-driven steps: OCR, content analysis, querying).
- Create `config/perimeter_access.yaml` from `config/perimeter_access.yaml.exemple` (this file is gitignored) and fill in `allowed_roots`: a YAML list of the allowed folders, e.g. `allowed_roots: ['C:\Users\you\Documents\pda-corpus']`. `exclusions` (globs, e.g. `'C:\**'`) take priority over allowed roots.

### Perimeter examples (`config/perimeter_access.yaml`)

`allowed_roots` and `exclusions` are **YAML lists** (not comma-separated values). Allowing a folder also allows all its subfolders. An `exclusion` **always wins** over an allowance: an excluded folder is never read, even under an allowed root. In globs, `**` (double star) crosses directories; a single `*` stays within one folder name. By default, anything not allowed is denied.

```yaml
# Example 1: allow one folder and everything it contains
allowed_roots: ['C:\Users\you\Documents\pda-corpus']
exclusions: []
follow_symlinks: false
```

```yaml
# Example 2: allow that same folder, except one of its subfolders
allowed_roots: ['C:\Users\you\Documents\pda-corpus']
exclusions: ['C:\Users\you\Documents\pda-corpus\drafts\**']
follow_symlinks: false
```

```yaml
# Example 3: allow only one folder on the drive
# (deny by default does the rest; if you explicitly exclude the root,
#  use 'C:\' and definitely not 'C:\**': since exclusions win,
#  'C:\**' would also block the allowed folder)
allowed_roots: ['C:\Users\you\Documents\pda-corpus']
exclusions: ['C:\']
follow_symlinks: false
```

### Global options

Placed before the subcommand:

- `--config DIR`: directory of the YAML configuration files (default: `./config`);
- `--base PATH`: path of the SQLite database (default: `data/personaldocagent.db`).

### Commands

| Command | Options | Description |
|---|---|---|
| `init-db` | \u2014 | Create the SQLite database from the schema (`src/personaldocagent/db/schema.sql`). |
| `load-tree` | \u2014 | Load the YAML seed of the classification tree (`config/classification.yaml`). |
| `reclassify` | `--from "A" --to "B" [--deactivate-source]` | Mass reclassification (deterministic, no model call): moves all documents of category `A` to category `B` (labels, not ids), keeping the history (`classification_date`/`valid_to`). `--deactivate-source` also marks the source category inactive (merge). |
| `reclassify-document` | `--doc-id N --to \"B\"` | **Unit** reclassification (T8.5): moves a single document to the target category `B` (label of an active category), keeping the history (`valid_to` on the old current classification; `is_primary` inherited). Idempotent: already in the target → nothing moved. Also exposed in the UI (Operations tab) and as a `query` agent tool (`reclassify_document`), with a double guard. |
| `review` | — | Targeted rework (loop E6): re-analyzes only the documents flagged by `pending_review()` (unknown issuer or confidence below threshold), replays issuer matching and rewrites the record; report "re-analyzed / still pending / failed". |
| `pipeline` | `--analyze` | Index the documents of the allowed perimeter: step 0 acquisition (direct read or Mistral OCR depending on `config/routing.yaml`), step 1 saving of the documents and their extracted text into the database. With `--analyze`: step 2 model-driven content analysis, issuer matching, full record writing and quality report. |
| `query` | `--ask "..."` | Query the collection in natural language; answers are anchored to documents (doc_id + title) and written in the language set by `config/agents.yaml` (`query_answer_language`). Without `--ask`, interactive session (end with `exit`, `quit` or Ctrl-D). History in `data/query_history.json`, query journal in `data/query.log`. **Bounded context memory**: beyond a threshold (number of exchanges or tokens of the last call, `agents.yaml`), the older history is compacted into a thematic summary placed at the top of the history; recent exchanges stay verbatim. |
| `reset-query` | — | Clear the `query` conversation memory (`data/query_history.json` + sidecar `data/query_usage.json`). Idempotent. |
| `forget` | `--doc-id N` | Forget a document: purge the database (cascade, FTS included) and exclude its source file from future re-ingestion (`exclusions:` of `perimeter_access.yaml`, written before deletion); the physical file is never touched. Audit in `data/forget.log`. Also exposed as a `query` agent tool (`forget_document`), with a double guard. |
| `ui` | — | Launch the local Streamlit UI (`app.py`), **bound to 127.0.0.1 only** (`--server.address` accepts only that value; Streamlit has no native authentication). Tabs: Administration (init-db, reset-query, load-tree, validated editing of `config/` files), Operations (pipeline/analysis in background, review, reclassify, reclassify-document (category dropdowns with full paths), forget), Conversation (chat with the query agent), Querying (predefined read-only SQL queries, `config/predefined_queries.json`), Category Tree (tree of active categories with cumulative counts of currently classified documents, documents listed at the leaves). |

> **Note on `document.status`**: the `status` column (`active` / `to_archive` / `to_destroy`) is a lifecycle field reserved for future sorting and purges (records management); no code workflow sets it yet — documents are created `active` and `forget` purges directly.

### Examples

```bash
# 1. Prepare the database and the classification tree
personaldocagent init-db
personaldocagent load-tree

# 2. Index the configured perimeter, with content analysis
personaldocagent pipeline --analyze

# 3. Query the collection
personaldocagent query --ask "What is the amount of my March 2026 EDF invoice?"
personaldocagent query   # interactive session
```

## Security

- **Configuration pinning**: when the `PERSONALDOCAGENT_CONFIG` environment variable is set, it designates the configuration directory and the `--config` option is refused (unless it equals the default `./config`). Resolution order: `PERSONALDOCAGENT_CONFIG` > `--config` > `./config`.
- **Audit journal**: on every launch, the invoked configuration directory and the SHA-256 fingerprints of its YAML files are recorded in `data/config_usage.log`.
- **Limits**: this protects against accidents (a stray `--config` cannot divert the perimeter); the real security boundary remains the operating-system user account.

## Tests

```bash
uv run pytest -q
```

## Structure

- `src/personaldocagent/` : source code (src layout)
- `config/` : external YAML configuration (access perimeter, routing table, analysis policy, agents, document fields `document_fields.yaml`, classification tree seed)
- `tests/` : unit (`unit/`) and integration (`integration/`) tests
- `data/` : SQLite database and logs (gitignored)
- `docs/` : design and project tracking (in French)
- `.python-version` + `uv.lock` : reproducible environment (uv)
- `.github/workflows/` : CI (triggered only on pull requests to `main`)
- `LICENSE` : AGPL-3.0 license
- `NOTICE` : project copyright notice

## Learning content

- Elementary RAG built upon SQLite and FTS5 
- Streamlit Front-end

## License

This project is licensed under **AGPL-3.0** — see [LICENSE](LICENSE); copyright (C) 2026 Thomas Soucheleau, see [NOTICE](NOTICE).