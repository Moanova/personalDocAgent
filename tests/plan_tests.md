# Plan de tests — personalDocAgent

Conventions : **TU** = test unitaire (`tests/unit/`), **TI** = test d'intégration (`tests/integration/`), **TB** = test de bout en bout (à définir avec les EPIC suivantes). Chaque test est rattaché à une tâche du kanban (`docs/projet/kanban.md`) et couvre un critère d'acceptation.

Les tests de l'EPIC E1 (49 tests) ont été écrits avant ce plan et ne portent pas d'identifiant ; ils restent exécutés par `python -m pytest`.

---

## EPIC E2 — étape 0 acquisition

| ID | Tâche | Description | Fichier de test |
|---|---|---|---|
| TU-01 | T2.1 | TXT lu en UTF-8, accents conservés | `tests/unit/test_direct_read.py` |
| TU-02 | T2.1 | Markdown lu tel quel | `tests/unit/test_direct_read.py` |
| TU-03 | T2.1 | HTML nettoyé : texte du document, balises `script`/`style` exclues | `tests/unit/test_direct_read.py` |
| TU-04 | T2.1 | DOCX : paragraphes et tableaux extraits (document créé via python-docx) | `tests/unit/test_direct_read.py` |
| TU-05 | T2.1 | ODT : texte extrait via odfpy (document créé via odfpy) | `tests/unit/test_direct_read.py` |
| TU-06 | T2.1 | Contrat `AcquisitionResult` : `route="direct_read"`, `model=None`, `source_file` canonique, `conversion_date` ISO 8601 UTC | `tests/unit/test_direct_read.py` |
| TU-07 | T2.1 | Extension hors voie `direct_read` ou fichier corrompu : rejet explicite (`ValueError` avec le chemin en contexte) | `tests/unit/test_direct_read.py` |
| TU-08 | T2.1 | Dispatch de `read_direct` : chaque extension `direct_read` routée vers le bon lecteur | `tests/unit/test_direct_read.py` |
| TI-01 | T2.1 | Branchement étape 0 en lecture seule : `run_step0_checks` accepte un fichier `direct_read` dans le périmètre, `read_direct` produit le texte ; un `.xyz` est rejeté et journalisé sans être lu | `tests/integration/test_step0_direct_read.py` |

| ID | Tâche | Description | Fichier de test |
|---|---|---|---|
| TU-09 | T2.2 | `convert` avec client mocké : contrat complet (route `ocr`, model `mistral-ocr-latest`, texte = `markdown` des pages joint par `index`, `source_file` canonique, `conversion_date` ISO 8601 UTC) | `tests/unit/test_ocr.py` |
| TU-10 | T2.2 | `convert` upload le fichier local (`files.upload`, `purpose="ocr"`) puis appelle `ocr.process` avec le `file_id` et le modèle (appels vérifiés sur le mock) | `tests/unit/test_ocr.py` |
| TU-11 | T2.2 | Erreur de l'API OCR enveloppée en `ValueError` contextualisé (chemin + cause) | `tests/unit/test_ocr.py` |
| TU-12 | T2.2 | `save_conversion` idempotent (`INSERT OR IGNORE`, PK `doc_id`+`model`) + `load_conversion` (roundtrip) | `tests/unit/test_ocr.py` |
| TU-13 | T2.2 | Trigger FTS : après `save_conversion`, le texte est retrouvé dans `conversion_fts` | `tests/unit/test_ocr.py` |
| TU-14 | T2.2 | `MISTRAL_API_KEY` absent → `RuntimeError` explicite, aucun appel réseau | `tests/unit/test_ocr.py` |
| TI-02 | T2.2 | Flux persistance complet sur base `init_db` : ligne `document` + `save_conversion` + `load_conversion` + requête FTS5 dans `conversion_fts` | `tests/integration/test_ocr_conversion.py` |

| ID | Tâche | Description | Fichier de test |
|---|---|---|---|
| TU-15 | T2.3 | `chunk_text` : texte court → 1 segment ; découpage sur frontières de paragraphes en respectant `max_chars` ; paragraphe trop long découpé « en dur » | `tests/unit/test_pipeline.py` |
| TU-16 | T2.3 | `acquire` dispatch voie `direct_read` : un `.txt` dans le périmètre produit un `AcquisitionResult` (route, texte) | `tests/unit/test_pipeline.py` |
| TU-17 | T2.3 | `acquire` : rejets journalisés et parcours poursuivi (`.xyz` = `unsupported_format`, doublon = `duplicate` après insertion d'une ligne `document`) | `tests/unit/test_pipeline.py` |
| TU-18 | T2.3 | `acquire` : échec de conversion (`.docx` corrompu) journalisé `conversion_failed`, aucune exception propagée, les autres fichiers sont traités | `tests/unit/test_pipeline.py` |
| TU-19 | T2.3 | `acquire` dispatch voie `ocr` via `ocr_convert` injecté (fake) : un `.pdf` produit un résultat `route="ocr"`, aucun appel réseau | `tests/unit/test_pipeline.py` |
| TI-03 | T2.3 | `acquire` sur arborescence complète : txt + html acceptés, sous-dossier exclu non parcouru, `.xyz` rejeté et journalisé | `tests/integration/test_step0_pipeline.py` |

| ID | Tâche | Description | Fichier de test |
|---|---|---|---|
| TU-20 | T2.4 | `main(["--config", cfg, "--base", db, "pipeline"])` sur corpus tmp (`monkeypatch.chdir` pour isoler le journal) : rc 0, base créée, rapport affiché | `tests/unit/test_cli_pipeline.py` |
| TI-04 | T2.4 | CLI `pipeline` de bout en bout : `.txt` acquis, `.xyz` rejeté et journalisé dans le répertoire de travail tmp, aucun appel réseau | `tests/integration/test_cli_run.py` |

| ID | Tâche | Description | Fichier de test |
|---|---|---|---|
| TU-21 | T3.1 | `persist` : ligne `document` déterministe (`source_file` canonique, `date_added` ISO 8601 UTC, `status='active'`, `dc_format`) + ligne `conversion` (`model = result.model or result.route`) + `WriteResult(written=True)` | `tests/unit/test_persist.py` |
| TU-22 | T3.1 | Idempotence : 2e `persist` sur le même `source_file` → `written=False, reason="duplicate"`, aucune ligne ajoutée | `tests/unit/test_persist.py` |
| TU-23 | T3.1 | FTS : après `persist`, le texte extrait est retrouvé dans `conversion_fts` | `tests/unit/test_persist.py` |
| TU-24 | T3.1 | Mapping MIME : `.pdf`→`application/pdf`, `.txt`→`text/plain`, extension inconnue→`application/octet-stream` | `tests/unit/test_persist.py` |
| TU-25 | T3.2 | `run(config_dir, base)` retourne des `WriteResult(written=True)` et écrit `document` + `conversion` | `tests/unit/test_run_persist.py` |
| TU-26 | T3.2 | 2e `run` : doublons rejetés à l'étape 0 (`duplicate` journalisé, rien acquis), base inchangée | `tests/unit/test_run_persist.py` |
| TU-27 | T3.2 | CLI `pipeline` : rapport acquis/écrits, rc 0, base remplie | `tests/unit/test_cli_pipeline.py` |
| TI-05 | T3.3 | Bout en bout : corpus tmp (txt, html, `.xyz`, `.docx` corrompu) → 2 écrits, FTS OK, rejets journalisés, 2e run idempotent (doublons rejetés à l'étape 0) | `tests/integration/test_pipeline_persist.py` |

| ID | Tâche | Description | Fichier de test |
|---|---|---|---|
| TU-28 | T4.1 | `analyze` avec client mocké, JSON valide → `AnalysisRecord` complet (catégorie résolue, champs remplis) | `tests/unit/test_analysis.py` |
| TU-29 | T4.1 | `keywords` > `policy.max_keywords` → `ValueError` (`AnalysisRecord.validate`) | `tests/unit/test_analysis.py` |
| TU-30 | T4.2 | catégorie absente de l'arbre → `ValueError` (choix contraint) | `tests/unit/test_analysis.py` |
| TU-31 | T4.1 | clé d'`attributes` non `snake_case` → `ValueError` | `tests/unit/test_analysis.py` |
| TU-32 | T4.2 | le prompt transmis contient l'export aplati de l'arbre + `max_keywords` + convention (appel mocké inspecté) | `tests/unit/test_analysis.py` |
| TU-33 | T4.1 | confiance hors [0,1] ou réponse JSON invalide → `ValueError` (avec aperçu du contenu brut) | `tests/unit/test_analysis.py` |
| TU-39 | T4.1 (fix) | `content` du modèle en liste de chunks (forme SDK 3.x : dicts ou TextChunk) normalisé avant `json.loads` | `tests/unit/test_analysis.py` |
| TI-06 | T4.3 | `pipeline --analyze` de bout en bout : corpus tmp + client fake → un `AnalysisRecord` par document persisté | `tests/integration/test_pipeline_analyze.py` |

| ID | Tâche | Description | Fichier de test |
|---|---|---|---|
| TU-34 | T5.1 | `match_issuer` : hit exact (label normalisé, casse/espaces) → `known` avec le bon `issuer_id` | `tests/unit/test_issuers.py` |
| TU-35 | T5.1 | LIKE approximatif à 1 hit → `known` ; TU-36 : plusieurs hits → `ambiguous` (`proposed_label`) ; TU-37 : 0 hit → `unknown` | `tests/unit/test_issuers.py` |
| TU-38 | T5.2 | `resolve_issuer` : confiance ≥ seuil → création auto (`known`) ; < seuil → `unknown` (file d'attente) ; `create_issuer` idempotent | `tests/unit/test_issuers.py` |
| TI-07 | T5.3 | Bout en bout : émetteur connu → `document.issuer_id` renseigné ; candidat inconnu + confiance faible → `issuer_id` NULL | `tests/integration/test_pipeline_issuers.py` |

| ID | Tâche | Description | Fichier de test |
|---|---|---|---|
| TU-42 | T6.1 | `write_record` : `attributes` JSON + `confidence` + `dc_title` (repli nom de fichier) + lignes filles subject/description/category (`is_primary=1`) | `tests/unit/test_write_record.py` |
| TU-43 | T6.1 | Idempotence : 2e `write_record` sur le même record → aucune ligne fille dupliquée | `tests/unit/test_write_record.py` |
| TU-44 | T6.1 | Migration : `init_db` ajoute la colonne `confidence` sur une base existante (PRAGMA) | `tests/unit/test_write_record.py` |
| TU-45 | T6.3 | `quality_report` / `pending_review` : totaux, par statut/catégorie, émetteurs en attente, confiance < seuil | `tests/unit/test_write_record.py` |
| TI-08 | T6.2/T6.3 | Bout en bout : `analyze_base(persist=True, with_issuers=True)` → fiches complètes en base, 2e run sans doublon, rapport CLI « Quality: » | `tests/integration/test_pipeline_write.py` |

| ID | Tâche | Description | Fichier de test |
|---|---|---|---|
| TU-46 | T7.1 | `search_documents` : filtres SearchFilters (catégorie, émetteur, dates, type, statut, mot-clé) | `tests/unit/test_query_tools.py` |
| TU-47 | T7.1 | `search_fulltext` : FTS5 MATCH sur `conversion_fts` → doc_id + extrait | `tests/unit/test_query_tools.py` |
| TU-48 | T7.1 | `read_document` : texte + description, troncature des textes longs (extrait autour des occurrences) | `tests/unit/test_query_tools.py` |
| TU-49 | T7.1 | `aggregate` : somme via `json_extract(attributes)`, champ non whitelisté → rejet | `tests/unit/test_query_tools.py` |
| TU-50 | T7.2 | `ask` avec client fake : tool_call → dispatch → réponse finale ancrée (doc_id + titre) | `tests/unit/test_query_agent.py` |
| TU-51 | T7.2 | Historique persisté/rechargé (JSON) + journal des requêtes | `tests/unit/test_query_agent.py` |
| TU-52 | T7.2 | tool inconnu / arguments invalides → erreur gérée, boucle interrompue proprement | `tests/unit/test_query_agent.py` |
| TI-09 | T7.3 | CLI `query --ask` avec client fake sur base seedée → réponse ancrée ; REPL hors scope test | `tests/integration/test_query_cli.py` |

| ID | Tâche | Description | Fichier de test |
|---|---|---|---|
| TU-53 | T8.1 | `analyze` : `dc_date`/`dc_type`/`dc_identifier`/`dc_language`/`agents` valides → `AnalysisRecord` rempli | `tests/unit/test_analysis.py` |
| TU-54 | T8.1 | `dc_date` hors format ISO 8601 ou date calendrier invalide → `ValueError` | `tests/unit/test_analysis.py` |
| TU-55 | T8.1 | `dc_type` hors de la liste de `document_fields.yaml` → `ValueError` (choix contraint) | `tests/unit/test_analysis.py` |
| TU-56 | T8.1 | `dc_language` non ISO 639-1 ou `dc_identifier` vide → `ValueError` | `tests/unit/test_analysis.py` |
| TU-57 | T8.1 | rôle `agents` hors liste ou plus de 5 agents → `ValueError` | `tests/unit/test_analysis.py` |
| TU-58 | T8.1 | champs `dc_*` absents/null → `None`/`[]` (rétrocompatibilité des anciens payloads) | `tests/unit/test_analysis.py` |
| TU-59 | T8.1 | le prompt transmis contient la liste `dc_types` et les rôles `agent_roles` ; le system prompt déclare les nouvelles clés | `tests/unit/test_analysis.py` |
| TU-60 | T8.1 | `write_record` : `dc_date`/`dc_type`/`dc_identifier`/`dc_language` écrits + ligne `document_agent` (idempotence incluse en TU-43) | `tests/unit/test_write_record.py` |
| TU-61 | T8.1 | `persist` écrit `dc_rights` (valeur par défaut de la config, étape 1) | `tests/unit/test_persist.py` |
| TI-10 | T8.1 | Bout en bout : `analyze_base(persist=True)` → `dc_*` + `document_agent` en base | `tests/integration/test_pipeline_analyze.py` |

| ID | Tâche | Description | Fichier de test |
|---|---|---|---|
| TU-62 | T8.2 | `resolve_category` : label normalisé (casse/espaces) résolu ; inconnu/ambigu/vide → `ValueError` | `tests/unit/test_classification.py` |
| TU-63 | T8.2 | `reclassify` : toutes les lignes de la source déplacées, `is_primary` propagé, ancienne ligne clôturée (`valid_to`), rapport | `tests/unit/test_classification.py` |
| TU-64 | T8.2 | Idempotence : 2e `reclassify` → `moved=0`, aucune ligne ajoutée | `tests/unit/test_classification.py` |
| TU-65 | T8.2 | Garde-fous : from==to, id inconnu, cible inactive → `ValueError` ; `deactivate_source` → `active=0` + `valid_to` | `tests/unit/test_classification.py` |
| TU-66 | T8.2 | Migration : `init_db` ajoute `valid_from`/`valid_to` à `category` et recrée `document_category` (PK `doc_id, category_id, classification_date` + `valid_to`) | `tests/unit/test_classification.py` |
| TI-11 | T8.2 | CLI `reclassify --from/--to [--deactivate-source]` bout en bout : déplacement + rapport, idempotence, label inconnu rejeté | `tests/integration/test_cli_reclassify.py` |

| ID | Tâche | Description | Fichier de test |
|---|---|---|---|
| TU-67 | T8.3 | `review_base` : seul le document signalé par `pending_review` est retraité ; l'autre inchangé ; rapport `{reviewed, failed, still_pending}` | `tests/unit/test_review.py` |
| TU-68 | T8.3 | Idempotence : 2e `review_base` → `reviewed=0`, plus rien en attente | `tests/unit/test_review.py` |
| TU-69 | T8.3 | Échec d'analyse → `failed=1`, document toujours en attente, message stderr « skipped » | `tests/unit/test_review.py` |
| TU-70 | T8.3 | `issuer_id` NULL → rapprochement émetteur rejoué pendant la reprise | `tests/unit/test_review.py` |
| TI-12 | T8.3 | CLI `review` bout en bout : document en attente retraité (rapport + fiche à jour), 2e run idempotent | `tests/integration/test_cli_review.py` |

| ID | Tâche | Description | Fichier de test |
|---|---|---|---|
| TU-71 | T8.4 | `resolve_config_dir` : `PERSONALDOCAGENT_CONFIG` définie → elle gagne (avec ou sans `--config` au défaut) | `tests/unit/test_config.py` |
| TU-72 | T8.4 | env définie + `--config` différent du défaut → `ValueError` (refus) | `tests/unit/test_config.py` |
| TU-73 | T8.4 | env absente → `--config` si passé, sinon `./config` (inchangé) | `tests/unit/test_config.py` |
| TU-74 | T8.4 | CLI : env épinglée + `--config` explicite → `SystemExit(2)` via `parser.error` | `tests/unit/test_config.py` |
| TU-75 | T8.4 | env épinglée → journal `data/config_usage.log` écrit avec le répertoire épinglé | `tests/unit/test_config.py` |

| ID | Tâche | Description | Fichier de test |
|---|---|---|---|
| TU-76 | T7.5 | `search_documents` filtre catégorie : seul le classement courant (`valid_to IS NULL`) matche (reclassé → ancienne catégorie vide, nouvelle catégorie trouvée) | `tests/unit/test_query_tools.py` |

| ID | Tâche | Description | Fichier de test |
|---|---|---|---|
| TU-77 | T7.4 | `split_blocks` : découpe en blocs d'échange (user + séquence tool + assistant final = 1 bloc) | `tests/unit/test_query_history.py` |
| TU-78 | T7.4 | Déclenchement par blocs (> `query_history_max_blocks`) : appel de résumé (sans tools, `max_tokens`) avant l'appel normal ; résumé = message `assistant` marqué en position 1 | `tests/unit/test_query_history.py` |
| TU-79 | T7.4 | Déclenchement par tokens : sidecar `usage.prompt_tokens` > seuil → compaction au `ask()` suivant même avec peu de blocs | `tests/unit/test_query_history.py` |
| TU-80 | T7.4 | Sous les deux seuils → aucune compaction, historique inchangé | `tests/unit/test_query_history.py` |
| TU-81 | T7.4 | `compact_history` : [system][résumé marqué][K derniers blocs verbatim] ; l'appel de résumé reçoit le résumé précédent + la tranche | `tests/unit/test_query_history.py` |
| TU-82 | T7.4 | Re-résumé : 2e compaction ré-ingère le résumé précédent (R + tranche → R′) | `tests/unit/test_query_history.py` |
| TU-83 | T7.4 | Aucune coupure au milieu d'une séquence tool (payload API et historique persisté valides) | `tests/unit/test_query_history.py` |
| TU-84 | T7.4 | Sidecar usage : `prompt_tokens` persisté après chaque appel, relu par `load_usage` (absent → `{}`) | `tests/unit/test_query_history.py` |
| TU-85 | T7.4 | CLI `reset-query` : supprime `query_history.json` + `query_usage.json`, idempotent | `tests/unit/test_query_history.py` |
| TU-86 | T7.4 | Historique compacté reste persistable (save/load JSON roundtrip) | `tests/unit/test_query_history.py` |
| TU-87 | T7.4 | Config : bornes mémoire depuis `agents.yaml` ; defaults de la dataclass = YAML livré | `tests/unit/test_query_history.py` |
| TU-88 | T7.4 | Prompt de résumé versionné : marqueur, langue injectée, borne de longueur | `tests/unit/test_query_history.py` |
| TI-13 | T7.4 | CLI `query --ask` bout en bout : historique persisté trop grand → compaction (appel sans tools) puis réponse ; historique persisté avec résumé en position 1 + blocs conservés ; sidecar usage écrit | `tests/integration/test_query_cli.py` |

| ID | Tâche | Description | Fichier de test |
|---|---|---|---|
| TU-89 | T7.6 | `forget_document` : purge cascade complète (tables filles + `conversion` + FTS via triggers) | `tests/unit/test_forget.py` |
| TU-90 | T7.6 | Exclusion unitaire écrite dans `perimeter_access.yaml` (rechargement valide), fichier exclu (`is_allowed` False), empreinte journalisée dans `config_usage.log` | `tests/unit/test_forget.py` |
| TU-91 | T7.6 | Idempotence : exclusion jamais dupliquée ; 2e forget sur doc purgé → `ValueError` | `tests/unit/test_forget.py` |
| TU-92 | T7.6 | `doc_id` inconnu → `ValueError("unknown doc_id: N")` | `tests/unit/test_forget.py` |
| TU-93 | T7.6 | Garde outil via `ask()` : `forget_document` refusé (`{"error": ...}`) si le `doc_id` n'apparaît pas comme entier isolé dans un message `user` ; sinon purge effective | `tests/unit/test_forget.py` |
| TU-94 | T7.6 | Audit `data/forget.log` : une ligne par oubli (doc_id, titre, source_file, question) | `tests/unit/test_forget.py` |
| TU-95 | T7.6 | `ask()` sans `config_dir` → `forget_document` refusé proprement (`{"error": ...}`) | `tests/unit/test_forget.py` |
| TI-14 | T7.6 | CLI `forget --doc-id` bout en bout : purge + exclusion écrite + prochain `pipeline` ne ré-ingère pas (0 written) ; `doc_id` inconnu → exit 1 propre | `tests/integration/test_cli_forget.py` |

| ID | Tâche | Description | Fichier de test |
|---|---|---|---|
| TU-96 | T9.1 | `_validate_queries` : structure valide acceptée ; non-liste, SQL non-SELECT, `columns` invalides → `ValueError` | `tests/unit/test_app.py` |
| TU-97 | T9.1 | `load_predefined_queries` : fichier absent → créé par copie du défaut ; invalide → fallback sur le défaut disque ; valide → utilisé | `tests/unit/test_app.py` |
| TU-98 | T9.1 | `editable_config_files` : YAML + `predefined_queries.json` éditables ; `*.default.*` et `*.exemple` exclus | `tests/unit/test_app.py` |
| TU-99 | T9.1 | `save_config_file` : YAML invalide → `ValueError`, fichier inchangé, pas de `.tmp` ; valide → écriture atomique + journal `config_usage.log` ; JSON requêtes non-SELECT → rien d'écrit | `tests/unit/test_app.py` |
| TU-100 | T9.1 | `connect_ro` : connexion `mode=ro` lit mais refuse toute écriture | `tests/unit/test_app.py` |
| TU-101 | T9.1 | `import app` ne lance pas le serveur (UI sous `__main__`) | `tests/unit/test_app.py` |

| ID | Tâche | Description | Fichier de test |
|---|---|---|---|
| TU-102 | T9.1 (fix CI) | `iter_allowed_files` : parcours trié (déterministe), indépendant de l'ordre de création des fichiers | `tests/unit/test_perimeter.py` |

| ID | Tâche | Description | Fichier de test |
|---|---|---|---|
| TU-103 | T9.2 (fix C.2.1/C.2.2) | `run_in_thread` : aucun accès à `st` (fix `NameError`) ; résultat/erreur/status écrits dans `app._JOB_STATE` depuis le thread (succès + exception) | `tests/unit/test_app.py` |

| ID | Tâche | Description | Fichier de test |
|---|---|---|---|
| TU-104 | T9.2 (C.3) | `log_command` : ligne horodatée ajoutée par appel ; ne lève jamais sur chemin inécrivable | `tests/unit/test_journal.py` |
| TU-105 | T9.2 (C.3) | `pipeline.run` journalise `pipeline start` + `pipeline done` (acquired/written/duplicates) dans `data/commands.log` | `tests/unit/test_journal.py` |
| TU-106 | T9.2 (C.3) | `analyze_base` / `review_base` journalisent start + done sur base vide (aucun appel API) | `tests/unit/test_journal.py` |

| ID | Tâche | Description | Fichier de test |
|---|---|---|---|
| TU-107 | T9.2 (C.3) | `app.JOB_STATE` est le même objet que `personaldocagent.ui_state.JOB_STATE` (module importé : persiste entre les reruns Streamlit) | `tests/unit/test_app.py` |

| ID | Tâche | Description | Fichier de test |
|---|---|---|---|
| TU-108 | T9.2 (C.3) | `_wait_thread` : widget `st.status` en ligne (state=running + temps écoulé, pas de %) pendant le job, puis complete/error et `(result, error)` ; idle → `(None, None)` | `tests/unit/test_app.py` |

| ID | Tâche | Description | Fichier de test |
|---|---|---|---|
| TU-109 | T9.2 (C.2.3) | `resolve_category` : libellé inconnu → `ValueError` avec suggestions de libellés actifs proches (« did you mean: ... »), ou nombre de catégories actives si aucune | `tests/unit/test_classification.py` |

| ID | Tâche | Description | Fichier de test |
|---|---|---|---|
| TU-110 | T9.2 (A.2.1) | Helpers `base_initialized` / `tree_loaded` / `has_query_history` : détection de l'état (base initialisée, arbre chargé, historique non vide) | `tests/unit/test_app.py` |

| ID | Tâche | Description | Fichier de test |
|---|---|---|---|
| TU-111 | T9.2 (A.2.2.3) | `active_category_labels` : libellés des catégories actives, triés ; inactives exclues ; base absente → liste vide | `tests/unit/test_app.py` |

| ID | Tâche | Description | Fichier de test |
|---|---|---|---|
| TU-112 | T9.2 (A.2.2.4) | `document_options` : options « doc_id — title (catégorie courante) », triées par doc_id ; sans catégorie → 'uncategorized' ; base absente → [] | `tests/unit/test_app.py` |

| ID | Tâche | Description | Fichier de test |
|---|---|---|---|
| TU-113 | T9.2 (A.2.3) | `visible_messages` : seuls les messages user/assistant à contenu non vide sont affichés (pas de bulle vide pour les appels d'outils) | `tests/unit/test_app.py` |

| ID | Tâche | Description | Fichier de test |
|---|---|---|---|
| TU-114 | T9.2 (retours v3, points 2/4) | `resolve_dialog_choice` : dialogue ouvert (confirm == flag) → "" ; après clic sur un bouton (choix stocké, flag levé), le choix est retourné une seule fois puis "" ; pas d'interférence entre flags | `tests/unit/test_app.py` |

| ID | Tâche | Description | Fichier de test |
|---|---|---|---|
| TU-115 | T9.2 (retours v4, point 2) | `with_blank_option` : valeur vide explicite prépendue aux options des selectbox (remise à blanc stable) ; "" falsy (gardes conservées) | `tests/unit/test_app.py` |

| ID | Tâche | Description | Fichier de test |
|---|---|---|---|
| TU-116 | T9.2 (retours v5, point 2) | ~~`new_session_messages`~~ **remplacé par TU-118** (séance 57 : le delta par index était décalé par l'insert du system prompt) | `tests/unit/test_app.py` |

| ID | Tâche | Description | Fichier de test |
|---|---|---|---|
| TU-117 | T9.2 (retours v6, point 1) | `consume_chat_question` : consommation idempotente d'une soumission chat_input (valeur re-livrée au rerun) — même si le job est déjà terminé ; marqueur levé à la soumission suivante | `tests/unit/test_app.py` |

| ID | Tâche | Description | Fichier de test |
|---|---|---|---|
| TU-118 | T10.1 (fix doublon chat, séance 57) | `chat_new_messages` : delta par identité d'objets (robuste à l'insert du system prompt en index 0), system et écho user de la question exclus — couvre historique frais et historique existant | `tests/unit/test_app.py` |

| ID | Tâche | Description | Fichier de test |
|---|---|---|---|
| TU-119 | T9.3 (revu séance 60) | `category_tree` : arbre imbriqué depuis `category` (actives), trié par libellé ; compteurs au classement courant **cumulatifs** (nœud + descendants) ; catégorie inactive exclue (enfant promu racine) ; base absente → [] | `tests/unit/test_app.py` |
| TU-120 | T9.3 | `documents_in_category` : (doc_id, title) du classement courant (`valid_to IS NULL`), triés par doc_id ; classements clôturés exclus ; base absente → [] | `tests/unit/test_app.py` |

| ID | Tâche | Description | Fichier de test |
|---|---|---|---|
| TU-121 | T8.5 | `reclassify_document` : déplacement unitaire, anciennes lignes courantes clôturées (`valid_to`), is_primary hérité du primaire, rapport `{doc_id, to, moved, from}` | `tests/unit/test_classification.py` |

| ID | Tâche | Description | Fichier de test |
|---|---|---|---|
| TU-122 | T8.5 | `reclassify_document` idempotent : déjà dans la cible → `moved=0`, aucune écriture | `tests/unit/test_classification.py` |

| ID | Tâche | Description | Fichier de test |
|---|---|---|---|
| TU-123 | T8.5 | `reclassify_document` document sans classement → insertion directe `is_primary=1`, `from=[]` | `tests/unit/test_classification.py` |

| ID | Tâche | Description | Fichier de test |
|---|---|---|---|
| TU-124 | T8.5 | `reclassify_document` gardes : doc_id inconnu, cible inconnue, cible inactive → ValueError | `tests/unit/test_classification.py` |

| ID | Tâche | Description | Fichier de test |
|---|---|---|---|
| TU-125 | T8.5 | Outil agent `reclassify_document` : double garde (doc_id mentionné par l'utilisateur) via `ask()` ; déplacement effectif quand mentionné | `tests/unit/test_query_agent.py` |

| ID | Tâche | Description | Fichier de test |
|---|---|---|---|
| TU-126 | T8.5 | `current_category_label` (UI) : libellé du classement courant (primaire d'abord) ; sans classement → None ; base absente → None | `tests/unit/test_app.py` |

| ID | Tâche | Description | Fichier de test |
|---|---|---|---|
| TI-15 | T8.5 | CLI `reclassify-document --doc-id --to` bout en bout : déplacement + historique conservé + rapport, idempotence (2e run = no-op), label/doc_id inconnu → exit 1 | `tests/integration/test_cli_reclassify_document.py` |

| ID | Tâche | Description | Fichier de test |
|---|---|---|---|
| TU-127 | T8.6 | `reclassify` déplace une ligne primaire → autres primaires courants du document rétrogradés (`is_primary=0`), un seul primaire courant | `tests/unit/test_classification.py` |

| ID | Tâche | Description | Fichier de test |
|---|---|---|---|
| TU-128 | T8.6 | `reclassify_document` sur multi-primaires legacy → une seule ligne courante primaire ; lignes historiques (`valid_to`) inchangées | `tests/unit/test_classification.py` |

| ID | Tâche | Description | Fichier de test |
|---|---|---|---|
| TU-129 | T8.6 | `write_record` ré-analyse dans une autre catégorie → ancien primaire courant rétrogradé (reste courant), nouvelle ligne = unique primaire | `tests/unit/test_write_record.py` |

| ID | Tâche | Description | Fichier de test |
|---|---|---|---|
| TU-130 | T9.4 | `category_path_options` : chemins complets « Racine › … › Label » triés, parent inactif → enfant promu racine, inactives exclues, base absente → [] ; `current_category_id` : id du classement courant (primaire d'abord) | `tests/unit/test_app.py` |
