# Projet personalDocAgent

Ce document suit l'avancement des tâches pour l'implémentation du projet **personalDocAgent**. Il est organisé en **4 colonnes** :
- **À faire** : Tâches non commencées.
- **En cours** : Tâches en cours d'implémentation.
- **En revue** : Tâches prêtes pour une revue ou des tests.
- **Terminé** : Tâches validées.

## Structure du kanban

- **EPICs** : ensemble des tâches de chaque étape du projet avec identifiant et nom de la tâche, et dépendance aux autres tâches
- **Tableau** : colonnes en id uniquement — chaque cellule ne contient que l'identifiant
  (`Tn.n`) ; la description de la tâche figure en « Description des tâches » ci-dessous.
- **Description des tâches** : entrées triées par ordre numérique d'identifiant ; chaque entrée =
  id, nom, objetif, livrables, critères d'acceptation et dépendances déclarées **uniquement sur la tâche dépendante**
  (`**Dépendances** : Tn.n`).
- **Fiche de tâche** : le détail (analyse, décisions, journal, historique et date de passage en
  Terminé) est consigné **uniquement** dans `docs/tasks/Tn.n_*.md`, créée au passage en
  En cours.
- Une tâche ne passe en **En cours** que si ses dépendances sont en **En revue** ou **Terminé**.
- **Terminé** = validée par l'utilisateur (tests exécutés + revue).

---

# EPICs

## E1 — Initialisation du socle technique
Fondations communes à tout le pipeline (cf. `docs/conception/conception.md`, §3, §3bis et §10) : structure du dépôt, base SQLite, arbre de classification, paramétrage externe et contrats d'interface entre modules.

| Tâche | Titre | Dépendances |
|---|---|---|
| T1.1 | Structure du dépôt Python | — |
| T1.2 | Schéma SQLite et index FTS5 | T1.1 |
| T1.3 | Arbre de classification (graine YAML + chargement) | T1.1, T1.2 |
| T1.4 | Configuration externe (périmètre d'accès + table de routage) | T1.1 |
| T1.5 | Contrats d'interface entre modules | T1.2, T1.3, T1.4 |
| T1.6 | Alignement standards de codage | T1.1-T1.5 |
| T1.7 | Environnement de travail reproductible (licence AGPL-3.0, uv.lock + .python-version, CI) | T1.1-T1.6 |


---

## E2 — Étape 0 : acquisition multi-format
Première brique du pipeline (cf. `docs/conception/conception.md` §4 et §5, `modèleTraitement.mmd`) : conversion des documents en texte par lecture directe ou handoff OCR, avant toute analyse. Les textes extraits sont persistés dans `conversion` pour ne jamais re-payer une conversion.

| Tâche | Titre | Dépendances |
|---|---|---|
| T2.1 | Voie lecture directe (TXT, MD, HTML nettoyé, DOCX, ODT) | T1.1, T1.4, T1.5 |
| T2.2 | Voie OCR (mistral-ocr-latest) + persistance dans `conversion` | T1.1, T1.2, T1.5 |
| T2.3 | Orchestration de l'étape 0 dans `pipeline.py` (3 contrôles + découpage des documents longs) | T1.4, T2.1, T2.2 |
| T2.4 | Commande CLI `pipeline` | T2.3 |


---

## E3 — Étape 1 : description formelle et persistance en base
À partir des `AcquisitionResult` de l'étape 0 (E2), écrire en base la fiche formelle minimale de chaque document, de façon déterministe et idempotente : ligne `document` (champs techniques : `source_file` canonique, `date_added`, `status`, `dc_format`) + texte extrait dans `conversion` (FTS5 alimenté par les triggers). Le contrôle duplicata (`is_duplicate` sur `source_file`) devient actif. Les champs issus de l'analyse agentique (titre, date, classement, résumé, émetteur) relèvent de l'EPIC E4.

| Tâche | Titre | Dépendances |
|---|---|---|
| T3.1 | Persistance étape 1 : `persist()` dans `pipeline.py` (`document` + `conversion`, idempotent) | T1.2, T1.5, T2.2, T2.3 |
| T3.2 | Branchement `run(config_dir, base) -> list[WriteResult]` + rapport CLI `pipeline` (acquis / écrits / rejetés) | T2.3, T2.4, T3.1 |
| T3.3 | Tests d'intégration de bout en bout (corpus tmp, 2e run idempotent, FTS) + validation E3 | T3.1, T3.2 |


---

## E4 — Étape 2 agentique : analyse de contenu
Pour chaque texte persisté dans `conversion`, produire via une complétion Mistral (`chat.completions`, prompts versionnés dans `prompts/`) une fiche d'analyse validée (contrat `AnalysisRecord`) : catégorie choisie **parmi les entrées existantes de l'arbre** (export aplati `classification.export_flat` fourni dans le contexte, cf. `conception.md` §4), émetteur candidat, mots-clés plafonnés par `analysis_policy.yaml`, résumé, attributs JSON en `snake_case`, score de confiance. Le rapprochement émetteur et l'écriture complète des tables filles relèvent des EPIC E5/E6.

| Tâche | Titre | Dépendances |
|---|---|---|
| T4.1 | Prompts versionnés + `analyze()` dans `analysis.py` (appel Mistral injectable, parsing JSON, validations) | T1.3, T1.5 |
| T4.2 | Contexte arbre (export aplati `id: label` + politique dans le prompt) et validation de `category_id` parmi les ids fournis | T1.3, T4.1 |
| T4.3 | Branchement `pipeline --analyze` (étapes 0-2, `analyze_base` sur les textes en base) + tests d'intégration | T3.2, T4.1, T4.2 |


---

## E5 — Rapprochement émetteur (boucle de contrôle d'autorité)
Rapprocher l'`issuer_candidate` produit par l'étape 2 (E4) au référentiel `issuer` (cf. `conception.md` §4, `modèleTraitement.mmd` E3A-E3C) : recherche SQL **exacte** (label normalisé) puis **approximative** (LIKE) ; issues `known` / `ambiguous` / `unknown` (contrat `IssuerMatch`). Création d'un nouvel émetteur uniquement après validation : automatique si la confiance ≥ `auto_confidence_threshold` (`analysis_policy.yaml`), sinon file d'attente (`issuer_id` NULL, validation humaine ultérieure). Un émetteur connu renseigne `document.issuer_id`.

| Tâche | Titre | Dépendances |
|---|---|---|
| T5.1 | `match_issuer()` dans `issuers.py` : normalisation + exact puis LIKE → `IssuerMatch` (known/ambiguous/unknown) | T1.2, T1.5 |
| T5.2 | Création idempotente + règle de confiance : `create_issuer`, `resolve_issuer` (auto si confiance ≥ seuil, sinon file d'attente) | T1.2, T4.1, T5.1 |
| T5.3 | Branchement pipeline : rapprochement après étape 2 + `UPDATE document.issuer_id` si connu + rapport CLI (connus/créés/en attente) + TI | T4.3, T5.1, T5.2 |


---

## E6 — Étape 4 : écriture complète, persistance de l'analyse, contrôle qualité
Persister les `AnalysisRecord` de l'étape 2 dans la fiche complète du document (cf. `conception.md` §4 « Écriture », contrat `DocumentRecord` T1.5) : `attributes` JSON + `confidence` (nouvelle colonne) + `dc_title` (repli = nom de fichier), tables filles `document_subject` / `document_description` / `document_category` (insertion idempotente). Puis reprise ciblée (confiance < seuil ou émetteur en attente) et contrôle qualité (statistiques). La colonne `confidence` est ajoutée au schéma avec migration idempotente.

| Tâche | Titre | Dépendances |
|---|---|---|
| T6.1 | `write_record()` (étape 4) + colonne `confidence` (schéma + migration idempotente) | T1.2, T1.5, T3.1, T4.1 |
| T6.2 | Persistance de l'analyse dans le pipeline : `analyze_base(..., persist=True)` + CLI `--analyze` | T4.3, T5.3, T6.1 |
| T6.3 | Reprise ciblée + contrôle qualité : `quality_report()`, `pending_review()` + rapport CLI + TI | T6.2 |


---

## E7 — Mode interrogation (agent conversationnel, lecture seule)
Recherche et question-réponse sur le fonds, distinct du pipeline par lots (cf. `conception.md` §7). L'agent n'a jamais de chemins de fichiers : il orchestre **4 outils en lecture seule** plus **1 outil à effet de bord** (`interrogation/tools.py`, T7.6) puis rédige la réponse. Outils : `search_documents(filters)` (métadonnées), `search_fulltext(expression)` (FTS5 sur `conversion`), `read_document(doc_id)` (texte + description, troncature avec extrait autour des occurrences), `aggregate(restricted_query)` (sommes/comptages sur champs whitelistés, montants via `json_extract` sur `attributes`), `forget_document(doc_id)` (purge base + exclusion du fichier source, double garde, audit `data/forget.log`). Architecture : `chat.complete` + function calling, historique dans une liste Python (persistable JSON), **ancrage obligatoire** des réponses (doc_id + titre), journalisation des requêtes.

| Tâche | Titre | Dépendances |
|---|---|---|
| T7.1 | `interrogation/tools.py` v0.2.0 : les 4 outils lecture seule (SQL/FTS5/whitelist JSON) | T1.2, T1.5, T3.1, T6.1 |
| T7.2 | `interrogation/agent.py` v0.2.0 : boucle `ask()` (function calling, historique local persistable, prompt d'ancrage, journal), client injectable | T7.1, T4.1 |
| T7.3 | CLI `query` (`--ask` one-shot + REPL interactif) + tests ; `test_cli.py` mis à jour (query n'est plus `NotImplementedError`) | T7.2, T2.4 |
| T7.4 | Gestion de la mémoire de contexte de l'agent d'interrogation (purge/compaction de `data/query_history.json`, borne de l'historique réinjecté à chaque appel API) | T7.2, T7.3 |
| T7.5 | Correctif : filtre par catégorie de `search_documents` restreint au classement courant (`valid_to IS NULL`) + alignements documentaires des modèles Mermaid (noms réels en base, références d'étapes E5A/E6/E7) | T7.1, T8.2 |
| T7.6 | Oubli d'un document par `doc_id` : purge en cascade de la base (fichier jamais touché) + exclusion unitaire dans `perimeter_access.yaml` ; CLI `forget` + outil agent `forget_document` | T1.4, T7.3 |


## E8 — Complément de la fiche documentaire et arbitrage P2
Compléter les champs et tables non renseignés en l'état du code (`document` : `dc_date`, `dc_type`, `dc_identifier`, `dc_language`, `dc_rights`, `reference` ; `issuer.linked_category` ; table `document_agent`) et arbitrer le lien avec la priorité P2 de `conception.md` §8 (extraction typée). **Choix acté : pas de recherche sémantique par embeddings dans cette version du projet.**

| Tâche | Titre | Dépendances |
|---|---|---|
| T8.1 | Remplissage des champs non renseignés de `document`/`issuer` et de la table `document_agent` (décision étape 1 formelle vs contrat étape 2 ; lien avec P2) | T3.1, T6.2 |
| T8.2 | Reclassement en masse des documents (opération courante prévue par `conception.md` §3.5/§9.4 ; appui sur `category.active` et la catégorie « Non classé ») | T1.3, T6.1 |
| T8.3 | Commande CLI de reprise ciblée (boucle E6 du `modèleTraitement.mmd` : relancer l'analyse des documents signalés par `pending_review()`) | T4.3, T6.3 |
| T8.4 | Sécurisation du chargement de la config : épinglage par variable d'environnement + audit (journalisation déjà en place) | T1.4 |
| T8.5 | Reclassification d'un document unitaire (`doc_id` → catégorie cible), commande purement programmatique (étude/conception) | T8.2 |
| T8.6 | Unicité du rattachement primaire par document : `is_primary=1` unique parmi les classements courants (`valid_to IS NULL`), rétrogradation des anciennes valeurs à 0 | T6.1, T8.2 |


## E9 — UI locale d'administration et d'utilisation (Streamlit)
Interface simple en local (Streamlit) pour administrer et utiliser l'application : initialisation de la base, édition de la configuration, lancement du pipeline/analyse, interrogation en langage naturel, requêtes SQL prédéfinies en lecture seule. **Choix actés** : connexion SQLite ouverte/fermée à chaque opération (pas de cache Streamlit, pas de connexion globale entre les réexécutions) ; lancement en local uniquement (`127.0.0.1`, aucune exposition réseau) ; appels API Mistral en thread d'arrière-plan avec progression.

| Tâche | Titre | Dépendances |
|---|---|---|
| T9.1 | UI Streamlit : init base, édition config, lancement analyse, chat d'interrogation, SQL prédéfinies | T4.3, T7.3, T8.4 |
| T9.2 | Retours de test de l'UI Streamlit (améliorations d'UI + correctifs d'exécution) | T9.1 |
| T9.3 | Volet « Category Tree » : hiérarchie des catégories en expanders imbriqués (compteurs de documents, liste des documents aux feuilles) | T9.2 |
| T9.4 | Listes déroulantes de catégories avec niveaux matérialisés (chemin complet « Racine › … › Label ») | T9.3, T8.5 |


## E10 — Revue de code (qualité et factorisation)
Revue transversale de la base de code (`src/personaldocagent/`, `app.py`, `tests/`) : étudier si des factorisations sont nécessaires (duplications, responsabilités à clarifier, helpers à extraire) et les appliquer si oui, sans régression (`pyflakes src` clean, suite de tests verte). Demandée avant l'implémentation de T9.3.

| Tâche | Titre | Dépendances |
|---|---|---|
| T10.1 | Revue de code : étude des factorisations nécessaires et application si oui | T9.2 |


---

# Tableau du kanban

## À faire
T9.4


## En cours


## En revue
T8.6


## Terminé

## Terminé
T1.1
T1.2
T1.3
T1.4
T1.5
T1.6
T1.7
T2.1
T2.2
T2.3
T2.4
T3.1
T3.2
T3.3
T4.1
T4.2
T4.3
T5.1
T5.2
T5.3
T6.1
T6.2
T6.3
T7.1
T7.2
T7.3
T7.4
T7.5
T7.6
T8.1
T8.2
T8.3
T8.4
T8.5
T9.1
T9.2
T9.3
T10.1


---

# Description des tâches

> Tâches triées par ordre numérique d'identifiant. L'état d'avancement de chaque tâche est indiqué dans le tableau ci-dessus.


## T1.1 — Structure du dépôt Python
- **Objectif** : poser l'arborescence, le packaging et les dépendances du projet.
- **Livrables** : `pyproject.toml` (dépendances `mistralai`, `beautifulsoup4`, `python-docx`, `odfpy` ; dev `pytest`), src layout `src/personaldocagent/`, `README.md`, `tests/` avec `conftest.py`, `unit/` et `integration/`, `config/` pour les YAML externes, `data/` (déjà gitignoré) pour la base SQLite et les journaux.
- **Arborescence cible** :
  ```
  src/personaldocagent/
  ├── __init__.py
  ├── __main__.py            # point d'entrée CLI
  ├── cli.py
  ├── config.py              # chargement/validation des YAML externes
  ├── perimeter.py           # évaluation des chemins (deny by default)
  ├── routing.py             # table de routage + contrôles format/duplicata
  ├── contracts.py           # dataclasses d'interface entre modules
  ├── db/
  │   ├── __init__.py
  │   ├── schema.sql         # 8 tables + index FTS5
  │   └── connection.py
  ├── classification.py      # graine YAML -> table categorie, export aplati
  ├── acquisition/
  │   ├── __init__.py
  │   ├── direct_read.py # TXT, MD, HTML, DOCX, ODT
  │   └── ocr.py             # handoff Mistral OCR, persistance dans conversion
  ├── pipeline.py            # orchestration des étapes 0-7
  ├── analysis.py             # étape 2 agentique (prompts + function calling)
  ├── issuers.py           # rapprochement exact puis approximatif
  ├── interrogation/
  │   ├── __init__.py
  │   ├── tools.py          # 4 outils en lecture seule
  │   └── agent.py           # chat.completions, historique maintenu localement
  └── prompts/               # prompts versionnés dans le code
  ```
- **Critères d'acceptation** : installation éditable OK, `python -m pytest` s'exécute, `python -m personaldocagent --help` répond.
- **Dépendances** : aucune.

## T1.2 — Schéma SQLite et index FTS5
- **Objectif** : créer le schéma de la base (fichier unique SQLite, sans serveur) à partir de `docs/conception/modèleDonnées.mmd`.
- **Livrables** : `db/schema.sql` (tables `document`, `document_agent`, `document_subject` (`document_sujet`), `document_description`, `category` (`categorie`), `document_category` (`document_categorie`), `issuer` (`emetteur`), `conversion`, clés étrangères et index), table virtuelle FTS5 sur `conversion(texte_extrait)` pour `search_fulltext`, `db/connection.py` (`init_db`, connexion contextuelle).
- **Critères d'acceptation** : création d'une base from scratch, intégrité référentielle, requête FTS5 fonctionnelle, tests unitaires au minimum.
- **Dépendances** : T1.1.

## T1.3 — Arbre de classification (graine YAML + chargement)
- **Objectif** : rendre l'arbre de classement opérationnel avant tout traitement (cf. `conception.md` §4 : « l'arbre doit exister avant le premier traitement »).
- **Livrables** : `config/classification.yaml` (transposition de `docs/conception/classificationInitiale.md`, catégorie « Non classé » incluse), `classification.py` (chargement YAML → table `category` (`categorie`) avec `parent_id`, `depth` (`profondeur`), `active` (`actif`) ; export aplati pour le contexte de l'agent).
- **Critères d'acceptation** : arbre chargé depuis le YAML, profondeurs correctes, export aplati généré, rechargement idempotent.
- **Dépendances** : T1.1, T1.2.

## T1.4 — Configuration externe (périmètre d'accès + table de routage)
- **Objectif** : externaliser le paramétrage exigé par `conception.md` §3bis (périmètre d'accès au système de fichiers) et §5 (table de routage).
- **Livrables** : `config/perimeter_access.yaml` (racines autorisées, exclusions glob, `suivre_liens_symboliques: false`) + `perimeter.py` (résolution canonique realpath, deny by default, ordre exclusion > autorisation, journalisation des rejets) ; `config/routing.yaml` (extension/MIME → voie `lecture_directe` ou `ocr`) + contrôles format et duplicata dans `routing.py`.
- **Critères d'acceptation** : un chemin hors périmètre est rejeté et journalisé sans être lu ; une extension inconnue est rejetée ; une exclusion prime sur une autorisation.
- **Dépendances** : T1.1.

## T1.5 — Contrats d'interface entre modules
- **Objectif** : définir les entrées/sorties de chaque étape du pipeline (point 4 des « prochaines étapes de conception », `conception.md` §10).
- **Livrables** : `contracts.py` (dataclasses + type hints, sans dépendance ajoutée) décrivant les objets échangés : résultat d'acquisition, fiche d'analyse (catégorie, émetteur candidat, mots-clés, résumé, attributs JSON), résultat d'écriture.
- **Critères d'acceptation** : chaque module du socle importe ses contrats depuis `contracts.py` ; tests de sérialisation des contrats.
- **Dépendances** : T1.2, T1.3, T1.4.

## T1.6 — Alignement standards de codage
- **Objectif** : appliquer les standards à toute l'arborescence : en-tête standardisé sur chaque script, docstrings et commentaires en anglais sur tous les scripts/classes/méthodes, identifiants (modules, classes, méthodes, variables) en anglais, `README.md` en français + `README.en.md`, docs projet en français, libellés de classification en français.
- **Livrables** : renommage des modules (`perimeter.py`, `routing.py`, `issuers.py`, `analysis.py`, `db/connection.py`, `acquisition/direct_read.py`, `interrogation/tools.py`), des fonctions/classes/contrats en anglais, des clés YAML de config en anglais (`allowed_roots`, `follow_symlinks`, `label`/`children` pour la classification), en-tête standard sur tous les scripts, `README.en.md`.
- **Choix acté** : le schéma SQL (tables/colonnes) est anglicisé (`issuer`, `category`, `source_file`, `status`…) ; les équivalents français sont conservés entre parenthèses dans `docs/conception/conception.md` et `docs/conception/modèleDonnées.mmd`.
- **Critères d'acceptation** : `python -m pytest` passe intégralement après renommage.
- **Dépendances** : T1.1-T1.5.

## T1.7 — Environnement de travail reproductible (licence, uv, CI)
- **Objectif** : doter le dépôt d'une licence, d'un environnement de développement reproductible et d'une CI limitée à la fusion `dev` → `main`.
- **Livrables** : `LICENSE` (AGPL-3.0) + `NOTICE` (copyright) + champ `license` de `pyproject.toml` ; `.python-version` (version Python épinglée) + `uv.lock` (`uv lock`) + groupe `dev` (`pytest`, `pyflakes`) dans `pyproject.toml` ; `.github/workflows/ci.yml` déclenché uniquement sur `pull_request` vers `main` (fusion `dev` → `main`) + `workflow_dispatch` : `uv venv`, `uv sync --no-install-project --locked`, `compileall -q src`, `pyflakes src`, `PYTHONPATH=src pytest tests/ -q` ; `AGENTS.md` et `kanban.md` rendus cohérents avec l'état du dépôt ; `README.md`/`README.en.md` (installation uv, tests, badge et section licence) ; fiche `docs/tasks/T1.7_environnement_travail.md`.
- **Critères d'acceptation** : `uv sync --locked` OK, `.venv/bin/python -m pyflakes src` clean, `.venv/bin/python -m pytest tests/ -q` vert, workflow CI valide et sans déclenchement sur `push`.
- **Dépendances** : T1.1-T1.6.

## T2.1 — Voie lecture directe
- **Objectif** : convertir en texte les formats lisibles sans appel API (cf. `conception.md` §5 : TXT, Markdown, HTML, DOCX, ODT).
- **Livrables** : `acquisition/direct_read.py` — `read_direct(path) -> AcquisitionResult` ; dispatch par extension ; TXT/MD lus en UTF-8 ; HTML nettoyé via BeautifulSoup (texte du document, scripts et styles exclus) ; DOCX via python-docx (paragraphes et tableaux) ; ODT via odfpy ; `model=None` (pas de modèle), `source_file` en chemin canonique, `conversion_date` en ISO 8601 UTC.
- **Critères d'acceptation** : les 5 extensions produisent un `AcquisitionResult` au contrat respecté ; aucun appel réseau ; tests unitaires autonomes (fixtures `tmp_path`).
- **Dépendances** : T1.1, T1.4, T1.5.

## T2.2 — Voie OCR et persistance
- **Objectif** : convertir PDF et images via `mistral-ocr-latest` (Markdown par page avec score de confiance) et persister le texte extrait dans `conversion` (cf. `conception.md` §6 et §9.5).
- **Livrables** : `acquisition/ocr.py` — `convert(path) -> AcquisitionResult` (`model="mistral-ocr-latest"`) ; helper d'insertion dans `conversion` (clé primaire `doc_id` + `model`, insertion idempotente) appelé lors de l'écriture de la fiche document.
- **Critères d'acceptation** : appel API mocké en test ; une conversion persistée est relue sans nouvel appel ; le retraitement d'un même document ne re-déclenche pas l'OCR.
- **Dépendances** : T1.1, T1.2, T1.5.

## T2.3 — Orchestration de l'étape 0
- **Objectif** : enchaîner les trois contrôles déterministes de T1.4 puis la bonne voie de conversion, avec découpage des documents longs (cf. `conception.md` §4).
- **Livrables** : `pipeline.py` — `run(config_dir, root)` itère `iter_allowed_files`, applique `run_step0_checks` (rejets journalisés sans lecture du fichier), dispatche vers `read_direct` ou `ocr.convert` selon la route, découpe les textes dépassant la taille de chunk fixée, retourne la liste des `AcquisitionResult`.
- **Critères d'acceptation** : fichier hors périmètre / format inconnu / duplicata sauté et journalisé sans être lu ; fichier accepté produit un résultat de la bonne voie ; texte long découpé en segments.
- **Dépendances** : T1.4, T2.1, T2.2.

## T2.4 — Commande CLI `pipeline`
- **Objectif** : rendre la sous-commande `pipeline` de `cli.py` fonctionnelle.
- **Livrables** : branchement de `cli.py` sur `pipeline.run` (`--config`, `--base`) avec rapport des résultats (acceptés / rejetés et raisons).
- **Critères d'acceptation** : `python -m personaldocagent pipeline --config config --base data/personaldocagent.db` s'exécute sur un petit corpus de test.
- **Dépendances** : T2.3.

## T3.1 — Persistance étape 1 (`persist`)
- **Objectif** : écrire en base, de façon déterministe et idempotente, la fiche formelle minimale d'un document acquis.
- **Livrables** : `pipeline.py` — `persist(conn, result: AcquisitionResult) -> WriteResult` : si `source_file` déjà présent → `WriteResult(written=False, reason="duplicate")` ; sinon insertion dans `document` (`source_file` canonique, `date_added` ISO 8601 UTC, `status='active'`, `dc_format` = MIME déduit de l'extension via `_MIME_BY_EXT`, repli `application/octet-stream`), puis `save_conversion(conn, doc_id, result)` avec `model = result.model or result.route` (colonne NOT NULL), retour `WriteResult(doc_id, written=True)` ; `IntegrityError` → `written=False, reason="duplicate"`.
- **Critères d'acceptation** : TU-21 à TU-24 (champs déterministes, idempotence, FTS alimenté, mapping MIME).
- **Dépendances** : T1.2, T1.5, T2.2, T2.3.

## T3.2 — Branchement `run` + rapport CLI
- **Objectif** : enchaîner étape 0 + persistance en respectant le contrat du squelette `run(...) -> list[WriteResult]` (testé dans `test_contracts.py`).
- **Livrables** : `pipeline.py` — `run(config_dir, base) -> list[WriteResult]` (charge la config, `init_db`, boucle sur les `allowed_roots` : `acquire` puis `persist` de chaque résultat) ; `cli.py` — branche `pipeline` sur `run`, rapport : acquis, écrits, doublons, rejets journalisés.
- **Critères d'acceptation** : TU-25 à TU-27 ; un 2e run rejette les doublons à l'étape 0 (`duplicate` journalisé, rien acquis, base inchangée).
- **Dépendances** : T2.3, T2.4, T3.1.

## T3.3 — Tests d'intégration bout en bout + validation E3
- **Objectif** : valider l'EPIC E3 de bout en bout sur un corpus temporaire.
- **Livrables** : `tests/integration/test_pipeline_persist.py` — TI-05 : corpus tmp (txt, html, `.xyz`, `.docx` corrompu) → 2 documents écrits, `conversion` + FTS5 interrogeables, rejets journalisés (`unsupported_format`, `conversion_failed`), 2e run idempotent (0 écrit).
- **Critères d'acceptation** : TI-05 passe, `python -m pytest` vert, E3 déplacée « En revue ».
- **Dépendances** : T3.1, T3.2.

## T4.1 — Prompts versionnés + `analyze()` (parsing/validation)
- **Objectif** : produire une fiche d'analyse validée à partir d'un texte extrait, via une complétion Mistral (cf. `conception.md` §6 : agents éphémères, prompts versionnés dans le code).
- **Livrables** : `prompts/` (prompt système + template utilisateur, versionnés, en anglais) ; `analysis.py` — `analyze(text, categories, policy, client=None) -> AnalysisRecord` : client Mistral paresseux (`MISTRAL_API_KEY`, injectable pour les tests), appel `chat.completions` avec réponse JSON exigée, parsing + validations déterministes : catégorie présente dans l'arbre, `len(keywords) <= policy.max_keywords` (`AnalysisRecord.validate`), clés d'`attributes` en `snake_case` (`policy.json_naming_convention`), `0 <= confidence <= 1` ; toute violation → `ValueError`.
- **Critères d'acceptation** : TU-28 à TU-33 (client mocké, zéro appel réseau).
- **Dépendances** : T1.3, T1.5.

## T4.2 — Contexte arbre + validation de `category_id`
- **Objectif** : contraindre le choix de catégorie aux entrées existantes de l'arbre (« choix contraint parmi les entrées existantes, fournies dans le contexte », `conception.md` §4). L'export aplati `export_flat` est au format `id: label` indenté : le modèle renvoie le `category_id`, validé contre les ids fournis.
- **Livrables** : construction du prompt avec `classification.export_flat(conn)` + politique (`max_keywords`, `json_naming_convention`) ; parsing des ids de l'export (`category_ids_from_export`) ; id inconnu → rejet `ValueError` ; vérification `active=1` en base.
- **Critères d'acceptation** : TU-30, TU-32 (le prompt transmis contient bien l'arbre aplati et la politique).
- **Dépendances** : T1.3, T4.1.

## T4.3 — Branchement `pipeline --analyze` + tests d'intégration
- **Objectif** : enchaîner l'analyse (étape 2) après la persistance (étapes 0-1), sur les textes déjà en base.
- **Livrables** : `pipeline.py` — `analyze_base(config_dir, base, client=None) -> list[AnalysisRecord]` (jointure `document`/`conversion`, texte découpé via `chunk_text` si long, `analyze` par document) ; `cli.py` — option `--analyze` sur la sous-commande `pipeline` (rapport : N analysés).
- **Critères d'acceptation** : TI-06 ; `pipeline --analyze` sur corpus tmp avec client fake.
- **Dépendances** : T3.2, T4.1, T4.2.

## T5.1 — `match_issuer()` (exact puis approximatif)
- **Objectif** : rapprocher un candidat émetteur au référentiel `issuer` (recherche SQL exacte puis LIKE, `conception.md` §4).
- **Livrables** : `issuers.py` — `match_issuer(conn, candidate) -> IssuerMatch` : normalisation (espaces/casse) ; hit exact → `known` ; LIKE : 1 hit → `known`, plusieurs → `ambiguous` (`proposed_label=candidate`), 0 → `unknown`.
- **Critères d'acceptation** : TU-34 à TU-37.
- **Dépendances** : T1.2, T1.5.

## T5.2 — Création d'émetteur et règle de confiance
- **Objectif** : créer un émetteur proprement, sans prolifération de quasi-doublons (« EDF » / « EDF SA »), selon le réglage de confiance (`conception.md` §4 : automatique si confiance élevée, validé sinon).
- **Livrables** : `issuers.py` — `create_issuer(conn, label, linked_category=None) -> int` (idempotent, `label UNIQUE`) ; `resolve_issuer(conn, match, candidate, confidence, policy) -> IssuerMatch` : `known` → inchangé ; `unknown` + confiance ≥ `policy.auto_confidence_threshold` → création automatique puis `known` ; sinon reste `unknown` (file d'attente : `issuer_id` NULL).
- **Critères d'acceptation** : TU-38 (seuil haut/bas, idempotence).
- **Dépendances** : T1.2, T4.1, T5.1.

## T5.3 — Branchement pipeline + rapport
- **Objectif** : enchaîner le rapprochement après l'étape 2 et renseigner `document.issuer_id` quand l'émetteur est connu.
- **Livrables** : `pipeline.py` — après `analyze_base`, pour chaque couple (doc_id, AnalysisRecord) : `match_issuer` + `resolve_issuer` (confiance du record, policy) + `UPDATE document SET issuer_id` si `known` ; `cli.py` — rapport « issuers: K known, C created, P pending » ; tests TI-07.
- **Critères d'acceptation** : TI-07 (émetteur connu renseigné, inconnu en attente avec `issuer_id` NULL).
- **Dépendances** : T4.3, T5.1, T5.2.

## T6.1 — `write_record()` (étape 4) + colonne `confidence`
- **Objectif** : écrire la fiche complète d'un document analysé (contrat `DocumentRecord`).
- **Livrables** : `db/schema.sql` — colonne `confidence REAL` sur `document` ; `db/connection.py` — migration idempotente (`PRAGMA table_info` + `ALTER TABLE` si absente) ; `pipeline.py` — `write_record(conn, doc_id, record: AnalysisRecord) -> WriteResult` : `UPDATE document` (`dc_title` repli = nom de fichier, `attributes` = JSON, `confidence`), `INSERT OR IGNORE` dans `document_subject`, `document_description`, `document_category` (`is_primary=1`, `classification_date` ISO).
- **Critères d'acceptation** : TU-42 à TU-44 (tables filles + JSON + confiance, idempotence, migration).
- **Dépendances** : T1.2, T1.5, T3.1, T4.1.

## T6.2 — Persistance de l'analyse dans le pipeline
- **Objectif** : écrire chaque analyse dès l'étape 2, sans réappeler l'API.
- **Livrables** : `pipeline.py` — `analyze_base(..., persist=False)` ; si `persist=True`, `write_record(conn, doc_id, record)` après résolution émetteur ; `cli.py` — `pipeline --analyze` passe `persist=True`.
- **Critères d'acceptation** : 2e run sans doublon de lignes filles ; TI-08.
- **Dépendances** : T4.3, T5.3, T6.1.

## T6.3 — Reprise ciblée + contrôle qualité
- **Objectif** : identifier les documents à retraiter et produire des statistiques (cf. `modèleTraitement.mmd` E6/E7).
- **Livrables** : `pipeline.py` — `quality_report(conn, policy) -> dict` (totaux, par statut, par catégorie, émetteurs en attente, confiance < seuil) et `pending_review(conn, policy) -> list[int]` (doc_id avec `issuer_id` NULL ou `confidence` < seuil) ; `cli.py` — ligne « Quality: ... » après `--analyze`.
- **Critères d'acceptation** : TU-45 + TI-08.
- **Dépendances** : T6.2.

## T7.1 — Les 4 outils lecture seule (`interrogation/tools.py`)
- **Objectif** : exposer à l'agent 4 outils strictement read-only sur la base (jamais de chemins de fichiers).
- **Livrables** : `tools.py` v0.2.0 — `search_documents(conn, filters: SearchFilters)` (catégorie/émetteur/dates/type/statut/mot-clé), `search_fulltext(conn, expression)` (FTS5 MATCH sur `conversion_fts`, doc_id + extrait), `read_document(conn, doc_id)` (texte extrait + description, troncature des textes longs avec extrait autour des occurrences), `aggregate(conn, restricted_query)` (sommes/comptages sur champs whitelistés uniquement ; montants via `json_extract(attributes, ...)` ; champ non whitelisté → rejet).
- **Critères d'acceptation** : TU-46 à TU-49.
- **Dépendances** : T1.2, T1.5, T3.1, T6.1.

## T7.2 — Agent d'interrogation (`interrogation/agent.py`)
- **Objectif** : boucle conversationnelle `chat.complete` + function calling, historique maintenu localement (persistable JSON), réponses ancrées (doc_id + titre), requêtes journalisées.
- **Livrables** : `agent.py` v0.2.0 — `ask(question, history=None, conn=None, client=None) -> str` : déclaration des 4 outils au modèle, dispatch des tool_calls vers `tools.py`, boucle jusqu'à réponse texte finale ; prompt système versionné (`prompts/query.py`) imposant l'ancrage doc_id+titre ; historique liste Python + `save_history`/`load_history` (JSON) ; journal des questions/réponses ; client injectable (tests hors ligne).
- **Critères d'acceptation** : TU-50 à TU-52.
- **Dépendances** : T7.1, T4.1.

## T7.3 — CLI `query`
- **Objectif** : rendre la commande `query` fonctionnelle (one-shot `--ask "..."` + REPL interactif sans argument).
- **Livrables** : `cli.py` v0.7.0 — branche `query` (charge config/base, client paresseux, boucle REPL ou one-shot, historique persistée dans `data/query_history.json`) ; `tests/unit/test_cli.py` mis à jour (`query` n'est plus `NotImplementedError`).
- **Critères d'acceptation** : TI-09 (CLI query avec client fake sur base seedée) ; `python -m personaldocagent query --ask "..."`.
- **Dépendances** : T7.2, T2.4.

## T7.4 — Gestion de la mémoire de contexte de l'agent d'interrogation
- **Objectif** : borner la croissance de l'historique de conversation (`data/query_history.json`), réinjecté intégralement à chaque appel API dans `ask()` (`interrogation/agent.py`) : purge/compaction automatique (ex. conservation des N derniers échanges, résumé, ou option CLI de reset), pour éviter le dépassement de la fenêtre de contexte du modèle et l'ancrage sur un contexte périmé. Constat utilisateur 2026-12-10 (séance 47) : en l'état, aucune purge ni compaction ; `MAX_TURNS = 10` ne borne que les tours d'outils par question.
- **Livrables** : décision tracée (stratégie de compaction), code + tests (`interrogation/agent.py`, `cli.py`), doc.
- **Critères d'acceptation** : l'historique réinjecté reste borné (nombre de messages et/ou taille), `pytest` vert, comportement de reset documenté.
- **Dépendances** : T7.2, T7.3.

## T7.5 — Filtre catégorie sur le classement courant + alignements documentaires des modèles Mermaid
- **Objectif** : corriger le filtre par catégorie de `search_documents` (`interrogation/tools.py:30`) pour qu'il ne matche que le **classement courant** (`document_category.valid_to IS NULL`), conformément à la convention du reste de l'application (T8.2) — sinon une recherche par catégorie inclut les classements historiques après un `reclassify`. Alignements documentaires mineurs demandés en même temps : `docs/conception/modèleDonnées.mmd` — nommage des tables et colonnes aligné sur les noms réels en base (`category`, `document_subject`, `document_category`, `issuer`, `source_file`, `date_added`, `status`, etc.) ; `docs/conception/modèleTraitement.mmd` — référence de l'étape ajoutée dans le texte descriptif des nœuds E5A, E6, E7 (pattern « Etape N - ... »).
- **Livrables** : correctif `interrogation/tools.py` + TU-76 (`tests/plan_tests.md`, `tests/unit/test_query_tools.py`) ; les deux fichiers `.mmd` alignés.
- **Critères d'acceptation** : après reclassement (ligne historique clôturée), une recherche par l'ancienne catégorie ne renvoie plus le document ; `pytest` vert, `pyflakes src` clean.
- **Dépendances** : T7.1, T8.2.

## T7.6 — Oubli d'un document (purge base + exclusion unitaire), CLI et outil agent
- **Objectif** : permettre d'« oublier » un document déjà ingéré, identifié par son `doc_id` : purger toute référence en base (ligne `document` + tables filles + `conversion`/FTS par cascade) **sans jamais toucher au fichier physique** (application en lecture seule sur le système de fichiers), et enregistrer l'exclusion unitaire du fichier (son `source_file` canonique dans `exclusions:` de `perimeter_access.yaml`) pour empêcher toute ré-ingestion au prochain `pipeline`. Exposable en CLI (`forget --doc-id N`) et comme outil de l'agent conversationnel (`forget_document(doc_id=...)`).
- **Décisions actées** (séance 49) : paramètre = `doc_id` uniquement (fichier non ingéré → exclusion manuelle YAML) ; purge complète, pas d'archivage, pas de statut, responsabilité utilisateur ; exclusion écrite **avant** la suppression (pas de fenêtre de résurrection), une entrée exacte par document, journalisée ; outil agent avec double garde (règle prompt système + vérification que le `doc_id` apparaît dans un message `user` de l'historique) et journal d'audit `data/forget.log` ; idempotent (doc_id inconnu → erreur, exclusion déjà présente → pas de doublon) ; le contrat E7 « 4 outils lecture seule » évolue (5ᵉ outil à effet de bord, `conception.md` §7 à mettre à jour).
- **Livrables** : cœur `forget_document(conn, config_dir, doc_id)` (lecture ligne → écriture exclusion → DELETE cascade → rapport), CLI `forget --doc-id`, outil agent + `TOOL_SPECS` + garde dans `ask()`, audit `data/forget.log`, TU/TI + `tests/plan_tests.md`, README, `conception.md` §7, fiche.
- **Critères d'acceptation** : purge cascade complète testée (FTS incluse) ; exclusion écrite, journalisée et effective (fichier non ré-ingéré au prochain `pipeline`) ; idempotence ; garde outil testée (doc_id non mentionné par l'utilisateur → refus) ; `pytest` vert, `pyflakes src` clean.
- **Dépendances** : T1.4, T7.3.

## T8.1 — Champs non renseignés de `document`/`issuer` et table `document_agent`
- **Objectif** : décider puis implémenter le remplissage des colonnes et tables jamais renseignées en l'état du code — `document` : `dc_date`, `dc_type`, `dc_identifier`, `dc_language`, `dc_rights`, `reference` ; `issuer.linked_category` ; table `document_agent` (rôles creator/contributor hors émission : destinataire, tiers mentionnés, cf. `conception.md` §3.2) — et arbitrer le lien avec la priorité P2 de `conception.md` §8 (extraction typée par catégorie, ancrée sur `attributes`/`reference`). **Choix acté** : pas de recherche sémantique par embeddings (P2 parallèle) dans cette version du projet.
- **Livrables** : décision tracée (compléter l'étape 1 « description formelle » et/ou élargir le contrat `AnalysisRecord` de l'étape 2 — cf. fiche T3.1 « dc_date renseignée plus tard par l'analyse E4 » vs périmètre livré de T4.1), code + tests, mise à jour de `conception.md` si la décision fait évoluer le périmètre.
- **Critères d'acceptation** : chaque champ/table a un mode de remplissage implémenté et testé, ou un report explicite et tracé ; `pytest` vert.
- **Dépendances** : T3.1, T6.2.

## T8.2 — Reclassement en masse des documents
- **Objectif** : doter l'application d'une opération de reclassement en masse, prévue comme « opération courante attendue » (`conception.md` §3.5) et « à prévoir » (§9.4) : reclasser en bloc les documents d'une catégorie vers une autre (ou vers « Non classé »), en s'appuyant sur `category.active` (fusion/renommage sans perte d'historique) et sur la table `document_category` (une catégorie principale par document, `is_primary`).
- **Livrables** : fonction/commande de reclassement en masse (ex. `document` d'une catégorie source vers une catégorie cible, avec rapport des documents déplacés), tests unitaires + intégration, mise à jour de la doc si besoin.
- **Critères d'acceptation** : reclassement idempotent, historique conservé (`classification_date` tracée), aucun document perdu (catégorie « Non classé » comme filet), `pytest` vert.
- **Dépendances** : T1.3, T6.1.

## T8.3 — Commande CLI de reprise ciblée
- **Objectif** : rendre opérationnelle la boucle E6 du `modèleTraitement.mmd` (`E6 --> E3A`, « Reprise ciblée : documents à faible confiance ou en attente ») : détecter via `pending_review()` les documents à retraiter (`issuer_id` NULL ou `confidence < auto_confidence_threshold`), relancer l'étape 2 (analyse) sur ces seuls documents puis réécrire la fiche (étape 4), avec rapport. Aujourd'hui seule la détection existe (T6.3) ; aucun déclencheur n'est implémenté.
- **Livrables** : `pipeline.py` — fonction de reprise (ex. `review_base(config_dir, base, client=None)`) qui boucle `pending_review` → `analyze` → `write_record` + rapprochement émetteur ; `cli.py` — commande dédiée (ex. `pipeline --review` ou sous-commande `review`) avec rapport (N documents retraités, encore en attente) ; tests unitaires + intégration (client fake) ; doc.
- **Critères d'acceptation** : seuls les documents signalés sont ré-analysés (pas de ré-analyse du reste), opération idempotente (2e run = aucun retraitement si plus rien n'est en attente), rapport CLI cohérent avec `quality_report`, `pytest` vert.
- **Dépendances** : T4.3, T6.3.

## T8.4 — Sécurisation du chargement de la configuration
- **Objectif** : prémunir l'application contre un détournement du périmètre d'accès via l'option `--config` (un config alternatif permettrait d'autoriser des dossiers exclus par la vraie config, et d'envoyer leur contenu à l'API Mistral). Livré en partie : **journalisation à chaque lancement** du répertoire de config invoqué + empreintes SHA-256 des YAML dans `data/config_usage.log` (`log_config_usage()`, commit 89fc92b). Reste à faire : mécanisme de **référence par variable d'environnement** (ex. `PERSONALDOCAGENT_CONFIG`) qui épingle le chemin de config — quand elle est définie, l'option `--config` est refusée explicitement ; ordre de résolution : variable d'environnement > `--config` > défaut `./config`.
- **Livrables** : `cli.py` (résolution et refus), `config.py` si besoin, tests unitaires (variable définie → `--config` refusé et variable gagnante ; non définie → comportement inchangé ; journal toujours écrit), `README.md`/`README.en.md` (section sécurité : variable d'environnement, journal `data/config_usage.log`, limites — le périmètre reste une protection contre les accidents, la frontière réelle étant le compte utilisateur OS).
- **Critères d'acceptation** : scénarios ci-dessus testés, `pytest` vert, journal `data/config_usage.log` écrit à chaque lancement quelle que soit la sous-commande.
- **Dépendances** : T1.4.

## T8.5 — Reclassification d'un document unitaire (commande purement programmatique)
- **Objectif** : étudier puis concevoir une opération de reclassement **unitaire** : déplacer un seul document (`doc_id`) vers une catégorie cible, en complément du reclassement en masse (T8.2) — commande purement programmatique (fonction appelable, ex. pour un agent/outil), avec historique conservé (`document_category.valid_to`) et rapport minimal. L'étude doit trancher : signature, idempotence, catégorie cible inactive ou non, interaction avec `is_primary`, journalisation.
- **Livrables** : conception actée (fiche), puis implémentation + tests si feu vert ; CLI/UI si décidé.
- **Critères d'acceptation** : conception validée point par point avec l'utilisateur ; si implémentée : idempotente, historique conservé, `pytest` vert, `pyflakes src` clean.
- **Dépendances** : T8.2.

## T8.6 — Unicité du rattachement primaire par document
- **Objectif** : garantir qu'un document n'a **qu'un seul** rattachement courant (`document_category.valid_to IS NULL`) avec `is_primary = 1`, en rétrogradant à 0 les éventuelles autres lignes primaires courantes. Contexte : l'invariant n'existe pas aujourd'hui — `write_record` insère `is_primary=1` sans clôturer l'ancien classement (via la reprise ciblée T8.3, un document ré-analysé dans une autre catégorie peut avoir deux primaires courants), `reclassify` propage `is_primary` tel quel, et aucune contrainte du schéma ne l'impose. La contrainte ne porte que sur les lignes courantes ; l'historique (`valid_to` non NULL) reste intact.
- **Choix acté** : approche **applicative** (recommandée) — avant chaque insertion d'une ligne courante primaire, `UPDATE document_category SET is_primary = 0 WHERE doc_id = ? AND is_primary = 1 AND valid_to IS NULL`, à appliquer dans tous les chemins d'écriture (`write_record`, `reclassify`, `reclassify_document` de T8.5). Un trigger SQLite est écarté (migration des bases existantes, changement de comportement de T8.2).
- **Livrables** : modification des chemins d'écriture de `document_category`, tests unitaires (un seul primaire courant après chaque opération, historique non touché), fiche `docs/tasks/T8.6_*.md`, kanban.
- **Critères d'acceptation** : unicité vérifiée après `write_record`, `reclassify` et `reclassify_document` ; lignes historiques inchangées ; `pytest` vert, `pyflakes src` clean.
- **Dépendances** : T6.1, T8.2.

## T9.1 — UI Streamlit d'administration et d'utilisation
- **Objectif** : fournir une UI simple, personnelle et locale (Streamlit) adossée aux points d'entrée existants : (1) initialisation de la base (`init_db`) ; (2) édition des fichiers YAML de la config — dans le respect de la config épinglée (T8.4), chaque modification étant tracée par les empreintes de `data/config_usage.log` ; (3) lancement du pipeline puis de l'analyse (`run` + `analyze_base(..., persist=True)`) ; (4) interrogation en langage naturel (chat `ask()`, historique `data/query_history.json`) ; (5) requêtes SQL prédéfinies (dictionnaire nom → `SELECT` en dur, connexion `mode=ro`).
- **Choix actés** : connexion SQLite **ouverte et fermée à chaque opération** (aucun cache Streamlit, aucune connexion globale conservée entre les réexécutions du script) ; lancement **local uniquement** (`streamlit run app.py --server.address 127.0.0.1`, Streamlit n'ayant pas d'authentification native) ; appels bloquants à l'API Mistral (OCR/analyse) en **thread d'arrière-plan** avec barre de progression (`st.progress` + polling), l'UI ne devant pas se figer.
- **Livrables** : `app.py` (une page, chaque fonction UI mappée 1:1 sur une fonction existante testée), dépendance `streamlit` ajoutée à `pyproject.toml` + `uv.lock` régénéré, `README.md`/`README.en.md` (lancement local), validation manuelle de l'UI (la logique métier reste couverte par les tests existants).
- **Critères d'acceptation** : `streamlit run` en local ouvre l'UI et chaque action fonctionne sur un petit corpus ; aucune exposition réseau ; `pytest` vert.
- **Dépendances** : T4.3, T7.3, T8.4.

## T9.2 — Retours de test de l'UI Streamlit (améliorations + correctifs)
- **Objectif** : intégrer les retours de test utilisateur sur l'UI Streamlit livrée en T9.1 (séance 51, consignés en détail dans `docs/tasks/T9.2_retours_test_ui.md`) : anglicisation/renommage des libellés, infobulles, champs d'état à gauche des boutons avec messages de résultat/erreur non rémanents, déplacements de boutons entre volets, nouveau volet « Querying », traduction en anglais des requêtes prédéfinies, correctifs d'exécution (`NameError: st` dans les threads pipeline/review, warning `use_container_width`, erreur `reclassify` sur catégorie cible inconnue).
- **Livrables** : `app.py`, `config/predefined_queries*.json`, tests (`tests/unit/test_app.py`, `tests/plan_tests.md`), fiche `docs/tasks/T9.2_retours_test_ui.md`, README si besoin.
- **Critères d'acceptation** : chaque point des retours traité ou arbitré point par point avec l'utilisateur ; `pytest` vert, `pyflakes src` clean, aucun warning Streamlit au lancement.
- **Dépendances** : T9.1.

## T9.3 — Volet « Category Tree » : hiérarchie des catégories en arbre visuel
- **Objectif** : ajouter un volet dédié à l'affichage de la **hiérarchie des catégories** (non tabulaire) : expanders imbriqués construits depuis `category.parent_id`, chaque nœud portant le **nombre de documents** au classement courant ; aux **feuilles** (catégorie sans sous-catégorie active), liste des documents rattachés (classement courant, `valid_to IS NULL`).
- **Livrables** : `app.py` (nouvel onglet « Category Tree »), helpers purs testables `category_tree(base)` (arbre + compteurs) et `documents_in_category(base, category_id)`, tests TU, fiche `docs/tasks/T9.3_volet_category_tree.md`.
- **Critères d'acceptation** : l'arbre reflète la table `category` (actives), les compteurs sont corrects, les feuilles listent leurs documents ; `pytest` vert, `pyflakes src` clean.
- **Dépendances** : T9.2.

## T9.4 — Listes déroulantes de catégories avec niveaux matérialisés (chemin complet)
- **Objectif** : matérialiser la profondeur des catégories dans les listes déroulantes de l'UI, au lieu du seul libellé. **Choix acté (séance 64, option 2)** : afficher le **chemin complet** « Racine › … › Label » (séparateur ` › `), plutôt qu'une simple indentation — la recherche au clavier du selectbox tape dans la chaîne affichée et les libellés dupliqués deviennent visibles. Un document peut être rattaché à une catégorie de tout niveau (conception confirmée), donc toutes les catégories actives restent proposées.
- **Livrables** : `app.py` — helper pur testable `category_path_options(base) -> list[tuple[str, int]]` (option affichée « chemin › label » → category_id, catégorie racine en tête de son chemin, tri par chemin) ; application aux trois listes de catégories : « Reclassify » (From/To) et « Reclassify Document » (cible) — la résolution se fait par id via la map option → id (plus besoin de `resolve_category` côté UI, la garde « catégorie active » reste satisfaite par construction) ; tests TU (chemin complet, catégorie racine, catégorie inactive exclue, parent inactif, base absente → []) ; fiche `docs/tasks/T9.4_*.md` ; README si besoin.
- **Critères d'acceptation** : les trois listes affichent les chemins complets des catégories actives ; la sélection résout le bon category_id (y compris libellés dupliqués à des branches différentes) ; `pytest` vert, `pyflakes src` clean.
- **Dépendances** : T9.3, T8.5.

## T10.1 — Revue de code : étude des factorisations nécessaires et application si oui
- **Objectif** : revue transversale de la base de code (`src/personaldocagent/`, `app.py`, `tests/`) pour étudier si des factorisations sont nécessaires — duplications, responsabilités à clarifier, helpers à extraire — et les appliquer si oui, sans régression. Demandée par l'utilisateur avant l'implémentation de T9.3.
- **Livrables** : code refactorisé si pertinent, tests (suite complète verte, `pyflakes src` clean), fiche `docs/tasks/T10.1_revue_de_code.md`, kanban.
- **Critères d'acceptation** : chaque factorisation proposée est justifiée (duplication avérée ou responsabilité mal placée) et validée avec l'utilisateur ; aucun changement de comportement ; `pytest` vert, `pyflakes src` clean.
- **Dépendances** : T9.2.
