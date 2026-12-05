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
the SAME SQLite transaction (explicit BEGIN IMMEDIATE / COMMIT) — a DB
can never end up with a schema change but no registry row, or the
inverse. A failing migration rolls both back and raises: init_db fails,
the app refuses to serve on a half-migrated DB (fail-safe, lot 2 adds
the user-facing layer around this).
"""
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone

# Migration apply: schema work on a connection (registry row is written
# by the runner, in the same transaction).
Apply = Callable[[sqlite3.Connection], None]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    apply: Apply


def _apply_v1(conn: sqlite3.Connection) -> None:
    """Baseline: the current schema state (post all legacy one-shots).
    Nothing to do — stamping the registry IS the migration."""
    return None


MIGRATIONS: tuple[Migration, ...] = (
    Migration(1, "baseline-2026-12-05", _apply_v1),
    # M002+ : chaque future migration = une entrée ici (apply idempotent
    # et convergent, même transaction que la ligne de registre).
)

SCHEMA_VERSION = max(m.version for m in MIGRATIONS)

_REGISTRY_DDL = """
CREATE TABLE IF NOT EXISTS migrations (
    version INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    applied_at TEXT NOT NULL
)
"""


def ensure_registry(c: sqlite3.Connection) -> None:
    """M000 — the registry itself (idempotent)."""
    c.executescript(_REGISTRY_DDL)
    c.commit()


def applied_versions(c: sqlite3.Connection) -> set[int]:
    row = c.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='migrations'"
    ).fetchone()
    if row is None:
        return set()
    return {r[0] for r in c.execute("SELECT version FROM migrations")}


def registry_state(c: sqlite3.Connection) -> dict:
    """Compact registry summary (for /api/health + admin panel)."""
    have = sorted(applied_versions(c))
    return {
        "schema_version": SCHEMA_VERSION,
        "applied": have,
        "complete": bool(have) and have[0] == 1 and have[-1] == SCHEMA_VERSION
        and len(have) == SCHEMA_VERSION,
    }


def apply_migrations(c: sqlite3.Connection) -> list[int]:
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
        # schema work + registry row in ONE transaction. (Any open
        # transaction from the boot path is flushed first; the runner
        # never starts one itself — the boot DDL above commits its own.)
        if c.in_transaction:
            c.execute("COMMIT")
        c.execute("BEGIN IMMEDIATE")
        try:
            m.apply(c)
            c.execute("INSERT INTO migrations (version, name, applied_at) "
                      "VALUES (?,?,?)", (m.version, m.name, _now()))
            c.execute("COMMIT")
        except BaseException:
            try:
                c.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        applied_now.append(m.version)
    return applied_now
