# AGENTS.md — personalDocAgent

Règles de travail pour tout agent IA intervenant sur ce dépôt.

## Vue d'ensemble

personalDocAgent est un agent personnel local de classification et d'interrogation documentaire :
- Classification des documents stockés dans les dossiers autorisés selon un modèle de données,
- Interrogations sur le corpus de documents classés.


## Documentation de contexte

Au début de chaque séance de travail, recharger dans le contexte (sans que cela dispense de relire la section ciblée au moment d'une modification) :
1. `docs/conception/conception.md` pour reprendre connaissance du schéma de conception du projet.
2. `docs/conception/modèleDonnées.mmd` pour reprendre connaissance du modèle de données du projet.
3. `docs/conception/modèleTraitement.mmd` pour reprendre connaissance du modèle de traitement du projet.
4. `SESSIONS.md` : pour reprendre connaissance des actions, décisions et blocages des séances précédentes.
5. `docs/projet/kanban.md` : pour reprendre connaissance du tableau des tâches.


## Suivi de projet

- L'avancement est suivi dans `docs/projet/kanban.md` (tâches Tn.n, dépendances déclarées uniquement sur la tâche dépendante).
- `docs/projet/kanban.md` est la source unique de vérité.
- Format du kanban et règles de mise à jour (colonnes en id uniquement, décrites en « Description des tâches », contenu des actions et passage en Terminé consignés uniquement dans la fiche) : section « Structure du kanban » de `docs/projet/kanban.md`.
- Le détail d'une tâche Tn.n (analyse, décisions, journal) est consigné dans `docs/tasks/Tn.n_*.md`, créé au passage en En cours.
- Une tâche ne passe en En cours que si ses dépendances sont en En revue ou en Terminé.


## Méthode de travail (types de séances)

Règle générale : toute action qui met à jour la base de code (séance d'implémentation ou non) peut être **commitée localement**, mais seuls les **push** (directement sur `dev`, sans PR) et les **PR** (passage `dev` → `main`, avec CI) sont effectués sur **instruction explicite** de l'utilisateur. Le merge de la PR reste à la charge de l'utilisateur.

### Conception / re-conception
- Échange conversationnel : analyse, propositions, décisions actées.
- Livrables : notes de conception (et rétro-spécifications techniques éventuelles) dans `docs/conception/` ; tâche créée dans `docs/projet/kanban.md` si besoin.

### Implémentation
- 1/ Établir le plan d'implémentation avec l'utilisateur ; 2/ implémenter les tests de la tâche sélectionnée ; 3/ implémenter la tâche sélectionnée ; 4/ exécuter les tests de validation.
- Tout se fait sur la branche `dev`. Si la boucle implémentation/test dépasse 3 itérations sans satisfaire 100 % des tests : arrêter et établir l'état des lieux pour décision utilisateur. En cas d'ambiguïté, demander les compléments nécessaires.
- Livrables : code + tests + docstrings, fiche `docs/tasks/Tn.n_*.md`, kanban (En cours → En revue après implémentation + tests, → Terminé après validation utilisateur).

### Validation
- Exécution des tests et revue des tâches en En revue ; retours de l'utilisateur.
- Livrables : résultats des tests consignés, kanban (En revue → Terminé), correctifs éventuels.

### Explication / appropriation de la base de code
- Réponses et explications pour le concepteur (celui qui veut s'approprier la base de code) : architecture, flux, patterns.
- Livrable : aucun fichier modifié.

### Re-documentation
- Mise à jour de la documentation existante (`README.md`, `AGENTS.md`, `docs/`, `SESSIONS.md`) et création de nouveaux documents si nécessaire (ex. rétro-spécification technique).
- Livrables : documents mis à jour ou créés.

### Fin de séance (tous types)
- `SESSIONS.md` renseigné : contenu des travaux, problèmes rencontrés, choix actés.
- Tout blocage non résolu en séance est consigné dans `BLOCKERS.md` (créé à la racine si absent).


## Environnement de développement

- Gestion d'environnement avec **uv** : version de Python épinglée dans `.python-version`, dépendances verrouillées dans `uv.lock`, environnement virtuel `.venv/` (gitignoré).
- Mise en place : `uv venv` puis `uv sync --locked` (installe le projet en éditable et le groupe `dev` : `pytest`, `pyflakes`).
- Après chaque changement de `pyproject.toml` : régénérer le lock avec `uv lock` (la CI échoue sinon, `uv sync --locked`).
- Licence : **AGPL-3.0** (fichiers `LICENSE` et `NOTICE` à la racine, champ `license` de `pyproject.toml`).


## Vérifications attendues après chaque modification

1. `.venv/bin/python -m py_compile` sur chaque fichier modifié.
2. `.venv/bin/python -m pyflakes src` (doit rester clean ; vérifié aussi en CI).
3. Suite de tests complète : `.venv/bin/python -m pytest tests/ -q`.
4. Ne pas lancer l'application en tâche de fond pour tester : préférer les tests (clients mockés, base SQLite temporaire).


## CI (GitHub Actions)

- Workflow : `.github/workflows/ci.yml`, déclenché **uniquement** sur `pull_request` vers `main` (fusion `dev` → `main`) et sur `workflow_dispatch` (lancement manuel) — aucun déclenchement sur `push`.
- Étapes : `uv venv` + `uv sync --no-install-project --locked` (échoue si `uv.lock` est périmé : régénérer le lock avec `uv lock` à chaque changement de `pyproject.toml`), `.venv/bin/python -m compileall -q src`, `.venv/bin/python -m pyflakes src`, `PYTHONPATH=src .venv/bin/python -m pytest tests/ -q` — `PYTHONPATH=src` est nécessaire car `--no-install-project` n'installe pas le projet et des tests lancent `python -m personaldocagent` en sous-processus (`pythonpath = ["src"]` dans `pyproject.toml` couvre les imports dans le processus pytest).
- Le lint porte sur `src/` uniquement (`tests/` a des warnings pyflakes pré-existants, hors scope).
