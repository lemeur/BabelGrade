# Plan — Portabilité de la base : couche de dialecte SQLite ⇄ PostgreSQL

> Décision (tibo, 2026-12-14) : le positionnement « tout tourne sur votre
> machine, aucun service » n'est plus l'unique posture — le support multi
> utilisateurs rend probable la **mutualisation du service** (plusieurs
> enseignants simultanés), et PostgreSQL « va assez vite devenir nécessaire
> pour certaines installations ». Ce plan fige la spec + le design + la
> découpage en lots **avant de coder**.
>
> ⚠️ Ce plan **ne remplace pas** `plan-migrations.md` : le registre
> versionné livré le 2026-12-05 (lot 1-3 de ce plan-là, mergé) EST le
> mécanisme de migrations qui est ici **réutilisé tel quel**, seulement
> élargi à deux backends.

## 1. Contexte & motivation

- **Mutualisation** : BabelGrade sait déjà gérer plusieurs comptes
  (`owner_id` partout, panneau Comptes, export/import par compte, migration v4
  `data_imports`). Un serveur partagé par N enseignants est un cas d'usage
  réel ; l'hygiène opérationnelle standard pour ce cas, dans les IT
  scolaires, c'est un vrai SGBD : sauvegardes `pg_dump` standard,
  séparation volume de données / volume media, supervision habituelle.
- **Concurrence** : le profil de charge réel de l'app est dominé par les
  analyses LLM (60–130 s pendant lesquelles la DB est idle). Le fix
  write-lock WAL (2026-12-12 : throttlage sliding-expiry 1×/h +
  `wal_checkpoint` au boot) a déjà éliminé le `database is locked` observé.
  **SQLite reste donc un backend tout à fait viable en concurrence** — la
  migration PG n'est pas un « sauvetage de perf », c'est une option
  opérationnelle pour les installs mutualisées.
- **Positionnement marketing (inchangé)** : « agentic, fully local AI
  assessment tool sur la machine du prof » reste exact — la partie critique
  du produit est l'IA locale (LLM + Whisper), pas la DB. SQLite reste le
  **défaut par défaut** ; PG est une option pour les installations partagées.
- **Fenêtre de tir** : le schéma est jeune (v4, ~14 tables), le registre de
  migrations date de 2026-12-05, et la couche DB fait ~3 000 lignes. Chaque
  version de schéma qui passe **sans** couche de dialecte rend la bascule
  plus chère : faire l'intermédiation maintenant est strictement moins cher
  que dans 2 ans (schéma 3-4× plus gros, plus de requêtes, plus de tests).

## 2. État des lieux du couplage SQLite (mesuré dans le code, 2026-12-14)

`app/db/` = connecteur (`__init__.py`, 631 L) + 7 modules entité
(`rubrics/students/assignments/submissions/analyses/annotations/jobs.py`) +
les lots migrations (`migrations.py`, `schema_spec.py`, `verify.py`,
`snapshots.py`). Surface de couplage réelle :

| Point de couplage | Où | Volume | Impact |
|---|---|---|---|
| Placeholders `?` | 7 modules entité | ~95 occurrences | Conversion mécanique vers paramètres nommés |
| `cursor.lastrowid` | 6 modules | id post-insert | `result.returned`/`inserted_primary_key` SQLAlchemy |
| `json_extract()` | `annotations.py` (ordre de tri des annotations) | 1 requête | Helper dialectique (§5 D5) |
| PRAGMA | `__init__.py` (WAL, `foreign_keys=ON`, `busy_timeout`), `verify.py`, `migrations.py` | ~12 | Branchement backend au connecteur + `verify` portable (§5 D4) |
| `VACUUM INTO` | `snapshots.py` (snapshots pré-migration) | 1 | Snapshot logique par backend (§5 D4) |
| DDL inline (`CREATE TABLE IF NOT EXISTS …`, 1 trigger) | `init_db`/`_init_schema` + migrations | ~14 tables | DDL décentralisé via métadonnées SQLAlchemy Core (§5 D3) |
| Modèle de threading : connexion thread-local + `RLock` module + détection restore par inode | `__init__.py` `_conn()` | 1 | Remplacé par pool + connection-per-request (§5 D2) |
| Tout le reste (SQL SELECT/INSERT/UPDATE/DELETE, `sqlite3.Row`→dictionnaire, `executescript`) | — | — | **SQL quasi portable tel quel** |

Conclusion : le SQL applicatif est ~90 % portable sans changement sémantique ;
le chantier réel = **connecteur + DDL + snapshots/verify + CI**, pas
« réécrire les requêtes ».

## 3. Décisions de conception

### D1 — Pas d'Alembic

Justification :
- Les vrais apports d'Alembic (génération automatique de migrations à partir
  de l'ORM + downgrades) ne s'appliquent pas : (a) on ne veut pas d'ORM,
  (b) le plan migrations est **forward-only par design** (les downgrades sont
  remplacés par le snapshot/restore utilisateur du panneau admin « Base »),
  (c) on a déjà un registre maison **plus adapté** à l'app : application de
  la migration + ligne de registre **dans la même transaction**, refus de
  boot si le DB est plus avancé que l'image, fail-safe `/api/health`,
  snapshots avant migration. Adopter Alembic, ce serait réécrire ce mécanisme
  validé (CI + e2e vertes, userguide §14, onglet Migrations du site) pour un
  framework qui ne ferait qu'ajouter une couche d'indirection.
- Avec Alembic **sans** ORM on ne paie le framework que pour la gestion de
  fichiers ; avec ORM on réécrit tout le DB layer pour le plaisir. Les deux
  chemins sont pires que réutiliser le registre existant en SQL portable.

### D2 — SQLAlchemy **Core** (pas l'ORM), connecteur piloté par URL

- `create_engine()` + pool + **paramètres nommés** (`?` → `:nom`) +
  sémantique transactionnelle standard : c'est exactement la « couche
  d'intermédiation » demandée, sans changer le style de code (SQL brut
  lisible, pas de classes ni de queries builder).
- Configuration : variable d'env **`BABELGRADE_DB_URL`** (naming cohérent
  avec les env existantes `BABELGRADE_DB_PATH`, `BABELGRADE_LLM_*`).
  - Défaut (absent) : `sqlite:///<repo>/data/babelgrade.db` — **zéro
    régression** pour les installs existantes.
  - Install partagée : `postgresql+psycopg://babelgrade:…@pg:5432/babelgrade`
    (driver `psycopg3`).
- Modèle d'accès : **fin de la connexion thread-local + `RLock`**. Chaque
  requête FastAPI reçoit sa connexion via une dépendance (`db_conn()`,
  `engine.connect()` du pool, commit/rollback/return en `finally`) ; les
  workers de jobs ouvrent une connexion par étape de job. Le `RLock`
  module-level disparaît (le pool + le SGBD gèrent la file). `check_same_thread`
  / détection par inode : remplacés par `pool_pre_ping` + le re-point
  post-restore passe par close du pool (§5 D4).
- `lastrowid` : `result.inserted_primary_key[0]` (portable, SQLite & PG).
- `row_factory` : pas d'équivalent direct ; les requêtes listent déjà leurs
  colonnes nommées → accès par `row.keys()`/mapping (à confirmer lot 1,
  coût faible car les requêtes sont descriptives).

### D3 — DDL : métadonnées SQLAlchemy Core comme source de vérité

- Les `CREATE TABLE` de `init_db`/`_init_schema` et le DDL des migrations
  passent par `MetaData` + `Table`/`Column` (types portables :
  `Integer` PK autoincrément, `Text`, `DateTime`…) : le même DDL s'exécute
  sur les deux backends (SQLite = `INTEGER PRIMARY KEY AUTOINCREMENT`
  implicite ; PG = `IDENTITY`).
- `schema_spec.py` (spec déclarative = source de `verify()`) reste la
  **déclaration lisible** du schéma attendu ; il ne change pas de rôle, il
  devient la base de la vérification du lot 2 (D4).
- Les colonnes JSON restent **`TEXT`** sur les deux backends (pas de
  `JSONB`) : portabilité maximale + `verify` simple ; `json_extract`/`->>`
  ne concerne qu'UN requête de tri (D5).

### D4 — Snapshots / verify / restore : portables par backend

- **Snapshots pré-migration** (mécanisme du lot 2 du plan migrations,
  inchangé dans son contrat) :
  - SQLite : `VACUUM INTO` (existant, rien à changer).
  - PG : dump logique SQL pur (`COPY (SELECT …) TO` table par table,
    ordonné FK-aware, packagé en archive), écrit par le code de
    `snapshots.py` — **aucun binaire externe** dans le conteneur
    (`pg_dump` ne doit PAS être un prérequis de l'image).
- **`verify()`** : les 6 checks passent en sous-ensemble portable
  (spec ↔ schéma réel via le **catalog du backend** :
  `information_schema` PG / `sqlite_master`+`PRAGMA table_info` SQLite,
  FK déclarées vs contraintes, intégrité référentielle en SQL portable
  `LEFT JOIN … IS NULL`) + checks spécifiques backend (WAL/inode côté
  SQLite ; rien d'équivalent critique côté PG → le check devient
  « backend natif OK »). Le rapport reste le même JSON consommé par
  `/api/health` + le panneau admin « Base ».
- **Restore** : contrat utilisateur inchangé (confirmation `RESTORE` via
  `POST /api/db/restore`, 409 si downgrade de version). Implémentation :
  - SQLite : `os.replace` du fichier + re-point par inode (existant).
  - PG : base dédiée `babelgrade` (la restauration ne touche QUE les données
    BabelGrade — même sémantique qu'aujourd'hui) : `DROP SCHEMA public
    CASCADE; CREATE SCHEMA public;` → re-DLL via la métadonnée (D3) →
    re-import du dump logique → re-assertion des contraintes. La session
    courante est invalidée comme aujourd'hui (token dans la table
    `sessions` du fichier restauré → ici de la base restaurée).
  - **Invariants conservés** : snapshot hard si migration destructive,
    rétention K + budget `BABELGRADE_SNAPSHOT_MAX_MB`, pas de downgrade.

### D5 — Helper dialectique minimal (`app/db/dialect.py`)

Pour les rares fonctions sans équivalent 1:1, un helper par cas au lieu de
dialects de requêtes dans le code applicatif :

- `json_get_text(col, key)` : `json_extract(col, '$.key')` (SQLite) /
  `col ->> 'key'` (PG). (Seul usager actuel : le tri des annotations.)
- `now_utc()` : déjà côté applicatif (`now_iso()`) — rien à faire ; noter
  que si un jour on passe au `TIMESTAMPTZ` PG natif, c'est là qu'on branchera.

Règle : **tout** SQL backend-spécifique vit dans ce module (et dans le
connecteur) ; les 7 modules entité ne connaissent que le dialecte standard.

### D6 — SQLite reste le défaut, PG est l'option

- Aucun comportement utilisateur ne change par défaut : même binaire,
  même volume `babelgrade-data`, même positionnement README
  (« fully local, aucun service »).
- PG s'active **explicitement** (URL fournie) pour les installations
  mutualisées ; `compose.prod.yml` gagne un profile `postgres` optionnel
  (lot 4). README/onepager : un paragraphe « installations partagées »
  (PostgreSQL supporté depuis vX.Y.Z, SQLite par défaut).

## 4. Hors périmètre (documenté pour ne pas se le ré-poser plus tard)

- **Multi-replicas de l'application** : la file de jobs reste mono-process
  (`app/jobs.py`, claim par lignes `jobs` + worker pool dans le process).
  PostgreSQL ne débloque PAS le multi-replicas sans refonte du claim
  (advisory locks / `SELECT … FOR UPDATE SKIP LOCKED` + dédoublement des
  SSE). La « mutualisation » ciblée = **1 process d'app partagé par N
  utilisateurs**, ce qui est le cas d'usage enseignant.
- **`JSONB`**, index GIN, sharding, réplication, read-replicas : hors
  périmètre (profil de charge = LLM-bound, pas DB-bound).
- **ORM** (SQLAlchemy ORM, Tortoise, …) : non.
- **Migration d'existing installs vers PG** : hors périmètre v1 — le
  support est « installer neuf sur PG » ; un outil de migration
  SQLite→PG pour les bases existantes est un candidat de follow-up
  (export existant par compte → import sur la base PG = déjà couvrable à
  la main par l'utilisateur).

## 5. Architecture cible

```
                    ┌────────────────────────────────────────────┐
                    │ app/db/__init__.py  (connecteur)            │
                    │  DB_URL = env BABELGRADE_DB_URL             │
                    │   défaut: sqlite:///<repo>/data/babelgrade.db
                    │  engine = create_engine(DB_URL, pool, pre_ping)
                    │  db_conn()  → connexion par requête (dépendance)
                    │  init_db()  → métadonnée.create_all (DDL, D3) │
                    │               + apply_migrations() (registres)│
                    │  bootstrap sqlite: WAL/foreign_keys/busy_timeout│
                    └──────────────┬─────────────────────────────┘
                                   │  SQL portable (paramètres nommés)
        ┌──────────────┬───────────┼──────────────┬──────────────────
        ▼              ▼           ▼              ▼
   rubrics.py  students.py  …(7 modules entité)…  jobs.py
                                   │
        ┌──────────────────────────┼──────────────────────────
        ▼                          ▼                          ▼
   migrations.py (registres,  snapshots.py (VACUUM INTO │     verify.py
   DDL portable, runner)         dump logique PG)        (catalog +
                                                       checks portables)
```

Contrats invariants (à ne pas casser) :
- `db.*` **re-exports** : aucun call site des ~30 modules importeurs
  (`auth`, `routes_*`, `matching`, `dataio`, `stats`, `media`,
  `llm_servers`, …) ne change de signature.
- Scoping multi-user (`_owner`/`_scoped`/`_rubric_scoped`, contextvar
  `auth.current_owner`) : inchangé, orthogonal au backend.
- Fail-safe boot : une base in-migrée → l'app refuse de servir
  (comportement du lot 1 du plan migrations, conservé).
- I18n / UI : aucune modification (sauf le label backend du panneau admin,
  lot 4).

## 6. Découpage en lots

Branche : **`db-portability`** (créée de `main` à sa tête au lancement du
lot 1). **Chaque commit se fait sur `db-portability`, JAMAIS sur `main`**
(règle de branche du plan migrations : `git branch --show-current` avant
chaque commit). Merge vers `main` à la fin de chaque lot validé.

### Lot 1 — Connecteur SQLAlchemy Core (le gros morceau)

Tâches :
1. `requirements.txt` : `sqlalchemy>=2.0` + `psycopg[binary]>=3.1`
   (psycopg3 est optionnel côté usage mais nécessaire à la CI, cf. L1.4).
2. `app/db/dialect.py` (D5) + `app/db/__init__.py` : `DB_URL`, `engine`,
   `db_conn()` (dépendance FastAPI + contexte jobs), bootstrap SQLite
   (WAL/`foreign_keys`/`busy_timeout` — seulement si le backend est SQLite),
   suppression du thread-local + `RLock` + détection par inode (remplacée
   par `pool_pre_ping` + close de pool au restore, lot 2).
3. Conversion des 7 modules entité : `?` → `:nom`, `lastrowid` →
   `inserted_primary_key`, `sqlite3.Row` → mapping (les ~95 requêtes,
   travail mécanique mais **exhaustif** : aucun call site SQL ne peut être
   oublié — la CI matrice du L1.4 est la preuve).
4. **CI matrice backends** (`ci.yml`) : job `test` existant (SQLite,
   toutes les suites in-process + lint) + **nouveau job `test-postgres`**
   : service `postgres:16` + les mêmes suites in-process lancées avec
   `BABELGRADE_DB_URL=postgresql+psycopg://postgres:postgres@localhost/babelgrade`
   (base créée dans le job). L'ensemble des suites in-process doit être
   vert sur les **deux** backends (ce sont elles qui couvrent
   `test_db_migrations`, `test_db_restore`, multi-user, media ownership…).
5. DDL : migration des `CREATE TABLE` de `init_db`/`_init_schema` vers
   `MetaData` (D3) — les deux backends partagent la source.
Critères d'acceptation :
- `make e2e` 100 % vert en local (SQLite, comportement par défaut inchangé,
  volume existant booté sans modification — **aucune** migration de données).
- CI : les 2 jobs du job `test` verts (py 3.11/3.13 × SQLite) + `test-postgres`
  vert (py 3.11/3.13 × PG16).
- `ruff check .` vert.
Effort estimé : 1–2 semaines (la conversion exhaustive + la CI matrice).

### Lot 2 — Snapshots / verify / restore portables

Tâches :
1. `snapshots.py` : snapshot par backend (SQLite `VACUUM INTO` inchangé ;
   PG dump logique `COPY TO` table par table, ordonné FK-aware, aucune
   dépendance binaire).
2. `verify.py` : sous-ensemble portable (catalog `information_schema` /
   `PRAGMA table_info`, FK déclarées vs contraintes, intégrité
   référentielle en SQL portable) + checks spécifiques backend ; rapport
   JSON identique (panneau admin + `/api/health` ne changent pas).
3. `routes_db.py` : restore par backend (contract utilisateur inchangé :
   confirmation `RESTORE`, 409 no-downgrade) ; re-point post-restore =
   close du pool (remplace la détection par inode).
4. Tests : `test_db_migrations` / `test_db_restore` couvrent les deux
   backends (le lot 1 les a déjà lancés sur PG ; ici on étend les asserts
   de snapshot/restore).
Critères d'acceptation : snapshot → corruption simulée → restore, vert sur
les deux backends ; panneau admin « Base » saine sur les deux.

### Lot 3 — Chaîne de migrations testée sur les deux backends

Tâches :
1. Runner `apply_migrations` : le DDL des `_apply_v*` passe en SQL
   portable (les v2/v3/v4 actuelles le sont déjà — `ALTER TABLE ADD
   COLUMN`, `CREATE TABLE IF NOT EXISTS` — vérification formelle +
   DDL de v1 via la métadonnée).
2. Test de chaîne : fixture **v1 legacy** (DB pré-batch-eval) → migration
   complète jusqu'à v4 → `verify()` OK, **sur les deux backends** ;
   + restore post-migration sur PG.
3. `schema_spec.py` : confirmation qu'il reste source de vérité portable
   (ajustements éventuels des types attendus PG vs SQLite — ex. type
   affiché `integer`/`INTEGER`).
Critères d'acceptation : fixture v1 → v4 vert sur SQLite et PG ; le
fail-safe « DB plus avancé que l'image » conservé sur les deux.

### Lot 4 — Packaging & docs

Tâches :
1. `compose.prod.yml` : profile `postgres` optionnel (service
   `postgres:16` + volume dédié + `BABELGRADE_DB_URL` en `.env`) ; le
   comportement sans profile reste inchangé (SQLite dans le volume
   `babelgrade-data`).
2. Panneau admin « Base » : ligne « Backend : SQLite (WAL) / PostgreSQL 16 »
   (+ clés i18n 4× si l'UI l'affiche).
3. Docs : `docs/migrations.md` (§ backends), `docs/testing.md` (CI matrice),
   README (paragraphe « installations partagées » : PostgreSQL supporté,
   SQLite par défaut), onepager FR (un paragraphe), userguide §14
   (mention du backend sans changer le contrat utilisateur).
4. Release : `docs/releasing.md` + checklist — vérifier `data_imports`/
   bundle Docker (l'image doit embarquer psycopg ; taille d'image à
   surveiller au bundle testé port 8191).
Critères d'acceptation : `docker compose -f compose.prod.yml --profile
postgres up` → app saine sur PG ; sans profile → identique à aujourd'hui ;
site Pages redéployé (docs modifiées) + captures éventuelles (règle :
jamais de vraie copie d'élève).

## 7. Risques & mitigations

| Risque | Mitigation |
|---|---|
| Call site SQL oublié pendant la conversion (lot 1) | La CI matrice PG le révèle automatiquement (tout SQL SQLite-specific non converti échoue au boot/test sur PG) + `ruff` |
| `test_db_restore` hardcodait déjà une fois une version (pitfall v0.4.0) | Vérifier les fixtures de migration au lot 3 sur `SCHEMA_VERSION`/`ALL_VERSIONS` |
| Comportement WAL changeant la sémantique de concurrence visible en e2e | Le pool + `busy_timeout` conservés côté SQLite ; `make e2e` en régression systématique |
| Image Docker alourdie (psycopg) | Mesurer au bundle (lot 4) ; psycopg binaire ~30 Mo, acceptable |
| `row` mapping (pas de `sqlite3.Row`) cassant des accès par position | Conversion explicite au lot 1, revue des requêtes retournant des tuples positionnels (rares, listées dans la tâche 3) |
| Restore PG (DROP SCHEMA) sur une base partagée avec d'autres données BabelGrade | La base est dédiée (D6) : sémantique = aujourd'hui (toutes les données de l'installe sont restaurées) ; l'admin reste averti par la confirmation `RESTORE` |
| Flaky CI sous charge (connu, pitfall YAML-only) | Re-run standard du runbook `docs/releasing.md` |

## 8. Effort total & calendrier

- Lot 1 : 1–2 semaines (gros : conversion exhaustive + CI matrice).
- Lots 2-3 : ~1 semaine au total (mécanisme déjà conçu, portée backend).
- Lot 4 : quelques jours.
- **Total : ~2–3 semaines livrées par chunks** (1 commit vérifié +
  entrées changelog par étape, comme la coutume).
- Coût récurrent assumé : CI **doublée** (matrice SQLite + PG) + e2e live
  (Playwright) restant sur SQLite (le backend par défaut) — un job e2e-PG
  serait un suivi optionnel, hors périmètre v1.

## 9. Points ouverts (à valider avec tibo avant le lot 4)

1. **Version cible de PostgreSQL** : proposition = **16 LTS** (stabilité,
   compatible `IDENTITY`, `COPY TO` standard).
2. **Base dédiée `babelgrade`** (pas un schéma dans une base partagée) :
   proposition = oui, sémantique de restore la plus simple.
3. **Naming de l'env** : `BABELGRADE_DB_URL` (cohérent avec `BABELGRADE_DB_PATH`,
   `BABELGRADE_LLM_*`) vs `DATABASE_URL` (convention du genre).
4. **Label du backend dans le panneau admin « Base »** : afficher
   « SQLite (WAL) » / « PostgreSQL <version> » (+ i18n 4×) — simple, mais
   tibo valide la forme.
5. **E2e live sur PG en CI** : hors périmètre v1 (coût Actions) — à
   ré-ouvrir si des cas d'usage mutualisés apparaissent avant le lot 4.
