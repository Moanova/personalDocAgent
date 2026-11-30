# AGENTS.md — personalDocAgent

Règles de travail pour tout agent IA intervenant sur ce dépôt.

## Vue d'ensemble

personalDocAgent est un agent personnel local de classification et d'interrogation documentaire :
- Classification des documents stockés dans les dossiers autorisés selon un modèle de données,
- Interrogations sur le corpus de documents classés.


## Documentation de contexte

Au début de chaque séance de travail, recharger dans le contexte (sans que cela dispense de relire la section ciblée au moment d'une modification) :
1. `docs/design/conception.md` pour reprendre connaissance du schéma de conception du projet.
2. `docs/design/modèleDonnées.mmd` pour reprendre connaissance du modèle de données du projet.
3. `docs/design/modèleTraitement.mmd` pour reprendre connaissance du modèle de traitement du projet.
4. `SESSIONS.md` : pour reprendre connaissance des actions, décisions et blocages des séances précédentes.
5. `docs/projet/kanban.md` : pour reprendre connaissance du tableau des tâches.


## Suivi de projet

- L'avancement est suivi dans `docs/projet/kanban.md` (tâches Tn.n, dépendances `→ #Tn.n` déclarées uniquement sur la tâche dépendante).
- `docs/projet/kanban.md` est la source unique de vérité.
- Format du kanban et règles de mise à jour (colonnes en id uniquement, décrites en « Description des tâches », contenu des actions et passage en Terminé consignés uniquement dans la fiche) : section « Structure du kanban » de `docs/projet/kanban.md`.
- Le détail d'une tâche Tn.n (analyse, décisions, journal) est consigné dans `docs/projet/tasks/TSKn.n_*.md`, créé au passage en Doing.
- Une tâche ne passe en Doing que si ses dépendances sont en Review ou en Done.


## Méthode de travail (types de séances)

Règle générale : toute action qui met à jour la base de code (séance d'implémentation ou non) peut être **commitée localement**, mais seuls les **push** (directement sur `dev`, sans PR) et les **PR** (passage `dev` → `main`, avec CI) sont effectués sur **instruction explicite** de l'utilisateur. Le merge de la PR reste à la charge de l'utilisateur.

### Conception / re-conception
- Échange conversationnel : analyse, propositions, décisions actées.
- Livrables : notes de conception dans `docs/conception/` et mises à jour des specs `docs/specification/` si décision actée ; tâche créée dans `docs/projet/kanban.md` si besoin.

### Implémentation
- 1/ Établir le plan d'implémentation avec l'utilisateur ; 2/ implémenter la tâche sélectionnée ; 3/ implémenter et exécuter les tests de validation.
- Tout se fait sur la branche `dev`. Si la boucle implémentation/test dépasse 3 itérations sans satisfaire 100 % des tests : arrêter et établir l'état des lieux pour décision utilisateur. En cas d'ambiguïté, demander les compléments nécessaires.
- Livrables : code + tests + docstrings, fiche `docs/projet/tasks/Tn.n_*.md`, kanban (Doing → Review après implémentation + tests, → Done après validation utilisateur).

### Validation
- Exécution des tests et revue des tâches en Review ; retours de l'utilisateur.
- Livrables : résultats des tests consignés, kanban (Review → Done), correctifs éventuels.

### Explication / appropriation de la base de code
- Réponses et explications pour le concepteur (celui qui veut s'approprier la base de code) : architecture, flux, patterns.
- Livrable : aucun fichier modifié.

### Re-documentation
- Mise à jour de la documentation existante (`README.md`, `AGENTS.md`, `docs/`, `SESSIONS.md`) et création de nouveaux documents si nécessaire (ex. rétro-spécification technique).
- Livrables : documents mis à jour ou créés.

### Fin de séance (tous types)
- `SESSIONS.md` renseigné : contenu des travaux, problèmes rencontrés, choix actés.
- Tout blocage non résolu en séance est consigné dans `BLOCKERS.md` (créé à la racine si absent).


## Vérifications attendues après chaque modification

1. `.venv/bin/python -m py_compile` sur chaque fichier modifié.
2. `.venv/bin/python -m pyflakes src` (doit rester clean ; vérifié aussi en CI).
3. Suite de tests complète (commande ci-dessus).
4. Ne pas lancer l'application en tâche de fond pour tester : préférer les tests offscreen (voir single-instance).


## CI (GitHub Actions)

- Workflow : `.github/workflows/ci.yml`, déclenché sur `push` et `pull_request` vers `main` (plus `workflow_dispatch` pour un lancement manuel).
- Étapes : `uv venv` + `uv sync --no-install-project --locked` (échoue si `uv.lock` est périmé : régénérer le lock avec `uv lock` à chaque changement de `pyproject.toml`), libs système Qt (apt), `compileall -q src`, `pyflakes src`, `QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest tests/ -q`.
- Le lint porte sur `src/` uniquement (`tests/` a des warnings pyflakes pré-existants, hors scope). Les tests Qt offscreen se skippent proprement si les libs Qt sont absentes.
