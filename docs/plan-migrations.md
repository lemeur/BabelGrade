# BabelGrade — Plan migrations versionnées (Option A)

> Décision (tibo, 2026-12-05) : traçabilité des migrations + filet de sécurité
> + tests de non-régression sur de vieilles bases. **Pas d'ORM ni d'Alembic
> maintenant** ; le passage SQLAlchemy (Option C) ne se relance que si Postgres
> devient un vrai besoin — ce plan laisse la porte ouverte (les versions de
> schéma donneront un point de `stamp` propre le jour J).

## Contexte

- `app/db/` : ~7 modules de requêtes SQL brutes sur `sqlite3` (WAL,
  `busy_timeout`, 1 trigger `trg_analyses_raw_default`).
- Migrations actuelles : **checks idempotents dispersés** dans `init_db()` /
  `_init_schema()` (`PRAGMA table_info` + `ALTER TABLE` si colonne manquante)
  + 2 rebuilds de tables à la main (`submissions` : correction FK `tasks` →
  `assignments` ; `analyses` : relaxe `raw_markdown NOT NULL`) + le renommage
  `tasks` → `assignments`. Pas de version, pas d'historique, pas de
  vérification « cette base est-elle saine ».
- Déploiement : Docker compose, volume `babelgrade-data` (DB + uploads).
  À terme : installs distantes où l'on ne peut pas intervenir à la main.

## Règle de branche (tibo)

TOUT le travail de ce plan se fait sur la branche **`migrations`** (créée de
`main` à sa tête au lancement du Lot 1). **Chaque commit des Lots 1-3 se fait
sur `migrations`, JAMAIS sur `main`.**

⚠️ PITFALL RÉCURRENT (surtout après un context-overflow / changement de
session) : la session re-dérive l'état du projet et commit par erreur
sur `main` au lieu de la branche de développement en cours. Avant CHAQUE
`git commit` : `git branch --show-current` doit afficher `migrations`
(vérifier, ne pas supposer). Le merge de `migrations` vers `main` ne se fait
qu'à la fin de chaque lot validé (ou en fin de plan selon la décision de
tibo) — un seul point de merge, pas de commit parasite sur `main`.

## Décisions de conception

### D1 — Version de schéma

- Version courante du schéma = **v1 (baseline)** : tout l'état actuel du code
  (après tous les one-shots historiques). Un code porte `SCHEMA_VERSION = 1`.
- Table `migrations(version INTEGER PRIMARY KEY, name TEXT NOT NULL,
  applied_at TEXT NOT NULL)` créée en premier (M000), dans `init_db()`.
- **One-shots historiques** (rename tasks→assignments, rebuilds
  submissions/analyses, backfills) restent dans le code mais sont reclassés en
  **prédicats de détection** : une base antérieure à v0.2.0 les exécute encore
  dans l'ordre ; une base ≥ v0.2.0 est détectée comme déjà migrée → on
  **stamp** directement la registry (équivalent manuel de `alembic stamp`).
- Toute nouvelle migration = `M00n` : numéro, nom, prédicat « à faire ? »,
  corps idempotent, **registry + schéma dans la même transaction SQLite**.

### D2 — Snapshots (fichier de secours avant migration)

- `VACUUM INTO` **avant chaque migration réellement exécutée** (boot no-op =
  pas de snapshot). Fichier : `data/babelgrade.db.snap-<UTC>-v<N>.db` où N =
  version de schéma PRÉ-migration (nom lisible par l'admin).
- **Rétention** : K = 5 snapshots conservés (`BABELGRADE_SNAPSHOT_KEEP`),
  LRU ; les `.pre-restore-*` (D4) comptent dans K. Budget global
  `BABELGRADE_SNAPSHOT_MAX_MB` (défaut 1024) : si un seul snapshot dépasserait
  le budget, on applique le split D2b (aujourd'hui DB = 2.3 Mo, marge énorme).
- **Contrôle d'espace AVANT la copie** : `shutil.disk_usage(DB_PATH)` (correct
  sur le volume Docker ; le snapshot est DANS le même volume) ; requis =
  1.2 × taille de la DB (sortie ≈ taille source + marge WAL).
  1. Espace insuffisant → on **épurgue d'abord le plus vieux snapshot** si ça
     suffit.
  2. Sinon, split par nature de la migration :
     - **additive** (ADD COLUMN, CREATE TABLE/INDEX) → **soft** : la migration
       tourne SANS snapshot ; `/api/health` porte le flag
       `snapshot_skipped: insufficient_space` + bannière d'avertissement dans
       l'UI admin. (Une migration additive idempotente est bas risque ; on ne
       bloque jamais l'app au démarrage pour une commodité de sécurité.)
     - **destructive** (rebuild de table, réécriture de données) → **hard** :
       le démarrage **échoue avant toute modification** ; l'app ne sert que
       `/api/health` + login avec le message :
       « Mise à jour de la base impossible : snapshot de sécurité manquant
       (espace disque insuffisant). Libérez ≈ X octets sur le volume data,
       puis redémarrez le conteneur. » Aucune donnée n'a été touchée.
- WAL : le snapshot est un fichier indépendant et cohérent (delete journal
  mode) ; `-wal`/`-shm` ne sont jamais copiés. `init_db` réapplique
  `PRAGMA journal_mode=WAL` au boot (idempotent, déjà en place).

### D3 — `verify()` : ce qui est contrôlé, concrètement

`verify(conn) -> report` (lecture seule, sans effet de bord) ; spec déclaratif
dans `db/schema_spec.py` (dict : tables → colonnes {type, pk, notnull,
default, check}, FK attendues, index nommés, triggers attendus).

| # | Contrôle | Source | Échec = |
|---|----------|--------|---------|
| 1 | Registry : `migrations` existe, versions 1..applies consécutives, pas de trous, max ≤ `SCHEMA_VERSION` | `migrations` | **bloquant** |
| 2 | Schéma : chaque table/colonne de la spec présente, types corrects, CHECK/FK conservés (texte `sqlite_master.sql` comparé pour les contraintes) | `PRAGMA table_info` + `sqlite_master` | **bloquant** (colonne manquante) ; warning (colonne inconnue extra) |
| 3 | Index nommés de la spec | `PRAGMA index_list` / `index_info` (autoindex PK/UNIQUE exclus) | warning |
| 4 | Triggers : `trg_analyses_raw_default` présent et DDL inchangé | `sqlite_master` | **bloquant** |
| 5 | Intégrité : `PRAGMA integrity_check` = ok, `PRAGMA foreign_key_check` vide, `journal_mode = wal` | PRAGMAs | **bloquant** (integrity/FK) ; warning (WAL) |
| 6 | Cohérence métier : pas de `owner_id` NULL dans les owned tables (sauf rubrics presets `is_preset=1`), pas d'orphelins analyses→submissions | requêtes simples | warning |

- **Au boot** : check registry uniquement (rapide, ~ms) — le plein `verify()`
  n'est jamais un chemin critique de démarrage.
- **À la demande** : `GET /api/admin/db/verify` (owner admin) → rapport JSON
  structuré ; aussi utilisé par les tests et, en CI, sur les fixtures.
- **`/api/health`** : `{schema_version, migrations: {applied, expected},
  snapshots: {count, last: {ts, version, size_mb}}, verified: ok|stale,
  snapshot_skipped: null|"insufficient_space"}`.

### D4 — Restauration d'un snapshot (image avancée d'un cran)

Invariant clé : un snapshot est **toujours** un état où la registry est
cohérente (pris AVANT la migration ; registry + schéma même transaction).

1. **Cas normal — snapshot plus ancien que l'image** : c'est le cas de
   figure. Restauration → reboot → `init_db` détecte la version du snapshot
   (lecture de `migrations` dans le fichier restauré) → **re-apply les
   migrations manquantes, dans l'ordre, forward-only**. Pour que ça converge,
   règle : toute transformation de données doit être **idempotente et
   convergente** (« WHERE col IS NULL », « seulement si ancienne valeur
   présente ») — c'est déjà le style des backfills existants (`kind` ←
   convention de nom). Pas de down-migration.
2. **Cas anormal — snapshot PLUS RÉCENT que l'image** (base d'avant plus
   avancée que le code, p. ex. conteneur rétrogradé) : `init_db` voit une
   ligne de registry > `SCHEMA_VERSION` → **refus dur** : « l'image de
   l'application est plus ancienne que la base de données — mettez à jour le
   conteneur ». L'admin ne peut pas non plus RESTAURER un snapshot dont la
   version dépasse `SCHEMA_VERSION` (l'endpoint le refuse avec ce même
   message). L'app ne downgrade jamais.
3. **Procédure de restore** — `POST /api/admin/db/restore {snapshot, confirm}` :
   1. ouverts en `mode=ro`, `integrity_check` + lecture de la version du
      snapshot ;
   2. garde-fou : version snapshot ≤ `SCHEMA_VERSION` (sinon 409) ;
   3. fermeture de toutes les connections app (pool thread-local) ;
   4. `babelgrade.db` → renommé `babelgrade.db.pre-restore-<ts>` (compté dans
      K — l'état « cassé » reste disponible) ;
   5. `os.replace(snapshot, babelgrade.db)` + suppression des `-wal`/`-shm`
      résiduels ;
   6. `init_db()` → re-migrations éventuelles ; `verify()` complet ;
   7. réponse = rapport : version restaurée, migrations réappliquées, verify
      ok/ko. Si la re-migration échoue → l'app redémarre en mode échec (D2b
      hard), le `.pre-restore` est toujours là, et un second restore vers le
      snapshot d'avant reste possible. Rien n'est supprimé sans confirmation.
4. Docker : DB + snapshots = même volume `babelgrade-data` → restore =
   `os.replace` sur le même filesystem, aucun copy inter-volumes.

## Lots (testables, séquentiels — commit après chaque lot)

### Lot 1 — Registre de migrations + `verify()` + fixtures de vieilles bases

- **Étape 0 (avant tout commit)** : `git checkout main && git pull && git
  checkout -b migrations` — tous les commits de ce lot suivent sur
  `migrations` (règle de branche ci-dessus ; re-vérifier
  `git branch --show-current` avant chaque commit).

Livrables :
- `app/db/migrations.py` : table `migrations`, `SCHEMA_VERSION`, runner
  (registry+schéma même transaction), prédicats de détection des one-shots
  historiques (reclassés), stamp de la baseline. `init_db()` devient : M000
  (registry) → détection/baseline → migrations manquantes →
  `_ensure_owner_columns` / `_migrate_multiuser` inchangés (ils tombent dans
  la détection baseline).
- `app/db/schema_spec.py` : spec déclarative du schéma v1 (source de vérité
  pour verify, générée/revue une fois depuis le DDL actuel).
- `app/db/verify.py` : les 6 contrôles D3, rapport structuré
  `{ok, blocking:[…], warnings:[…], details}`.
- `scripts/make_fixture_db.py` : génère 2 fixtures **synthétiques** (aucune
  vraie donnée élève) :
  - `tests/fixtures/db-v010-era.db` : schéma de l'ère v0.1.0 (DDL
    extraite de `git show v0.1.0:app/db.py` — tables `tasks`, pas de
    `classroom`, pas de owner, pas de `jobs`…), quelques lignes d'époque ;
  - `tests/fixtures/db-v020-era.db` : schéma de l'ère v0.2.0 (DDL de
    `git show v0.2.0:app/db.py`, owner_id présents, `assignments` renommé…)
    + lignes de synthèse (élèves/sujets/analyses avec FK cohérentes).
- `tests/test_db_migrations.py` (in-process, CI) :
  - fixture v0.1.0 → `init_db` (env `BABELGRADE_DB_PATH`) → assert : schéma
    courant exact (verify ok), données d'époque intactes, registry
    cohérente ;
  - idem fixture v0.2.0 → stamp direct (les one-shots détectés appliqués) ;
  - DB vierge → création directe + stamp v1 ;
  - `verify()` sur une base corrompue à la main (colonne supprimée via
    `ALTER TABLE DROP COLUMN`, FK orpheline) → les checks 2/5 détectent.
- **Garde-fou prod** (avant de toucher le DB réel) : copie de
  `data/babelgrade.db` vivante dans `/tmp` → `init_db` sur la copie →
  verify ok + compteurs d'objets identiques avant/après.
- Changelog repo + `TODO.md` + mise à jour du skill.

Tests du lot : `ruff check .`, `python -m pytest tests/test_db_migrations.py`
(venv hermes), `make e2e` (45 suites) vertes, garde-fou prod.

### Lot 2 — Snapshots + fail-safe + `/api/health` + panneau admin « Base »

Livrables :
- `app/db/snapshots.py` : `snapshot_before(version) -> path|None`
  (contrôle espace D2 + split soft/hard), `prune(keep=5)`, `list_snapshots()`
  (taille + version lue en `ro` dans chaque fichier).
- Hook dans le runner de migrations : snapshot avant chaque M réellement
  exécutée ; flag `snapshot_skipped` exposé au module `health`.
- `/api/health` : champ `db` (D3).
- UI admin (vue « Data » ou nouvelle sous-section) :
  - carte « Base de données » : version de schéma, migrations appliquées,
    K snapshots (ts, version, taille), dernier verify ;
  - bouton **Vérifier** → rapport verify (blocking/warnings lisibles, i18n
    4×4) ;
  - liste des snapshots + bouton **Restaurer** (modal de confirmation avec
    le texte du D4.2 : « l'image est plus ancienne ? » + « N migrations
    seront réappliquées »).
- `tests/test_db_restore.py` (in-process) : fixture v0.2.0 → migrer à v1 →
  corrompre la DB courante (ex. DROP une colonne via SQL direct + registry
  cohérente mais schéma cassé) → `restore(snapshot)` → assert : schéma v1
  complet, données = celles du snapshot, `.pre-restore` créé, verify ok.
  + refus d'un snapshot « futur » (version > SCHEMA_VERSION → 409).
- Suite Playwright live `tests/test_db_admin_panel.py` (ajoutée à `CANONICAL`
  de `scripts/run_e2e.py` + exit code dur) : panneau rendu, bouton Vérifier
  → rapport ok, 4 langues FR/EN/ES/DE.
- Changelog + skill.

Tests du lot : in-process + `make e2e` 46/46 + run live sur la VM (reboot du
conteneur sur DB réelle 2.3 Mo → `/api/health` `db` correct, 0 snapshot car
boot no-op, 1 snapshot si on force une migration par fixture).

### Lot 3 — Durcissement & docs

- `docs/migrations.md` (dev) : comment ajouter une migration M00n (prédicat,
  idempotence, transaction registry, fixture, test attendu) + règle
  « transformation de données convergente ».
- `docs/releasing.md` : step checklist — avant toute release qui contient une
  migration destructive : vérif que le snapshot + restore passent sur une
  fixture.
- Userguide : section courte « Mises à jour & intégrité de la base » (FR, ton
  utilisateur, zéro jargon : ce que fait l'app au démarrage, comment voir
  l'état, que faire si le démarrage refuse).
- CI : `tests/test_db_migrations.py` + `test_db_restore.py` ajoutés aux
  suites in-process de `.github/workflows/ci.yml`.

## Risques & pièges connus

- **Ne pas toucher les one-shots historiques** avant d'avoir les fixtures de
  leur état « avant » (Lot 1 les fabrique — c'est pourquoi c'est le lot 1).
- `sqlite_sequence` : les rebuilds historiques font du dedup seq (pitfall
  existant) — conserver tel quel dans les prédicats.
- Tests in-process : `BABELGRADE_DB_PATH` + connection fraîche
  (thread-local `_conn` : le pattern est dans `references/multi-user.md`).
- `VACUUM INTO` prend le write lock WAL brièvement au boot : app
  single-process, pool de workers en attente → acceptable ; à ne JAMAIS
  faire depuis un handler de route (boot uniquement + restore admin qui
  close les connections d'abord).
- Le panneau admin doit respecter le scoping owner (route `/api/admin/*`
  existe déjà — s'y adosser, pas de nouveau canal).
- Les fixtures sont **synthétiques uniquement** (règle de contenu) ; le
  garde-fou prod utilise une copie, jamais la base vivante.

## Hors périmètre (à ne pas faire maintenant)

- SQLAlchemy / Alembic / Postgres (Option C, relancée uniquement si Postgres
  devient un vrai besoin).
- Migrations de données rétroactives « down ».
- Sauvegardes automatiques quotidiennes hors migration (autre sujet — un
  `VACUUM INTO` périodique pourrait être étendu plus tard, même mécanique).
