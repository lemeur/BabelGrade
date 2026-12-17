# Tests & régression E2E — runbook

> BabelGrade · `scripts/run_e2e.py` + `scripts/run_playwright.sh` + `Makefile`
> Mise à jour : 2026-12-04 — P3.12 (audit « anti-rouille ») : la régression
> Playwright live vit désormais dans **une seule commande canonique**, plus dans
> le skill ni dans les sessions.

Document **interne** (pas publié sur le site GitHub Pages — il n'est pas dans
le `DEV_DOCS` de `scripts/build_site.py`).

## 1. Les deux familles de tests

| Famille | Où | Besoin | Qui la lance |
|---|---|---|---|
| **Hermétiques (in-process)** | `tests/test_*.py` (TestClient / mock LLM, pas de navigateur) | rien (venv hermes) | la **CI** (`.github/workflows/ci.yml` — job `test` SQLite + job `test-postgres` PG) |
| **Playwright live** | `tests/test_*.py` qui pilotent un vrai Chromium | serveur up sur `:8090` + credentials | **`make e2e`** (local, backend SQLite par défaut) |

Les suites hermétiques couvrent le backend (multi-user, ownership media, mock
LLM end-to-end, roster import, prompt ui_language, i18n 4×4 + liveness, OCR
resnap, WAL concurrence, SSE rebuild). Les suites live couvrent le UI (nav,
radial, évaluateur, filtres, mobile, a11y, i18n des cartes, équivalence de
découpage byte-identique, word-selection…).

### La matrice backends (CI `test` + `test-postgres`)

Depuis le plan portabilité DB (`docs/plan-db-portability.md`), le job CI
`.github/workflows/ci.yml` a **deux jobs** qui se complètent :

- **`test`** (SQLite, le défaut) — lint `ruff`, byte-compile, les 14 suites
  in-process + `pytest test_ocr_resnap.py`. C'est le backend par défaut, celui
  que les installs existantes utilisent : aucun comportement ne change.
- **`test-postgres`** (service `postgres:16`, `BABELGRADE_DB_URL` pointant sur
  la base du service) — le **boot frais sur PG** (`test_db_portability_pg`),
  le **snapshot/restore/verify** (`test_db_restore_pg`) et la **chaîne de
  migrations v1→v4** (`test_db_migrations_pg`). Chaque suite est **gated** :
  elle SKIP (exit 0) si `BABELGRADE_DB_URL` est absent ou `sqlite://`, donc
  on ne les liste volontairement **que** dans `test-postgres` — le job SQLite
  les exécuterait en SKIP sans valeur.

> **Pourquoi pas de job e2e-PG ? :** les suites Playwright pilotent le serveur
> sur le backend **par défaut** (SQLite) — c'est le comportement que les
> utilisateurs voient. Le e2e-PG en CI serait un coût Actions sans bénéfice
> utilisateur pour v1 (le plan classe ça hors périmètre ; à ré-ouvrir si des
> cas d'usage mutualisés apparaissent). La preuve de portabilité PG est dans
> les suites in-process du job `test-postgres`.

Pour reproduire la matrice PG en local (VM de dev, conteneur `bg-pg-probe`
sur `127.0.0.1:5433`) :

```bash
cd /home/tibo/babelgrade
export BABELGRADE_DB_URL="postgresql+psycopg://postgres:postgres@127.0.0.1:5433/babelgrade"
python tests/test_db_portability_pg.py
python tests/test_db_restore_pg.py
python tests/test_db_migrations_pg.py
# ou tout le lot in-process sur PG :
./scripts/l14_pg_matrix.sh
```


## 2. La commande canonique : `make e2e`

```bash
cd /home/tibo/babelgrade
make e2e                 # = ./scripts/run_playwright.sh
```

Variants :

```bash
make e2e-list            # imprime l'ordre canonique (ne lance rien)
make e2e-ONLY='p8 home a11y'   # filtre par sous-chaîne sur les noms de suite
./scripts/run_playwright.sh --only p0 p1 p2    # même chose via le wrapper
```

Le moteur (`scripts/run_e2e.py`) fait 4 choses, dans l'ordre :

1. **Préconditions** (échec rapide, exit 4) : venv Playwright importable, serveur
   répond sur `BABELGRADE_E2E_BASE` (défaut `http://127.0.0.1:8090`), credentials
   présents (`tests/.credentials` ou `BABELGRADE_TEST_PASSWORD`).
2. **Self-check anti-rouille** (exit 3) : la liste canonique codée dans
   `scripts/run_e2e.py` doit **coïncider exactement** avec les suites live
   détectées sur disque (tout `tests/test_*.py` qui importe `sync_playwright`/
   `chromium`). Une suite live **ajoutée mais pas listée** → le run s'aborte au
   lieu de tourner une liste périmée en silence. C'est le garde-fou qui rend
   « une seule commande » honnête.
3. **Exécution** : chaque suite est lancée avec le venv Playwright, sortie
   streamée en direct + tee dans `logs/e2e/<suite>.log`. Une suite est PASSE
   **si et seulement si** son process sort 0 (voir §4).
4. **Résumé** : tableau PASS/FAIL + temps, exit 1 si au moins une suite échoue
   (CI-friendly), `ALL GREEN ★` sinon.

Environnement (défauts alignés sur ce projet) :

| Variable | Défaut | Rôle |
|---|---|---|
| `BABELGRADE_PW_PYTHON` | `/home/tibo/.cache/pwvenv/bin/python` | venv qui exécute les suites (Chromium) |
| `BABELGRADE_E2E_BASE` | `http://127.0.0.1:8090` | base du serveur live |
| `BABELGRADE_E2E_PY` | `python3` | interpréteur du moteur (stdlib seul) |
| `BABELGRADE_TEST_USERNAME`/`_PASSWORD` | `tests/.credentials` | login serveur |

## 3. Préparer le run

```bash
# 1. serveur live sur :8090 (run.sh ; vérifie la santé)
cd /home/tibo/babelgrade && ./run.sh &        # ou relance si modifié
curl -s localhost:8090/api/health             # {"ok":true,...}

# 2. credentials (une fois)
cat tests/.credentials
#   BABELGRADE_TEST_USERNAME="tibo"
#   BABELGRADE_TEST_PASSWORD="<...>"

# 3. la régression
make e2e
```

> **Note durée.** La plupart des suites sont des checks UI rapides (chaque
> Chromium ~1–5 s). Quelques suites créent une analyse ; la plupart se contentent
> du squelette enseignant instantané (`/api/evaluate`) ou rechargent des analyses
> de fixture déjà présentes. `test_ui_language_frontend` **moque** le SSE. Seul
> `test_v5_queue_position_ui` déclenche une vraie analyse IA textuelle
> (~60–130 s). Compter **~15–20 min** pour la régression complète.

## 4. Le contrat d'exit (P3.12)

Le moteur se fie à **uniquement** au code de sortie : une suite est verte si son
process finit 0. Pour que ce soit fiable, **toutes les suites live doivent
`sys.exit(1)` (ou équivalent) quand `FAIL` est non vide.** 9 suites ne le faisaient
pas avant P3.12 (elles affichaient « FAILED » mais sortaient 0 → un runner qui
se fierait à l'exit code les aurait laissées passer en silence) :

- `test_a11y_foundations`, `test_p0_bottom_nav`, `test_p0_carousel_affordance`,
  `test_p0_deep_link`, `test_p0_fr_labels`, `test_p0_nav_indicator`,
  `test_p0_required_fields`, `test_p1_dedup`, `test_p1_devdocs`.

Règle durable : **toute nouvelle suite live termine par `sys.exit(1 if FAIL else 0)`
(et importe `sys`).** C'est ce qui rend `make e2e` un signal fiable.

## 5. Ajouter / retirer une suite live

1. Crée `tests/test_<nom>.py` (pattern standard : `import _testpw as TESTPW`,
   `sync_playwright`, `BASE`, `PASS,FAIL=[]`, `check(...)`, `sys.exit(1 if FAIL
   else 0)` en fin).
2. **Ajoute le nom à `CANONICAL` dans `scripts/run_e2e.py`** (au bon groupe).
   Oubli = le self-check du point 2 abort au prochain `make e2e` (by design).
3. Retirer une suite = retirer sa ligne de `CANONICAL` (et le fichier).

Aucune autre liste à entretenir : le moteur se re-synchronise sur le disque à
chaque run.

## 6. Suivi des échecs

Chaque suite logue dans `logs/e2e/<suite>.log` (gitignored). Le résumé final
pointe les échecs vers leur log :

```bash
make e2e
# ...
# FAILED:
#   - test_p8_home.py -> logs/e2e/test_p8_home.py.log
```

Re-lancer une suite seule : `./scripts/run_playwright.sh --only p8_home`.

> **Flake connu (indépendant)** : le radial a un flake de timing « Nouveau sujet »
> ~1–3×/6 dans `test_p8_home.py` (documenté round 2 du header 2026-11-30) ;
> re-lance la suite isolée, elle passe 62/62. Ne le compte pas comme régression.

## 7. Où ça se replie

- **Ordre canonique + moteur** : `scripts/run_e2e.py` (source de vérité des 50 suites).
- **Wrapper** : `scripts/run_playwright.sh` · **alias** : `Makefile` (`make e2e`).
- **CI hermétique** : `.github/workflows/ci.yml` — job `test` (SQLite : lint,
  compile, 14 suites in-process + pytest `test_ocr_resnap.py`) + job
  `test-postgres` (service `postgres:16`, suites boot/restore/migrations PG —
  voir §1 « matrice backends »).
- **Recette de vérification** avant de clore un item : `TODO.md` § « Recette de
  vérification ».
- **Détail par feature + fixtures + mocks** : skill `devops/babelgrade`
  (`references/`).
