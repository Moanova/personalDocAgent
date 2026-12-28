# SESSIONS.md — Journal des séances

Journal des actions, décisions et blocages par séance (repris automatiquement en début de séance, cf. AGENTS.md).

---

## 2026-11-11 — Séance 1 : socle technique (EPIC E1) + standards de codage

### Actions réalisées
- **T1.1** — Structure du dépôt Python : `pyproject.toml` (src layout, dépendances mistralai/beautifulsoup4/python-docx/odfpy/pyyaml, dev pytest), CLI `init-db`/`load-tree` fonctionnelles, squelette des modules, tests. Terminé.
- **T1.2** — Schéma SQLite (8 tables) + index FTS5 external content sur `conversion` + 3 triggers de synchro + index. Terminé.
- **T1.3** — Arbre de classification : graine `config/classification.yaml` (53 catégories, « Non classé »), `load_tree` idempotent, `export_flat`. Terminé.
- **T1.4** — Configuration externe : périmètre d'accès deny-by-default (realpath, exclusions glob `**` > autorisations), `iter_allowed_files`, journal des rejets `data/rejections.log` ; routage par extension (`direct_read`/`ocr`/`reject`) ; `run_step0_checks` (3 contrôles enchaînés). Terminé.
- **T1.5** — Contrats d'interface (`contracts.py`) : `AcquisitionResult`, `AnalysisRecord`, `IssuerMatch`, `DocumentRecord`, `WriteResult`, `SearchFilters`. Terminé.
- **T1.6** — Alignement standards de codage. Terminé.

### Décisions clés
- Standards de codage : en-tête standard (Application/Script/Version/Date/Design/Build) sur tous les scripts ; identifiants (modules, classes, méthodes, variables) et docstrings en anglais ; `AGENTS.md`, `README.md`, `docs/` en français ; `README.en.md` créé pour la version anglaise ; libellés de classification en français (clés `label`/`children`).
- Schéma SQL anglicisé (`issuer`, `category`, `source_file`, `status` avec valeurs `active`/`to_archive`/`to_destroy`, `attributes`, `label`, `depth`, `active`, `is_primary`, `extracted_text`…) ; équivalents français conservés entre parenthèses dans `docs/conception/conception.md` et `docs/conception/modèleDonnées.mmd`.
- En-tête en `--` dans `db/schema.sql` (`#` n'est pas un commentaire SQL — premier échec de test corrigé).
- CLI en anglais : `init-db`, `load-tree`, `pipeline`, `query` ; options `--config`, `--base`.
- FTS5 en external content sur `conversion` (pas de duplication du texte extrait).
- 49 tests passent (`python -m pytest`).

### Blocages
- Aucun (`BLOCKERS.md` non créé).

### Prochaine séance
- EPIC suivante : **étape 0 acquisition** — voie `direct_read` d'abord (TXT, MD, HTML nettoyé via BeautifulSoup, DOCX via python-docx, ODT via odfpy), testable sans appel API ; puis voie OCR (`mistral-ocr-latest`) avec persistance dans `conversion`.

---

## 2026-11-12 — Séance 2 : création de l'EPIC E2 (étape 0 acquisition) + plan et implémentation de T2.1 et T2.2

### Actions réalisées
- **EPIC E2** créée dans `docs/projet/kanban.md` (étape 0 acquisition, cf. `conception.md` §4/§5) : T2.1 voie lecture directe, T2.2 voie OCR + persistance dans `conversion`, T2.3 orchestration de l'étape 0 dans `pipeline.py`, T2.4 commande CLI `pipeline`.
- **Plan T2.1** établi et documenté dans `docs/tasks/T2.1_lecture_directe.md` : dispatch par extension ; lecteurs TXT/MD en UTF-8, HTML nettoyé via BeautifulSoup, DOCX via python-docx, ODT via odfpy ; contrat `AcquisitionResult` (`model=None`, `source_file` canonique, `conversion_date` ISO 8601 UTC) ; erreurs de lecture en `ValueError` contextualisé.
- **`tests/plan_tests.md` créé** (référencé par AGENTS.md mais absent) : conventions TU/TI/TB + entrées T2.1 (TU-01 à TU-08, TI-01).
- **T2.1 implémentée** : `acquisition/direct_read.py` v0.2.0 — table `_READERS` par extension (insensible à la casse), lecteurs TXT/MD (UTF-8), HTML (BeautifulSoup, `script`/`style` exclus), DOCX (python-docx, paragraphes + tableaux), ODT (odfpy) ; rejets (extension hors voie, fichier corrompu) en `ValueError` avec le chemin en contexte.
- **Tests T2.1 écrits** : `tests/unit/test_direct_read.py` (TU-01 à TU-08, aucun appel réseau) + `tests/integration/test_step0_direct_read.py` (TI-01). Le module d'intégration a été renommé (`test_step0_direct_read.py`) : conflit de basename pytest entre `unit/` et `integration/` sans `__init__.py`.
- **Validation agent (étape 5)** : `python -m pytest` → **60 tests passent** (49 existants + 11 nouveaux) ; T2.1 déplacée « En revue » dans `docs/projet/kanban.md`.
- **Plan T2.2** établi et documenté dans `docs/tasks/T2.2_voie_ocr.md` : client Mistral paresseux (`MISTRAL_API_KEY`, injectable pour les tests) ; `convert(path)` = `files.upload(purpose="ocr")` → `ocr.process(model="mistral-ocr-latest", document={"type": "file", "file_id": ...})` (SDK mistralai 3.4.0 vérifié) → `AcquisitionResult(route="ocr", model="mistral-ocr-latest")` ; helpers `save_conversion` (INSERT OR IGNORE, idempotent) / `load_conversion` dans `conversion` ; tests TU-09 à TU-14 + TI-02, 100 % hors ligne. T2.2 placée « En cours ».
- **T2.2 implémentée** : `acquisition/ocr.py` v0.2.0 — `_client()` paresseux (`MISTRAL_API_KEY`, `RuntimeError` explicite si absente) ; `convert(path, client=None)` = `files.upload(purpose="ocr")` → `ocr.process(model="mistral-ocr-latest", document={"type": "file", "file_id": ...})` → `AcquisitionResult(route="ocr", model="mistral-ocr-latest")` (pages triées par `index`, markdown joint par `\n\n`), erreur API enveloppée en `ValueError` ; `save_conversion` (INSERT OR IGNORE, idempotent) / `load_conversion` dans `conversion` (triggers FTS5 automatiques).
- **Tests T2.2 écrits** : `tests/unit/test_ocr.py` (TU-09 à TU-14, client fake, zéro appel réseau) + `tests/integration/test_ocr_conversion.py` (TI-02 : routage `.pdf` → `ocr` + persistance + FTS5).
- **Validation agent (étape 5)** : `python -m pytest` → **67 tests passent** (60 + 7 nouveaux) ; T2.2 déplacée « En revue » dans `docs/projet/kanban.md`.
- **Plan T2.3** établi dans `docs/tasks/T2.3_orchestration_etape0.md` : `acquire()` = `iter_allowed_files` + `run_step0_checks` + dispatch `direct_read`/`ocr` (convertisseur OCR injectable) + rejet `conversion_failed` journalisé sans arrêter le lot ; `chunk_text()` (découpage documents longs, frontières de paragraphes) ; `run(config_dir, base)` agrège toutes les `allowed_roots`. Tests TU-15 à TU-19 + TI-03. T2.3 placée « En cours ».
- **Plan T2.4** établi dans `docs/tasks/T2.4_cli_pipeline.md` : branche `pipeline` dans `cli.py` → `pipeline.run_step0` + rapport par voie ; `init_db` idempotent ; tests TU-20 + TI-04 avec config tmp et `chdir` isolé (journal `data/rejections.log`).
- **T2.3 implémentée** : `pipeline.py` v0.2.0 — `acquire()` (`iter_allowed_files` + `run_step0_checks` + dispatch `direct_read`/`ocr` avec convertisseur injectable, rejets journalisés, `conversion_failed` sans arrêt du lot), `chunk_text()` (`DEFAULT_CHUNK_CHARS=8000`, frontières de paragraphes, découpage dur), `run_step0(config_dir, base)` ; le squelette `run(...) -> list[WriteResult]` est conservé (contrat vérifié par `test_contracts.py`). Tests : `tests/unit/test_pipeline.py` (TU-15 à TU-19) + `tests/integration/test_step0_pipeline.py` (TI-03).
- **T2.4 implémentée** : `cli.py` v0.2.0 — branche `pipeline` → `run_step0(args.config, args.base)` + rapport par voie (`Counter` des routes) ; `tests/unit/test_cli.py` : la commande non implémentée testée passe de `pipeline` à `query`. Tests : `tests/unit/test_cli_pipeline.py` (TU-20) + `tests/integration/test_cli_run.py` (TI-04).
- **Validation agent (étape 5)** : `python -m pytest` → **77 tests passent** (67 + 10 nouveaux) ; T2.3 et T2.4 déplacées « En revue » dans `docs/projet/kanban.md`.

### Décisions clés
- T2.1 en premier : voie 100 % déterministe, testable sans appel API (cohérent avec la clôture de la séance 1).
- T2.2 : persistance dans `conversion` via un helper d'insertion idempotente (clé `doc_id` + `model`), appelé à l'écriture de la fiche document.
- T2.3 : orchestration = `iter_allowed_files` + `run_step0_checks` (T1.4) + dispatch des deux voies + découpage des documents longs.
- Environnement : installation editable `pip install -e ".[dev]"` (pytest, python-docx, odfpy étaient absents du sandbox) ; baseline 49 tests verts avant modification.
- T2.1 à T2.4 validées par l'utilisateur (étape 6) : déplacées « Terminé » dans le kanban, puis **commit + push sur `dev`** (demandé explicitement, conforme à la règle AGENTS.md §3.C).
- Le squelette `pipeline.run(...) -> list[WriteResult]` est un contrat testé (T1.5) : l'étape 0 a été livrée via `run_step0(...) -> list[AcquisitionResult]` sans modifier ce contrat.
- Scores de confiance OCR par page non persistés : ni `AcquisitionResult` ni la table `conversion` n'ont de colonne dédiée — point de conception ouvert, hors périmètre de T2.2.

### Blocages
- Aucun.

### Prochaine séance
- **EPIC E3** : étape 1 — description formelle Dublin Core + écriture en base (`document`, `conversion` via `save_conversion`, tables filles), branchement de `pipeline.run` sur `run_step0` puis les étapes suivantes.
- Test en mode réel : voie `direct_read` testable localement (txt/md/html/docx/odt) ; voie OCR nécessite `MISTRAL_API_KEY` + accès réseau à l'API Mistral (absent du sandbox).

---

## 2026-11-12 — Séance 3 : correctif périmètre (séparateurs Windows) + plan de test manuel

### Actions réalisées
- **Signalement utilisateur** (poste Windows) : 3 échecs dans `tests/unit/test_perimeter.py` (tous liés aux exclusions glob), 74 passés.
- **Cause racine démontrée** : `_is_excluded()` matchait `str(canonical)` (backslashes sous Windows) contre une regex de glob construite avec `/` uniquement → les exclusions ne matchaient jamais sous Windows (règle « exclusion > autorisation » inopérante), alors que `_is_under_root()` (pathlib) restait valide. Sous Linux, les 77 tests passaient.
- **Correctif** dans `perimeter.py` v0.2.0 : normalisation POSIX des deux côtés — `canonical.as_posix()` dans `_is_excluded()`, et `pattern.replace("\\", "/")` dans `_glob_to_regex()`.
- **Test de régression** `test_exclusion_matches_windows_style_separators` (PureWindowsPath, motifs backslash et slash) ajouté dans `tests/unit/test_perimeter.py` v0.2.0.
- **Validation** : `python -m pytest` → **78 tests passent**.
- **Plan de test manuel minimal** remis à l'utilisateur pour son poste (dossier autorisé + quelques documents, `init-db`/`load-tree`/`pipeline`, attendu, pièges).
- Commit + push sur `dev` (demandé explicitement).

### Décisions clés
- Correction ponctuelle hors kanban (AGENTS.md §4), journalisée ici ; aucun mouvement de tâche sur le board Miro (pas de tâche concernée).

### Blocages
- Aucun.

### Prochaine séance
- Relancer `python -m pytest -q` sur le poste Windows (attendu : 78 passed) et le plan de test manuel.
- **EPIC E3** : étape 1 — description formelle Dublin Core + écriture en base (`document`, `conversion`, tables filles).

---

## 2026-11-12 — Séance 4 : correctif glob `**/` en tête de motif

### Actions réalisées
- **Cause** : un motif commençant par `**/` ne matchait pas le `/` initial des chemins absolus POSIX (la regex `(?:[^/]+/)*` ne peut pas consommer un `/` de tête) — fonctionne par accident sous Windows (lettre de lecteur).
- **Correctif** `perimeter.py` v0.3.0 : `**/` initial traduit en `/?(?:[^/]+/)*` (autorise le `/` initial).
- **Test de non-régression** `test_exclusion_glob_leading_double_star_matches_absolute_paths` (chemins POSIX absolus + PureWindowsPath, `**/archive/**`, `**/*.pdf`, cas négatifs).
- **Validation** : `python -m pytest` → **79 tests passent**. Commit + push sur `dev` (demandé explicitement).
- **Sémantique périmétrique clarifiée avec l'utilisateur** : `allowed_roots` récursif (tout le sous-arbre est autorisé) ; deny-by-default exclut le reste ; `exclusions` ne sert qu'à faire des trous dans une racine autorisée (`<dossier>\<sous-dossier>\**`) ; ne jamais mettre `C:\**` en exclusion (l'emporte sur `allowed_roots`).

### Blocages
- Aucun.

### Prochaine séance
- Sur le poste Windows : `git pull`, `python -m pytest -q` (attendu : 79 passed), puis test réel avec `allowed_roots` = dossiers retenus uniquement.
- **EPIC E3** : étape 1 — description formelle Dublin Core + écriture en base (`document`, `conversion` via `save_conversion`, tables filles), contrôle duplicata actif.

---

## 2026-11-12 — Séance 5 : définition de l'EPIC E3 (étape 1 + persistance) et plans détaillés

### Actions réalisées
- **EPIC E3** enregistrée dans `docs/projet/kanban.md` : étape 1 — description formelle et persistance en base (déterministe, idempotente ; duplicata actif) : **T3.1** `persist()` dans `pipeline.py` (« En cours »), **T3.2** `run(config_dir, base) -> list[WriteResult]` + rapport CLI (« À faire »), **T3.3** tests d'intégration bout en bout + validation (« À faire »).
- **Plans détaillés** : `docs/tasks/T3.1_persistance_etape1.md`, `T3.2_run_et_rapport_cli.md`, `T3.3_tests_integration_e3.md`.
- **Plan de tests** : TU-21 à TU-27 + TI-05 ajoutés dans `tests/plan_tests.md` (persist déterministe/idempotent/FTS/MIME, run + 2e run doublons, CLI, bout en bout).
- Sémantique périmètre actée avec l'utilisateur : `allowed_roots` récursif, deny-by-default, `exclusions` = trous internes (`<dossier>\<sous>\**`), jamais `C:\**`.
- **EPIC E3 implémentée** : `pipeline.py` v0.3.0 — `persist()` (insertion `document` déterministe : `source_file` canonique, `date_added` ISO UTC, `status='active'`, `dc_format` MIME via `_MIME_BY_EXT` + repli `application/octet-stream` ; `save_conversion` avec `model = result.model or result.route` ; idempotent, `IntegrityError` → `duplicate`) et `run(config_dir, base) -> list[WriteResult]` (contrat squelette respecté) ; `cli.py` v0.3.0 — branche `pipeline` sur `run`, rapport « acquired / written / duplicates » + journal.
- **Tests E3** : `tests/unit/test_persist.py` (TU-21 à TU-24), `tests/unit/test_run_persist.py` (TU-25, TU-26), `tests/unit/test_cli_pipeline.py` (TU-20/TU-27), `tests/integration/test_pipeline_persist.py` (TI-05 : 2 écrits, FTS OK, rejets journalisés, 2e run idempotent).
- **Comportement constaté et acté** : au 2e run, les doublons sont rejetés à l'étape 0 (`run_step0_checks` → `duplicate` journalisé) avant toute conversion — conforme à la conception (l'OCR n'est jamais re-payé) ; la branche `duplicate` de `persist()` n'est qu'un garde-fou de course (TU-22). TU-26 et les docs corrigés en conséquence.
- **Validation agent (étape 5)** : `python -m pytest` → **87 tests passent** (79 + 8 nouveaux) ; T3.1-T3.3 « En revue » (kanban + board Miro). Commit + push sur `dev` (demandé explicitement).

### Décisions clés
- `persist()` écrit `document` (champs techniques : `source_file`, `date_added`, `status='active'`, `dc_format` MIME) + `conversion` via `save_conversion` avec `model = result.model or result.route` (colonne NOT NULL).
- `run(config_dir, base)` respecte le contrat squelette `-> list[WriteResult]` (testé) ; `run_step0` conservé.
- Champs issus de l'analyse (titre, date, classement, résumé, émetteur) hors E3 → EPIC E4 (étape 2 agentique).

### Blocages
- Aucun.

### Prochaine séance
- Validation utilisateur de T3.1-T3.3 (« Terminé » + Miro « Fait » si validé).
- **EPIC E4** : étape 2 agentique (`analysis.py` + prompts, catégorie contrainte via l'arbre, mots-clés, résumé, émetteur candidat, `attributes` JSON ; `chat.completions` mocké en test).

---

## 2026-11-12 — Séance 6 : définition de l'EPIC E4 (étape 2 agentique)

### Actions réalisées
- **EPIC E4** enregistrée dans `docs/projet/kanban.md` : étape 2 agentique — analyse de contenu par complétion Mistral, contrat `AnalysisRecord` validé : catégorie contrainte dans l'arbre (export aplati `export_flat`), émetteur candidat, mots-clés plafonnés (`analysis_policy.yaml`), résumé, `attributes` JSON `snake_case`, confiance ∈ [0,1]. Tâches : **T4.1** prompts versionnés + `analyze()` (« En cours »), **T4.2** contexte arbre + mapping label→`category_id`, **T4.3** `pipeline --analyze` + TI (« À faire »).
- **Plan de tests** : TU-28 à TU-33 + TI-06 ajoutés dans `tests/plan_tests.md` (`tests/unit/test_analysis.py`, `tests/integration/test_pipeline_analyze.py`).
- Squelettes vérifiés compatibles : `analysis.analyze(text, categories, policy) -> AnalysisRecord`, `classification.export_flat(conn)` (format `id: label` indenté), `prompts/` (vide, `.gitkeep`).
- **Plans détaillés T4.1-T4.3** établis : `docs/tasks/T4.1_prompts_et_analyze.md` (prompts versionnés `prompts/analysis.py` + `analyze(..., client=None)` avec validations), `T4.2_contexte_arbre.md` (`category_ids_from_export`, `is_active_category`, contexte prompt), `T4.3_pipeline_analyze.md` (`analyze_base` sur textes persistés, 1er segment via `chunk_text`, CLI `pipeline --analyze`, TI-06).
- Choix acté : le modèle renvoie le `category_id` (int) contraint aux ids de l'export aplati — validation déterministe, pas de mapping label ambigu (kanban T4.2 corrigé en conséquence).
- **EPIC E4 implémentée** : `prompts/analysis.py` (prompts versionnés, anglais) ; `analysis.py` v0.2.0 — `_client()` paresseux mémoïsé (`lru_cache`), `analyze(text, categories, policy, client=None)` (`chat.completions`, `response_format=json_object`, parsing + validations : category_id ∈ export, keywords ≤ max, clés snake_case, confiance [0,1]), helpers `category_ids_from_export` / `is_active_category` (T4.2) ; `pipeline.py` v0.4.0 — `analyze_base()` (arbre chargé si vide, conversion la plus récente par document, 1er segment `chunk_text`) ; `cli.py` v0.4.0 — `pipeline --analyze`.
- **Tests E4** : `tests/unit/test_analysis.py` (TU-28 à TU-33 + helpers) + `tests/integration/test_pipeline_analyze.py` (TI-06 x2 : `analyze_base` client fake, flag CLI monkeypatché) — zéro appel réseau.
- **Validation agent (étape 5)** : `python -m pytest` → **96 tests passent** (87 + 9 nouveaux) ; T4.1-T4.3 « En revue » (kanban + board Miro). Commit + push sur `dev` (demandé explicitement).

### Décisions clés
- `analyze(text, categories, policy, client=None)` : client Mistral paresseux (`MISTRAL_API_KEY`) et injectable — tests 100 % hors ligne.
- Choix de catégorie contraint aux entrées existantes de l'arbre ; label inconnu → `ValueError`. Rapprochement émetteur et écriture des tables filles réservés à E5/E6.

### Blocages
- Aucun.

### Prochaine séance
- Validation utilisateur de T3.1-T3.3 et T4.1-T4.3 (« Terminé » + Miro « Fait » si validé).
- **EPIC E5** : rapprochement émetteur (`issuers.py`) — recherche SQL exacte puis approximative (LIKE), statuts connu / ambigu / inconnu, file d'attente ; puis **E6** écriture complète étape 4 (tables filles) et **E7** mode interrogation (4 outils + CLI `query`).

---

## 2026-11-12 — Séance 7 : définition de l'EPIC E5 (rapprochement émetteur)

### Actions réalisées
- **EPIC E5** enregistrée dans `docs/projet/kanban.md` : rapprochement de l'`issuer_candidate` (E4) au référentiel `issuer` — exact (label normalisé) puis LIKE ; issues `known`/`ambiguous`/`unknown` (contrat `IssuerMatch`) ; création auto si confiance ≥ `auto_confidence_threshold`, sinon file d'attente (`issuer_id` NULL) ; émetteur connu → `document.issuer_id` renseigné. Tâches : **T5.1** `match_issuer()` (« En cours »), **T5.2** `create_issuer`/`resolve_issuer` (règle de confiance), **T5.3** branchement pipeline + rapport CLI (« À faire »).
- **Plan de tests** : TU-34 à TU-38 + TI-07 ajoutés dans `tests/plan_tests.md` (`tests/unit/test_issuers.py`, `tests/integration/test_pipeline_issuers.py`).
- Squelette vérifié compatible : `issuers.match_issuer(conn, candidate) -> IssuerMatch`.
- Board Miro synchronisé (T5.1 « En cours », T5.2/T5.3 « À faire »).

### Décisions clés
- Sémantique du matching : exact → `known` ; LIKE 1 hit → `known` ; plusieurs → `ambiguous` ; 0 → `unknown`.
- Pas de validation humaine câblée pour l'instant : `unknown` = file d'attente (`issuer_id` NULL), résolution ultérieure.

### Blocages
- Aucun.

### Prochaine séance
- Plans détaillés puis implémentation de T5.1-T5.3 ; `python -m pytest` (attendu : 96 + nouveaux) ; puis **EPIC E6** (écriture complète étape 4) et **E7** (mode interrogation).

---

## 2026-11-12 — Séance 8 : correctif appel chat (SDK mistralai 3.x) après essai réel

### Signalement utilisateur (poste Windows, run réel)
`python -m personaldocagent pipeline --analyze` : étapes 0-1 OK (**115 documents acquis et écrits**, voie OCR fonctionnelle avec la clé), puis crash étape 2 au 1er document : `AttributeError: 'Chat' object has no attribute 'completions'`, masqué en `ValueError: Analysis completion failed`.

### Cause racine
`analysis.py` appelait `client.chat.completions.create(...)` (ancienne API), alors que le SDK mistralai 3.x expose `client.chat.complete(...)` (vérifié : `Chat` a `complete`, pas `completions`). Les tests ne l'avaient pas vu car le faux client imitait la mauvaise forme.

### Correctif (3 points, demandés par l'utilisateur)
1. `analysis.py` v0.2.1 : appel `client.chat.complete(model=..., messages=..., response_format={"type": "json_object"})`.
2. Tests : fakes en `chat.complete` + **test de garde** `test_sdk_chat_api_shape` (`Chat` a `complete`, n'a pas `completions`).
3. `pipeline.py` v0.4.1 : `analyze_base` résilient — `ValueError` par document attrapé, document ignoré avec avertissement stderr, le lot continue (test `test_analyze_base_skips_failing_document`).

### Validation
- `python -m pytest` → **98 tests passent** (96 + 2 nouveaux). Commit + push sur `dev` (demandé explicitement).

### Note d'usage
- Tant que l'analyse n'est pas persistée (EPIC E6), chaque `pipeline --analyze` réappelle l'API pour **tous** les documents persistés en base ; pour un essai économique, utiliser une base neuve (`--base` vers un nouveau fichier).

### Blocages
- Aucun.

### Prochaine séance
- Re-test utilisateur sur petit corpus avec base neuve ; puis plans détaillés et implémentation de **T5.1-T5.3** (EPIC E5).

---

## 2026-11-12 — Séance 9 : correctif content chunké (SDK 3.x) après essai réel sur 6 PDF

### Signalement utilisateur
Run réel sur 6 PDF : étapes 0-1 OK (6 acquis, 6 écrits), étape 2 : les 6 documents ignorés avec `Analysis completion failed: the JSON object must be str, bytes or bytearray, not list`.

### Cause racine
Dans mistralai 3.x, `AssistantMessage.content` est `str | list[TextChunk]` : avec `response_format=json_object`, le SDK renvoie une **liste de chunks**, et `json.loads` recevait la liste. Les fakes de test renvoyaient une `str` — même leçon que `chat.completions`.

### Correctif
- `analysis.py` v0.2.2 : `_content_to_str()` normalise le content (str tel quel ; liste de chunks dict/str/TextChunk jointe) avant `json.loads` ; en cas de JSON invalide, le `ValueError` inclut un aperçu de 200 caractères du contenu brut (débuggabilité).
- Tests : TU-39 (content chunké en dicts et en objets TextChunk) ; TU-33 complété (aperçu dans l'erreur).

### Validation
- `python -m pytest` → **99 tests passent** (98 + TU-39). Commit + push sur `dev` (demandé explicitement).

### Prochaine séance
- Re-test utilisateur (petit corpus, base neuve) ; puis **T5.1-T5.3** (EPIC E5).

---

## 2026-11-12 — Séance 10-11 : run réel validé (6 PDF) + correctif chunks thinking + config locale non versionnée + plans détaillés E5

### Actions réalisées
- **Correctif chunks thinking poussé par l'utilisateur** (commit `f6d0a48`, après que mon commit local a735e9a a été annulé à sa demande) : `_content_to_str` ignore les chunks `thinking`/`reasoning` (ThinkChunk sans `.text`), `_extract_json` extrait le premier bloc `{...}` en secours.
- **Run réel validé** : `pipeline --analyze` sur 6 PDF → `6 acquired / 6 written / 6 analyzed` (étapes 0-2 OK de bout en bout, voie OCR comprise).
- **Config locale non versionnée** (commit utilisateur `d9ec6ab`) : `config/perimeter_access.yaml` retiré du dépôt (`.gitignore` ligne 12) et remplacé par le template `config/perimeter_access.yaml.exemple`. Bac à sable resynchronisé (`HEAD` = `d9ec6ab`) ; fichier local recréé depuis le template ; **99 tests passent**. Note retenue : `load_config()` exige le fichier local (copier depuis `.exemple`) ; faire pointer le `FileNotFoundError` vers le template (à formaliser).
- **Plans détaillés E5** établis : `docs/tasks/T5.1_match_issuer.md`, `T5.2_create_resolve_issuer.md`, `T5.3_branchement_pipeline.md`.

### Décisions clés
- Matching émetteur en Python sur labels normalisés (`casefold`) plutôt que LIKE SQL (échappement, casse ASCII-only) — référentiel de taille modeste.
- `ambiguous` laissé en attente (arbitrage ultérieur, E6) ; création d'émetteur auto uniquement si confiance ≥ `auto_confidence_threshold`.
- T5.3 : `analyze_base(..., with_issuers=True)` en une seule passe (pas d'appel API supplémentaire), `UPDATE document.issuer_id` si `known`, rapport CLI depuis la base.

### Blocages
- Push depuis le bac à sable toujours bloqué (token `GH_TOKEN` invalide → 502 GitHub) ; l'utilisateur pousse depuis son poste. Les commits locaux de cette séance sont en attente de push.

### Prochaine séance
- Implémentation de T5.1-T5.3 selon les plans ; `python -m pytest` ; commit (par l'utilisateur si le token sandbox reste invalide).

---

## 2026-11-12 — Séance 12 : implémentation EPIC E5 (rapprochement émetteur)

### Actions réalisées
- **Accès GitHub rétabli** (app réassociée) : push OK (`d9ec6ab..92c5295`).
- **T5.1** : `issuers.py` v0.2.0 — `_normalize` (casefold), `match_issuer` exact puis approximatif (Python, référentiel entier) → known/ambiguous/unknown. TU-34 à TU-37.
- **T5.2** : `create_issuer` (idempotent sur label normalisé, `IntegrityError` → relecture), `resolve_issuer` (confiance ≥ `auto_confidence_threshold` → création auto, sinon file d'attente). TU-38.
- **T5.3** : `pipeline.py` v0.5.0 — `analyze_base(..., with_issuers=True)` (une seule passe) → `UPDATE document.issuer_id` si known ; `cli.py` v0.5.0 — `pipeline --analyze` + rapport « Issuers: K known, P pending ». TI-07 (EDF connu assigné, inconnu confiance 0.5 en attente, rapport CLI).
- **Validation agent (étape 5)** : `python -m pytest` → **105 tests passent** (99 + 6 nouveaux) ; T5.1-T5.3 « En revue » (kanban + Miro). Commit + push sur `dev`.

### Blocages
- Aucun.

### Prochaine séance
- Validation utilisateur T3-T5 ; **EPIC E6** : écriture complète étape 4 (tables filles : subjects, descriptions, categories, attributes, agents), reprise ciblée, persistance des AnalysisRecord ; puis **E7** mode interrogation (4 outils + CLI `query`).

---

## 2026-11-12 — Séance 13 : définition de l'EPIC E6 (écriture complète étape 4) + plans détaillés

### Actions réalisées
- **EPIC E6** enregistrée dans `docs/projet/kanban.md` : écriture complète (étape 4) — `write_record()` (T6.1, « En cours »), persistance de l'analyse dans le pipeline `analyze_base(persist=True)` + CLI (T6.2), reprise ciblée + contrôle qualité `quality_report`/`pending_review` (T6.3, « À faire »).
- **Plans détaillés** : `docs/tasks/T6.1_write_record.md`, `T6.2_persistance_analyse.md`, `T6.3_controle_qualite.md`.
- **Plan de tests** : TU-42 à TU-45 + TI-08 (`tests/unit/test_write_record.py`, `tests/integration/test_pipeline_write.py`).
- **Décision de conception** : nouvelle colonne `confidence REAL` sur `document` (contrat `DocumentRecord` en a une, la table non) + migration idempotente dans `init_db` (PRAGMA + ALTER). `dc_title` : repli = nom de fichier. Tables filles en `INSERT OR IGNORE` (idempotence).
- Board Miro : non mis à jour pour les statuts (l'outil refuse l'édition de lignes kanban par id — noté) ; `kanban.md` = source de vérité, validé par l'utilisateur.
- Commit + push sur `dev` (accès GitHub rétabli).

### Blocages
- Miro : édition de lignes kanban par `data-record-id` refusée par l'outil (2 tentatives) — contournement manuel ou à retenter.

### Prochaine séance
- Implémentation T6.1-T6.3 ; `python -m pytest` (attendu : 105 + nouveaux) ; commit/push ; puis **EPIC E7** (mode interrogation : 4 outils lecture seule + FTS5 + CLI `query`).

---

## 2026-11-12 — Séance 14 : implémentation EPIC E6 (écriture complète étape 4 + contrôle qualité)

### Actions réalisées
- **T6.1** : `db/schema.sql` + colonne `confidence REAL` sur `document` ; `db/connection.py` v0.2.0 — migration idempotente (PRAGMA + ALTER) ; `pipeline.py` v0.6.0 — `write_record()` (dc_title repli = stem, attributes JSON, confidence, INSERT OR IGNORE subject/description/category is_primary=1). TU-42 à TU-44 (TU-44 : migration testée via DROP COLUMN puis re-init).
- **T6.2** : `analyze_base(..., persist=True)` → `write_record` dans la même passe (0 appel API en plus) ; CLI `--analyze` → `persist=True`. TI-08 : fiches complètes, 2e run sans doublon.
- **T6.3** : `quality_report()` (totaux, par statut/catégorie, pending issuers, low-confidence) + `pending_review()` ; CLI : ligne « Quality: ... ». TU-45 + TI-08 (rapport CLI vérifié).
- **Validation agent (étape 5)** : `python -m pytest` → **110 tests passent** (105 + 5 nouveaux) ; T6.1-T6.3 « En revue » dans le kanban. Commit + push sur `dev`.

### Blocages
- Aucun (le blocage Miro sur l'édition de lignes kanban reste contourné : kanban.md = source de vérité).

### Prochaine séance
- Validation utilisateur T3-T6 ; **EPIC E7** : mode interrogation — `interrogation/tools.py` (4 outils lecture seule : search_documents, search_fulltext FTS5, read_document, aggregate), `interrogation/agent.py` (chat.complete + function calling, historique local), CLI `query`.

---

## 2026-11-12 — Séance 15 : définition de l'EPIC E7 (mode interrogation) + plans détaillés

### Actions réalisées
- **EPIC E7** enregistrée dans `docs/projet/kanban.md` : mode interrogation conversationnel, lecture seule (conception §7) — 4 outils (`search_documents`, `search_fulltext` FTS5, `read_document` avec troncature, `aggregate` whitelist + `json_extract`) ; agent `ask()` en function calling, historique liste Python persistable JSON, ancrage doc_id+titre obligatoire, journal des requêtes, jamais de chemins de fichiers exposés. Tâches : **T7.1** outils (v0.2.0, « En cours »), **T7.2** agent (v0.2.0 + `prompts/query.py`), **T7.3** CLI `query` (`--question` + REPL, v0.7.0, « À faire »).
- **Plans détaillés** : `docs/tasks/T7.1_outils_lecture.md`, `T7.2_agent_query.md`, `T7.3_cli_query.md`.
- **Plan de tests** : TU-46 à TU-52 + TI-09 (`tests/unit/test_query_tools.py`, `tests/unit/test_query_agent.py`, `tests/integration/test_query_cli.py`) ; `test_cli.py` à mettre à jour (query ne sera plus NotImplementedError).
- Squelettes vérifiés : `tools.py` (4 fonctions), `agent.py` (`ask(question, history=None) -> str`).
- Commit + push sur `dev`.

### Blocages
- Aucun.

### Prochaine séance
- Implémentation T7.1-T7.3 ; `python -m pytest` (attendu : 110 + nouveaux) ; commit/push. Puis clôture P1 du projet (conception §8).

---

## 2026-11-12 — Séance 16 : implémentation EPIC E7 (mode interrogation)

### Actions réalisées
- **T7.1** : `interrogation/tools.py` v0.2.0 — 4 outils lecture seule (`search_documents`, `search_fulltext` FTS5 + `snippet()`, `read_document` avec troncature à 4000 car., `aggregate` whitelist snake_case + `json_extract` sur `attributes`) ; `source_file` jamais exposé. Correctif : `search_documents` accepte aussi un dict de filtres (appels tool envoyés par le modèle). TU-46 à TU-49 (`tests/unit/test_query_tools.py`).
- **T7.2** : `prompts/query.py` v0.1.0 (prompt système versionné : ancrage doc_id + titre obligatoire, français, aucun chemin de fichier exposé) ; `interrogation/agent.py` v0.2.0 — `ask(question, history, conn, client)` : boucle `chat.complete` + function calling (4 outils déclarés), dispatch vers `tools.py`, erreur d'un outil renvoyée au modèle (`{"error": ...}`), tool inconnu → `ValueError`, boucle bornée (`MAX_TURNS = 10`), historique = liste Python persistable (`save_history`/`load_history`, JSON), journal `data/query.log`, client injectable (même `_client()` mémoïsé que `analysis.py`). TU-50 à TU-52 (`tests/unit/test_query_agent.py`, client fake à réponses en file).
- **T7.3** : `cli.py` v0.7.0 — sous-commande `query` : `--question "..."` one-shot, sinon REPL interactif (`input()`, sortie par exit/quit ou Ctrl-D) ; historique chargé/sauvegardé dans `data/query_history.json`. `test_cli.py` mis à jour (`query` n'est plus `NotImplementedError` : test du `--help`). TI-09 (`tests/integration/test_query_cli.py`) : base seedée + client fake injecté → réponse ancrée `[doc 1 - ...]`, historique et journal écrits.
- **Validation** : `python -m pytest -q` → **119 tests passent** (110 + 9 nouveaux) ; `python -m personaldocagent query --help` OK. T7.1-T7.3 « En revue » dans le kanban. Commit + push sur `dev`.

### Blocages
- Aucun.

### Prochaine séance
- Validation utilisateur du mode interrogation en réel (`query --question` et REPL) ; clôture P1 du projet (conception §8) : revue de conception, bilan et clôture.

---

## 2026-11-12 — Séance 17 : documentation utilisateur (README)

### Actions réalisées
- `README.md` et `README.en.md` : section « Utilisation »/« Usage » réécrite — prérequis (`MISTRAL_API_KEY`, création de `config/perimeter_access.yaml` depuis l'exemple gitignoré avec `allowed_roots` en liste YAML, priorité des `exclusions`), options globales (`--config`, `--base`), tableau des 4 commandes avec leurs options (`init-db`, `load-tree`, `pipeline [--analyze]`, `query [--question "..."]` + REPL), et 3 exemples concrets (préparation, indexation avec analyse, interrogation one-shot et interactive).
- Aucun test impacté (documentation seule) ; `python -m pytest -q` toujours vert (119 tests). Commit + push sur `dev`.

### Blocages
- Aucun.

### Prochaine séance
- Validation utilisateur du mode interrogation en réel ; clôture P1 du projet (conception §8).

---

## 2026-11-12 — Séance 18 : correctifs validation réelle du mode query

### Actions réalisées
- **Diagnostic** (traceback utilisateur sur `personaldocagent query` en REPL) : deux bugs — (1) appel outil `search_documents` sans argument `filters` → `TypeError` non capté (seul `ValueError` l'était) → crash de la boucle ; (2) `message.content` retourné sous forme de liste de chunks (`ThinkChunk`/`TextChunk`) → `save_history` en échec (`json.dumps`).
- **Correctifs** : `tools.py` v0.2.1 — `filters` optionnel (défaut : tous les documents) ; `agent.py` v0.2.1 — nouveau `_content_to_text()` (normalise le contenu assistant en texte, ne garde que les parties textuelles des chunks) appliqué à l'historique et à la réponse, et dispatch des outils captant `ValueError` **et** `TypeError` (renvoyés au modèle sous `{"error": ...}`, la boucle continue) ; `cli.py` v0.7.1 — en mode REPL, une erreur sur une question est affichée (`Erreur: ...`) sans tuer la session (mode one-shot inchangé : l'exception remonte).
- **Tests** : TU-52 étendu (argument requis manquant → erreur renvoyée au modèle), TU-51 étendu (contenu en chunks → historique JSON-sérialisable + `save_history`/`load_history`), TU-46 étendu (`search_documents()` sans filtre → tous les documents). `python -m pytest -q` → **121 tests passent**. Commit + push sur `dev`.

### Blocages
- Aucun.

### Prochaine séance
- Re-test utilisateur du REPL `query` ; puis clôture P1 du projet (conception §8).

---

## 2026-11-12 — Séance 19 : remarque de conception notée (whitelist query codée en dur)

### Actions réalisées
- **Remarque notée (sans évolution pour l'instant)** : la liste blanche du mode interrogation est codée en dur dans `interrogation/tools.py` (colonnes des SELECT, clés de filtres de `_build_where`, regex `_SNAKE_KEY` de l'agrégat) ; aucun YAML n'est lu côté query. `source_file` reste exclu par conception (règle « aucun chemin exposé », `prompts/query.py`). Point ouvert : si besoin, on pourra envisager ultérieurement d'exposer davantage de champs en lecture (`attributes`, `confidence`, sujets, catégories) ou de piloter la whitelist par config — **à rediscuter, non retenu pour l'instant**.
- Question connexe de l'utilisateur : moyen le plus simple d'interroger la base en SQL → réponse : `python -m sqlite3 data/personaldocagent.db` (CLI sqlite intégrée à Python ≥ 3.12), ou `sqlite3 data/personaldocagent.db` si le CLI sqlite est installé, ou DB Browser for SQLite (GUI) ; en lecture seule garantie via URI `file:...?mode=ro`.
- Commit + push sur `dev` (documentation seule).

### Blocages
- Aucun.

### Prochaine séance
- Validation utilisateur du mode interrogation en réel ; clôture P1 du projet (conception §8).

---

## 2026-11-12 — Séance 20 : fin de séance, point noté (renommage de scripts)

### Actions réalisées
- **Point noté pour plus tard (pas d'action maintenant)** : l'utilisateur va relire le code pour appropriation et demandera probablement un **renommage de scripts pour lisibilité** — notamment le doublon `analysis.py` : `src/personaldocagent/analysis.py` (logique de l'étape 2) vs `src/personaldocagent/prompts/analysis.py` (prompt versionné de l'analyse). À traiter sur demande explicite, avec renommage des imports et tests associés.
- Rappel de la feuille de route : clôture P1 (conception §8) après les tests approfondis du mode interrogation ; P2 (extraction typée / embeddings) documenté mais non engagé ; remarque séance 19 (whitelist query) en attente.
- Commit + push sur `dev` (documentation seule). Fin de séance.

### Blocages
- Aucun.

### Prochaine séance
- Tests approfondis du mode interrogation par l'utilisateur ; relecture du code et demande éventuelle de renommage ; puis clôture P1.

---

## 2026-11-30 — Séance 21 : environnement de travail (T1.7 : licence AGPL-3.0, uv, CI) + cohérence AGENTS.md/kanban.md

### Actions réalisées
- **T1.7** (nouvelle tâche de l'EPIC E1, passée En revue après tests) : licence **AGPL-3.0** (`LICENSE` texte canonique + `license = "AGPL-3.0-only"` dans `pyproject.toml`) ; environnement **uv** (`.python-version` = 3.12, `uv.lock` généré par `uv lock`, groupe `dev` `pytest`+`pyflakes` déclaré en `[dependency-groups]`, en remplacement de `[project.optional-dependencies]`) ; **CI** `.github/workflows/ci.yml` déclenchée **uniquement** sur `pull_request` vers `main` (fusion `dev` → `main`) + `workflow_dispatch`, aucun trigger sur `push` — étapes : `uv venv`, `uv sync --no-install-project --locked`, `compileall -q src`, `pyflakes src`, `pytest tests/ -q`.
- **Cohérence AGENTS.md** avec l'état du dépôt : chemins de contexte corrigés (`docs/conception/...` et non `docs/design/...`), fiches de tâches `docs/tasks/Tn.n_*.md` (et non `docs/projet/tasks/TSKn.n_*.md`), noms de colonnes alignés sur le kanban (En cours / En revue / Terminé), référence `docs/specification/` alignée sur `docs/conception/`, nouvelle section « Environnement de développement », section CI réécrite (trigger PR vers `main` uniquement, étapes réelles — mentions Qt/offscreen hors projet supprimées), commandes de vérification explicitées.
- **Cohérence kanban.md** : « 4 colonnes » (et non 5), chemin des fiches `docs/tasks/Tn.n_*.md`, format des dépendances (`**Dépendances** : Tn.n`), tâche T1.7 ajoutée à E1 avec fiche `docs/tasks/T1.7_environnement_travail.md`.
- **README.md / README.en.md** : installation via uv (`uv venv` + `uv sync --locked`), tests `uv run pytest -q`, badge Python 3.11+ (cohérent avec `requires-python = ">=3.11"`), sections Structure et Licence mises à jour.
- **Correctifs** (trouvés à la mise en place de la CI) : (1) `tests/unit/test_config.py::test_loads_repo_config` échouait sur clone frais car `config/perimeter_access.yaml` est gitignoré — le test matérialise désormais la config du dépôt dans `tmp_path` depuis les YAML commités + `perimeter_access.yaml.exemple` ; (2) avec `uv sync --no-install-project --locked` (étape CI), les tests lançant `python -m personaldocagent` en sous-processus échouaient (src layout, projet non installé) — `pythonpath = ["src"]` dans `[tool.pytest.ini_options]` + `PYTHONPATH=src` sur l'étape pytest du workflow CI.

### Décisions clés
- CI limitée à la fusion `dev` → `main` (PR vers `main`) + lancement manuel, conformément à la demande ; aucun déclenchement sur `push`.
- Gestion d'environnement 100 % uv : `uv.lock` commité, `.python-version` épinglé, groupe `dev` en `[dependency-groups]`.
- Licence AGPL-3.0 (fichier `LICENSE` + champ `license` de `pyproject.toml` + section Licence des README).

### Validation
- `uv venv` + `uv sync --locked` OK ; `uv sync --no-install-project --locked` OK (étape CI) ; `uv lock --check` OK.
- `.venv/bin/python -m compileall -q src` OK ; `.venv/bin/python -m pyflakes src` clean ; `.venv/bin/python -m pytest tests/ -q` → **121 tests passent**.
- Workflow CI : YAML valide, triggers `pull_request` (branches `[main]`) + `workflow_dispatch` uniquement.
- Commit local sur `dev` (push non demandé pour cette séance).

### Blocages
- Aucun (`BLOCKERS.md` non créé).

### Prochaine séance
- Validation utilisateur (revue de T1.7 et des tâches T3.1-T7.3 en En revue) ; PR `dev` → `main` avec CI sur instruction explicite de l'utilisateur.

---

## 2026-11-30 — Séance 22 : NOTICE + badge licence (suite T1.7)

### Actions réalisées
- **`NOTICE`** créé à la racine : `personalDocAgent` / Copyright (C) 2026 Moanova / renvoi vers `LICENSE` (AGPL-3.0-only, texte canonique conservé verbatim) — choix acté : le copyright du projet figure dans `NOTICE`, pas dans les en-têtes de scripts.
- **Badge licence** ajouté dans `README.md` et `README.en.md` (à côté des badges existants) : `![License: AGPL-3.0](https://img.shields.io/badge/License-AGPL--3.0-blue.svg)` ; sections « Licence »/« License » et « Structure » mises à jour (lien vers `NOTICE`).
- Cohérence : `AGENTS.md` (section Environnement de développement), `docs/projet/kanban.md` (livrables T1.7) et la fiche `docs/tasks/T1.7_environnement_travail.md` mis à jour.
- Aucun code modifié ; `pyflakes src` clean et **121 tests** toujours verts. Commit + **push sur `dev`** (feu vert utilisateur en fin de séance).

### Blocages
- Aucun.

### Prochaine séance
- Push effectué sur `dev` ; la PR `dev` → `main` (avec CI) reste à faire sur instruction explicite de l'utilisateur.

---

## 2026-12-07 — Séance 23 : validation des travaux (retours de test utilisateur) + correctifs

### Actions réalisées
- **Correctif `docs/conception/modèleDonnées.mmd`** : erreur de syntaxe mermaid corrigée — les alias entre guillemets (`CATEGORY "categorie" ||--o{ ...`, `DOCUMENT }o--|| ISSUER "emetteur" : ...`) ne sont pas supportés par la grammaire ER (un alias n'est admis que sur la déclaration d'une entité, entre crochets) ; les 2 lignes de relations sont ramenées à des extrémités nues et les 9 blocs d'entités utilisent désormais `ENTITÉ["alias"]` (ex. `CATEGORY["categorie"]`). Les guillemets restants ne sont que des libellés de relations et des commentaires d'attributs (syntaxe valide).
- **Docstrings manquantes ajoutées** (audit AST de `src/`, docstrings en anglais per T1.6) : `classification._load_node`, `classification._find_or_create`, `config._load_yaml`, `perimeter._is_excluded`, `perimeter._is_under_root`.
- **Variables applicatives externalisées** dans un nouveau fichier `config/agents.yaml` (chargé strictement par `load_config`, nouvelle section `AgentsConfig` dans `config.py`) : `api_key_env` (MISTRAL_API_KEY), `ocr_model`, `analysis_model`, `query_model`, `query_answer_language`. Constantes supprimées de `analysis.py` (`ANALYSIS_MODEL`, `API_KEY_ENV`) et `acquisition/ocr.py` (`OCR_MODEL`, `API_KEY_ENV`) ; `_client(api_key_env)`, `analyze(..., agents, ...)`, `ocr.convert(path, agents, ...)`, `pipeline` passe `config.agents`, `interrogation/agent.ask(..., agents=...)`.
- **Langue de réponse de l'agent d'interrogation déplacée dans la config** : `prompts/query.py` expose désormais `build_system_prompt(language)` (PROMPT_VERSION 2.0.0) ; la langue provient de `agents.query_answer_language` (défaut « French »). Un **exemple** question/réponse ancrée a été ajouté au prompt système (réponse à la question de pertinence : oui, un exemple court du format attendu [doc N - titre] renforce l'ancrage).
- **CLI** : sous-option `--question` remplacée par `--ask` sur `query` (`cli.py` v0.8.0, `args.ask`) ; la branche `query` charge désormais la config (`--config`) pour alimenter l'agent.
- **Tests** : helpers de config des tests complétés avec `agents.yaml` ; signatures mises à jour (`analyze` avec `AgentsConfig`, `convert` avec `AgentsConfig`, `_fake_analyze(..., agents=None, ...)`, monkeypatch `_client` avec args) ; TI-09 et TU query adaptés à `--ask` ; nouveau TU : langue/modèle du prompt query pilotés par `agents` (`test_answer_language_comes_from_agents_config`).
- **Doc** : `README.md`/`README.en.md` (`--ask`, mention de `agents.yaml`), `docs/projet/kanban.md` (T7.3), `docs/tasks/T7.3_cli_query.md`, `tests/plan_tests.md` (TI-09).

### Décisions clés
- Un seul fichier `agents.yaml` regroupe accès API (nom de la variable d'environnement, jamais la clé), choix des modèles par étape agentique et langue de réponse de l'interrogation.
- La langue du prompt d'analyse (anglais) est volontairement inchangée : les modèles Mistral sont multilingues et l'arbre de classification (libellés français) est fourni dans le prompt utilisateur ; l'anglais du prompt système ne pénalise ni la classification ni l'interrogation de documents français (réponse à la question 4 — pas de modification retenue).
- `AgentsConfig` a des défauts identiques au `agents.yaml` livré (même pattern que les autres sections de config) ; le YAML reste la source de vérité à l'exécution via `load_config`.

### Validation
- `.venv/bin/python -m py_compile` sur les fichiers modifiés OK ; `.venv/bin/python -m pyflakes src` clean ; `.venv/bin/python -m pytest tests/ -q` → **122 tests passent** (121 + 1 nouveau).
- Smoke : `python -m personaldocagent query --help` affiche `--ask` ; `build_system_prompt("French")` produit « Answer in French » + exemple.
- Commit local sur `dev` (push non demandé pour cette séance).

### Blocages
- Aucun (`BLOCKERS.md` non créé).

### Prochaine séance
- Revue utilisateur des correctifs ; PR `dev` → `main` (CI) sur instruction explicite ; clôture P1 (conception §8) après validation du mode interrogation.

---

## 2026-12-07 — Séance 24 : diagnostic de l'état de la base après acquisition de 6 PDF (séance d'explication)

### Actions réalisées
- **Séance d'explication uniquement — aucun fichier de code modifié.** Diagnostic des retours de test utilisateur après `pipeline` sur 6 PDF :
  1. Colonnes `dc_title`, `dc_date`, `dc_type`, `dc_identifier`, `dc_language`, `dc_rights`, `issuer_id`, `reference`, `attributes` vides et tables filles vides : comportement attendu si seule l'étape 0-1 a tourné (`pipeline` sans `--analyze`). `persist()` (pipeline.py:60) n'écrit que `source_file`, `date_added`, `status`, `dc_format` (+ ligne `conversion`) ; `dc_title`/`attributes`/`confidence` sont écrits par `write_record()` (pipeline.py:153), `issuer_id` par `analyze_base` (pipeline.py:260), et les tables `document_subject`/`document_description`/`document_category` uniquement par `write_record()` — le tout sous `pipeline --analyze`. `document_agent` et `reference` ne sont écrits par aucune étape du code actuel (réservés).
  2. Colonne `confidence` absente de la base bien que présente dans `schema.sql` : `CREATE TABLE IF NOT EXISTS` n'altère jamais une table existante ; la colonne provient du CREATE (base fraîche) ou de la migration idempotente d'`init_db` (`ALTER TABLE document ADD COLUMN confidence REAL`, connection.py), exécutée à chaque `init-db`/`pipeline`. Base créée avant T6.1 et non réinitialisée depuis → relancer `personaldocagent init-db` (idempotent, sans perte) ajoute la colonne. Même avec la colonne, `confidence` reste NULL tant que l'étape 4 n'a pas tourné.
- Aucun document indexé nécessaire pour le diagnostic (l'état dépend des étapes exécutées, pas du contenu).

### Blocages
- Aucun.

### Prochaine séance
- L'utilisateur relance `pipeline --analyze` (avec `MISTRAL_API_KEY`) puis revérifie la base ; en cas d'échec de l'étape 2, les messages « Step 2 analysis: doc_id=N skipped (...) » sur stderr sont le premier indice.

---

## 2026-12-07 — Séance 25 : sémantique métier des colonnes/tables de `document` (séance d'explication)

### Actions réalisées
- **Séance d'explication uniquement — aucun fichier de code modifié.** Réponses aux questions sur la sémantique métier après test correct (`pipeline --analyze`) :
  1. `dc_date` = date du document lui-même (distincte de `date_added`, date d'intégration) ; `dc_type` = genre du document (Facture, Relevé…) ; `dc_identifier` = identifiant externe/interne (n° de facture…) ; `dc_language` = langue du contenu ; `reference` = rattachement modèle sériel (n° de facture, période d'un relevé — cf. conception.md §2 « fiches sérielles »). À ce stade, seules `dc_format` (étape 1) et `dc_title` (étape 4) sont alimentées par le code ; les autres sont prévues au schéma/contrat (`DocumentRecord`) mais pas encore écrites.
  2. `document_agent` vide = normal : table réservée aux éléments Dublin Core répétés creator/contributor pour les rôles autres que l'émission (destinataire, tiers mentionnés) — l'émission étant portée par `issuer_id` ; aucune étape actuelle ne l'alimente.
  3. `document_subject` = mots-clés libres (dc:subject) produits par l'agent d'analyse à l'étape 2 (`keywords`, plafonnés par `max_keywords` de `analysis_policy.yaml`), écrits par `write_record()` (`INSERT OR IGNORE`), et utilisés par l'outil `search_documents(keyword=...)` en mode interrogation.

### Blocages
- Aucun.

### Prochaine séance
- Suite des tests réels du mode interrogation ; clôture P1 sur validation utilisateur.

---

## 2026-12-07 — Séance 26 : inventaire des tables/colonnes jamais renseignées + traces doc des décisions futures (explication)

### Actions réalisées
- **Séance d'explication uniquement — aucun fichier de code modifié.** Inventaire croisé schéma (`db/schema.sql`) × écritures SQL de `src/` :
  - Table jamais écrite : `document_agent` (toutes colonnes).
  - Colonnes jamais écrites : `document.dc_date`, `dc_type`, `dc_identifier`, `dc_language`, `dc_rights`, `reference` ; `issuer.linked_category` (paramètre existe mais toujours appelé avec None). Nuance : `document.status` n'est écrite qu'avec la valeur constante `'active'` (jamais `to_archive`/`to_destroy`). `conversion_fts` n'est alimentée que par triggers (by design).
  - Traces doc des décisions futures : conception.md §3.2 (document_agent = rôles hors émission : destinataire, tiers), §3/§3bis (`reference` = millésime sériel ; `status` = cycle de vie alimentant tri et purges, « tri annuel = liste, jamais suppression »), §3.5/§9.4 (reclassement en masse, catégorie « Non classé »), §4 étape 2 + §3.7 (`issuer.linked_category` = catégories habituelles de l'émetteur pour le contexte agent), §8 P2 (extraction typée par schéma JSON ancrée sur `attributes`/`reference` ; embeddings avec table de vecteurs), §9.2 (extraction XML embarqué Factur-X/camt.053 via la table de routage), contrat `DocumentRecord` (champs dc_* / reference / agents prévus), kanban E3 (« champs issus de l'analyse agentique : titre, date, classement, résumé, émetteur »), SESSIONS.md séance 19 (point ouvert : élargir la whitelist de lecture query — `attributes`, `confidence`, sujets, catégories — non retenu pour l'instant). Adjacent : `pending_review()` (T6.3) existe mais n'est appelé par aucune commande (testé seulement).

### Blocages
- Aucun.

### Prochaine séance
- Tests réels du mode interrogation ; clôture P1 sur validation utilisateur ; PR dev → main sur instruction explicite.

---

## 2026-12-07 — Séance 27 : validation + correctifs + cadrage des évolutions (clôture P1)

### Actions réalisées
- **Validation des travaux de la séance précédente et correctifs livrés** (commit `74c5a09`, poussé sur `dev`) : correction syntaxe `modèleDonnées.mmd` (alias entre crochets uniquement sur les déclarations d'entités, extrémités de relations nues), 5 docstrings ajoutées, externalisation des variables applicatives dans `config/agents.yaml` (`AgentsConfig`), renommage `--question` → `--ask`, langue de réponse query dans la config (`build_system_prompt(language)` + exemple dans le prompt). 122 tests verts.
- **Séances d'appropriation (questions, diagnostic)** : état de la base après acquisition de 6 PDF (colonnes `dc_*`/tables filles vides = étape 0-1 seule ; `confidence` absente = base créée avant T6.1, migration idempotente d'`init_db`) ; sémantique métier des colonnes (`dc_date`, `dc_type`, `dc_identifier`, `dc_language`, `reference`, `document_agent`, `document_subject`) ; inventaire des tables/colonnes jamais renseignées (`document_agent` entière ; `document.dc_date/dc_type/dc_identifier/dc_language/dc_rights/reference` ; `issuer.linked_category` ; `status` constant `'active'`) ; étape 3 = nœuds E3A-E3C de `modèleTraitement.mmd` ; T6.3 = détection seule (`pending_review()` non câblée à une commande CLI).
- **Évolutions demandées et livrées** : titres « Etape 3A/3B/3C » dans `modèleTraitement.mmd` (`a2af6e6`) ; `conception.md` §8 explicité sur P2 (schéma JSON par type, charge de maintenance, critère de décision sur documents réels) + choix acté « pas d'embeddings dans cette version » (`5b64f78`) ; **journalisation du config invoquée à chaque lancement** avec empreintes SHA-256 dans `data/config_usage.log` (`log_config_usage()`, `89fc92b`, 124 tests) ; kanban : **E8/T8.1** (champs non renseignés), **T8.2** (reclassement en masse), **T8.3** (commande CLI de reprise ciblée), **T8.4** (sécurisation config : épinglage par variable d'environnement `PERSONALDOCAGENT_CONFIG` à venir), **E9/T9.1** (UI Streamlit locale) ; passage de **T1.7 + T3.1–T7.3 de « En revue » à « Terminé »** (`e8bf7b8`) → **clôture du périmètre P1** (conception §8).

### Décisions clés
- Pas d'embeddings dans cette version (P2 parallèle écarté) ; P2 extraction typée tranchée ultérieurement sur résultats réels.
- Sécurité config : `--config` surcharge bien le périmètre (risque de détournement vers l'API Mistral) ; pour l'app perso, journalisation (fait) + épinglage par variable d'environnement (T8.4) retenus ; Docker = bonne frontière seulement avec lanceur fixe (mounts RO, config embarquée, clé API dans le conteneur).
- UI Streamlit (T9.1) : connexion SQLite ouverte/fermée à chaque opération (pas de cache), lancement local `127.0.0.1` uniquement, appels API Mistral en thread d'arrière-plan avec progression.

### Validation
- `.venv/bin/python -m py_compile` OK ; `pyflakes src` clean ; `.venv/bin/python -m pytest tests/ -q` → **124 tests passent** ; smoke CLI OK (`query --help` → `--ask`, `config_usage.log` écrit).
- Validation utilisateur sur 6 PDF réels : `Issuers: 6 known, 0 pending`, `Quality: 6 document(s), 0 pending issuer(s), 0 low-confidence`.
- Push sur `dev` effectué sur instruction explicite.

### Blocages
- Aucun (`BLOCKERS.md` non créé).

### Prochaine séance
- Reprendre les tâches « À faire » : T8.1–T8.4 (EPIC E8), T9.1 (EPIC E9) ; PR `dev` → `main` (CI) sur instruction explicite de l'utilisateur.

---

## 2026-12-08 — Séance 28 : passage de T8.1 en « En cours » + cadrage des décisions (re-documentation)

### Actions réalisées
- **Kanban** (`docs/projet/kanban.md`) : T8.1 déplacée de « À faire » à « En cours » (dépendances T3.1, T6.2 Terminé — règle de passage satisfaite).
- **Fiche de tâche créée** : `docs/tasks/T8.1_champs_non_renseignes.md` — inventaire des champs/tables non renseignés (séance 26) + **8 points de décision explicités (D1–D8)** avec enjeux, options (étape 1 formelle A / contrat étape 2 élargi B / report tracé C) et conséquences pour chaque champ : `dc_date`, `dc_type`, `dc_identifier`, `dc_language`, `dc_rights`, `reference`, `issuer.linked_category`, table `document_agent`.
- Aucun fichier de code modifié ; 124 tests inchangés.

### Décisions clés
- Aucune décision d'implémentation actée à ce stade : la séance est un cadrage. Les options A/B/C sont consignées par champ dans la fiche T8.1 pour décision utilisateur.

### Blocages
- Aucun (`BLOCKERS.md` non créé).

### Prochaine séance
- Décision utilisateur sur D1–D8 (mode de remplissage par champ) puis plan d'implémentation ; tâches « À faire » restantes : T8.2–T8.4 (EPIC E8), T9.1 (EPIC E9) ; PR `dev` → `main` (CI) sur instruction explicite de l'utilisateur.

---

## 2026-12-08 — Séance 29 : explication détaillée du mécanisme JSON de l'étape 2 pour T8.1/D1 (séance d'explication)

### Actions réalisées
- **Séance d'explication uniquement — aucun fichier de code modifié.** Détail du flux « JSON » de l'étape 2 pour D1 (`dc_date`) : la réponse du modèle Mistral est demandée en `response_format={"type": "json_object"}` (`analysis.py:135`) ; le schéma attendu est décrit dans `SYSTEM_PROMPT` (`prompts/analysis.py:19-27`, 6 clés) ; parsing/validation dans `_parse_record` (`analysis.py:55-82`) → `AnalysisRecord` (`contracts.py:26`) ; persistance dans `write_record` (`pipeline.py:144-154`, seuls `dc_title`/`attributes`/`confidence` écrits aujourd'hui). Aucun fichier JSON de schéma n'existe.
- **Décision utilisateur actée pour D1** : `dc_date` extraite de façon agentique (option B), jamais depuis le fichier.

### Blocages
- Aucun.

### Prochaine séance
- Détail un par un des points D2–D8 de la fiche `docs/tasks/T8.1_champs_non_renseignes.md` ; décisions A/B/C par champ ; PR `dev` → `main` (CI) sur instruction explicite.

---

## 2026-12-08 — Séance 30 : synthèse de P2 + enjeu libre/liste fermée pour D2 `dc_type` (séance d'explication)

### Actions réalisées
- **Séance d'explication uniquement — aucun fichier modifié.** Synthèse de `conception.md` §8 pour D2 : P2 « extraction typée » = un schéma JSON par type de document injecté dans le prompt de l'étape 2 (ancrages prévus : `attributes`, table `issuer`), bénéfice agrégats fiables, charge de maintenance récurrente par nouveau type, critère de décision tranché sur documents réels ; P2 parallèle « embeddings » écarté (choix acté 2026-12-07). Lien avec D2 : `dc_type` est la clé qui permettrait de savoir quel schéma P2 appliquer — D2 est un prérequis de P2.
- **Enjeu libre vs liste pour `dc_type`** : libre = filtre `dc_type = ?` et mapping P2 inutilisables (hétérogénéité), zéro config ; liste fermée (pattern déjà existant de `category_id` « MUST be one of », validé dans `_parse_record`) = filtres et P2 fiables, au prix d'une liste courte à définir/maintenir et d'un risque de forçage (prévoir `null` autorisé).

### Blocages
- Aucun.

### Prochaine séance
- Suite des points D3–D8 de la fiche T8.1 ; décisions utilisateur ; PR `dev` → `main` (CI) sur instruction explicite.

---

## 2026-12-08 — Séance 31 : clarification du statut de P2 vs D2 (séance d'explication + re-doc)

### Actions réalisées
- **Séance d'explication + re-documentation — aucun fichier de code modifié.** Correction actée par l'utilisateur : P2 extraction typée **n'est pas acté** (décision 2026-12-07, `conception.md` §8 / kanban T8.1 : tranché ultérieurement sur résultats réels ; pas d'embeddings dans cette version). La formulation « prérequis de P2 » était imprécise : D2 (`dc_type`) se justifie par son propre enjeu (filtre `dc_type` de `search_documents`), et ne serait l'ancrage de P2 que si celui-ci était retenu un jour.
- **Fiche `docs/tasks/T8.1_champs_non_renseignes.md` clarifiée** (D2) : P2 non acté, pas une justification de D2.

### Blocages
- Aucun.

### Prochaine séance
- Suite des points D3–D8 de la fiche T8.1 ; décisions utilisateur ; PR `dev` → `main` (CI) sur instruction explicite.

---

## 2026-12-08 — Séance 32 : validation « pas de P2 pour le moment » + D2 liste de valeurs (séance d'explication)

### Actions réalisées
- **Séance d'explication — aucun fichier de code modifié.** **Validation utilisateur actée** : P2 (extraction typée et embeddings) n'est pas traité pour le moment, aucune anticipation à prévoir dans T8.1.
- **D2 (`dc_type`)** : réponse à la question « la liste de valeurs est-elle inutile sans P2 ? » — **non** : même hors P2, le filtre `dc_type = ?` de `search_documents` (`interrogation/tools.py:40`) est une égalité SQL ; en texte libre (« Facture » / « facture EDF ») il est inutilisable en pratique et le champ perd sa cohérence. La liste fermée (pattern `category_id` existant) reste donc recommandée, au coût d'une liste courte + validation. Décision finale laissée à l'utilisateur.
- Fiche T8.1 : journal mis à jour (validation P2, D1 acté = B).

### Blocages
- Aucun.

### Prochaine séance
- Décision D2 (liste vs libre) puis D3–D8 ; PR `dev` → `main` (CI) sur instruction explicite.

---

## 2026-12-08 — Séance 33 : sensibilité à la casse FTS5 vs colonne ordinaire (vérifié empiriquement)

### Actions réalisées
- **Séance d'explication — aucun fichier modifié.** Test SQLite 3.46.1 en mémoire : FTS5 (tokenizer `unicode61` par défaut, comme `conversion_fts` `schema.sql:78`) est **insensible à la casse** (`MATCH 'facture'` et `MATCH 'FACTURE'` trouvent « Facture EDF ») ; une colonne TEXT ordinaire avec `=` est en collation **BINARY** (sensible à la casse : `'facture' != 'Facture'`) ; `LIKE` et `COLLATE NOCASE` sont insensibles à la casse (ASCII). Conséquence : le filtre `dc_type = ?` (`tools.py:40`) est une égalité BINARY — la FTS5 n'y participe pas, l'argument pro-liste pour D2 tient.

### Blocages
- Aucun.

### Prochaine séance
- Décision D2 puis D3–D8 ; PR `dev` → `main` (CI) sur instruction explicite.

---

## 2026-12-08 — Séance 34 : parcours utilisateur du filtre `dc_type` (séance d'explication)

### Actions réalisées
- **Séance d'explication — aucun fichier modifié.** Le filtre `dc_type = ?` intervient **uniquement en mode interrogation** (commande `query`), jamais dans le pipeline : l'utilisateur pose une question en langage naturel (« quelles sont mes factures de 2025 ? »), l'agent d'interrogation choisit l'outil `search_documents` (function calling, `interrogation/agent.py:25-50`, `dc_type` exposé comme filtre ligne 43) et renseigne `filters.dc_type` ; `search_documents` (`tools.py:57`) construit le WHERE via `_build_where` (`tools.py:39-41`, `d.dc_type = ?`). Sans `dc_type` rempli/normalisé, l'agent doit se rabattre sur le plein texte (FTS5) ou la catégorie — moins direct et fiable pour « tous les documents of type X ».

### Blocages
- Aucun.

### Prochaine séance
- Décision D2 puis D3–D8 ; PR `dev` → `main` (CI) sur instruction explicite.

---

## 2026-12-08 — Séance 35 : FTS5 = interrogation libre, filtres métadonnées = complément structuré (séance d'explication)

### Actions réalisées
- **Séance d'explication — aucun fichier modifié.** Clarification actée : l'agent d'interrogation expose **4 outils distincts** (`agent.py`) : `search_documents` (filtres sur métadonnées structurées : category_id, issuer_id, dates, dc_type, status, keyword — égalités SQL BINARY), `search_fulltext` (**FTS5 sur le contenu extrait**, interrogation libre, insensible à la casse), `read_document`, `aggregate`. FTS5 est bien le mécanisme d'interrogation libre non contraint ; le filtre `dc_type = ?` n'en est pas un substitut mais un complément structuré pour les questions « tous les documents de tel type ». Le choix liste/libre de D2 ne concerne que ce filtre structuré.

### Blocages
- Aucun.

### Prochaine séance
- Décision D2 puis D3–D8 ; PR `dev` → `main` (CI) sur instruction explicite.

---

## 2026-12-08 — Séance 36 : décisions D1–D8 actées + plan d'implémentation T8.1 (conception)

### Actions réalisées
- **Fiche `docs/tasks/T8.1_champs_non_renseignes.md` mise à jour** : décisions actées avec l'utilisateur + plan d'implémentation en 5 étapes (config `document_fields.yaml` avec `dc_types`/`agent_roles`/`dc_rights_default` ; contrat `AnalysisRecord` + `SYSTEM_PROMPT` v2.0.0 + validations de forme dans `_parse_record` ; persistance `write_record` (dc_date/dc_type/dc_identifier/dc_language + INSERT `document_agent`) et `persist` (dc_rights étape 1) ; tests TU/TI ; doc + kanban).
- **Décisions actées** : D1 `dc_date` = B (agentique, ISO) ; D2 `dc_type` = liste fermée en config + null ; D3 `dc_identifier` = B (forme seule) ; D4 `dc_language` = B (ISO 639-1) ; D5 `dc_rights` = A (défaut config, étape 1) ; D6 `reference` = C (report tracé) ; D7 `issuer.linked_category` = C **temporaire** (réévaluer quand fonds étoffé) ; D8 `document_agent` = B (liste `agents` rôles contraints, INSERT idempotent, pas de référentiel d'autorité). Règle générale : bornage = validation de forme seule, aucun recoupement sémantique inter-champs. **P2 non traité** (validation utilisateur).
- Aucun fichier de code modifié ; 124 tests inchangés.

### Blocages
- Aucun.

### Prochaine séance
- Implémentation T8.1 selon le plan (étapes 1-5) : tests d'abord, puis code, `pytest` vert, kanban « En revue » ; PR `dev` → `main` (CI) sur instruction explicite de l'utilisateur.

---

## 2026-12-08 — Séance 37 : implémentation T8.1 (champs non renseignés)

### Actions réalisées
- **Config (étape 1)** : `config/document_fields.yaml` (`dc_types`, `agent_roles`, `dc_rights_default`) + `DocumentFieldsConfig` dans `config.py` v0.3.0 — fichier **optionnel** (défauts identiques au YAML) pour ne pas casser les configs de test partielles.
- **Étape 2 (étape 2 du plan)** : `AnalysisRecord` + `dc_date`/`dc_type`/`dc_identifier`/`dc_language`/`agents` (`contracts.py` v0.2.0) ; `SYSTEM_PROMPT` v2.0.0 + `build_user_prompt` injecte `dc_types`/`agent_roles` (`prompts/analysis.py` v0.2.0) ; `analyze(..., fields=None)` + validations de forme dans `_parse_record` (`analysis.py` v0.4.0 : ISO 8601, ISO 639-1, liste `dc_types`, rôles `agent_roles`, ≤ 5 agents, `dc_identifier` ≤ 64 car.) — aucun recoupement sémantique inter-champs (règle actée).
- **Persistance (étape 3)** : `write_record` écrit `dc_*` + `INSERT OR IGNORE document_agent` ; `persist(conn, result, dc_rights)` écrit `dc_rights` (étape 1, valeur config) ; `analyze_base` passe `fields=config.document_fields` (`pipeline.py` v0.8.0).
- **Tests (étape 4)** : TU-53–TU-61 + TI-10 (`tests/plan_tests.md`) ; fakes `_fake_analyze(..., fields=None)` mis à jour. **134 tests passent**, `pyflakes src` clean, `py_compile` OK.
- **Doc (étape 5)** : `conception.md` §4 (étape 2 + remarque reports D6/D7), `README.md`/`README.en.md` (config), kanban T8.1 → « En revue », fiche T8.1 statut/journal.

### Décisions clés
- D1=B, D2=liste config, D3=B (forme seule), D4=B, D5=A, D6=C (report), D7=C temporaire, D8=B — cf. fiche T8.1. Bornage = validation de forme seule.

### Blocages
- Aucun.

### Prochaine séance
- Revue utilisateur de T8.1 (kanban « En revue » → « Terminé ») ; tâches « À faire » : T8.2–T8.4, T9.1 ; PR `dev` → `main` (CI) sur instruction explicite de l'utilisateur.

---

## 2026-12-08 — Séance 38 : T8.2 passée en « En cours » + nature de l'opération actée (conception)

### Actions réalisées
- **Kanban** : T8.2 déplacée de « À faire » à « En cours » (dépendances T1.3, T6.1 Terminé).
- **Fiche créée** : `docs/tasks/T8.2_reclassement_en_masse.md` — éléments de conception actés (`category.active` fusion/renommage sans perte d'historique, catégorie « Non classé », `document_category.is_primary`) + 4 points de décision ouverts (forme CLI, sémantique historique, portée, fusion active=0).
- **Décision actée avec l'utilisateur** : le reclassement en masse est une opération **programmatique (déterministe)**, jamais agentique — aucun appel au modèle ; l'agent d'interrogation peut seulement suggérer en amont.

### Blocages
- Aucun.

### Prochaine séance
- Conception T8.2 : trancher les 4 points de décision puis plan d'implémentation ; revue T8.1 (« En revue » → « Terminé ») ; PR `dev` → `main` (CI) sur instruction explicite.

---

## 2026-12-08 — Séance 39 : conception T8.2 actée + plan d'implémentation (conception)

### Actions réalisées
- **Fiche `docs/tasks/T8.2_reclassement_en_masse.md` consolidée** : décisions actées + plan en 5 étapes.
- **Décisions actées** : opération **programmatique** (jamais agentique, cible fournie explicitement) ; sous-commande CLI dédiée `reclassify --from/--to` en **labels** (normalisation, erreur si inconnu/ambigu) + fonction Python testable ; historique **variante 2** (`document_category.valid_to`, PK élargie `(doc_id, category_id, classification_date)` ; `category.valid_from/valid_to`, `active = valid_to IS NULL`) ; portée = **toutes** les lignes de la source, `is_primary` propagé ; source **toujours active par défaut**, option `--deactivate-source` facultative.
- Aucun code modifié ; 134 tests inchangés.

### Blocages
- Aucun.

### Prochaine séance
- Implémentation T8.2 (étapes 1-5) : migration schéma, `resolve_category`/`reclassify`, CLI, TU/TI, `pytest` vert, kanban « En revue » ; revue T8.1 ; PR `dev` → `main` (CI) sur instruction explicite.

---

## 2026-12-08 — Séance 40 : implémentation T8.2 (reclassement en masse)

### Actions réalisées
- **Schéma** : `category` + `valid_from`/`valid_to` ; `document_category` recréée avec PK `(doc_id, category_id, classification_date)` + `valid_to` ; migration idempotente dans `init_db` (`db/connection.py` v0.3.0).
- **Logique** (`classification.py` v0.2.0) : `resolve_category(label)` (normalisation, inconnu/ambigu → erreur) ; `reclassify(conn, from, to, deactivate_source, now)` — déplace toutes les lignes courantes de la source, clôture `valid_to`, insère la nouvelle ligne (is_primary propagé), idempotent, option `deactivate_source` (active=0 + valid_to) ; `load_tree` renseigne valid_from/valid_to.
- **Persistance/CLI** : `write_record` idempotent sur la ligne courante (`valid_to IS NULL`) ; `cli.py` v0.9.0 — commande `reclassify --from "A" --to "B" [--deactivate-source]` avec rapport.
- **Tests** : TU-62–TU-66 + TI-11 (`tests/plan_tests.md`, nouveau `tests/integration/test_cli_reclassify.py`). **142 tests passent** (2 runs stables), `pyflakes src` clean.
- **Doc** : `conception.md` §3 (valid_from/valid_to, PK, reclassify), README.md/README.en.md (commande), kanban T8.2 → « En revue », fiche T8.2.

### Décisions clés
- Reclassement programmatique (jamais agentique) ; labels saisis (pas d'id) ; variante 2 (valid_to + PK élargie) ; portée = toutes les catégories du document ; source active par défaut, `--deactivate-source` facultatif.

### Blocages
- Aucun.

### Prochaine séance
- Revue utilisateur T8.1 + T8.2 (« En revue » → « Terminé ») ; tâches « À faire » : T8.3, T8.4, T9.1 ; PR `dev` → `main` (CI) sur instruction explicite.

---

## 2026-12-08 — Séance 41 : T8.3 passée en « En cours » + fiche (conception)

### Actions réalisées
- **Kanban** : T8.3 déplacée de « À faire » à « En cours » (dépendances T4.3, T6.3 Terminé).
- **Fiche créée** : `docs/tasks/T8.3_reprise_ciblee.md` — objectif (boucle E6 du `modèleTraitement.mmd` : `pending_review()` → ré-analyse étape 2 → réécriture étape 4, avec rapport) + 3 points de décision ouverts (forme CLI `review` vs `pipeline --review` ; portée avec ou sans rapprochement émetteur ; contenu du rapport).
- Rappel : `pending_review()` (T6.3) existe mais n'est appelé par aucune commande (séance 26).

### Blocages
- Aucun.

### Prochaine séance
- Conception T8.3 (3 points de décision) puis implémentation ; revue T8.1/T8.2 ; PR `dev` → `main` (CI) sur instruction explicite.

---

## 2026-12-08 — Séance 42 : conception T8.3 actée + plan d'implémentation (conception)

### Actions réalisées
- **Fiche `docs/tasks/T8.3_reprise_ciblee.md` consolidée** : décisions + plan en 4 étapes.
- **Décisions actées** : sous-commande CLI dédiée `review` ; portée complète (ré-analyse étape 2 + rapprochement émetteur si `issuer_id` NULL + réécriture fiche étape 4, E6 → E3A) ; rapport en 3 compteurs (retraités / encore en attente / échoués).
- **Plan** : `review_base(config_dir, base, client=None)` dans `pipeline.py` (boucle `pending_review` → analyze → resolve_issuer → write_record, rapport dict) ; CLI `review` ; TU-67+ / TI-12 ; doc + kanban.
- Aucun code modifié ; 142 tests inchangés.

### Blocages
- Aucun.

### Prochaine séance
- Implémentation T8.3 (étapes 1-4) ; revue T8.1/T8.2 ; PR `dev` → `main` (CI) sur instruction explicite.

---

## 2026-12-08 — Séance 43 : implémentation T8.3 (reprise ciblée, boucle E6)

### Actions réalisées
- **`pipeline.py` v0.9.0** : `review_base(config_dir, base, client=None)` — boucle `pending_review()` → `analyze` (avec `fields`) → rapprochement émetteur si `issuer_id` NULL → `write_record` ; rapport `{reviewed, failed, still_pending}` (still_pending recalculé après) ; échecs comptés + stderr « skipped ».
- **`cli.py` v0.10.0** : sous-commande `review` avec rapport « Review: N re-analyzed, M still pending, K failed ».
- **Tests** : TU-67–TU-70 (`tests/unit/test_review.py`) + TI-12 (`tests/integration/test_cli_review.py`) ; `plan_tests.md`. **146 tests passent**, `pyflakes src` clean, `py_compile` OK.
- **Doc** : README.md/README.en.md (commande `review`), kanban T8.3 → « En revue », fiche T8.3.

### Décisions clés
- Sous-commande `review` dédiée ; portée complète (analyse + émetteur + fiche, E6 → E3A) ; rapport 3 compteurs. Seuls les documents signalés sont retraités ; opération idempotente.

### Blocages
- Aucun.

### Prochaine séance
- Revue utilisateur T8.1–T8.3 (« En revue » → « Terminé ») ; tâches « À faire » : T8.4, T9.1 ; PR `dev` → `main` (CI) sur instruction explicite.

---

## 2026-12-08 — Séance 44 : T8.4 passée en « En cours » + fiche (conception)

### Actions réalisées
- **Kanban** : T8.4 déplacée de « À faire » à « En cours » (dépendance T1.4 Terminé).
- **Fiche créée** : `docs/tasks/T8.4_securisation_config.md` — déjà livré : journalisation `data/config_usage.log` + SHA-256 (`log_config_usage()`, 89fc92b) ; reste à faire : épinglage par variable d'environnement `PERSONALDOCAGENT_CONFIG` (refus de `--config` si définie ; ordre env > `--config` > défaut `./config`), tests, README section sécurité.

### Blocages
- Aucun.

### Prochaine séance
- Implémentation T8.4 ; revue T8.1–T8.3 ; PR `dev` → `main` (CI) sur instruction explicite.

---

## 2026-12-08 — Séance 45 : implémentation T8.4 (épinglage config par variable d'environnement)

### Actions réalisées
- **`config.py` v0.4.0** : `resolve_config_dir(config_arg, env)` + `CONFIG_ENV_VAR = "PERSONALDOCAGENT_CONFIG"` — ordre env > `--config` > `./config` ; env définie + `--config` ≠ défaut → `ValueError` (refus) ; `--config` == défaut non refusé.
- **`cli.py` v0.11.0** : `--config` passe à `default=None` ; résolution avant `log_config_usage` ; refus via `parser.error` (SystemExit 2) ; journal toujours écrit avec le répertoire résolu (épinglé si env).
- **Tests** : TU-71–TU-75 (`tests/unit/test_config.py`, `plan_tests.md`). **152 tests passent**, `pyflakes src` clean, `py_compile` OK.
- **Doc** : README.md/README.en.md (section « Sécurité » : épinglage, ordre de résolution, journal `data/config_usage.log`, limites — frontière réelle = compte OS), kanban T8.4 → « En revue », fiche T8.4.

### Décisions clés
- `PERSONALDOCAGENT_CONFIG` épingle la config ; `--config` refusé (parser.error) si explicitement passé avec une autre valeur ; journal d'audit inchangé.

### Blocages
- Aucun.

### Prochaine séance
- Revue utilisateur T8.1–T8.4 (« En revue » → « Terminé ») ; dernière tâche « À faire » : T9.1 (UI Streamlit) ; PR `dev` → `main` (CI) sur instruction explicite.

---

## 2026-12-08 — Séance 46 : clôture de séance — EPIC E8 implémentée (T8.1–T8.4) + push sur dev

### Actions réalisées
- **T8.1** (séance 37) : champs non renseignés remplis — `dc_date`/`dc_type`/`dc_identifier`/`dc_language` (extraction agentique, validations de forme, prompt v2.0.0, `document_fields.yaml`), `dc_rights` (config, étape 1), `document_agent` (liste `agents`, INSERT idempotent) ; `reference` et `issuer.linked_category` en report tracé (D7 temporaire). 134 tests.
- **T8.2** (séance 40) : reclassement en masse programmatique — commande `reclassify --from/--to [--deactivate-source]` en labels ; `valid_from`/`valid_to` sur `category` et `document_category`, PK élargie `(doc_id, category_id, classification_date)`, historique conservé, idempotent. 142 tests.
- **T8.3** (séance 43) : reprise ciblée (boucle E6) — `review_base()` + commande `review` (analyse + rapprochement émetteur + fiche, seuls les documents signalés, rapport 3 compteurs). 147 tests.
- **T8.4** (séance 45) : sécurisation config — `PERSONALDOCAGENT_CONFIG` épingle le répertoire (ordre env > `--config` > défaut, refus explicite), journal `data/config_usage.log` à chaque lancement. 152 tests.
- **État final** : 152 tests verts (runs stables), `pyflakes src` clean ; kanban « En revue » : T8.1–T8.4 ; « À faire » : T9.1 (EPIC E9, UI Streamlit) ; 10 commits locaux sur `dev` cette journée, **push sur `dev` effectué sur instruction explicite** (séance 46).

### Décisions clés
- P2 non traité (validation utilisateur) ; bornage agentique = validation de forme seule ; reclassement programmatique en labels avec historique `valid_to` ; reprise ciblée en commande `review` dédiée ; config épinglable par variable d'environnement.

### Problèmes rencontrés
- TI-12 non déterministe (émetteur non résolu) → corrigé (commit 75fe4c9).

### Blocages
- Aucun (`BLOCKERS.md` non créé).

### Prochaine séance
- Retours de tests utilisateur sur T8.1–T8.4 (« En revue » → « Terminé ») ; sinon T9.1 (UI Streamlit locale, EPIC E9) ; PR `dev` → `main` (CI) sur instruction explicite de l'utilisateur.

---

## 2026-12-10 — Séance 47 : revue utilisateur EPIC E8 (T8.1–T8.4 validées → Terminé) + création T7.4 (validation)

### Actions réalisées
- **Revue utilisateur T8.1–T8.4, toutes validées** : T8.1 (champs `dc_*`/`dc_rights`/`document_agent` remplis ; `reference` et `issuer.linked_category` NULL conformes aux reports tracés D6/D7) ; T8.2 (`reclassify` 9→54 sur 6 documents avec `--deactivate-source` ; historique `valid_to` conforme : ancienne ligne clôturée, nouvelle ligne courante) ; T8.3 (`review` : 4 documents signalés repris, 0 still pending, 0 failed, fiches réécrites en base) ; T8.4 (épinglage `PERSONALDOCAGENT_CONFIG` : refus de `--config` explicite confirmé (exit 2) quand la variable est définie dans la session ; journal `data/config_usage.log` conforme).
- **Kanban** : T8.1–T8.4 passées « Terminé » ; EPIC E8 clôturée. Fiches T8.1–T8.4 mises à jour. Commits locaux : 1324fee, 76e3e31.
- **Nouvelle tâche T7.4** créée au kanban (« À faire », EPIC E7, dépendances T7.2/T7.3) : gestion de la mémoire de contexte de l'agent d'interrogation. Constats actés : l'historique `data/query_history.json` est chargé à chaque lancement de `query` et réinjecté **intégralement** à chaque appel API (`agent.py` `ask()`), sans purge ni compaction ; `MAX_TURNS = 10` ne borne que les tours d'outils par question (dépassement → `ValueError`, exit REPL « Erreur: ... », échange partiel persisté quand même). Commit local : 79beb7c.
- **Vérifications code/bac à sable** : `load-tree` ne ferme jamais de catégorie et ne touche pas `document_category` (repro) ; `--config` accepte tout chemin, y compris absolu hors arborescence projet (test `/tmp/pda-config-test`) ; refus T8.4 reproduit (exit 2) avec la variable définie.

### Décisions clés
- T8.1–T8.4 validées par l'utilisateur → « Terminé » ; revue de l'EPIC E8 clôturée.
- T7.4 créée pour borner la mémoire de contexte de l'agent d'interrogation (stratégie de purge/compaction à définir en conception).

### Problèmes rencontrés
- Confusions résolues avec l'utilisateur : chemins Windows (`~` non expansé par PowerShell ; `C:Users` = chemin relatif au lecteur, pas la racine) ; variable d'environnement non perçue par la session active (définie hors session → nouvelle fenêtre requise ; `$env:` dans la même fenêtre = effet immédiat).
- Point noté, hors revue : le filtre par catégorie de `search_documents` (`interrogation/tools.py:30`) ne filtre pas `valid_to IS NULL` → une recherche par catégorie inclut aussi les classements historiques (à traiter : correctif ou nouvelle tâche, à décider).

### Blocages
- Aucun (`BLOCKERS.md` non créé).

### Prochaine séance
- T7.4 (mémoire de contexte agent) ou T9.1 (UI Streamlit locale, EPIC E9) ; PR `dev` → `main` (CI) sur instruction explicite de l'utilisateur.

---

## 2026-12-10 — Séance 48 : T7.5 implémentée (filtre catégorie sur classement courant + alignements Mermaid) (implémentation)

### Actions réalisées
- **T7.5 créée au kanban** (« En cours », EPIC E7, dépendances T7.1/T8.2) + fiche `docs/tasks/T7.5_filtre_categorie_courant.md` : correctif du filtre par catégorie de `search_documents` + alignements documentaires demandés.
- **Correctif code** : `interrogation/tools.py` `_build_where` — clause catégorie complétée par `AND dc.valid_to IS NULL` (seul le classement courant matche, conforme à T8.2).
- **Test** : TU-76 (`tests/unit/test_query_tools.py`, enregistré dans `tests/plan_tests.md`) — document reclassé : recherche par ancienne catégorie = vide, par nouvelle = le document. **153 tests passent** (2 runs stables), `pyflakes src` clean, `py_compile` OK.
- **Doc** : `docs/conception/modèleDonnées.mmd` aligné sur les noms réels en base (`category`, `document_subject`, `document_category`, `issuer`, `source_file`, `date_added`, `status`, `value`, etc. — alias français supprimés) ; `docs/conception/modèleTraitement.mmd` : « Etape 5A - », « Etape 6 - », « Etape 7 - » ajoutés aux nœuds E5A/E6/E7.
- Kanban T7.5 → « En revue » ; fiche mise à jour.

### Décisions clés
- T7.5 : un seul correctif + TU (pas de TI dédié, le TU couvre le filtre ; comportement CLI inchangé).
- Alignements Mermaid : nommage sur les noms réels en base + références E5A/E6/E7 ; puis, sur demande utilisateur, enrichissement du modèle de données avec les colonnes réelles ajoutées par T6.1/T8.2 (`document.confidence`, `category.valid_from/valid_to`, `document_category.valid_to`).

### Problèmes rencontrés
- Aucun.

### Blocages
- Aucun (`BLOCKERS.md` non créé).

### Prochaine séance
- Revue utilisateur T7.5 (« En revue » → « Terminé ») ; puis T7.4 (mémoire de contexte) ou T9.1 (UI Streamlit, EPIC E9) ; PR `dev` → `main` (CI) sur instruction explicite de l'utilisateur.

---

## 2026-12-10 — Séance 49 : conception T7.6 « oubli d'un document » actée + kanban (T7.5 Terminé, T7.4/T7.6 À faire) (conception)

### Actions réalisées
- **Conception T7.6 actée avec l'utilisateur** (fonctionnalité « oubli ») : purge de la **base uniquement** par `doc_id` (fichier physique jamais touché, appli lecture seule), exclusion **unitaire** du `source_file` canonique dans `exclusions:` de `perimeter_access.yaml` (écrite avant la suppression, journalisée), CLI `forget --doc-id N` + outil agent `forget_document(doc_id)` avec double garde (prompt + vérification historique `user` + audit `data/forget.log`), idempotent. Décisions consignées dans la fiche `docs/tasks/T7.6_oubli_document.md` (D1-D5 + plan).
- **Kanban** : T7.6 créée (« À faire » + description + ligne EPIC E7, dépendances T1.4/T7.3) ; T7.5 passée « Terminé » (validation utilisateur) ; T7.4 remise en « À faire » (retirée par erreur lors de la séance 48).
- Aucun code modifié ; 153 tests inchangés.

### Décisions clés
- Oubli = `doc_id` ; purge cascade complète (pas d'archivage/statut) ; exclusion unitaire par fichier, écrite avant suppression ; outil agent avec garde prompt + code + audit.

### Blocages
- Aucun.

### Prochaine séance
- Implémentation T7.6 (sur feu vert) ou T7.4 ; revue kanban ; push/PR sur instruction explicite.

---

## 2026-12-17 — Séance 50 : T7.4, T7.6 et T9.1 implémentées + PR #1 dev→main mergée

### Actions réalisées
- **T7.4 (mémoire de contexte agent query)** : conception actée point par point (S1–S5, fiche `docs/tasks/T7.4_memoire_contexte.md`) — double seuil en OU (25 blocs OU 64 000 tokens via sidecar `data/query_usage.json`), compaction au début de chaque `ask()` en résumé cumulé unique (message `assistant` marqué en position 1), 5 derniers blocs verbatim, prompt de résumé thématique versionné (`prompts/query.py`), commande `reset-query` dédiée, tout paramétrable dans `agents.yaml`. Implémentée + TU-77 à TU-88 + TI-13 (166 tests). Commit `fcead61`, push `dev`.
- **T7.6 (oubli d'un document)** : points 1–6 actés (fiche `docs/tasks/T7.6_oubli_document.md`) — cœur `forget_document()` dans `interrogation/tools.py`, CLI `forget --doc-id` (ValueError → exit 1 propre), 5ᵉ outil agent avec garde `\bN\b` dans un message `user`, audit `data/forget.log`, contrat `conception.md` §7 mis à jour (5 outils) + addendum §8. Implémentée + TU-89 à TU-95 + TI-14 (173 tests). Commit `fb05d00`, push `dev`.
- **T9.1 (UI Streamlit locale)** : conception 8 points actés (fiche `docs/tasks/T9.1_ui_streamlit.md`) — `app.py` (sidebar config/base, 3 onglets Base & config / Opérations / Interrogation), édition config validée + écriture atomique, pipeline/analyse/review en thread + progression, chat natif avec historique persisté, SQL prédéfinies configurables (`config/predefined_queries.json`, défaut non éditable, fallback disque, SELECT-only, `mode=ro`), commande CLI `ui` encapsulant `streamlit run app.py --server.address 127.0.0.1` (valeur unique). Implémentée + TU-96 à TU-101 (179 tests). Commit `fb941d9`, push `dev`.
- **Fix CI** : la PR #1 a échoué en CI (`test_pipeline_persists_analysis_and_reports_quality`, `assert 'b' == 'a'`) — cause racine : `iter_allowed_files` parcourait le répertoire dans l'ordre du système de fichiers (non déterministe), donc l'ordre d'ingestion/doc_id dépendait de la plateforme. Fix : parcours trié (`perimeter.py` v0.4.0) + TU-102. 180 tests, commit `01b97e7`, push `dev`. CI de la PR #1 repassée au vert.
- **PR #1 « PR ::: Project CLI » (dev → main)** : créée par l'utilisateur, CI verte après le fix, **mergée par l'utilisateur** (122 fichiers).

### Décisions clés
- T7.4 : résumé cumulé unique (pas de tranches empilées — croissance du contexte), déclenchement par taille d'historique totale (hérité + session), dérive sémantique du re-résumage acceptée, résumé thématique sans identifiants.
- T7.6 : cœur dans `tools.py` comme les autres outils ; séparation CLI admin (`forget`) / utilisateur (`query`) ; registre des oublis = `exclusions:` de `perimeter_access.yaml` + audit `forget.log` (rien en base, choix D2).
- T9.1 : 3 onglets, `personaldocagent ui` seule façon de lancer l'UI (127.0.0.1 uniquement), requêtes SQL en fichier de config (défaut non éditable en UI, fallback disque), écriture atomique des configs.
- Langue de réponse query déjà paramétrée (`agents.yaml` `query_answer_language`) — confirmé, aucune action.

### Validation
- `uv lock --check` OK, `uv sync --locked` OK, `compileall` OK, `pyflakes src` clean, **180 tests passent**. CI PR #1 : success.

### Blocages
- Aucun (`BLOCKERS.md` non créé).

### Prochaine séance
- Retours de test de l'UI (T9.1, `personaldocagent ui`) ; validation utilisateur des tâches en « En revue » (T7.4, T7.6, T9.1 → « Terminé »).

---

## 2026-12-18 — Séance 51 : retours de test UI (T9.1) enregistrés dans une nouvelle tâche T9.2 (validation)

### Actions réalisées
- **Tâche T9.2 créée dans le kanban** (`docs/projet/kanban.md`, EPIC E9) : « Retours de test de l'UI Streamlit (améliorations d'UI + correctifs d'exécution) », colonne « À faire », dépendance T9.1 ; description ajoutée dans « Description des tâches ».
- **Retours de test enregistrés en détail** dans la fiche `docs/tasks/T9.2_retours_test_ui.md` : A. UI (sidebar, volet Administration ex « Base & config », volet Operations, volet Conversation ex « Interrogation », nouveau volet « Querying »), B. traduction en anglais des requêtes prédéfinies (2 fichiers JSON), C. exécution (warning `use_container_width`, `NameError: st` dans `run_in_thread` pour pipeline et review, erreur `reclassify` sur catégorie inconnue) + questions ouvertes listées.
- **Correctif C.2.1/C.2.2 implémenté** (feu vert utilisateur) : cause racine = `import streamlit as st` local à `main()` (`app.py:161`), `st` invisible de `run_in_thread` → `NameError` avant le démarrage du thread. Fix dans `app.py` : état des jobs dans un dict module `_JOB_STATE` (le thread n'accède plus à `st.session_state`), `_wait_thread(st, key, label)` reçoit `st` en paramètre (thread principal), TU-103 (`tests/unit/test_app.py` + `tests/plan_tests.md`). Kanban T9.2 → « En cours ». Vérifications : `py_compile` OK, `pyflakes src app.py` clean, **181 tests passent**. Commit + push `dev` (instruction explicite).

### Décisions clés
- Question utilisateur « arrêt propre d'une exécution Streamlit » : réponse actée — **Ctrl+C dans le terminal est le fonctionnement standard** pour arrêter `streamlit run` ; il n'existe pas de bouton/commande d'arrêt du serveur dans l'UI (`st.stop()` ne fait qu'interrompre la réexécution courante du script, pas le serveur).
- Question « message affiché si `PERSONALDOCAGENT_CONFIG` non renseignée » : constaté dans `app.py:177-179` — **aucun message** n'est affiché dans ce cas (le `st.warning` n'apparaît que si la variable est définie).

### Blocages
- Aucun (`BLOCKERS.md` non créé).

- **Retours v2 reçus et enregistrés** dans la fiche T9.2 (remplace la v1) : suppression des champs d'information à gauche des boutons (remplacés par des fenêtres de confirmation pour init-db/reset-query/load-tree), de la contrainte de position de la case « Inclure l'analyse » et de la question succès/échec de A.2.1.2.
- **Retest utilisateur du fix C.2.1/C.2.2 confirmé** (plus d'exception) + nouveau point C.3 : barre de progression qui disparaît en 1-2 s et demande de journalisation des sorties de commandes. Cause racine de la barre : `st.rerun()` dans `_wait_thread` relance le script depuis le haut, où le bouton n'est plus pressé → plus de polling. **Correctif C.3 implémenté** (feu vert) : polling déplacé hors du bloc bouton (appel à chaque rerun, barre animée via `start` dans `_JOB_STATE`) + `src/personaldocagent/journal.py` (`log_command` → `data/commands.log`, ne lève jamais) câblé dans `run`/`analyze_base`/`review_base`/`reclassify`/`forget_document` (start/done/failed) → CLI et UI produisent le même journal. TU-104 à TU-106 (`tests/unit/test_journal.py`). Vérifications : `py_compile` OK, `pyflakes src app.py` clean, **184 tests passent**. Commit `81e5c70` pushé sur `dev` (instruction explicite).
- **Retest C.3** : journal OK (CLI + UI), barre toujours disparue en 1-2 s. Cause racine : `_JOB_STATE` était une globale de `app.py`, réinitialisée à chaque rerun Streamlit (namespace `__main__` neuf à chaque passe). **Fix** (feu vert) : état déplacé dans `src/personaldocagent/ui_state.py` (`JOB_STATE`, module importé → mis en cache dans `sys.modules`, persiste entre les reruns) ; TU-107. **185 tests**, `pyflakes` clean. Commit `1a7ec74` pushé sur `dev` (instruction explicite). **Retest utilisateur : comportement confirmé correct.**
- **Nouveau point UX (séance 51)** : la barre `tick % 100` « repart » en fin de job, suggérant une progression calculée. **Décision (feu vert)** : indicateur indéterminé + temps écoulé. Itération 1 : `st.spinner` (flotte en haut à droite — comportement standard Streamlit, confirmé à l'utilisateur). Itération 2 (feu vert + push autorisé, messages en anglais) : **`st.status` en ligne** à la place de l'ancienne barre (`state="running"` + elapsed → `complete`/`error`), libellés anglais (« Pipeline running... (42 s) » / « Pipeline done (118 s) ») ; TU-108 réécrit. **186 tests**, `pyflakes` clean. Commit `95ad542` pushé sur `dev`. **Retest utilisateur : comportement confirmé conforme.**
- **C.2.3 (reclassify)** : réponse actée — `resolve_category` ne accepte que les libellés des catégories **actives** de l'arbre (correspondance exacte normalisée ; cible inactive refusée aussi). **Décision (feu vert, option 1)** : comportement conservé (création de catégories uniquement via seed YAML) + message d'erreur enrichi avec suggestions de libellés proches (`difflib.get_close_matches`, « did you mean: ... ») ou nombre de catégories actives ; TU-109. **187 tests**, `pyflakes` clean.
- **C.1 (warning au lancement)** : cause = `st.dataframe(df, use_container_width=True)` (`app.py:369`, usage unique). **Fix (feu vert + push autorisé)** : `width="stretch"` (Streamlit 1.68) — warning supprimé. **187 tests**, `pyflakes` clean. Commits `5f3eae5` (C.2.3) + `04ca278` (C.1) pushés sur `dev`.
- **B (requêtes prédéfinies, feu vert)** : `config/predefined_queries.default.json` traduit en anglais (6 requêtes, alias SQL et colonnes) ; `cli.py` « Erreur: » → « Error: » (2x). Note : le fichier utilisateur `config/predefined_queries.json` (copie runtime) doit être supprimé localement pour régénérer la version anglaise. **Scan du français restant** : `app.py` — tous les libellés UI encore en français (seront traités au point A) ; `src/` — plus de message affiché en français, sauf `config.py:74` `dc_rights_default="privé — usage personnel"` (valeur de donnée écrite en base, pas un message — laissée inchangée). **187 tests**, `pyflakes` clean. Commit `42eb96d` pushé sur `dev`.
- **A.1 (sidebar, feu vert)** : « Parameters », « Application Configuration File » / « Application Database » + infobulles « Enter the ... and press Enter to apply », warning « PERSONALDOCAGENT_CONFIG environment variable set to: ... » et `st.info` « ... not set » quand la variable est absente (avant : aucun message). **187 tests**, `pyflakes` clean.
- **A.2 (espace central, feu vert)** : titre « Personal Document Agent » (page + affichage) ; lien « Deploy » = élément standard de la toolbar Streamlit, **ignoré** (pas de `toolbarMode=minimal`, la toolbar Stop/Rerun est conservée) ; boutons : `width=250` fixe sur les 8 `st.button` (`width="stretch"` écarté car les onglets sont pleine largeur). **187 tests**, `pyflakes` clean. Commit `e377cb2` local (push sur instruction).
- **A.2.1/A.2.1.1 (feu vert)** : onglet « Base & config » → « Administration », section « Base » → « Database » ; boutons « Initialize the Application Database », « Reset Context Memory » (déplacé depuis Operations, après init), « Load the Application's Category Tree » — chacun avec **dialogue de confirmation `st.dialog`** si déjà fait (helpers `base_initialized` / `has_query_history` / `tree_loaded`), action directe sinon ; `st.divider()` avant « Configuration » ; messages du volet en anglais ; TU-110. **188 tests**, `pyflakes` clean. Commit local (push sur instruction).
- **A.2.1.2 (feu vert)** : « Fichier » → « Configuration File » + infobulle « Select the configuration file to edit » ; « Enregistrer » → « Save File » + infobulle. **Réponse spellcheck** : `st.text_area` (Streamlit 1.68) n'a pas de paramètre `spellcheck` → non désactivable côté app, c'est un réglage navigateur. **188 tests**, `pyflakes` clean. Commit `9bcaf1c` local (push sur instruction).
- **A.2.2.1/A.2.2.2 (feu vert)** : « Include analysis (--analyze) » + infobulle, « Launch Pipeline » + infobulle, section « Review », « Launch Review » + infobulle, `st.divider()` entre sections, métriques et messages en anglais (Acquired/Written/Duplicates/Analyzed). **188 tests**, `pyflakes` clean. Commit `f5f54e2` local (push sur instruction).
- **A.2.2.3 (feu vert)** : From/To en `st.selectbox` alimentés par les catégories actives (`active_category_labels`, TU-111) — **complétion en tapant via `filter_mode="fuzzy"`** (natif `st.selectbox` 1.68 ; pas de `st.autocomplete` dans cette version) ; « Deactivate Original Category » + infobulle ; « Launch Reclassification » + infobulle ; séparateur ; message anglais. **189 tests**, `pyflakes` clean. Commit `baf1996` local (push sur instruction).
- **A.2.2.4 (feu vert + push autorisé)** : section « Forget Document » ; selectbox « Document to forget » alimentée par `document_options(base)` (« doc_id — titre (catégorie courante) », complétion fuzzy, TU-112) ; bouton « Forget Document » + **confirmation `st.dialog`** systématique ; messages anglais. La phrase « comment afficher succès/échec » retirée des retours par l'utilisateur (oubli v2). **190 tests**, `pyflakes` clean. Commit `c5ef326` pushé sur `dev`.
- **A.2.3 (feu vert)** : onglet « Conversation » (sous-titre « Chat » supprimé) ; **`st.chat_input` sorti de l'onglet et placé en fin de `main()`** → épinglé en bas nativement (Streamlit 1.68, pin du corps principal), placeholder « What would you like to do or know? » ; **amnésie d'affichage par exécution** (session `chat_history` vide au démarrage, historique disque conservé comme mémoire agent pour `ask()` — comportement CLI) ; champ vide supprimé. **Investigation lignes vides** : cause = messages `assistant` à `content=None` avec `tool_calls` (tours d'outils) rendus en bulles vides → fix `visible_messages()` (user/assistant à contenu non vide uniquement), TU-113. **191 tests**, `pyflakes` clean. Commit local (push sur instruction).
- **A.2.4 (feu vert + push autorisé)** : nouvel onglet « Querying » après « Conversation » ; bloc SQL déplacé (« Predefined Queries ») ; étiquette selectbox masquée (`label_visibility="collapsed"`) ; index du tableau masqué (`hide_index=True`) ; pas de `LIMIT` (décision utilisateur — `st.dataframe` rend tout côté navigateur, à paginer si besoin). **191 tests**, `pyflakes` clean. Commits pushés sur `dev` (`27bb0a8`).
- **Kanban T9.2 → « En revue »** (tous les points A/B/C traités, 191 tests verts) ; validation utilisateur en attente. Commit local (push sur instruction).
- **Question ouverte (séance 51)** : volet dédié à la hiérarchie des catégories en vue arborescente — options identifiées : `st.expander` imbriqués (natif, repliable), `st.graphviz_chart` (DOT, graphe visuel), HTML/JS custom via `components.html`. Pas de `st.tree`/`st.mermaid` en 1.68.

### Clôture de séance (2026-12-18, séance 51)
- **T9.2 « En revue »** : tous les retours v2 traités (A.1→A.2.4, B, C.1→C.3) — 191 tests verts, `pyflakes` clean, aucun warning au lancement. 10 commits pushés sur `dev` (`f633150`…`27bb0a8`).
- **T9.3 créée** (« Category Tree », À faire, dépendance T9.2) : expanders imbriqués + compteurs de documents + liste des documents aux feuilles ; fiche `docs/tasks/T9.3_volet_category_tree.md`.
- Kanban et fiches à jour ; ce commit est pushé sur `dev`.

### Prochaine séance
- Validation utilisateur de T9.2 (derniers tests UI) → « Terminé » ; revue des tâches en « En revue » (T7.4, T7.6, T9.1) ; implémentation T9.3 sur feu vert ; PR `dev` → `main` (CI) sur instruction explicite.

### Prochaine séance
- Retest utilisateur du fix C.2.1/C.2.2 (pipeline/review dans l'UI), puis suite des points T9.2 v2 un par un (A. UI, B. requêtes, C.1/C.2.3 restants) ; validation des tâches en « En revue » (T7.4, T7.6, T9.1) ; PR dev → main sur instruction explicite.

---

## 2026-12-18 — Séance 52 : retours de test UI v3 (T9.2) — 7 correctifs (validation)

### Actions réalisées
- **Retours v3 (7 points) enregistrés dans la fiche T9.2** et traités dans `app.py` :
  1. `st.chat_input` déplacé **dans l'onglet « Conversation » uniquement** (n'apparaît plus dans tous les volets ; le pin natif bas-de-page n'est possible que hors onglet — compromis acté : saisie uniquement dans l'onglet).
  2. & 4. **Confirm/Cancel inopérants des dialogues** (init-db, load-tree) : cause racine confirmée dans la doc Streamlit 1.68 — `st.dialog` hérite de `st.fragment`, un clic ne relance que le fragment. Fix : clic → `st.session_state["dialog_choice"]` + levée du flag + `st.rerun()` (rerun complet) ; lecture du choix via helper pur `resolve_dialog_choice` (**TU-114**, `tests/plan_tests.md`). S'applique à tous les dialogues (init-db, reset-query, load-tree, forget).
  3. **Confirmation « Reset Context Memory »** : elle était implémentée mais conditionnelle (historique non vide) — passée en **confirmation systématique** (action destructive), comme « Forget Document ».
  5. & 6. Selectbox **From/To** (Reclassify) et **Document to forget** initialisées à vide (`index=None` + placeholder).
  7. **Message utilisateur affiché immédiatement** après Entrée (rendu avant l'appel bloquant `ask()`), avec `st.spinner` « The agent is thinking... » pendant la génération.
- **Vérifications** : `py_compile` OK, `pyflakes src app.py` clean, **192 tests passent** (191 + TU-114). Commit local (push sur instruction explicite).

### Décisions clés
- Point 1 : saisie chat cantonnée à l'onglet Conversation (pin bas-de-page abandonné — incompatible avec la restriction à un onglet en Streamlit 1.68).
- Point 3 : confirmation systématique pour reset-query (l'utilisateur s'attendait à une fenêtre de confirmation).
- Points 2/4 : pattern « session_state + st.rerun() dans le fragment dialog » retenu pour tous les dialogues.

### Blocages
- Aucun (`BLOCKERS.md` non créé).

### Prochaine séance
- Retest utilisateur des 7 correctifs (T9.2 « En revue » → « Terminé » si validé) ; revue T7.4/T7.6/T9.1 ; implémentation T9.3 sur feu vert ; PR `dev` → `main` (CI) sur instruction explicite de l'utilisateur.

---

## 2026-12-18 — Séance 53 : retours de test UI v4 (T9.2) — 3 effets de bord corrigés (validation)

### Actions réalisées
- **Retours v4 (3 points) enregistrés dans la fiche T9.2** et traités dans `app.py` :
  1. **Messages d'info absents après confirmation** (Administration/Database) : cause racine — `st.rerun()` juste après `st.success(...)` efface le run courant (tout élément rendu avant un `st.rerun()` est écarté). Fix : suppression des `st.rerun()` post-confirm/cancel (init-db, reset-query, load-tree, forget) ; le flag étant levé par le dialogue, aucun rerun n'est nécessaire.
  2. **Selectbox From/To et Document-to-forget qui se re-remplissent après remise à blanc** : l'état « effacé » d'une selectbox `index=None` n'est pas stable. Fix : valeur vide explicite prépendue via helper pur `with_blank_option` (`[""] + options`, `index=0`) — **TU-115** ; `""` falsy → gardes de boutons conservées.
  3. **Chat : saisie déplacée sous la réponse** : restructuration — message user ajouté à l'historique (affichage immédiat au-dessus de la saisie après rerun), `ask()` lancée en **thread** (`JOB_STATE["chat"]`, statut « Agent running... (Xs) » via `_wait_thread`), puis réinjection des nouveaux messages + `st.rerun()` en fin de réponse : la conversation reste au-dessus de la zone de saisie, en bas du volet Conversation (option B retenue ; option A — chat input hors onglet épinglé — écartée car visible dans tous les volets).
- **Vérifications** : `py_compile` OK, `pyflakes src app.py` clean, **193 tests passent** (192 + TU-115). Commit local (push sur instruction explicite).

### Décisions clés
- Suppression des `st.rerun()` post-confirmation : le dialogue se ferme via le flag levé dans le fragment, pas besoin de rerun — et le rerun aurait effacé le message de succès.
- Valeur vide explicite (`""`) plutôt que `index=None` pour les pickers : remise à blanc stable.
- Chat : pattern thread + rerun (cohérent avec pipeline/review) ; compromis acté — saisie en bas du volet Conversation mais non collée au bas de la fenêtre.

### Blocages
- Aucun (`BLOCKERS.md` non créé).

### Prochaine séance
- Retest utilisateur des 3 correctifs (T9.2 « En revue » → « Terminé » si validé) ; revue T7.4/T7.6/T9.1 ; implémentation T9.3 sur feu vert ; PR `dev` → `main` (CI) sur instruction explicite de l'utilisateur.

---

## 2026-12-18 — Séance 54 : retours de test UI v5 (T9.2) — 3 correctifs (validation)

### Actions réalisées
- **Retours v5 (3 points) enregistrés dans la fiche T9.2** et traités dans `app.py` :
  1. **Dialogue load-tree « branché » sur init-db** : cause racine — `resolve_dialog_choice` popait la clé globale `dialog_choice` sur le premier appel dont le flag ne correspondait pas → consommation croisée. Fix : clé **par flag** (`dialog_choice_<flag}`) ; TU-114 réécrit (test de non-interférence entre flags).
  2. **Message utilisateur en double** : `ask()` ré-ajoute le message `user` dans l'historique ; le code l'ajoutait aussi à la soumission. Fix : helper pur `new_session_messages` (écho user leading écarté) — **TU-116**.
  3. **(Optionnel) Saisie chat toujours visible** : CSS `position: sticky; bottom: 0` sur `div[data-testid="stChatInput"]` dans le volet Conversation (best-effort).
- **Vérifications** : `py_compile` OK, `pyflakes src app.py` clean, **194 tests passent** (193 + TU-116). Commit local (push sur instruction explicite).

### Décisions clés
- Clé de choix de dialogue par flag (pas de clé globale) : un dialogue en attente ne peut plus être consommé par un autre gestionnaire.
- Le doublon venait de la responsabilité partagée de l'ajout du message user (UI + `ask()`) ; l'écho est désormais écarté côté UI.

### Blocages
- Aucun (`BLOCKERS.md` non créé).

### Prochaine séance
- Retest utilisateur des 3 correctifs (T9.2 « En revue » → « Terminé » si validé) ; revue T7.4/T7.6/T9.1 ; implémentation T9.3 sur feu vert ; PR `dev` → `main` (CI) sur instruction explicite de l'utilisateur.

---

## 2026-12-18 — Séance 55 : retour UI v6 (T9.2) — doublon du premier message chat (validation)

### Actions réalisées
- **Diagnostic du doublon du premier message utilisateur** (constaté 1 fois sur 2, absent après relance) : cause racine **côté implémentation**, pas côté chunks LLM — la valeur soumise à `st.chat_input` est re-livrée au rerun suivant quand le script appelle `st.rerun()` dans le même run que la soumission (`_wait_thread` le fait à chaque polling). Si le job agent est déjà terminé à ce run (réponse rapide), la question re-livrée était consommée une 2ᵉ fois → message user dupliqué. Le hasard venait de la latence de la réponse, pas du contenu LLM. **Fix** : `consume_chat_question` (marqueur `chat_consumed` idempotent) — **TU-117**.
- **Vérifications** : `py_compile` OK, `pyflakes src app.py` clean, **195 tests passent**. Commit local (push sur instruction explicite).

### Décisions clés
- Consommation idempotente de la soumission chat (marqueur de session), le statut du job ne suffisant pas (course fin-du-job/rerun).

### Blocages
- Aucun (`BLOCKERS.md` non créé).

### Prochaine séance
- Retest utilisateur (T9.2 « En revue » → « Terminé » si validé) ; revue T7.4/T7.6/T9.1 ; implémentation T9.3 sur feu vert ; PR `dev` → `main` (CI) sur instruction explicite de l'utilisateur.

---

## 2026-12-18 — Séance 56 : validation T7.4/T7.6/T9.1/T9.2 (→ Terminé) + création T10.1 revue de code (gestion de projet)

### Actions réalisées
- **Kanban** : T7.4, T7.6, T9.1, T9.2 passées de « En revue » à **« Terminé »** (validation utilisateur séance 55 : « tous les tests sont bons ») ; dates de validation consignées dans les 4 fiches (`docs/tasks/T*.md`).
- **T10.1 créée** (nouvel EPIC E10 « Revue de code », colonne « À faire », **avant T9.3** sur demande utilisateur, dépendance T9.2) : « Revue de code : étude des factorisations nécessaires et application si oui » — périmètre `src/`, `app.py`, `tests/`, sans régression ; description ajoutée dans « Description des tâches », fiche `docs/tasks/T10.1_revue_de_code.md` créée.
- Aucun code modifié ; **195 tests** inchangés (dernière exécution séance 55).

### Décisions clés
- T10.1 avant T9.3 : la revue de code (factorisations éventuelles) est faite sur une base de code stabilisée avant d'y ajouter le volet Category Tree.

### Blocages
- Aucun (`BLOCKERS.md` non créé).

### Prochaine séance
- T10.1 (revue de code, En cours → En revue) sur feu vert ; puis T9.3 ; PR `dev` → `main` (CI) sur instruction explicite de l'utilisateur.

---

## 2026-12-18 — Séance 57 : T10.1 revue de code — rapport + factorisations appliquées (implémentation)

### Actions réalisées
- **T10.1 passée « En cours »** (séance 56) puis revue effectuée : scan AST (docstrings, code mort, duplications) + lecture de `src/`, `app.py`, `tests/` (~7 900 lignes). Rapport consigné dans `docs/tasks/T10.1_revue_de_code.md`.
- **Correctifs 1–5 appliqués** (feu vert utilisateur) : (1) `pipeline.run_step0` supprimé (code mort) ; (2) `clients.py::mistral_client` factory mémoïsé unique (analysis/ocr/agent ; alias `_client` conservé pour les tests) — la voie OCR hérite du cache ; (3) `journal.append_log` unique pour les 5 helpers de log, sémantique « ne lève jamais » unifiée ; (4) `app.py` : `query_ro()` unique, `connect_ro` dans `db/connection.py`, requête Querying exécutée une seule fois ; (5) docstrings des 4 fermetures d'`app.py` + `import pandas` en tête. Proposition 6 (blocs confirmation Administration) non retenue.
- **Vérifications** : `py_compile` OK, `pyflakes src app.py` clean, **195 tests passent**, 0 docstring manquante, 0 référence à `run_step0`. Commit local (push sur instruction). Kanban T10.1 → « En revue ».

### Décisions clés
- Logs : sémantique unifiée « ne lève jamais » (OSError avalé partout) ; `_log_query` écrit Q et A sur deux lignes horodatées.
- `connect_ro` centralisé dans `db/connection.py` (un seul pattern de connexion).

### Blocages
- Aucun (`BLOCKERS.md` non créé).

### Prochaine séance
- Validation utilisateur T10.1 (« En revue » → « Terminé ») ; puis T9.3 (volet Category Tree) ; PR `dev` → `main` (CI) sur instruction explicite de l'utilisateur.

---

## 2026-12-18 — Séance 58 : fix du doublon du premier message chat (T10.1, correctif post-revue)

### Actions réalisées
- **Diagnostic demandé avant action** : la refactorisation de la séance 57 n'était PAS en cause (seule une docstring ajoutée au bloc chat). Cause racine prouvée par simulation : `ask()` insère le system prompt en index 0 sur un historique disque vide → le delta par index `full_history[before:]` incluait le message user original + l'écho → doublon, uniquement au premier échange d'une exécution fraîche (cohérent avec les constats utilisateur).
- **Correctif (feu vert)** : delta par identité d'objets — `chat_new_messages(full_history, prefix_ids, question)` dans `app.py` (system et écho user exclus) ; `new_session_messages` supprimé, TU-116 remplacé par **TU-118** (historique frais + historique existant).
- **Vérifications** : simulation du scénario bugé → session `[user, assistant]` (1 user) ; `py_compile` OK, `pyflakes src app.py` clean, **195 tests passent**. Commit + push `dev` (instruction explicite).

### Décisions clés
- Le delta « nouveaux messages » ne doit pas être calculé par index (insert du system prompt) mais par identité d'objets.

### Blocages
- Aucun.

### Prochaine séance
- Validation utilisateur T10.1 (« En revue » → « Terminé ») ; puis T9.3 (volet Category Tree) ; PR `dev` → `main` (CI) sur instruction explicite.

---

## 2026-12-18 — Séance 59 : libellé UI « saved and logged » + création T8.5 (reclassification unitaire) (gestion de projet)

### Actions réalisées
- **UI** : message « Save File » du volet Administration/Configuration : « saved and journalled » → « saved and logged » (`app.py`). (Autres occurrences de « journalled » laissées telles quelles, hors scope : `cli.py` « Rejections journalled in ... », docstring `pipeline.py`.)
- **Kanban** : **T8.5 créée** (EPIC E8, colonne « À faire », dépendance T8.2) : « Reclassification d'un document unitaire (`doc_id` → catégorie cible), commande purement programmatique » — étude/conception d'abord (signature, idempotence, cible inactive, `is_primary`, historique `valid_to`, journalisation, usages prévus) ; description ajoutée dans « Description des tâches », fiche `docs/tasks/T8.5_reclassification_unitaire.md` créée.
- **Vérifications** : `py_compile` OK, `pyflakes src app.py` clean, **195 tests passent**. Commit local (push sur instruction explicite).

### Décisions clés
- T8.5 en E8 à côté de T8.2 (reclassement en masse), dépendance T8.2.

### Blocages
- Aucun.

### Prochaine séance
- Validation T10.1 → « Terminé » ; conception T8.5 ou implémentation T9.3 sur feu vert ; PR `dev` → `main` (CI) sur instruction explicite.

---

## 2026-12-18 — Séance 60 : T9.3 implémentée (volet « Category Tree ») (implémentation)

### Actions réalisées
- **T9.3 passée « En cours »** (dépendance T9.2 Terminé) ; conception déjà actée (séance 51) — aucune autre décision nécessaire, onglet placé juste après « Querying » (confirmé).
- **Implémentation dans `app.py`** : helpers purs `category_tree(base)` (arbre imbriqué depuis `category` actives, trié par libellé, compteurs au classement courant `valid_to IS NULL`, catégorie inactive exclue avec promotion de l'enfant en racine) et `documents_in_category(base, category_id)` (classement courant, trié par doc_id), tous deux via `query_ro` ; nouvel onglet « **Category Tree** » après « Querying » : `st.expander` imbriqués « label (N) », les feuilles listent « doc_id — title ».
- **Tests** : TU-119 (`category_tree`) + TU-120 (`documents_in_category`) dans `tests/unit/test_app.py` + `tests/plan_tests.md`.
- **Vérifications** : `py_compile` OK, `pyflakes src app.py` clean, **197 tests passent**, scan AST : 0 docstring manquante. Commit local (pas de push demandé). Kanban T9.3 → « En revue ».

### Décisions clés
- Rendu 100 % natif (expanders imbriqués) ; compteurs et listes au classement courant uniquement (cohérent T7.5/T8.2).

### Blocages
- Aucun.

### Prochaine séance
- Validation utilisateur T9.3 et T10.1 (« En revue » → « Terminé ») ; conception T8.5 (reclassification unitaire) ; push `dev` et PR `dev` → `main` (CI) sur instruction explicite.

---

## 2026-12-18 — Séance 61 : retours T9.3 — compteurs cumulatifs + expandeurs sans bordure (validation)

### Actions réalisées
- **Retour 2 (compteurs)** : confirmé — le compteur par nœud ne comptait que les documents directement rattachés (pas les sous-catégories). Fix : `category_tree` rend le compteur **cumulatif** (nœud + descendants, agrégation bottom-up) ; TU-119 revue avec un document direct sur le parent (cumul 3 = 1 direct + 2 fils).
- **Retour 1 (UI)** : CSS injecté dans le volet « Category Tree » pour supprimer la bordure des expandeurs (`border:none; box-shadow:none` sur `stExpander`) — seul le texte reste visible.
- **Vérifications** : `py_compile` OK, `pyflakes src app.py` clean, **197 tests passent**. Commit local (push sur instruction explicite).

### Décisions clés
- Compteur d'un nœud = documents au classement courant, **cumulés sur toute la branche**.

### Blocages
- Aucun.

### Prochaine séance
- Retest utilisateur T9.3 ; validation T9.3/T10.1 → « Terminé » ; conception T8.5 ; push `dev` + PR `dev` → `main` (CI) sur instruction explicite.

---

## 2026-12-18 — Séance 62 : retour T9.3 (cadres) — sélecteur CSS corrigé (validation)

### Actions réalisées
- **Cadres des catégories toujours visibles** : cause racine trouvée dans le frontend Streamlit 1.68 — le cadre est porté par le `details` interne de l'expander (`hasBorder` → `borderStyle/Width/Color`) et le filet par le `summary`, pas par `div[data-testid="stExpander"]`. CSS corrigé : `div[data-testid="stExpander"] details, summary { border:none !important; box-shadow:none !important; outline:none !important; }`.
- **Vérifications** : `py_compile` OK, `pyflakes src app.py` clean, **197 tests passent**. Commit local (push sur instruction explicite).

### Blocages
- Aucun.

### Prochaine séance
- Retest visuel T9.3 ; validation T9.3/T10.1 → « Terminé » ; conception T8.5 ; push `dev` + PR `dev` → `main` (CI) sur instruction explicite.

---

## 2026-12-18 — Séance 62 : alignements documentaires avant merge dev→main (re-documentation)

### Actions réalisées
- **README.md / README.en.md** (ligne `ui`) : onglets de l'UI mis à jour — Administration / Operations / Conversation / Querying / **Category Tree** (arborescence des catégories actives, compteurs cumulatifs au classement courant, documents aux feuilles). La ligne était obsolète depuis T9.2 (anciens noms « Base & config », « Opérations », « Interrogation », reset-query déplacé).
- **docs/conception/conception.md** §8 P1 : « mode interrogation à quatre outils » → « cinq outils (T7.6 : `forget_document` ajouté) ».
- **docs/projet/kanban.md** (description EPIC E7) : « 4 outils en lecture seule » → « 4 outils en lecture seule + 1 outil à effet de bord (`forget_document`, T7.6) », outil ajouté à la liste.
- Aucun autre écart trouvé (scan « Base & config », « quatre outils », onglets UI) ; kanban, fiches, `plan_tests.md`, SESSIONS.md déjà à jour.
- **Vérifications** : `pyflakes src app.py` clean, **197 tests passent** (docs seuls modifiés). Commit local (push sur instruction explicite).

### État avant merge
- T9.3 et T10.1 en « En revue » (à valider → « Terminé » avant merge) ; T8.5 « À faire » ; PR `dev` → `main` (CI) sur instruction explicite.

### Blocages
- Aucun.

---

## 2026-12-18 — Séance 63 : validation T9.3 et T10.1 (→ Terminé) + push dev (gestion de projet)

### Actions réalisées
- **Kanban** : T9.3 et T10.1 passées de « En revue » à **« Terminé »** (validation utilisateur séance 62) ; dates consignées dans les fiches. Colonne « En revue » vide. Reste en « À faire » : T8.5 (reclassification unitaire — nouvelle fonctionnalité).
- **Push `dev`** (instruction explicite) : envoi des derniers commits locaux (`663a20a`, `0b5aa6d`, `cd0d1cc`, `23fe70d`, `5a2229b`, `fc373ce`).
- **Vérifications** : `pyflakes src app.py` clean, **197 tests passent**.

### Décisions clés
- Projet quasiment terminé hors T8.5 (en conception).

### Blocages
- Aucun.

### Prochaine séance
- Conception T8.5 (reclassification unitaire) ; PR `dev` → `main` (CI) sur instruction explicite de l'utilisateur (le merge reste à sa charge).

---

## 2026-12-18 — Séance 63 (clôture) : PR #2 dev→main mergée, CI verte, main alignée sur dev (gestion de projet)

### Actions réalisées
- **PR #2 (`dev` → `main`) ouverte par l'utilisateur, CI passée (compileall + pyflakes + 197 tests), mergée par l'utilisateur** : `main` = `28b936f` (« Merge pull request #2 »), alignée avec `dev` = `8b506c2`.
- **État du projet** : toutes les tâches Terminé sauf **T8.5 « À faire »** (reclassification d'un document unitaire, commande programmatique — conception à faire, fiche `docs/tasks/T8.5_reclassification_unitaire.md`, questions de conception listées).
- Kanban, fiches, `plan_tests.md` (TU-96 à TU-120), README FR/EN, `conception.md`, SESSIONS.md à jour. `pyflakes src app.py` clean, **197 tests passent**. Commit de clôture pushé sur `dev`.

### Décisions clés
- Fin de séance 2026-12-18 : projet quasiment terminé hors T8.5.

### Blocages
- Aucun (`BLOCKERS.md` non créé).

### Prochaine séance
- Conception T8.5 (reclassification unitaire) : questions listées dans la fiche (signature, idempotence, cible inactive, `is_primary`, historique `valid_to`, journalisation, usages prévus) ; puis implémentation sur feu vert.

---

## 2026-12-28 — Séance 64 : conception T8.5 actée + création T8.6 (conception / gestion de projet)

### Actions réalisées
- **Conception T8.5 finalisée et actée point par point** avec l'utilisateur, consignée dans `docs/tasks/T8.5_reclassification_unitaire.md` : fonction cœur `reclassify_document(conn, doc_id, to_id) -> dict` dans `classification.py` (factorisée avec `reclassify` via un helper par document), idempotente (no-op `moved=0` si déjà dans la cible), cible inactive refusée, `is_primary` hérité tel quel (premier rattachement en primaire), historique conservé via `valid_to`, commande générique (document « uncategorized » accepté, aucun filtre sur `document.status`), `log_command` ; exposition triple : CLI `reclassify-document --doc-id N --to LABEL`, section UI dans l'onglet Operations après « Reclassify » (tuple doc_id+nom, modale `_confirm_dialog` toujours affichée avec message spécifique cible = catégorie courante), outil LLM avec double garde façon `forget_document` (T7.6). Approche « delta » (Category Tree) écartée. Unicité du libellé de catégorie : gérée par `resolve_category` (erreur « Ambiguous »), aucun changement.
- **T8.6 créée dans le kanban** (« À faire », EPIC E8, dépendances T6.1, T8.2) : unicité du rattachement primaire par document (`is_primary=1` unique parmi les classements courants `valid_to IS NULL`, rétrogradation des anciennes valeurs), approche applicative retenue (UPDATE avant INSERT dans tous les chemins d'écriture), trigger SQLite écarté. Contexte documenté : multi-primaires atteignable aujourd'hui via T8.3 (`write_record` n'clôture pas l'ancien classement) et T8.2.
- **Point 6 acté** : le statut `to_archive`/`to_destroy` (workflow de purge non traité dans l'immédiat, jamais alimenté par le code) sera documenté dans `README.md` au moment de l'implémentation.

### Décisions clés
- T8.5 : no-op idempotent avec message spécifique dans la modale quand cible = catégorie courante ; test de la cible dans la fenêtre d'avertissement (Streamlit ne permet pas de griser une option de selectbox) ; seules les catégories actives dans la liste UI (déjà le cas via `active_category_labels`) et cible inactive refusée côté CLI/cœur (déjà le cas via `resolve_category` + garde `reclassify`).

### Blocages
- Aucun.

### Prochaine séance
- Implémentation T8.5 sur feu vert utilisateur (fonction cœur + tests, CLI, UI, outil LLM) ; T8.6 en attente derrière.

---

## 2026-12-28 — Séance 64 (suite) : implémentation T8.5 + push dev (implémentation)

### Actions réalisées
- **T8.5 implémentée** (feu vert utilisateur) :
  - `classification.py` : factorisation de `reclassify` (T8.2) via `_close_current_row` / `_insert_current_row` / `_move_document` + nouvelle fonction cœur `reclassify_document(conn, doc_id, to_id, now=None) -> dict` (clôture de toutes les lignes courantes, `is_primary` hérité, no-op idempotent `moved=0`, cible inactive/doc_id inconnu → `ValueError`, `log_command`) ;
  - CLI `reclassify-document --doc-id N --to LABEL` (`cli.py`, exit 1 propre on erreur) ;
  - outil agent `reclassify_document(doc_id, to_label)` (`interrogation/tools.py` + dispatch/garde dans `agent.py` + règle dans le prompt système `prompts/query.py`), double garde « doc_id mentionné par l'utilisateur » comme `forget_document` ;
  - UI : helper `current_category_label` + section « Reclassify Document » dans l'onglet Operations après « Reclassify » (selectbox doc tuple id+nom, selectbox cibles actives, modale toujours affichée avec message spécifique cible = catégorie courante).
- **Tests** : TU-121 à TU-124 (cœur), TU-125 (garde outil), TU-126 (helper UI), TI-15 (CLI bout en bout) — `tests/plan_tests.md` à jour.
- **Vérifications** : `py_compile` OK, `pyflakes src app.py` clean, **205 tests passent** (197 + 8).
- **Doc** : README.md / README.en.md (commande `reclassify-document`, volet Operations, note `document.status` `to_archive`/`to_destroy` réservé au futur workflow de purge), fiche T8.5 (journal d'implémentation), kanban T8.5 → « En revue ».
- **Push `dev`** (instruction explicite) après commit.

### Décisions clés
- T8.6 (unicité `is_primary=1`) : voie applicative validée par l'utilisateur (UPDATE avant INSERT, trigger écarté) ; reste « À faire ».

### Blocages
- Aucun.

### Prochaine séance
- Validation utilisateur de T8.5 (→ Terminé) ; puis T8.6 si souhaité ; PR `dev` → `main` sur instruction explicite.

---

## 2026-12-28 — Séance 64 (clôture) : T8.5 validée par l'utilisateur (→ Terminé) ; question profondeur des catégories (gestion de projet)

### Actions réalisées
- **T8.5 passée « Terminé »** (validation utilisateur après test, séance 64) : kanban + fiche mises à jour.
- **Question utilisateur tranchée** : un document peut être rattaché à une catégorie **quel que soit son niveau de profondeur** (ex. « Santé » plutôt que sa feuille « Hospitalisation ») — aucune contrainte de feuille n'existe : `document_category.category_id` référence toute catégorie, `resolve_category`/`export_flat`/`active_category_labels` couvrent toutes les catégories actives sans filtre de `depth`, et les compteurs cumulatifs du volet Category Tree (T9.3) présupposent ce rattachement à tout niveau. Les listes déroulantes (catégories) affichent donc toutes les actives, par conception.

### Décisions clés
- Rattachement à toute profondeur = comportement voulu, aucun changement.

### Blocages
- Aucun.

### Prochaine séance
- T8.6 (unicité `is_primary=1`) en « À faire » ; PR `dev` → `main` (CI) sur instruction explicite de l'utilisateur.

---

## 2026-12-28 — Séance 64 (fin) : création T9.4 (chemins complets dans les listes déroulantes) (gestion de projet)

### Actions réalisées
- **T9.4 créée au kanban** (« À faire », EPIC E9, dépendances T9.3 + T8.5) : matérialiser les niveaux dans les trois listes déroulantes de catégories (Reclassify From/To, Reclassify Document cible) via le **chemin complet « Racine › … › Label »** — option 2 validée par l'utilisateur (indentation simple écartée : moins bonne recherche au clavier et doublons de libellés invisibles ; sélecteurs en cascade écartés : coût/état Streamlit disproportionné). Livrable : helper `category_path_options(base) -> list[tuple[str, int]]` (option → category_id, résolution par id côté UI), tests TU, fiche.

### Décisions clés
- Chemin complet avec séparateur ` › ` ; toutes les catégories actives proposées (rattachement à tout niveau confirmé).

### Blocages
- Aucun.

### Prochaine séance
- T8.6 et/ou T9.4 en « À faire » ; PR `dev` → `main` (CI) sur instruction explicite.

---

## 2026-12-28 — Séance 64 (suite 2) : T8.6 passée « En cours », décisions actées (gestion de projet)

### Actions réalisées
- **T8.6 déplacée « En cours »** ; fiche `docs/tasks/T8.6_unicite_is_primary.md` créée (contexte multi-primaires via T8.3/T8.2, voie applicative validée, trigger écarté).

### Décisions clés
- Ré-analyse (T8.3) dans une autre catégorie : **rétrogradation seule** de l'ancien primaire (la ligne reste courante, non primaire) — pas de clôture `valid_to`, portée stricte de l'unicité.
- Données existantes : **unicité aux seules nouvelles écritures**, aucune réparation rétroactive.

### Blocages
- Aucun.

### Prochaine séance
- Implémentation T8.6 (helper `_demote_other_primaries` + appels dans `write_record`/`reclassify`/`reclassify_document` + tests) ; T9.4 en « À faire ».

---

## 2026-12-28 — Séance 64 (suite 3) : implémentation T8.6 (unicité is_primary) (implémentation)

### Actions réalisées
- **T8.6 implémentée** : helper `_demote_current_primaries(conn, doc_id)` dans `classification.py`, appelé par `_insert_current_row` quand la ligne insérée est primaire (couvre `reclassify` T8.2 et `reclassify_document` T8.5) + appel explicite dans `write_record` (`pipeline.py`) avant son insertion primaire — ré-analyse : ancien primaire courant rétrogradé, reste courant (décision actée), historique `valid_to` intact, aucune migration des données existantes.
- **Tests** : TU-127 (`reclassify`), TU-128 (`reclassify_document`, historique intact), TU-129 (`write_record`) — plan_tests.md à jour.
- **Vérifications** : `py_compile` OK, `pyflakes src` clean, **208 tests passent** (205 + 3).
- Kanban T8.6 → « En revue » ; fiche à jour.

### Décisions clés
- Unicité du primaire courant appliquée aux seules nouvelles écritures dans les trois chemins (`write_record`, `reclassify`, `reclassify_document`).

### Blocages
- Aucun.

### Prochaine séance
- Validation utilisateur T8.6 (→ Terminé) ; T9.4 en « À faire » ; push dev / PR dev→main sur instruction explicite.

---

## 2026-12-28 — Séance 64 (suite 4) : T9.4 passée « En cours » (gestion de projet)

### Actions réalisées
- **T9.4 déplacée « En cours »** ; fiche `docs/tasks/T9.4_chemins_categories_ui.md` créée. Aucun point de décision bloquant : l'approche chemin complet (option 2) est déjà actée. Défauts proposés pour les détails restants : tri par chemin, libellé simple (pas le chemin) pour la catégorie entre parenthèses dans la liste des documents, séparateur ` › ` non traité dans les libellés.

### Prochaine séance
- Implémentation T9.4 au feu vert (helper `category_path_options` + 3 selectbox + TU-130).

---

## 2026-12-28 — Séance 64 (suite 5) : implémentation T9.4 (chemins complets dans les listes déroulantes) (implémentation)

### Actions réalisées
- **T9.4 implémentée** (feu vert) : `category_path_options(base)` dans `app.py` (chemins `Racine › … › Label`, tri par chemin, parent inactif → enfant promu racine, inactives exclues) ; `current_category_id` + `_current_category_row` partagé (comparaison modale cible = courante par id) ; les 3 selectbox de catégories (Reclassify From/To, Reclassify Document cible) affichent les chemins et résolvent par id — `resolve_category` retiré du chemin UI. Liste des documents inchangée (libellé simple entre parenthèses, défaut validé).
- **Tests** : TU-130 (`category_path_options`, `current_category_id`) — plan_tests.md à jour.
- **Vérifications** : `py_compile` OK, `pyflakes src app.py` clean, **210 tests passent** (208 + 2).
- Kanban T9.4 → « En revue » ; fiche, README FR/EN à jour.

### Blocages
- Aucun.

### Prochaine séance
- Validations T8.6 et T9.4 (→ Terminé) ; push dev / PR dev→main sur instruction explicite.

---

## 2026-12-28 — Séance 64 (clôture finale) : T8.6 et T9.4 validées (→ Terminé), push dev, inventaire des points futurs (gestion de projet)

### Actions réalisées
- **T8.6 et T9.4 passées « Terminé »** (validation utilisateur) : kanban + fiches mises à jour. Kanban : toutes les tâches Terminé, colonnes « À faire »/« En cours »/« En revue » vides.
- **Push `dev`** (instruction explicite) : `e1984ce..d3db6ba`.
- **Inventaire des points laissés pour de futures itérations** (cf. réponse à l'utilisateur) : workflow de purge (`status` `to_archive`/`to_destroy`, documenté dans README), scores de confiance OCR par page non persistés, whitelist de lecture du mode interrogation codée en dur, P2 extraction typée (à trancher sur documents réels), pas d'embeddings (choix acté), extraction XML embarqué Factur-X/camt.053 via le routage.

### Blocages
- Aucun (`BLOCKERS.md` non créé).

### Prochaine séance
- PR `dev` → `main` (CI) sur instruction explicite de l'utilisateur (le merge reste à sa charge) ; futures itérations selon les points ci-dessus.

---

## 2026-12-28 — Séance 64 (fin) : document de cadrage des fonctionnalités futures (re-documentation)

### Actions réalisées
- **`docs/projet/fonctionnalites_futures.md` créé** : liste des 7 évolutions repérées et non retenues pour la version courante, avec un paragraphe d'explication chacune — (1) workflow de purge/archivage `document.status`, (2) extraction typée par schéma JSON (P2, non acté), (3) embeddings (P2 parallèle, écarté par choix acté), (4) scores de confiance OCR par page non persistés, (5) whitelist de lecture du mode interrogation en dur, (6) extraction XML embarqué Factur-X/camt.053 via le routage, (7) champs prévus non renseignés (`issuer.linked_category`, rôles `document_agent` hors émission).

### Prochaine séance
- Chaque point fera l'objet d'une tâche kanban et d'une décision utilisateur le moment venu ; PR `dev` → `main` sur instruction explicite.

---

## 2026-12-28 — Séance 64 (fin) : réécriture des points 4 et 5 de fonctionnalites_futures.md (re-documentation)

### Actions réalisées
- **Points 4 (scores de confiance OCR par page) et 5 (whitelist de lecture du mode interrogation) réécrits en détail** dans `docs/projet/fonctionnalites_futures.md` : distinction `conversion` vs `document.confidence` (analyse étape 2), décisions à prendre (colonne JSON, seuil d'alerte) ; pour la whitelist, détail des champs exposés/filtres/regex `_SNAKE_KEY`, ce qui n'est pas interrogeable, exclusion volontaire de `source_file`, et la recommandation d'évoluer au cas par cas plutôt qu'un pilotage libre par config.

---

## 2026-12-28 — Séance 64 (clôture du projet) : badge « Projet clos », push final (gestion de projet)

### Actions réalisées
- **Badge d'état mis à jour** dans `README.md` et `README.en.md` (versions maintenues en miroir) : « En développement » → **« Projet clos »** (vert), sur instruction utilisateur.
- **Clôture du projet actée** : PR `dev` → `main` passée par l'utilisateur (CI verte, `main` à jour). Toutes les tâches du kanban sont « Terminé » ; les évolutions repérées sont consignées dans `docs/projet/fonctionnalites_futures.md` (7 points, non engagés). Le projet pourra être rouvert ultérieurement si le besoin se présente.
- **Push final `dev`** (instruction explicite).

### Blocages
- Aucun (`BLOCKERS.md` non créé).

### Prochaine séance
- Projet clos en l'état. À rouvrir sur décision utilisateur (futures itérations : cf. `docs/projet/fonctionnalites_futures.md`).
