# Fonctionnalités futures envisagées

Document de cadrage listant les évolutions repérées en cours de projet (SESSIONS.md, `docs/conception/conception.md`) et non retenues pour la version courante. Aucune n'est engagée : chacune fera l'objet d'une tâche kanban et d'une décision utilisateur le moment venu.

## 1. Workflow de purge et d'archivage (`document.status`)

La colonne `status` (`active` / `to_archive` / `to_destroy`) est prévue par le schéma et la conception comme champ de cycle de vie alimentant le tri et les purges (« tri annuel = liste, jamais suppression »). Aucun workflow du code ne l'alimente aujourd'hui : les documents sont créés `active` et la commande `forget` purge directement (choix acté T7.6 : purge complète, pas d'archivage). Le statut est documenté dans les README comme réservé à ce futur workflow. À implémenter : tri périodique produisant une liste, passage à `to_archive`/`to_destroy`, puis purge effective — avec la décision de rétention associée.

## 2. Extraction typée par schéma JSON (P2, `conception.md` §8)

Un schéma JSON par type de document (facture : numéro, montant HT, TVA, date ; syndic : résolutions ; bibliographie : références) serait injecté dans le prompt de l'étape 2, comme l'arbre de classification aujourd'hui, avec validation de la sortie — ou adossé à une table spécialisée par type liée à `document`. Bénéfice : interrogation et agrégats fiables sur champs typés. **Non acté** : à trancher sur la base de résultats obtenus sur des documents réels (critère de décision de la conception). Coût connu : un schéma à écrire et maintenir par type de document rencontré.

## 3. Recherche sémantique par embeddings (P2 parallèle, écarté)

Encodage des documents par un modèle d'embedding (mistral-embed) avec table de vecteurs `doc_id`/vecteur et similarité cosinus calculée en Python (SQLite n'a pas de recherche vectorielle native — raisonnable jusqu'à quelques dizaines de milliers de documents). Bénéfice : retrouver par reformulation (« réfection du toit » trouve « travaux sur la toiture »), éventuellement en hybride FTS5 + sémantique. **Choix acté le 2026-12-07 : pas d'embeddings dans cette version du projet.** P3 : industrialisation hybride / moteurs vectoriels dédiés si la volumétrie l'exige.

## 4. Scores de confiance OCR par page

Lors de la voie OCR (T2.2), `acquisition/ocr.py::convert()` aplati la réponse de `ocr.process(model="mistral-ocr-latest", ...)` en un seul texte (pages triées par `index`, `markdown` joints) : les métadonnées de confiance par page renvoyées par l'API sont jetées à ce moment-là. Rien n'est persisté côté OCR — la table `conversion` ne contient que `extracted_text`, `model`, `conversion_date`, et `AcquisitionResult` n'a pas de champ dédié. Ne pas confondre avec `document.confidence` : ce score existe mais celui de l'**analyse** (étape 2, renseigné par le modèle dans l'`AnalysisRecord`), pas celui de l'OCR. Point de conception ouvert depuis la séance 2.

**Utilité** : détecter les pages mal reconnues (scans de travers, tableaux, tampons) pour une relecture manuelle ciblée ou une pondération, plutôt que de traiter tout le texte extrait comme également fiable. **Décisions à prendre si on le fait** : colonne JSON dédiée dans `conversion` (ex. `page_confidences`), champ dans `AcquisitionResult`, et politique d'usage (seuil d'alerte dans le rapport `pipeline` ?).

## 5. Whitelist de lecture du mode interrogation (codée en dur, à discuter)

L'agent d'interrogation ne voit qu'une liste blanche de champs, codée en dur dans `interrogation/tools.py` : `search_documents` ne renvoie que `doc_id, dc_title, dc_date, dc_type, status, issuer` ; les filtres de `_build_where` n'acceptent que `issuer_id`, `category_id`, `date_from`, `date_to`, `dc_type`, `status`, `keyword` (sujets) ; `aggregate` ne somme que les clés JSON de `attributes` validées par la regex `_SNAKE_KEY` (`^[a-z][a-z0-9_]*$`), toute autre clé étant rejetée. `source_file` est délibérément exclu partout (règle de conception « l'agent n'a jamais de chemins de fichiers », prompt système + code).

**Ce qui n'est donc pas interrogeable aujourd'hui** : `dc_identifier`, `dc_language`, `dc_rights`, `reference`, `confidence`, la catégorie en clair dans les résultats (seul `category_id` est filtrable), et les valeurs de `attributes` autrement que par somme. **Point ouvert depuis la séance 19** : élargir la whitelist (`attributes`, `confidence`, sujets, catégories en clair) ou la piloter par un YAML de config — non retenu pour l'instant. La whitelist joue un double rôle de sécurité et de sobriété (surface d'exposition maîtrisée, requêtes pas trop larges) : la bonne pratique serait de la faire évoluer au cas par cas, chaque ajout justifié, plutôt qu'un pilotage entièrement libre par config.

## 6. Extraction XML embarqué (Factur-X, camt.053) via la table de routage

La conception (§9.2) prévoit de router certains PDF de factures hybrides vers une extraction de leur XML embarqué (Factur-X), ou des relevés bancaires formatés (camt.053), via `config/routing.yaml`, plutôt que de payer un OCR complet. Non traité à ce jour.

## 7. Champs prévus mais non renseignés

- `issuer.linked_category` : paramètre prévu (`conception.md` §3.7) pour véhiculer les catégories habituelles d'un émetteur dans le contexte de l'agent d'analyse ; toujours appelé avec `None`.
- `document_agent` : rôles prévus au-delà de l'émission (destinataire, tiers — `conception.md` §3.2) ; seule l'émission est produite aujourd'hui.
