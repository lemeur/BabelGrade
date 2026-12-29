"""Versioned schema migrations — registry + forward-only runner.

BabelGrade keeps raw SQL (no ORM); what it was missing is *traceability*:
a registry of which schema version a given DB actually reached, and a
verifiable convergence story for pre-existing databases.

Flow (called from init_db in app/db/__init__.py):
  M000  registry table created (CREATE TABLE IF NOT EXISTS migrations)
        Legacy one-shots (tasks->assignments rename, submissions FK
        rebuild, raw_markdown relax, owner backfill) run exactly as
        before — they are *detection predicates*, no-ops on current DBs.
  M001+ forward migrations. Version 1 = the baseline (the whole current
        schema state); its apply is a stamp, mirroring `alembic stamp`.

Guarantee: each migration's schema work and its registry row commit in
the SAME transaction — a DB can never end up with a schema change but no
registry row, or the inverse. A failing migration rolls both back and
raises: init_db fails, the app refuses to serve on a half-migrated DB
(fail-safe, lot 2 adds the user-facing layer around this).

Backends (plan-db-portability): the runner is portable — on SQLite it
uses `BEGIN IMMEDIATE` (exclusive write lock, the proven mechanism); on
PostgreSQL the equivalent is a plain `BEGIN` (the pool + the DB's
transaction lock serialise writers). The pre-migration safety snapshot
is file-based (`VACUUM INTO`) on SQLite; the PostgreSQL logical-dump
snapshot arrives with lot 2 — until then the runner flags
`LAST_SNAPSHOT` instead of silently pretending.
"""
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from . import dialect as _d
from . import engine as _eng

# Migration apply: schema work on a connection (registry row is written
# by the runner, in the same transaction).
Apply = Callable[["sqlite3.Connection | _eng.PGConn"], None]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    apply: Apply
    destructive: bool = False
    """D2: a destructive migration (table rebuild, data rewrite) REQUIRES a
    snapshot to proceed (hard fail-safe); an additive one (ADD COLUMN,
    CREATE TABLE/INDEX) may proceed without it, flagged via LAST_SNAPSHOT.
    The baseline v1 is a pure stamp → additive."""


def _apply_v1(conn: sqlite3.Connection) -> None:
    """Baseline: the current schema state (post all legacy one-shots).
    Nothing to do — stamping the registry IS the migration."""
    return None


def _apply_v2(conn: "sqlite3.Connection | _eng.PGConn") -> None:
    """Batch-eval (2026-12-05): two additive columns on `submissions`.

    - `classroom`: the class a submission is FILED under, kept even when
      `student_id` is NULL (a batch submission has no student yet). This is
      the "bien ranger" key that lets the class filter work without a
      student link. Denormalised by design: it is the class at batch time,
      not the student's current class.
    - `student_match_json`: the student-matching audit (AI suggestion +
      confidence + alternatives + evidence + matched_by). Pure audit; the
      authoritative student link is still `student_id` (set by the teacher's
      confirmation or by the high-confidence heuristic).

    Both are plain ADD COLUMN (additive, idempotent) — safe without a
    snapshot. A fresh DB already has them from the CREATE TABLE DDL, so this
    apply is a no-op there and only stamps the registry row."""
    cols = _d.table_columns(conn, "submissions", _eng.IS_SQLITE)
    if "classroom" not in cols:
        conn.execute("ALTER TABLE submissions ADD COLUMN classroom TEXT")
    if "student_match_json" not in cols:
        conn.execute("ALTER TABLE submissions ADD COLUMN student_match_json TEXT")


def _apply_v3(conn: "sqlite3.Connection | _eng.PGConn") -> None:
    """Accounts (2026-12-12): a `role` column on `users`.

    - `role` ∈ 'user' | 'admin', default 'user'. The FIRST account ever
      created is the admin (created via the first-boot gate / bootstrap,
      where `auth.create_user` detects count==0 and sets 'admin'); on a
      PRE-EXISTING DB (account already existed before this column) the
      backfill below promotes the min-id user to 'admin' so the operator
      keeps the account-management surface.
    - Additive (ADD COLUMN + a single idempotent backfill UPDATE) — safe
      without a hard snapshot; a fresh DB already has the column from the
      CREATE TABLE DDL, so this apply is a no-op there beyond stamping."""
    cols = _d.table_columns(conn, "users", _eng.IS_SQLITE)
    if "role" not in cols:
        conn.execute(
            "ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'user'")
    # backfill: the first (min-id) account is the admin. Idempotent — a fixed
    # value on a single row. Fresh DBs reach here with no users yet (the
    # first account is created through the gate after boot, and
    # auth.create_user() itself marks it admin when it is account #1).
    conn.execute(
        "UPDATE users SET role='admin' WHERE id=(SELECT MIN(id) FROM users)")


def _apply_v4(conn: "sqlite3.Connection | _eng.PGConn") -> None:
    """Data export/import (2026-12-12): a per-owner import registry.

    Records every successful import (by the export's ``export_id``) so a user
    cannot re-import the same backup twice and create duplicate rows. Scoped
    by owner: the same ``export_id`` is importable once per account. Additive
    (CREATE TABLE IF NOT EXISTS) — safe without a hard snapshot."""
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS data_imports (
            owner_id INTEGER NOT NULL,
            export_id TEXT NOT NULL,
            imported_at TEXT NOT NULL,
            counts_json TEXT NOT NULL,
            PRIMARY KEY (owner_id, export_id)
        );
        """
    )


def _apply_v5(conn: "sqlite3.Connection | _eng.PGConn") -> None:
    """Note-suggest grid on assignments (2026-12-21, feat-note-suggest).

    Two additive columns on `assignments`:
    - `note_track`: LVA | LVB (the official LVA/LVB attestation track of the
      subject) — seeds the class/track selectors of the report's "Note sur 20"
      panel so the /20 note suggestion (B.O. conversion table) is inherited
      from the subject instead of re-picked per submission.
    - `note_classe`: premiere | terminale (same role on the class axis).

    Both optional: a subject without them leaves the panel on its current
    per-submission selection. Additive (ADD COLUMN) — safe without a hard
    snapshot; a fresh DB already has them from the CREATE TABLE DDL, so this
    apply is a no-op there and only stamps the registry row."""
    cols = _d.table_columns(conn, "assignments", _eng.IS_SQLITE)
    if "note_track" not in cols:
        conn.execute("ALTER TABLE assignments ADD COLUMN note_track TEXT")
    if "note_classe" not in cols:
        conn.execute("ALTER TABLE assignments ADD COLUMN note_classe TEXT")


def _apply_v6(conn: "sqlite3.Connection | _eng.PGConn") -> None:
    """Assignment source-document text cache (2026-12-21, doc-extract-cache).

    A subject whose source document is photos (or a scanned PDF / instruction
    photos) used to ship the RAW PHOTOS to the LLM on EVERY evaluation — one
    full vision re-read of the same material per student. Two additive
    columns on `assignments` break that loop:

    - `doc_extract_json`: ONE LLM pass (the `doc_extract` job) transcribes the
      source document into text once; every evaluation then reads this cache
      instead of the photos. Shape (form 1, legacy):
      {"text": str, "instruction": str, "sources": ["instruction_photos",
      "document_photos", "document_pdf_pages"], "photo_names": {slot:
      [names…]}, "material_fp": str, "warnings": [str], "extracted_at": iso,
      "model": str}
      (NULL when the subject has no document photos/scanned PDF to extract.)
    - `doc_view_mode`: "text" (default — use the cached text at evaluation) |
      "photos" (force the raw photos, pre-feature behaviour — the quality
      escape hatch). NULL/"text" = text cache.

    Both additive (ADD COLUMN) — safe without a hard snapshot; a fresh DB
    already has them from the CREATE TABLE DDL, so this apply is a no-op
    there and only stamps the registry row.

    (Phase 2, 2026-12-22) the cache may also carry a "form": 2 shape with
    per-piece text keyed by piece id (see _apply_v7 / pieces_json); readers
    tolerate both forms. `doc_view_mode` becomes obsolete once the per-piece
    "re-read original" toggle takes over, but the column is kept (read-only).
    """
    cols = _d.table_columns(conn, "assignments", _eng.IS_SQLITE)
    if "doc_extract_json" not in cols:
        conn.execute("ALTER TABLE assignments ADD COLUMN doc_extract_json TEXT")
    if "doc_view_mode" not in cols:
        conn.execute("ALTER TABLE assignments ADD COLUMN doc_view_mode TEXT")


def _apply_v7(conn: "sqlite3.Connection | _eng.PGConn") -> None:
    """Assignment multi-role pieces (2026-12-22, feat-assignment-pieces).

    A subject is now composed of an ORDERED list of "pieces" (photo, pdf,
    text, audio). Each piece declares the ROLES it plays in the evaluation
    prompt — a subset of {document, instruction, eval_notes} — and an optional
    "re-read the original at every evaluation" flag (photos/pdfs only: the
    raw image goes back into the prompt instead of the cached text, for
    landscape/art photos where a transcription is not enough).

    - `pieces_json`: the ordered piece list, one JSON column on
      `assignments`. Shape:
      [{"id": "p1", "kind": "photo", "roles": ["document"],
        "re_read": false, "name": "mc1.jpg", "text": "",
        "auto_classified": false}, ...]
      NULL until the teacher first saves an edited subject — then the pieces
      are DERIVED from the legacy columns at read time (no destructive
      rewrite; see app/pieces.get_pieces). Additive (ADD COLUMN) — safe
      without a hard snapshot; a fresh DB already has the column from the
      CREATE TABLE DDL, so this apply is a no-op there and only stamps the
      registry row."""
    cols = _d.table_columns(conn, "assignments", _eng.IS_SQLITE)
    if "pieces_json" not in cols:
        conn.execute("ALTER TABLE assignments ADD COLUMN pieces_json TEXT")


def _apply_v8(conn: "sqlite3.Connection | _eng.PGConn") -> None:
    """Assignment lots (2026-12-23, feat-assignment-lots).

    The Phase-2 piece model (one piece = one file, roles per piece) is the
    prompt-routing unit, but the teacher's mental model is LOTS: "I drop a
    batch of sheets, I tag the batch" (document / instruction / repères),
    one drop-zone with an "add lot" button and a list of the lots with their
    tags; a lot may also carry typed text; the photos within a lot are
    ordered.

    - `lots_json`: the ordered lot list, one JSON column on `assignments`.
      Shape:
      [{"id": "l1", "roles": ["document"], "re_read": false,
        "auto_classified": false, "text": "",
        "files": [{"ref": "dph0", "kind": "photo", "name": "pg-…jpg"}]}, …]
      where each file's `ref` is the deterministic legacy-column id the
      piece model uses (dph0 / iph0 / dpdf / …) and `name` is the real
      server-stored filename. NULL until the teacher first saves via the
      lots UI — then the lots are DERIVED from the pieces / legacy columns
      at read time (no destructive rewrite; see app/lots.lots_from_assignment).
      Additive (ADD COLUMN) — safe without a hard snapshot; a fresh DB
      already has the column from the CREATE TABLE DDL, so this apply is a
      no-op there and only stamps the registry row.
    """
    cols = _d.table_columns(conn, "assignments", _eng.IS_SQLITE)
    if "lots_json" not in cols:
        conn.execute("ALTER TABLE assignments ADD COLUMN lots_json TEXT")


def _apply_v9(conn: "sqlite3.Connection | _eng.PGConn") -> None:
    """Evaluation report language (2026-12-29, feat-eval-language).

    The teacher can now choose the LANGUAGE OF THE EVALUATION REPORT
    (independent of the interface language) and, a posteriori, translate an
    already-done evaluation into another language. Two additive columns:

    - `analyses.report_lang`: the language the report's PROSE fields
      (executive summary, justifications, notes, feedback) were written in —
      set by the analyze/evaluate/translate jobs from the language actually
      used. The verbatim quotes from the student's work never change language
      (they are evidence, not prose); the column only records which language
      the surrounding prose is in. Drives the UI affordances (the "Translate
      report" target-language picker defaults to the interface language, and
      the report can show a "translated to X" marker).
    - `submissions.report_lang`: mirrors the analysis's language on the
      submission so the HISTORY LIST (whose SELECT deliberately omits the
      analysis matrix blob) can carry it without loading the analysis row's
      JSON. Written by the same jobs (a single source of truth per
      submission's latest analysis).

    Both plain ADD COLUMN (additive, idempotent) — safe without a hard
    snapshot; a fresh DB already has them from the CREATE TABLE DDL, so this
    apply is a no-op there beyond stamping the registry row."""
    cols_a = _d.table_columns(conn, "analyses", _eng.IS_SQLITE)
    if "report_lang" not in cols_a:
        conn.execute("ALTER TABLE analyses ADD COLUMN report_lang TEXT")
    cols_s = _d.table_columns(conn, "submissions", _eng.IS_SQLITE)
    if "report_lang" not in cols_s:
        conn.execute("ALTER TABLE submissions ADD COLUMN report_lang TEXT")


def _apply_v10(conn: "sqlite3.Connection | _eng.PGConn") -> None:
    """Student feedback report (2026-12-30, feat/feedback-report-pdf).

    The teacher can now edit a DIFFUSE-TO-STUDENT feedback report
    (executive summary + feedback text + strong points + areas for
    improvement, pre-filled from the AI's draft) and export it to PDF.
    The per-criterion grid inside the report is NOT editable — it is
    re-derived from the (teacher-validated) attestation at read time.

    - `analyses.feedback_report_json`: the teacher's SAVED editable text
      ({executive_summary, feedback, strong_points[], areas[], lang,
      updated_at}). NULL until the first save; reads fall back to the
      AI pre-fill (the grid is always re-derived live, never stored).
    Plain ADD COLUMN (additive, idempotent) — safe without a hard
    snapshot; a fresh DB already has the column from the CREATE TABLE
    DDL, so this apply is a no-op there beyond stamping the registry
    row.
    """
    cols = _d.table_columns(conn, "analyses", _eng.IS_SQLITE)
    if "feedback_report_json" not in cols:
        conn.execute("ALTER TABLE analyses ADD COLUMN feedback_report_json TEXT")


MIGRATIONS: tuple[Migration, ...] = (
    Migration(1, "baseline-2026-12-05", _apply_v1),
    Migration(2, "batch-eval-submissions-classroom-and-match", _apply_v2),
    Migration(3, "users-role-admin", _apply_v3),
    Migration(4, "data-imports-registry", _apply_v4),
    Migration(5, "assignments-note-suggest-grid", _apply_v5),
    Migration(6, "assignments-doc-extract-cache", _apply_v6),
    Migration(7, "assignments-pieces-json", _apply_v7),
    Migration(8, "assignments-lots-json", _apply_v8),
    Migration(9, "analyses-report-lang", _apply_v9),
    Migration(10, "analyses-feedback-report", _apply_v10),
    # M003+ : chaque future migration = une entrée ici (apply idempotent
    # et convergent, même transaction que la ligne de registre).
    # Marquer `destructive=True` tout rebuild/rewrite de données.
)

SCHEMA_VERSION = max(m.version for m in MIGRATIONS)

_REGISTRY_DDL = """
CREATE TABLE IF NOT EXISTS migrations (
    version INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    applied_at TEXT NOT NULL
)
"""


def ensure_registry(c: "sqlite3.Connection | _eng.PGConn") -> None:
    """M000 — the registry itself (idempotent, portable: plain `CREATE TABLE
    IF NOT EXISTS` runs on both backends through the engine)."""
    c.execute(_REGISTRY_DDL)
    c.commit()


def applied_versions(c: "sqlite3.Connection | _eng.PGConn") -> set[int]:
    if not _d.table_exists(c, "migrations", _eng.IS_SQLITE):
        return set()
    return {r[0] for r in c.execute("SELECT version FROM migrations")}


def registry_state(c: "sqlite3.Connection | _eng.PGConn") -> dict:
    """Compact registry summary (for /api/health + admin panel)."""
    have = sorted(applied_versions(c))
    return {
        "schema_version": SCHEMA_VERSION,
        "applied": have,
        "complete": bool(have) and have[0] == 1 and have[-1] == SCHEMA_VERSION
        and len(have) == SCHEMA_VERSION,
    }


def _db_path_from(c: "sqlite3.Connection") -> Path:
    """The live database FILE of a SQLite connection (PRAGMA database_list,
    'main'). Deriving it from the connection keeps the runner decoupled
    from the connector's DB_PATH module attribute (tests repoint it)."""
    row = c.execute("PRAGMA database_list").fetchone()
    # row = (seq, name, file)
    return Path(row[2])


def _snapshot_before(c: "sqlite3.Connection | _eng.PGConn",
                     pre_version: int, hard: bool) -> None:
    """Pre-migration safety snapshot (D2/D4), backend-aware.

    SQLite: `VACUUM INTO` on the live file (the proven lot-2 mechanism).
    PostgreSQL: a logical COPY dump to a `.pg/` directory (lot 2) — no
    binary dependency, restore re-imports it in place.
    """
    from . import snapshots as _snap
    if _eng.IS_SQLITE:
        assert isinstance(c, sqlite3.Connection)
        try:
            _snap.snapshot_before(_db_path_from(c), pre_version, hard=hard)
        except sqlite3.Error:
            # VACUUM INTO needs the DB file; if it transiently fails on a
            # soft migration we proceed flagged, on a hard one we surface it.
            _snap.LAST_SNAPSHOT.update(
                {"status": "insufficient_space",
                 "skipped_reason": "snapshot read failed"})
            if hard:
                raise
        return
    # PostgreSQL: logical-dump snapshot (lot 2).
    _snap.snapshot_before_pg(pre_version, hard=hard)


def apply_migrations(c: "sqlite3.Connection | _eng.PGConn") -> list[int]:
    """Run all pending migrations (version > applied), each atomic with
    its registry row. Returns the list of versions applied this call
    (empty = boot no-op — no snapshot to take in lot 2)."""
    done = applied_versions(c)
    if done and max(done) > SCHEMA_VERSION:
        # registry ahead of this image: a FUTURE schema on an OLD app
        # (D4.2) — refuse instead of pretending everything is fine.
        raise RuntimeError(
            "BabelGrade: the database schema (v%d) is NEWER than this "
            "application image (v%d) — upgrade the container before "
            "continuing." % (max(done), SCHEMA_VERSION))
    applied_now = []
    for m in MIGRATIONS:
        if m.version in done:
            continue
        # D2/D4: safety snapshot BEFORE each migration actually run.
        # pre_version = last applied version (0 = no registry yet). Soft for
        # additive migrations (may skip on short space, flagged), hard for
        # destructive ones (raises → app refuses to boot, nothing modified).
        pre_version = max(done) if done else 0
        _snapshot_before(c, pre_version, hard=m.destructive)
        # schema work + registry row in ONE transaction. (Any open
        # transaction from the boot path is flushed first; the runner
        # never starts one itself — the boot DDL above commits its own.)
        if c.in_transaction:
            c.execute("COMMIT")
        if _eng.IS_SQLITE:
            c.execute("BEGIN IMMEDIATE")
        else:
            # PostgreSQL: plain BEGIN (the transaction itself is the write
            # lock; no IMMEDIATE equivalent, not needed).
            c.execute("BEGIN")
        try:
            m.apply(c)
            c.execute("INSERT INTO migrations (version, name, applied_at) "
                      "VALUES (?,?,?)", (m.version, m.name, _now()))
            c.execute("COMMIT")
        except BaseException:
            try:
                c.execute("ROLLBACK")
            except Exception:
                pass
            raise
        applied_now.append(m.version)
    return applied_now
