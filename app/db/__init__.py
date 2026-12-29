"""BabelGrade persistence — package (SQLite default, PostgreSQL opt-in).

The connector lives here. **Backends** (plan-db-portability D2/D6):

  * **SQLite** (default, `data/babelgrade.db`): the legacy thread-local
    sqlite3 connector (`_conn`, RLock, inode restore-detection, WAL pragmas).
    Byte-identical behaviour — the app's call sites run unchanged on the
    proven path.
  * **PostgreSQL** (opt-in via `BABELGRADE_DB_URL`, e.g.
    `postgresql+psycopg://user:pw@host:5432/babelgrade`): the SQLAlchemy
    Core engine (`engine.py`) is the backend. Every call site runs inside
    `db_tx()` (one pooled connection per active operation, `?`-style SQL
    translated to named bindings by the PG execution facade, commit on
    clean exit / rollback on error) — C2 retired the per-call `PGConn`
    bridge: reaching `_conn()` on PG is now a programming error.

Per-entity CRUD lives in sibling modules:
  rubrics.py / students.py / assignments.py / submissions.py
  analyses.py / annotations.py / jobs.py
Every name is re-exported below so each existing `db.*` call site keeps
working unchanged — the entity modules are the single source of truth.

New D2 intermédiation handles (both backends, from `engine.py`):
  `db_conn()` / `db_tx()` — per-request/pooled connection, commit on exit,
  rollback on error; `named()` — `?` → `:pN` translation; `backend_label()`.

Versioned migrations (2026-12-05, docs/plan-migrations.md lot 1):
  migrations.py    registry table + forward-only runner (SCHEMA_VERSION)
  schema_spec.py   declarative spec of the v1 schema (verify source)
  verify.py        read-only 6-check integrity report (plan D3)
"""
import os
import re
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone

from . import engine as _engine  # SQLAlchemy Core connector (D2)
from . import migrations as _mig  # versioned migration registry (lot 1)

# The SQLite file (None on PG). MUST track the engine's backend decision: when
# BABELGRADE_DB_URL points at PostgreSQL there is no database FILE, and every
# file-based call site (routes_health → db_status, routes_db, _conn's inode
# check) keys off this being None. Mirror the engine's resolution (which reads
# BABELGRADE_DB_URL first, then BABELGRADE_DB_PATH) so the package and the
# engine can never disagree about "is there a file?". Tests still repoint this
# attribute directly (db.DB_PATH = …) for the throwaway-file pattern.
DB_PATH = _engine.DB_PATH
_LOCK = threading.RLock()
_local = threading.local()


def _conn():
    """A DB handle for the current thread.

    SQLite (default): the legacy thread-local sqlite3 connection — unchanged
    (RLock + inode restore-detection + per-connection WAL/busy_timeout
    pragmas). The whole app + the in-process test suites run on this path
    byte-identically to before the portability work.

    PostgreSQL: C2 retired the per-call `PGConn` bridge — every call site now
    runs inside `db_tx()` (one pooled connection per active operation,
    committed on clean exit / rolled back on error). Reaching this function
    on PG is a programming error: it would open a pooled connection that
    nothing returns to the pool.
    """
    if _engine.IS_POSTGRES:
        raise RuntimeError(
            "BabelGrade: PG call sites must run inside `db.db_tx()` "
            "(C2 bridge retirement) — `_conn()` only serves the legacy "
            "SQLite path")
    conn = getattr(_local, "conn", None)
    # 2026-12-05 (plan-migrations lot 2): a DB RESTORE replaces the file on
    # disk (os.replace) — a cached connection would keep the OLD inode.
    # Compare inodes: file changed since we opened → close and reopen.
    if conn is not None:
        try:
            cur_inode = os.stat(str(DB_PATH)).st_ino
        except OSError:
            cur_inode = None
        if cur_inode != getattr(_local, "ino", None):
            try:
                conn.close()
            except sqlite3.Error:
                pass
            conn = None
    if conn is None:
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        _local.ino = None
        try:
            _local.ino = os.stat(str(DB_PATH)).st_ino
        except OSError:
            pass
        # V5 (2026-11-24): busy_timeout=5000ms — a writer holding the single
        # SQLite write lock (or the WAL write lock) makes every other connection
        # WAIT up to 5s instead of failing fast with "database is locked".
        # Per-connection pragma (must be re-asserted on every new connection).
        conn.execute("PRAGMA busy_timeout=5000")
        _local.conn = conn
    return conn


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# db_tx() — the unified per-operation handle (plan D2, C2)
#
# SQLite (default): re-enters the legacy thread-local connection (byte-
# identical behaviour — nested `db_tx()` / `_conn()` calls in the same
# thread share it, exactly as before).
#
# PostgreSQL: one pooled connection per ACTIVE operation (per thread,
# re-entrant). Nested calls reuse the open connection; only the outermost
# exit commits (clean) / rolls back (error) and returns the connection to
# the pool. This is what makes every call site uniform on both backends
# and what retires the per-call PGConn bridge (C2): the bridge object is
# still the PG execution surface (`db_exec`), but its lifetime is now the
# operation, not the call.
# ---------------------------------------------------------------------------
_db_txn_local = threading.local()


def db_tx(commit: bool = True):
    """The unified per-operation DB handle (both backends).

    Usage (every call site, SQLite and PG)::

        with db_tx() as c:
            c.execute("INSERT INTO … VALUES (?,?,?)", (a, b))
            c.commit()          # optional — SQLite: as today; PG: no-op
                                 # inside the block (commit happens on exit)

    SQLite: yields the legacy thread-local connection (unchanged path).
    PostgreSQL: yields a `PGConn` facade over a pooled connection — re-
    entrant (a nested `db_tx()` on the same thread reuses the open one),
    commit on clean outermost exit, rollback on error, connection back to
    the pool on exit.
    """
    @contextmanager
    def _sqlite_path():
        with _LOCK:
            yield _conn()

    @contextmanager
    def _pg_path():
        st = getattr(_db_txn_local, "st", None)
        if st is not None:
            # Nested (same thread, operation still open): reuse, no commit/
            # close here — the outermost exit owns the transaction.
            st["depth"] += 1
            try:
                yield st["conn"]
            finally:
                st["depth"] -= 1
            return
        conn = _engine.PGConn(_engine._engine().connect())
        st = {"conn": conn, "depth": 1}
        _db_txn_local.st = st
        try:
            yield conn
            if commit:
                conn.commit()
        except BaseException:
            try:
                conn.rollback()
            except Exception:
                pass
            raise
        finally:
            _db_txn_local.st = None
            try:
                conn.close()
            except Exception:
                pass

    return _pg_path() if _engine.IS_POSTGRES else _sqlite_path()


def db_exec(c, sql, args=None):
    """Execute `sql` on a `db_tx()` handle.

    SQLite: a plain pass-through to the legacy sqlite3 connection.
    PostgreSQL: routes through the `PGConn` facade (`?` → named bindings,
    lastrowid via `lastval()`, transaction-control translation).
    """
    return c.execute(sql, args)


# ---------------------------------------------------------------- multi-user
_OWNED_TABLES = ("students", "assignments", "submissions", "analyses",
                 "annotations", "jobs")


def _owner() -> int | None:
    """The authenticated user id for the current request/job (contextvar set
    by main.py's auth middleware / the job worker). Every scoping helper
    reads it, so callers never pass the owner explicitly."""
    try:
        from .. import auth
        return auth.current_owner()
    except Exception:
        return None


def _scoped(table: str, alias: str = "") -> tuple[str, list]:
    """SQL WHERE clause limiting one owned table to the current user's rows.

    `alias` is the SQL table alias to use in the clause (e.g. "sub" for the
    submissions table). Returns ("", []) when unauthenticated (system
    context — bootstrap, migrations) or when `table` is not an owned table.
    """
    if table not in _OWNED_TABLES:
        return "", []
    o = _owner()
    if o is None:
        return "", []
    return f"{alias or table}.owner_id=?", [o]


def _rubric_scoped(alias: str = "r") -> tuple[str, list]:
    """Rubrics are shared-or-owned: presets (owner_id IS NULL) are visible to
    everyone, custom rubrics only to their owner."""
    o = _owner()
    if o is None:
        return "", []
    return f"({alias}.owner_id IS NULL OR {alias}.owner_id=?)", [o]


def init_db() -> None:
    if _engine.IS_POSTGRES:
        _init_db_postgres()
        return
    with _LOCK:
        c = _conn()
        # V5-C1 (2026-11-24): switch the DB to WAL journal mode — PERSISTENT
        # (stored in the DB file header, survives restarts; the pragma re-applies
        # as a no-op once already WAL). WAL lets 3 concurrent sessions READ
        # freely while ONE writes, with a correct write queue instead of the
        # whole file being locked for every connection under `delete` mode.
        # Idempotent + guarded: a read-only / immutable / foreign-locked DB
        # returns "readonly"/"error" without raising — we log-and-continue.
        try:
            jm = c.execute("PRAGMA journal_mode=WAL").fetchone()[0]
            if jm != "wal":
                import logging
                logging.getLogger(__name__).warning(
                    "BabelGrade: journal_mode is '%s' (WAL requested) — "
                    "concurrent writes may hit 'database is locked'", jm)
        except sqlite3.Error:
            pass
        # 2026-10-13 multi-user: users + sessions tables (created FIRST so
        # the owner backfill below can reference the initial account).
        c.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                username_lower TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'user'
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                created_at TEXT NOT NULL
            );
            """)
        c.commit()
    _init_schema()          # pre-multi-user schema + forward migrations
    _ensure_owner_columns() # owner_id on every owned table (after they exist)
    _migrate_multiuser()    # attach legacy rows to the first account
    # Versioned migrations (2026-12-05, plan-migrations.md lot 1): the
    # one-shots above are *detection predicates* — by the time we reach
    # here the schema has converged to the current state, and the registry
    # stamps/records it. Each pending M runs atomically with its registry
    # row (same transaction); a failure raises → the app refuses to boot
    # on a half-migrated DB (fail-safe).
    with _LOCK:
        c = _conn()
        _mig.ensure_registry(c)
        _mig.apply_migrations(c)


def _ensure_owner_columns() -> None:
    """Add owner_id to every owned table if missing (fresh DBs create the
    tables WITHOUT owner_id via _init_schema; existing DBs already have it
    from a previous boot). Preset rubrics keep owner_id NULL = shared by
    everyone (official LVA/LVB grids)."""
    with _LOCK:
        c = _conn()
        for tbl in ("rubrics", "students", "assignments", "submissions",
                    "analyses", "annotations", "jobs"):
            cols = {r[1] for r in c.execute(f"PRAGMA table_info({tbl})")}
            if "owner_id" not in cols:
                c.execute(f"ALTER TABLE {tbl} ADD COLUMN owner_id INTEGER")
        c.commit()


def _migrate_multiuser() -> None:
    """One-shot owner backfill (2026-10-13): existing single-user data is
    attached to the initial account (the first user in the table). Idempotent
    — never touches rows that already carry an owner."""
    with db_tx() as c:
        owner = c.execute("SELECT id FROM users ORDER BY id LIMIT 1").fetchone()
        if not owner:
            return  # no account yet (fresh install) — nothing to migrate
        owner_id = owner[0]
        for tbl in ("students", "assignments", "submissions", "analyses",
                    "annotations", "jobs"):
            c.execute(f"UPDATE {tbl} SET owner_id=? WHERE owner_id IS NULL",
                      (owner_id,))
        # rubrics: backfill only the NON-preset ones (presets stay shared).
        c.execute("UPDATE rubrics SET owner_id=? "
                  "WHERE owner_id IS NULL AND is_preset=0", (owner_id,))
        c.commit()


def _init_db_postgres() -> None:
    """PostgreSQL boot path (plan-db-portability D2/D3/D6).

    SQLite keeps its proven executescript DDL + one-shot path
    (byte-identical, zero regression). A fresh PG install builds its schema
    from the shared MetaData (D3): all 12 app tables at the current v4 shape
    + the `migrations` registry + the single analyzes trigger (PG twin of the
    SQLite inline trigger). Existing PG rows (re-boot / post-restore) are
    untouched: `create_all` only creates MISSING objects.

    After the DDL, the same forward-only migration runner + owner backfill as
    SQLite run on the PG connection — the registry stamps the v1..v4 chain
    exactly as on SQLite, so the fail-safe "DB newer than the image" and the
    snapshot-before-migration contract are backend-agnostic.
    """
    _engine.ensure_database()          # create the target PG db if missing
    eng = _engine._engine()
    _schema.create_all(eng)            # D3: MetaData DDL, idempotent
    with eng.connect() as c:
        need_trigger = not _dialect.pg_trigger_exists(
            c, "trg_analyses_raw_default")
    if need_trigger:
        _schema.create_trigger(eng)    # PG twin of the SQLite inline trigger
    # Forward-only migrations + owner backfill, on the pooled connection
    # the rest of the app uses (C2: `db_tx()`, not the retired `_conn()`
    # bridge). `_migrate_multiuser` is idempotent (owner_id IS NULL
    # backfill) — a fresh PG base has no users yet, so it is a no-op
    # until the first account registers (bootstrap_admin re-runs it, as
    # on SQLite).
    with db_tx() as c:
        _mig.ensure_registry(c)
        _mig.apply_migrations(c)
    _ensure_owner_columns_pg()
    _migrate_multiuser()


def _ensure_owner_columns_pg() -> None:
    """owner_id backfill (PG twin of `_ensure_owner_columns`).

    A fresh PG base already has owner_id from the MetaData DDL; this only
    matters if a PG base was created before the column existed (legacy
    manual installs). `ALTER TABLE … ADD COLUMN IF NOT EXISTS` is PG-native
    and portable-safe; SQLite's `ADD COLUMN` (no IF NOT EXISTS) stays in
    `_ensure_owner_columns`.
    """
    with db_tx() as c:
        for tbl in ("rubrics", "students", "assignments", "submissions",
                    "analyses", "annotations", "jobs"):
            if "owner_id" not in _dialect.table_columns(
                    c, tbl, _engine.IS_SQLITE):
                c.execute(
                    f"ALTER TABLE {tbl} ADD COLUMN IF NOT EXISTS owner_id INTEGER")
        c.commit()


def _init_schema() -> None:
    """Schema creation + forward migrations (the pre-multi-user init_db
    body, kept verbatim)."""
    with _LOCK:
        c = _conn()
        # 2026-10-05 rename: tasks -> assignments (UI concept "Sujets /
        # Assignments"). Runs BEFORE the fresh-DB CREATE TABLE: otherwise
        # `assignments` gets created empty and the rename below is skipped
        # because both tables already exist. Idempotent. SQLite >= 3.25
        # updates other schemas' references on RENAME.
        old_tables = {r[0] for r in c.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        if "tasks" in old_tables:
            if "assignments" in old_tables:
                # broken intermediate state from an earlier boot: carry the
                # data over by explicit column names (the live tasks table may
                # have a different column ORDER than the fresh DDL because
                # older versions added columns via ALTER TABLE), then drop it. The live submissions column already reads
                # `assignment_id REFERENCES tasks(id) ON DELETE SET NULL`, so
                # with foreign_keys ON the DROP would NULL out every linked
                # submission -> do the drop (and the submissions rebuild
                # below) with foreign keys OFF.
                c.execute("PRAGMA foreign_keys=OFF")
                task_cols = [r[1] for r in c.execute("PRAGMA table_info(tasks)")]
                asgn_cols = [r[1] for r in c.execute("PRAGMA table_info(assignments)")]
                common = [k for k in asgn_cols if k in task_cols]
                c.execute(f"INSERT INTO assignments ({', '.join(common)}) "
                          f"SELECT {', '.join(common)} FROM tasks")
                c.execute("DROP TABLE tasks")
                # dropping tasks leaves its sqlite_sequence row; dedup so the
                # assignments seq stays authoritative.
                c.execute("DELETE FROM sqlite_sequence WHERE name='tasks'")
            else:
                # clean path: RENAME carries the data AND (SQLite >= 3.25)
                # updates other schemas' FK references to the new name, so
                # linked submissions keep their ids.
                c.execute("ALTER TABLE tasks RENAME TO assignments")
        old_sub_cols = {r[1] for r in c.execute("PRAGMA table_info(submissions)")}
        if "task_id" in old_sub_cols and "assignment_id" not in old_sub_cols:
            c.execute("ALTER TABLE submissions RENAME COLUMN task_id TO assignment_id")
        # Follow-up of the rename: REname COLUMN does NOT update the FK's
        # referenced table name, so the live submissions schema can still read
        # `assignment_id INTEGER REFERENCES tasks(id)`. Rebuild the table with
        # the corrected FK (same column order, same constraints) when needed.
        # Fresh DBs: the table does not exist yet (created below) — skip.
        sub_sql = c.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='submissions'"
        ).fetchone()
        sub_sql = sub_sql[0] if sub_sql else None
        if sub_sql and "REFERENCES tasks(" in sub_sql:
            live_cols = [r[1] for r in c.execute("PRAGMA table_info(submissions)")]
            new_cols = ("id", "student_id", "kind", "title", "source_type",
                        "payload_path", "language", "duration_s",
                        "target_level", "created_at", "payload_meta_json",
                        "context_json", "eval_notes_json", "assignment_id",
                        "accommodations")
            c.execute("CREATE TABLE submissions_new ("
                      "id INTEGER PRIMARY KEY AUTOINCREMENT,"
                      "student_id INTEGER REFERENCES students(id) ON DELETE SET NULL,"
                      "kind TEXT NOT NULL CHECK (kind IN ('written','oral')),"
                      "title TEXT,"
                      "source_type TEXT NOT NULL,"
                      "payload_path TEXT,"
                      "language TEXT,"
                      "duration_s REAL,"
                      "target_level TEXT,"
                      "created_at TEXT NOT NULL,"
                      "payload_meta_json TEXT,"
                      "context_json TEXT,"
                      "eval_notes_json TEXT,"
                      "assignment_id INTEGER REFERENCES assignments(id) ON DELETE SET NULL,"
                      "accommodations TEXT)")
            # 2026-12-05 (plan-migrations lot 1): the live table may have
            # MORE columns than this DDL (later ALTER backfills) or FEWER
            # (ancient table, e.g. no `accommodations` yet) — a positional
            # INSERT only works when both sides have the same width. Copy
            # by explicit column intersection instead (the pattern the
            # tasks/assignments broken-state path already uses).
            common = [col for col in new_cols if col in live_cols]
            c.execute(f"INSERT INTO submissions_new ({', '.join(common)}) "
                      f"SELECT {', '.join(common)} FROM submissions")
            c.execute("DROP TABLE submissions")
            c.execute("ALTER TABLE submissions_new RENAME TO submissions")
            # keep AUTOINCREMENT continuity: a DROP TABLE keeps the old
            # sqlite_sequence row, so delete-then-insert (dedup) the seq.
            c.execute("DELETE FROM sqlite_sequence WHERE name='submissions'")
            c.execute("INSERT INTO sqlite_sequence(name, seq) VALUES ('submissions', "
                      "(SELECT MAX(id) FROM submissions))")
        # the broken-state path above dropped tables with foreign keys OFF —
        # restore the session default so FK enforcement stays ON afterwards.
        c.execute("PRAGMA foreign_keys=ON")
        c.executescript(
            """
            CREATE TABLE IF NOT EXISTS rubrics (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                mode TEXT NOT NULL CHECK (mode IN ('written','oral')),
                criteria_json TEXT NOT NULL,
                meta_json TEXT,
                is_preset INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS students (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                classroom TEXT,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS assignments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                description TEXT,
                target_level TEXT,
                skill TEXT,          -- comprehension | expression (type d'exercice)
                kind TEXT,           -- written | oral (canal : écrit ou oral)
                note_track TEXT,     -- LVA | LVB (grille de suggestion de note /20)
                note_classe TEXT,    -- premiere | terminale (grille de suggestion de note /20)
                doc_extract_json TEXT,  -- source-document text cache (one LLM pass, not per evaluation)
                doc_view_mode TEXT,     -- 'text' (default) | 'photos' (force raw photos at evaluation)
                pieces_json TEXT,       -- ordered multi-role piece list (Phase 2, 2026-12-22)
                lots_json TEXT,         -- ordered lot list (Phase 2.5, 2026-12-23): the editor's batches
                instruction TEXT,
                instruction_pdf_name TEXT,
                instruction_photo_names TEXT,
                document_text TEXT,
                document_pdf_name TEXT,
                document_pdf_page_names TEXT,
                document_photo_names TEXT,
                document_audio_name TEXT,
                eval_notes TEXT,
                eval_notes_pdf_name TEXT,
                eval_notes_pdf_page_names TEXT,
                eval_notes_photo_names TEXT,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS submissions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER REFERENCES students(id) ON DELETE SET NULL,
                assignment_id INTEGER REFERENCES assignments(id) ON DELETE SET NULL,
                kind TEXT NOT NULL CHECK (kind IN ('written','oral')),
                title TEXT,
                source_type TEXT NOT NULL,   -- image | text | audio
                payload_path TEXT,           -- stored file (image/audio) or transcript text
                language TEXT,
                duration_s REAL,
                target_level TEXT,
                payload_meta_json TEXT,    -- e.g. {"page_paths": [...], "page_count": N}
                context_json TEXT,         -- assignment context: instruction + source document
                eval_notes_json TEXT,      -- teacher evaluation notes {text, pdf_name, page_count}
                accommodations TEXT,       -- per-student evaluation accommodations
                classroom TEXT,            -- batch-eval: filed class (kept when student_id IS NULL)
                student_match_json TEXT,   -- batch-eval: AI/teacher student-matching audit
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS analyses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                submission_id INTEGER NOT NULL REFERENCES submissions(id) ON DELETE CASCADE,
                rubric_id TEXT REFERENCES rubrics(id),
                overall_level TEXT,
                raw_markdown TEXT DEFAULT '',
                matrix_json TEXT,
                feedback TEXT,
                fluency_json TEXT,
                transcript_json TEXT,
                status TEXT NOT NULL DEFAULT 'done',   -- done | error | processing
                error TEXT,
                created_at TEXT NOT NULL
            );
            CREATE TRIGGER IF NOT EXISTS trg_analyses_raw_default
            AFTER INSERT ON analyses
            WHEN NEW.raw_markdown IS NULL
            BEGIN UPDATE analyses SET raw_markdown = '' WHERE id = NEW.id; END;
            """
        )
        # schema migration: relax raw_markdown NOT NULL on pre-existing DBs.
        # 2026-12-05 (plan-migrations lot 1): moved BEFORE the analyses
        # backfill loop so an ancient DB converges in ONE boot: the rebuild
        # creates the fresh 12-column shape (+ owner_id), then the backfill
        # loop adds note20_json & co. Positional INSERTs would break on a
        # live table whose width differs from this DDL, so copy by column
        # intersection (same pattern as the submissions rebuild). The
        # rebuild must NOT rename the original table: a RENAME re-points
        # other tables' FKs (SQLite >= 3.25) at the temporary name and the
        # later DROP leaves them dangling — instead build analyses_new,
        # drop the old table, rename the new one: the FKs keep the name
        # "analyses" throughout.
        info = {r[1]: r for r in c.execute("PRAGMA table_info(analyses)")}
        if "raw_markdown" in info and info["raw_markdown"]["notnull"]:
            live = [r[1] for r in c.execute("PRAGMA table_info(analyses)")]
            new = ("id", "submission_id", "rubric_id", "overall_level",
                   "raw_markdown", "matrix_json", "feedback", "fluency_json",
                   "transcript_json", "status", "error", "created_at",
                   "owner_id")
            c.executescript(
                "CREATE TABLE analyses_new ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT,"
                "submission_id INTEGER NOT NULL,"
                "rubric_id TEXT,"
                "overall_level TEXT,"
                "raw_markdown TEXT DEFAULT '',"
                "matrix_json TEXT,"
                "feedback TEXT,"
                "fluency_json TEXT,"
                "transcript_json TEXT,"
                "status TEXT NOT NULL DEFAULT 'done',"
                "error TEXT,"
                "created_at TEXT NOT NULL,"
                "owner_id INTEGER"
                ");")
            common = [col for col in new if col in live]
            c.execute(f"INSERT INTO analyses_new ({', '.join(common)}) "
                      f"SELECT {', '.join(common)} FROM analyses")
            c.execute("DROP TABLE analyses")
            c.execute("ALTER TABLE analyses_new RENAME TO analyses")
            # the old table's trigger was dropped with it (the fresh
            # CREATE TRIGGER IF NOT EXISTS in the DDL block above ran
            # BEFORE this rebuild, so it cannot cover this case): re-assert
            c.execute("CREATE TRIGGER IF NOT EXISTS trg_analyses_raw_default "
                      "AFTER INSERT ON analyses "
                      "WHEN NEW.raw_markdown IS NULL "
                      "BEGIN UPDATE analyses SET raw_markdown = '' "
                      "WHERE id = NEW.id; END")
            # keep AUTOINCREMENT continuity: a DROP TABLE keeps the old
            # sqlite_sequence row, so dedup it (same pattern as submissions)
            c.execute("DELETE FROM sqlite_sequence WHERE name='analyses'")
            c.execute("INSERT INTO sqlite_sequence(name, seq) VALUES "
                      "('analyses', (SELECT MAX(id) FROM analyses))")
        # schema migration: add new columns to pre-existing DBs
        for col in ("fluency_json TEXT", "transcript_json TEXT",
                    "note20_json TEXT", "validated_at TEXT",
                    "ai_matrix_json TEXT", "ai_mode TEXT", "ai_at TEXT",
                    "transcript_correction_json TEXT",
                    "transcript_mode TEXT",
                    "feedback_report_json TEXT"):
            existing = {r[1] for r in c.execute("PRAGMA table_info(analyses)")}
            if col.split()[0] not in existing:
                c.execute(f"ALTER TABLE analyses ADD COLUMN {col}")
        sub_cols = {r[1] for r in c.execute("PRAGMA table_info(submissions)")}
        if "target_level" not in sub_cols:
            c.execute("ALTER TABLE submissions ADD COLUMN target_level TEXT")
        if "payload_meta_json" not in sub_cols:
            c.execute("ALTER TABLE submissions ADD COLUMN payload_meta_json TEXT")
        if "context_json" not in sub_cols:
            c.execute("ALTER TABLE submissions ADD COLUMN context_json TEXT")
        if "eval_notes_json" not in sub_cols:
            c.execute("ALTER TABLE submissions ADD COLUMN eval_notes_json TEXT")
        if "ocr_json" not in sub_cols:
            c.execute("ALTER TABLE submissions ADD COLUMN ocr_json TEXT")
        if "assignment_id" not in sub_cols:
            c.execute("ALTER TABLE submissions ADD COLUMN assignment_id INTEGER "
                      "REFERENCES assignments(id) ON DELETE SET NULL")
        if "accommodations" not in sub_cols:
            c.execute("ALTER TABLE submissions ADD COLUMN accommodations TEXT")
        stu_cols = {r[1] for r in c.execute("PRAGMA table_info(students)")}
        if "classroom" not in stu_cols:
            c.execute("ALTER TABLE students ADD COLUMN classroom TEXT")
        asgn_cols = {r[1] for r in c.execute("PRAGMA table_info(assignments)")}
        for col in ("document_pdf_page_names TEXT", "eval_notes_pdf_page_names TEXT",
                    "skill TEXT", "kind TEXT", "eval_notes_photo_names TEXT"):
            if col.split()[0] not in asgn_cols:
                c.execute(f"ALTER TABLE assignments ADD COLUMN {col}")
        # one-shot backfill of the exercise type (2026-10-10): pre-existing
        # subjects carry the written/oral channel ONLY in their name
        # (convention "… (oral)" / "… (written)"). Seed the new `kind` column
        # from that convention so the UI can auto-pick the matching rubric;
        # anything without the convention stays NULL (= unknown). Idempotent:
        # only rows with a NULL kind are ever touched.
        _asgn_cols = {r[1] for r in c.execute("PRAGMA table_info(assignments)")}
        if "kind" in _asgn_cols:
            _rows = c.execute(
                "SELECT id, name FROM assignments WHERE kind IS NULL").fetchall()
            for _r in _rows:
                _s = (_r["name"] or "").lower()
                _k = None
                if "(oral" in _s or re.search(r"\boral\b", _s):
                    _k = "oral"
                elif "(written" in _s or re.search(r"\bwritten\b", _s):
                    _k = "written"
                if _k:
                    c.execute("UPDATE assignments SET kind=? WHERE id=? AND kind IS NULL",
                              (_k, _r["id"]))
        rub_cols = {r[1] for r in c.execute("PRAGMA table_info(rubrics)")}
        if "meta_json" not in rub_cols:
            c.execute("ALTER TABLE rubrics ADD COLUMN meta_json TEXT")
        # 2026-10-06: async job queue — long processing (Whisper transcription,
        # PDF extraction, LLM analysis, run-ai) runs in worker tasks off the
        # request thread; jobs are persisted so the queue survives a restart.
        c.executescript(
            """
            CREATE TABLE IF NOT EXISTS jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                kind TEXT NOT NULL,                    -- analyze | evaluate | run_ai
                status TEXT NOT NULL DEFAULT 'queued',-- queued|running|done|error|cancelled
                payload_json TEXT NOT NULL,
                submission_id INTEGER,
                analysis_id INTEGER,
                cancel_flag INTEGER NOT NULL DEFAULT 0,
                phase TEXT,
                created_at TEXT NOT NULL,
                started_at TEXT,
                finished_at TEXT,
                elapsed_s REAL,
                error TEXT,
                retry_count INTEGER NOT NULL DEFAULT 0  -- c3 (2026-12-07): attempts used
            );
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )
        job_cols = {r[1] for r in c.execute("PRAGMA table_info(jobs)")}
        if "phase" not in job_cols:
            c.execute("ALTER TABLE jobs ADD COLUMN phase TEXT")
        # 2026-10-13: terminal payload of a job (the stats-ai "class insight"
        # JSON result) — persisted so the result survives the 15-min stream GC.
        if "result_json" not in job_cols:
            c.execute("ALTER TABLE jobs ADD COLUMN result_json TEXT")
        # c3 (2026-12-07): attempts used before the job reached a terminal
        # state.  Bumped in run_job when a transient LLM failure triggers a
        # retry, so the Jobs UI can show "retry 2/2" without a second look.
        job_cols2 = {r[1] for r in c.execute("PRAGMA table_info(jobs)")}
        if "retry_count" not in job_cols2:
            c.execute("ALTER TABLE jobs ADD COLUMN retry_count INTEGER "
                      "NOT NULL DEFAULT 0")
        # 2026-10-08: teacher annotations — passages the teacher highlights on
        # the student's copy (written: text span over the OCR lines; oral: time
        # span over the transcript), each carrying an emoji sticker, an
        # estimated level, and an optional note. One row = one annotation; the
        # spans are stored in span_json.
        c.executescript(
            """
            CREATE TABLE IF NOT EXISTS annotations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                submission_id INTEGER NOT NULL REFERENCES submissions(id) ON DELETE CASCADE,
                analysis_id INTEGER,
                kind TEXT NOT NULL CHECK (kind IN ('written','oral')),
                page_idx INTEGER,
                span_json TEXT NOT NULL,
                quote TEXT,
                sticker TEXT,
                level TEXT,
                note TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT
            );
            CREATE TABLE IF NOT EXISTS passage_links (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                analysis_id INTEGER NOT NULL REFERENCES analyses(id) ON DELETE CASCADE,
                annotation_id INTEGER NOT NULL REFERENCES annotations(id) ON DELETE CASCADE,
                criterion TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            """
        )
        c.commit()



# --- entity modules: re-exports (the split is transparent to callers) ---
# E402 suppressed for this file only (ruff.toml): these imports MUST run
# after the connector definitions above, because the submodules pull
# _LOCK/_conn/now_iso/_owner/_scoped from this package namespace.

from . import dialect as _dialect  # noqa: E402  (PG trigger twin, lot 1)
from . import schema as _schema    # noqa: E402  (MetaData DDL, D3)

from .rubrics import (
    delete_rubric, get_rubric, list_rubrics, rubric_matches_mode,
    upsert_rubric,
)
from .students import (
    count_students_classroom_prefix, create_student,
    delete_students_classroom_prefix, delete_student, get_student,
    list_students, students_as_rows, update_student, upsert_student_csv,
)
from .assignments import (
    ASSIGNMENT_LIST_COLS, assignments_referencing_file,
    create_assignment, delete_assignment, get_assignment, list_assignments,
    update_assignment,
)
from .submissions import (
    _media_map_bump, apply_student_match, create_submission,
    delete_submission, get_submission,
    list_submissions, media_owner_map, set_submission_ocr,
    update_submission,
)
from .analyses import (
    _CLEAR, create_analysis, enrich_analysis, get_analysis,
    latest_analysis_for_submission, update_analysis,
)
from .annotations import (
    annotations_for_prompt, create_annotation, delete_annotation,
    get_annotation, link_passage, list_annotations, passage_links,
    unlink_passage, update_annotation,
)
from .jobs import (
    create_job, get_setting, job_active_for, job_claim_next, job_cleanup,
    job_counts, job_get, job_list, job_queue_positions, job_requeue,
    job_update, set_setting,
)
from .migrations import SCHEMA_VERSION, registry_state
from .verify import verify

__all__ = [
    # connector
    "DB_PATH", "_LOCK", "_local", "_conn", "now_iso", "_OWNED_TABLES",
    "_owner", "_scoped", "_rubric_scoped", "init_db", "_init_schema",
    "_ensure_owner_columns", "_migrate_multiuser",
    # versioned migrations (lot 1)
    "SCHEMA_VERSION", "registry_state", "verify",
    # rubrics
    "upsert_rubric", "get_rubric", "rubric_matches_mode", "list_rubrics",
    "delete_rubric",
    # students
    "create_student", "update_student", "list_students", "get_student",
    "delete_student", "count_students_classroom_prefix",
    "delete_students_classroom_prefix", "students_as_rows",
    "upsert_student_csv",
    # assignments
    "ASSIGNMENT_LIST_COLS", "create_assignment", "get_assignment",
    "list_assignments", "update_assignment", "delete_assignment",
    "assignments_referencing_file",
    # submissions (+ media ownership)
    "_media_map_bump", "apply_student_match", "create_submission",
    "get_submission",
    "list_submissions", "delete_submission", "set_submission_ocr",
    "update_submission", "media_owner_map",
    # analyses
    "_CLEAR", "create_analysis", "update_analysis", "get_analysis",
    "enrich_analysis", "latest_analysis_for_submission",
    # annotations
    "create_annotation", "get_annotation", "list_annotations",
    "update_annotation", "delete_annotation", "link_passage",
    "unlink_passage", "passage_links", "annotations_for_prompt",
    # jobs (+ settings)
    "get_setting", "set_setting", "create_job", "job_claim_next",
    "job_update", "job_get", "job_queue_positions", "job_list", "job_counts",
    "job_active_for", "job_cleanup", "job_requeue",
]
