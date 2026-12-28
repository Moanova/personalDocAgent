# personalDocAgent

> English version: [README.en.md](README.en.md)

Agent personnel local de classification et d'interrogation documentaire : applicatif Python indexant les documents stockés sur l'espace privé d'un particulier ou d'un foyer (documents administratifs, intellectuels, courants) pour les retrouver, les décrire et les organiser.

Principes de conception (détaillés dans `docs/conception/conception.md`) : base SQLite fichier unique sans serveur, pipeline déterministe en Python avec étapes agentiques Mistral (OCR, analyse de contenu), périmètre d'accès au système de fichiers en deny by default, prompts versionnés dans le code source.

Standards de codage : scripts, classes, méthodes et variables en anglais avec docstring et en-tête standard ; documentation projet en français ; `AGENTS.md` et `README.md` en français, `README.en.md` pour la version anglaise.

![Status: In development](https://img.shields.io/badge/Statut-En%20développement-orange)
![Python: 3.11+](https://img.shields.io/badge/Python-3.11+-blue.svg?logo=python)
![License: AGPL-3.0](https://img.shields.io/badge/License-AGPL--3.0-blue.svg)

## Installation

Prérequis : [uv](https://docs.astral.sh/uv/) installé. La version de Python est épinglée dans `.python-version` et les dépendances sont verrouillées dans `uv.lock`.

```bash
uv venv
uv sync --locked   # crée .venv/ et installe le projet (éditable) + le groupe dev (pytest, pyflakes)
```

Après chaque modification de `pyproject.toml`, régénérer le lock : `uv lock`.

## Utilisation

Deux modes d'exécution : **pipeline** (indexation par lots) et **query** (interrogation en langage naturel). Les commandes s'invoquent indifféremment via le script installé (`personaldocagent ...`) ou `python -m personaldocagent ...`.

### Prérequis

- La variable d'environnement `MISTRAL_API_KEY` doit être renseignée (étapes agentes : OCR, analyse de contenu, interrogation).
- Créer `config/perimeter_access.yaml` à partir de `config/perimeter_access.yaml.exemple` (ce fichier est gitignoré) et y renseigner `allowed_roots` : liste YAML des dossiers autorisés, par ex. `allowed_roots: ['C:\Users\vous\Documents\pda-corpus']`. Les `exclusions` (globs, ex. `'C:\**'`) sont prioritaires sur les racines autorisées.

### Exemples de périmètre (`config/perimeter_access.yaml`)

`allowed_roots` et `exclusions` sont des **listes YAML** (et non des valeurs séparées par des virgules). Autoriser un dossier autorise aussi tous ses sous-dossiers. Une `exclusion` est **toujours prioritaire** sur une autorisation : un dossier exclu n'est jamais lu, même sous une racine autorisée. Dans les globs, `**` (double étoile) traverse les dossiers ; une seule `*` reste dans un seul nom de dossier. Par défaut, tout ce qui n'est pas autorisé est refusé.

```yaml
# Exemple 1 : autoriser un dossier et tout ce qu'il contient
allowed_roots: ['C:\Users\vous\Documents\pda-corpus']
exclusions: []
follow_symlinks: false
```

```yaml
# Exemple 2 : autoriser ce même dossier, sauf l'un de ses sous-dossiers
allowed_roots: ['C:\Users\vous\Documents\pda-corpus']
exclusions: ['C:\Users\vous\Documents\pda-corpus\brouillons\**']
follow_symlinks: false
```

```yaml
# Exemple 3 : n'autoriser qu'un seul dossier du disque
# (le refus par défaut fait le reste ; si vous excluez explicitement la racine,
#  utilisez 'C:\' et surtout pas 'C:\**' : l'exclusion étant prioritaire,
#  'C:\**' bloquerait aussi le dossier autorisé)
allowed_roots: ['C:\Users\vous\Documents\pda-corpus']
exclusions: ['C:\']
follow_symlinks: false
```

### Options globales

Placées avant la sous-commande :

- `--config DIR` : répertoire des fichiers YAML de configuration (défaut : `./config`) ;
- `--base PATH` : chemin de la base SQLite (défaut : `data/personaldocagent.db`).

### Commandes

| Commande | Options | Description |
|---|---|---|
| `init-db` | — | Crée la base SQLite à partir du schéma (`src/personaldocagent/db/schema.sql`). |
| `load-tree` | — | Charge la graine YAML de l'arbre de classification (`config/classification.yaml`). |
| `reclassify` | `--from "A" --to "B" [--deactivate-source]` | Reclassement en masse (déterministe, sans appel au modèle) : déplace tous les documents de la catégorie `A` vers la catégorie `B` (labels, pas des id), en conservant l'historique (`classification_date`/`valid_to`). `--deactivate-source` marque en plus la source inactive (fusion). |
| `reclassify-document` | `--doc-id N --to \"B\"` | Reclassement **unitaire** (T8.5) : déplace un seul document vers la catégorie cible `B` (label d'une catégorie active), en conservant l'historique (`valid_to` sur l'ancien classement courant ; `is_primary` hérité). Idempotent : déjà dans la cible → aucun déplacement. Également exposé dans l'UI (volet Operations) et comme outil de l'agent `query` (`reclassify_document`), avec double garde. |
| `review` | — | Reprise ciblée (boucle E6) : ré-analyse (étape 2) uniquement les documents signalés par `pending_review()` (émetteur inconnu ou confiance < seuil), rejoue le rapprochement émetteur et réécrit la fiche ; rapport « retraités / encore en attente / échoués ». |
| `pipeline` | `--analyze` | Indexe les documents du périmètre autorisé : étape 0 acquisition (lecture directe ou OCR Mistral selon `config/routing.yaml`), étape 1 sauvegarde des documents et de leur texte extrait dans la base de données. Avec `--analyze` : étape 2 analyse de contenu par le modèle, rattachement des émetteurs, écriture des fiches complètes et rapport de qualité. |
| `query` | `--ask "..."` | Interroge le fonds en langage naturel ; les réponses sont ancrées aux documents (doc_id + titre) et rédigées dans la langue de `config/agents.yaml` (`query_answer_language`). Sans `--ask`, session interactive (fin par `exit`, `quit` ou Ctrl-D). Historique dans `data/query_history.json`, journal des requêtes dans `data/query.log`. **Mémoire de contexte bornée** : au-delà d'un seuil (nombre d'échanges ou tokens du dernier appel, `agents.yaml`), l'historique ancien est compacté en un résumé thématique placé en tête de l'historique ; les échanges récents restent verbatim. |
| `reset-query` | — | Vide la mémoire de conversation de `query` (`data/query_history.json` + sidecar `data/query_usage.json`). Idempotent. |
| `forget` | `--doc-id N` | Oublie un document : purge la base (cascade, FTS comprise) et exclut son fichier source de toute ré-ingestion (`exclusions:` de `perimeter_access.yaml`, écrit avant la suppression) ; le fichier physique n'est jamais touché. Audit dans `data/forget.log`. Également exposé comme outil de l'agent `query` (`forget_document`), avec double garde. |
| `ui` | — | Lance l'interface Streamlit locale (`app.py`), **bornée à 127.0.0.1 uniquement** (`--server.address` n'accepte que cette valeur ; Streamlit n'a pas d'authentification native). Onglets : Administration (init-db, reset-query, load-tree, édition validée des fichiers de `config/`), Operations (pipeline/analyse en arrière-plan, review, reclassify, reclassify-document (listes de catégories avec chemin complet), forget), Conversation (chat avec l'agent d'interrogation), Querying (requêtes SQL prédéfinies en lecture seule, `config/predefined_queries.json`), Category Tree (arborescence des catégories actives avec compteurs cumulatifs de documents au classement courant, documents listés aux feuilles). |

> **Note sur `document.status`** : la colonne `status` (`active` / `to_archive` / `to_destroy`) est un champ de cycle de vie réservé au tri et aux purges futurs (gestion archivistique) ; aucun workflow du code ne la renseigne pour l'instant — les documents sont créés `active` et `forget` purge directement.

### Exemples

```bash
# 1. Préparer la base et l'arbre de classification
personaldocagent init-db
personaldocagent load-tree

# 2. Indexer le périmètre configuré, avec analyse de contenu
personaldocagent pipeline --analyze

# 3. Interroger le fonds
personaldocagent query --ask "Quel est le montant de ma facture EDF de mars 2026 ?"
personaldocagent query   # session interactive
```

## Sécurité

- **Épinglage de la configuration** : si la variable d'environnement `PERSONALDOCAGENT_CONFIG` est définie, elle désigne le répertoire de configuration et l'option `--config` est refusée (sauf si elle vaut la valeur par défaut `./config`). Ordre de résolution : `PERSONALDOCAGENT_CONFIG` > `--config` > `./config`.
- **Journal d'audit** : à chaque lancement, le répertoire de config invoqué et les empreintes SHA-256 de ses fichiers YAML sont consignés dans `data/config_usage.log`.
- **Limites** : il s'agit d'une protection contre les accidents (un `--config` oublié ne détourne pas le périmètre) ; la frontière de sécurité réelle reste le compte utilisateur du système d'exploitation.

## Tests

```bash
uv run pytest -q
```

## Structure

- `src/personaldocagent/` : code source (src layout)
- `config/` : paramétrage externe en YAML (périmètre d'accès, table de routage, politique d'analyse, agents, champs documentaires `document_fields.yaml`, graine de l'arbre de classification)
- `tests/` : tests unitaires (`unit/`) et d'intégration (`integration/`)
- `data/` : base SQLite et journaux (gitignoré)
- `docs/` : conception et suivi de projet
- `.python-version` + `uv.lock` : environnement reproductible (uv)
- `.github/workflows/` : CI (déclenchée uniquement sur les pull requests vers `main`)
- `LICENSE` : licence AGPL-3.0
- `NOTICE` : avis de copyright du projet

## Contenu d'aprentissage

- RAG élémentaire construit sur SQLite et FTS5 
- Front-end Streamlit

## Licence

Ce projet est distribué sous licence **AGPL-3.0** — voir [LICENSE](LICENSE) ; copyright (C) 2026 Thomas Soucheleau, voir [NOTICE](NOTICE).