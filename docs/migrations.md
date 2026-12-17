# Versioned schema migrations — developer guide

> BabelGrade · `app/db/migrations.py` + `app/db/snapshots.py` + `app/db/verify.py`
> Plan de fond: `docs/plan-migrations.md` (Option A — pas d'ORM/Alembic) — document
> interne de travail, pas publié sur le site.

BabelGrade reste en SQL brut (pas d'ORM). Le backend par défaut est
**SQLite** ; **PostgreSQL** est une option pour les installations
mutualisées (plan `docs/plan-db-portability.md`, lots 1–4). Ce que manquait le
code était la **traçabilité** : quelle version de schéma a réellement atteint
une base donnée, et la convergence vérifiable des bases existantes. C'est
maintenant en place (lots 1–2, 2026-12-05 ; backends, 2026-12-17). Ce document
explique comment **ajouter une migration M00n** et les règles qui s'appliquent.

## Map des modules

| Fichier | Rôle |
| --- | --- |
| `app/db/migrations.py` | Registre `migrations(version, name, applied_at)`, `SCHEMA_VERSION` (= max version), runner forward-only atomique. |
| `app/db/schema_spec.py` | Spéc déclarative du schéma à la version courante (tables/colonnes/types, PK, FK, trigger DDL). Source de vérité du `verify()` — **à mettre à jour dans le même commit que la migration**. |
| `app/db/verify.py` | Les 6 contrôles de non-régression (lecture seule, sans effet de bord) : registre, schéma vs spec, index, trigger, `integrity_check` + `foreign_key_check` + WAL, cohérence métier. |
| `app/db/snapshots.py` | Snapshot `VACUUM INTO` cohérent avant chaque migration réellement exécutée ; rétention K + budget ; `restore()` (D4.2 no-downgrade). |
| `app/db/db_status.py` | État compact pour `/api/health` (registre + inventaire snapshots) — le `verify()` complet reste on-demand. Backend-aware. |
| `app/db/engine.py` | Connecteur SQLAlchemy Core : `DB_URL` (env `BABELGRADE_DB_URL`, défaut SQLite), pool, `db_tx()`/`db_conn()`, `backend_label()`. |
| `app/db/dialect.py` | Helpers backend-spécifiques isolés (`json_get_text`, catalog, FK) — seul endroit qui connaît les deux dialectes. |
| `app/routes_db.py` | `/api/admin/db/{status,verify,restore}` + panneau admin « Base » (`#db-overlay`, affiche le backend). |
| `scripts/make_fixture_db.py` | Les fixtures synthétiques versionnées `tests/fixtures/db-vNNN-era.db` (jamais de vraie donnée — règle de contenu). |
| `tests/test_db_migrations.py` | Chaîne one-shots + registre + verify + idempotence (in-process, CI). |
| `tests/test_db_migrations_pg.py` | Jumeau PostgreSQL : chaîne v1→v4 + verify + restore post-migration + fail-safe (gated `BABELGRADE_DB_URL`, job CI `test-postgres`). |
| `tests/test_db_restore.py` | Snapshot → corrompre → restore → D4.2 (in-process, CI). |
| `tests/test_db_restore_pg.py` | Jumeau PostgreSQL : snapshot logique + restore + fail-safe (gated, job CI `test-postgres`). |

## Le flux au boot

`init_db()` (app/db/__init__.py) :

1. Les **one-shots historiques** (rename `tasks`→`assignments`, rebuild FK
   `submissions`, relax `raw_markdown`, backfills owner) tournent comme avant.
   Ce sont des **prédicats de détection** : no-op sur une base à jour,
   appliqués sur une base ancienne — ils ne portent pas de version.
2. `ensure_registry()` + `apply_migrations()` : chaque M en attente s'exécute
   **dans la même transaction que sa ligne de registre** (`BEGIN IMMEDIATE`
   → COMMIT ; ROLLBACK sur échec → l'app refuse de booter sur une base à
   moitié migrée). Avant chaque M réellement exécutée, un **snapshot**
   `VACUUM INTO` de la base (le `pre_version` dans le nom = la version
   contenue dans le fichier).
3. Garde-fou D4.2 : registre **plus récent** que l'image → `RuntimeError` au
   boot (on ne laisse pas une app ancienne servir sur un schéma futur).

## Ajouter une migration M00n

1. **Écrire `def _apply_vN(conn)`** dans `migrations.py` :
   - **Idempotent et convergent** : le prédicat détecte l'état « avant » et
     n'agit que si nécessaire (re-buter sur une base déjà à jour = no-op).
   - **Copie par intersection de colonnes nommées** — jamais de
     `INSERT … SELECT` positionnel (voir règle ci-dessous).
   - Rebuild de table = **new-table** (`CREATE t_new` → INSERT SELECT →
     `DROP t` → `RENAME t_new → t`), re-création explicite des triggers +
     dedup `sqlite_sequence` (continuité AUTOINCREMENT).
2. **Régistrer dans le tuple `MIGRATIONS`** :
   `Migration(N, "name-YYYY-MM-DD", _apply_vN, destructive=…)`.
   `SCHEMA_VERSION` se calcule tout seul (= max version).
   - `destructive=True` **si** la migration reconstruit une table ou
     réécrit des données : elle **exige** le snapshot (hard fail-safe —
     disque court = refus de boot, rien n'est modifié). Les migrations
     additives (`ADD COLUMN`, `CREATE TABLE/INDEX`) laissent le snapshot
     soft (peut être skip sur espace court, flag `LAST_SNAPSHOT` exposé au
     `/api/health` + panneau admin).
3. **Mettre à jour `schema_spec.py` dans le même commit** : le `verify()`
   compare le schéma réel à la spec ; une migration qui change le schéma
   sans toucher la spec produit un faux « colonne manquante » bloquant.
4. **Fixture** : si la migration ne peut se prouver sur une base de
   l'époque, étendre `scripts/make_fixture_db.py` avec une fixture
   `db-v(N-1)-era.db` (schéma « avant » + données synthétiques), la
   régénérer (`python3 scripts/make_fixture_db.py`), et ajouter les checks
   dans `tests/test_db_migrations.py` : boot sur la fixture → converge à
   vN, données intactes, **idempotence au 2ᵉ boot** (re-`init_db()` =
   no-op).
5. **Filet** : `ruff check .` + `tests/test_db_migrations.py` +
   `tests/test_db_restore.py` (in-process) verts avant le commit.

## Règle « transformation de données convergente »

Tout code qui transforme des données à la volée (backfill, rebuild,
migration) doit satisfaire les trois propriétés vérifiées par les fixtures :

1. **Détection d'état, pas d'horodatage** : « si la colonne X n'existe pas
   et que Y est rempli → copier Y vers X ». Jamais « si date < … ».
2. **Intersection nommée** : `INSERT INTO t_new (a, b, c) SELECT a, b, c
   FROM t` sur les colonnes qui existent **des deux côtés** (pas de liste
   positionnelle figée — c'est ce qui cassait les one-shots historiques sur
   les bases plus anciennes).
3. **Convergence en 1 boot** : quel que soit l'état « avant » (base v0.1.0,
   v0.2.0, ou l'état intermédiaire où le one-shot X a tourné mais pas Y),
   un seul `init_db()` doit aboutir au schéma + données cible ; le second
   boot est un no-op strict.

C'est exactement ce que révèlent les fixtures : `db-v010-era.db` (schéma
d'époque + données d'époque → chaîne one-shots complète) et
`db-v020-era.db` (schéma courant sans registre → stamp propre, le cas réel
de toute install existante).

## Pitfalls connus

- **Ordre de boot des tests in-process** : le fixture doit être copé
  **avant** `import app.main` — `main.py` exécute `init_db()` à l'import,
  et un `shutil.copy` fait après laisse un `-wal` stales qui crible la
  fixture au connect suivant (`tests/test_db_restore.py` en a fait les
  frais — docstring du test).
- **`VACUUM INTO`** prend le write lock WAL brièvement : acceptable au boot
  (app single-process, pool de workers en attente) ; à ne JAMAIS faire
  depuis un handler de route (boot uniquement + restore admin).
- **Le snapshot porte le `pre_version`** : `babelgrade.db.snap-<utc>-v<N>.db`
  où N = version **pré**-migration (le contenu réel du fichier). Un
  snapshot est donc toujours restaurable par forward-migration.
- **Restore ≠ re-login** : le token de session vit dans la table `sessions`
  du fichier restauré ; un snapshot pré-migration ne le contient pas →
  401 jusqu'au re-login. C'est le comportement attendu (pas un bug).
- **Imports relatifs** dans `app/db/` (descente d'un niveau) : `from . import
  X` / `..` selon la profondeur — un `except Exception: return None` silencieux
  autour d'un import peut masquer un ImportError (scoping multi-user
  désactivé sans erreur).
- **Les fixtures sont synthétiques uniquement** (règle de contenu) ; le
  garde-fou prod utilise une copie de la base vivante, jamais la base elle-même.

## Backends (SQLite par défaut, PostgreSQL optionnel)

Le registre et le runner de migrations sont **identiques sur les deux
backends** — seule la surface SQL sous-jacente change, via :

- `app/db/engine.py` — le connecteur. `BABELGRADE_DB_URL` absent
  → `sqlite:///<repo>/data/babelgrade.db` (défaut, zéro changement) ;
  `postgresql+psycopg://user:pw@host:5432/db` → PostgreSQL (installs
  mutualisées). Le pool + `pool_pre_ping` remplacent la connexion
  thread-local + la détection par inode ; le re-point post-restore
  ferme le pool.
- `app/db/dialect.py` — les rares fonctions sans équivalent 1:1
  (`json_extract`/`->>`, lecture du catalog `information_schema` vs
  `PRAGMA`, intégrité référentielle) y sont isolées ; les 7 modules
  entité ne connaissent que le dialecte standard.
- `app/db/verify.py` + `snapshots.py` — le `verify()` consomme le catalog
  du backend ; le snapshot est `VACUUM INTO` (SQLite) ou dump logique
  `COPY TO` table par table (PG, aucune dépendance binaire `pg_dump`).

Chaque suite in-process porte son jumeau PG : `test_db_migrations(_pg)`,
`test_db_restore(_pg)` — les jumeaux sont gated (ils SKIP si
`BABELGRADE_DB_URL` est absent/sqlite) et ne s'exécutent que dans le job
CI `test-postgres` (service `postgres:16`). Voir `docs/testing.md`.

L'installation partagée est livrée par `compose.prod.yml`
(`--profile postgres` : service `postgres:16` + volume dédié
`babelgrade-pgdata` + `BABELGRADE_DB_URL` en `.env`) — sans le profile,
le comportement reste SQLite, inchangé.

## Hors périmètre

Migrations « down » (remplacées par le snapshot/restore utilisateur du
panneau admin « Base »), sauvegardes quotidiennes hors migration (une
extension du `VACUUM INTO` / du dump logique périodique est possible plus
tard, même mécanique), et le multi-replicas de l'application (la file de
jobs reste mono-process ; PostgreSQL ne le débloque pas sans refonte du
claim — voir plan `plan-db-portability.md` §4).
