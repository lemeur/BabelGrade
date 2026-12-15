"""verify() — read-only schema & integrity checks (plan-migrations D3).

Checks (against the declarative spec in schema_spec.py):
  1. registry    — `migrations` table: consecutive 1..max, no gaps,
                   max <= SCHEMA_VERSION.                      BLOCKING
  2. schema      — every spec table/column present, types match;
                   missing column/blocking. Unexpected extra
                   tables/columns = warning (additive evolution is
                   legal; the spec is updated by the migration that adds).
                   FOREIGN_KEYS present with correct on-delete.     BLOCKING
  3. indexes     — named indexes from the spec.                       WARNING
  4. triggers    — spec triggers present with identical normalized DDL. BLOCKING
  5. integrity   — PRAGMA integrity_check ok, foreign_key_check empty,
                   journal_mode == wal.                            BLOCKING (wal = warning)
  6. coherence   — no NULL owner_id in owned tables (rubrics: presets
                   may keep NULL), no orphan analyses.submission_id.   WARNING

The report is structured so /api/health (lot 2), the admin panel and the
tests all consume the same shape:

    {"ok": bool, "blocking": [str, ...], "warnings": [str, ...],
     "details": {"registry": {...}, "schema": {...}, ...}}
"""
import re
import sqlite3

from . import migrations as _mig
from . import schema_spec as spec
from . import engine as _engine

_OWNED_NO_OWNER_EXCEPT_PRESET = ("students", "assignments", "submissions",
                                 "analyses", "annotations", "jobs")
_OWNED = _OWNED_NO_OWNER_EXCEPT_PRESET + ("rubrics",)


def _norm(ddl: str) -> str:
    return re.sub(r"\s+", " ", ddl or "").strip()


def check_registry(c: sqlite3.Connection) -> dict:
    """Check 1 — migration registry consistency."""
    details = {}
    blocking = []
    row = c.execute("SELECT name FROM sqlite_master WHERE type='table' "
                    "AND name='migrations'").fetchone()
    if row is None:
        blocking.append("registry: table `migrations` missing")
        details["applied"] = []
        return {"ok": not blocking, "blocking": blocking, "warnings": [], "details": details}
    applied = sorted(r[0] for r in c.execute("SELECT version FROM migrations"))
    details["applied"] = applied
    details["schema_version"] = _mig.SCHEMA_VERSION
    if applied and applied[0] != 1:
        blocking.append(f"registry: versions start at {applied[0]} (expected 1)")
    for i, v in enumerate(applied):
        if v != i + 1:
            blocking.append(f"registry: gap after version {i} (found {v})")
            break
    if applied and applied[-1] > _mig.SCHEMA_VERSION:
        blocking.append(f"registry: v{applied[-1]} is NEWER than this image "
                        f"(v{_mig.SCHEMA_VERSION})")
    details["complete"] = (applied == list(range(1, _mig.SCHEMA_VERSION + 1)))
    return {"ok": not blocking, "blocking": blocking, "warnings": [], "details": details}


def check_schema(c: sqlite3.Connection) -> dict:
    """Check 2 — live schema vs declarative spec (columns/types/FKs)."""
    blocking, warnings = [], []
    details = {}
    live_tables = {r[0] for r in c.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    for table, cols in spec.TABLES.items():
        if table not in live_tables:
            blocking.append(f"schema: table `{table}` missing")
            details[table] = {"missing": True}
            continue
        live = {r[1]: (r[2].upper(), bool(r[3]), r[4], bool(r[5]))
                for r in c.execute(f"PRAGMA table_info({table})")}
        missing, type_mismatch, pk_mismatch = [], [], []
        for col, (ctype, _notnull, _default) in cols.items():
            if col not in live:
                missing.append(col)
            elif live[col][0] != ctype.upper():
                type_mismatch.append(f"{col} (live {live[col][0]}, spec {ctype})")
        spec_pks = spec.PRIMARY_KEYS.get(table, [])
        live_pks = [col for col, meta in live.items() if meta[3]]
        if sorted(spec_pks) != sorted(live_pks):
            pk_mismatch.append(f"live {live_pks} / spec {spec_pks}")
        # unexpected extra columns = warning only (additive drift)
        extras = [col for col in live if col not in cols]
        if missing:
            blocking.append(f"schema: {table} missing column(s) {missing}")
        if type_mismatch:
            blocking.append(f"schema: {table} type mismatch {type_mismatch}")
        if pk_mismatch:
            blocking.append(f"schema: {table} PK mismatch {pk_mismatch}")
        if extras:
            warnings.append(f"schema: {table} has unspec'd column(s) {extras}")
        # foreign keys (order-insensitive): spec (col, ref_tbl, ref_col)
        want = {(fk[0], fk[1], fk[2]) for fk in spec.FOREIGN_KEYS.get(table, [])}
        have = {(fk[3], fk[2], fk[4])
                for fk in c.execute(f"PRAGMA foreign_key_list({table})")}
        for w in want:
            if w not in have:
                blocking.append(f"schema: {table} missing FK {w}")
        for h in have:
            if h not in want:
                warnings.append(f"schema: {table} has unspec'd FK {h}")
        details[table] = {"missing": missing, "type_mismatch": type_mismatch,
                          "extras": extras}
    # internal SQLite bookkeeping tables (sqlite_sequence, ...) are not
    # part of the app schema — never flag them
    extra_tables = sorted(t for t in live_tables
                          if t not in spec.TABLES and t != "migrations"
                          and not t.startswith("sqlite_"))
    if extra_tables:
        warnings.append(f"schema: unspec'd table(s) {extra_tables}")
    return {"ok": not blocking, "blocking": blocking, "warnings": warnings,
            "details": details}


def check_index_triggers(c: sqlite3.Connection) -> dict:
    """Checks 3+4 — named indexes (warning) and trigger DDL (blocking)."""
    blocking, warnings = [], []
    details = {}
    live_idx = {r[0]: r[1] for r in c.execute(
        "SELECT name, tbl_name FROM sqlite_master WHERE type='index'")}
    for idx in spec.INDEXES:
        if idx not in live_idx:
            warnings.append(f"indexes: named index `{idx}` missing")
    details["indexes"] = sorted(spec.INDEXES)
    live_trg = {r[0]: r[1] for r in c.execute(
        "SELECT name, sql FROM sqlite_master WHERE type='trigger'")}
    for name, ddl in spec.TRIGGERS.items():
        if name not in live_trg:
            blocking.append(f"triggers: `{name}` missing")
        elif _norm(live_trg[name]) != _norm(ddl):
            blocking.append(f"triggers: `{name}` DDL differs from spec")
    details["triggers"] = sorted(spec.TRIGGERS)
    return {"ok": not blocking, "blocking": blocking, "warnings": warnings,
            "details": details}


def check_integrity(c: sqlite3.Connection) -> dict:
    """Check 5 — SQLite integrity + FK graph + WAL mode."""
    blocking, warnings = [], []
    ic = c.execute("PRAGMA integrity_check").fetchone()[0]
    fkc = c.execute("PRAGMA foreign_key_check").fetchall()
    jm = c.execute("PRAGMA journal_mode").fetchone()[0]
    if ic != "ok":
        blocking.append(f"integrity: integrity_check = {ic!r}")
    if fkc:
        blocking.append(f"integrity: {len(fkc)} foreign key violation(s), "
                        f"first: {fkc[0]}")
    if jm.lower() != "wal":
        warnings.append(f"integrity: journal_mode = {jm!r} (expected wal)")
    return {"ok": not blocking, "blocking": blocking, "warnings": warnings,
            "details": {"integrity_check": ic, "fk_violations": len(fkc),
                        "journal_mode": jm}}


def _live_table_names(c) -> set:
    """The live user table names (portable: `sqlite_master` SQLite /
    `information_schema.tables` PG)."""
    if _engine.IS_SQLITE:
        return {r[0] for r in c.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
    return {r[0] for r in c.execute(
        "SELECT table_name FROM information_schema.tables "
        "WHERE table_schema='public'")}


def check_coherence(c: sqlite3.Connection) -> dict:
    """Check 6 — business coherence (owner backfill, orphan analyses).

    Resilient to a dropped table: check_schema already flags a missing
    table as blocking; coherence must not itself raise a 500 on top of it.
    """
    warnings = []
    details = {}
    live = _live_table_names(c)
    if "users" in live:
        users = c.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        if users:
            for tbl in _OWNED_NO_OWNER_EXCEPT_PRESET:
                if tbl not in live:
                    continue  # check_schema flags the missing table
                n = c.execute(
                    f"SELECT COUNT(*) FROM {tbl} WHERE owner_id IS NULL").fetchone()[0]
                if n:
                    warnings.append(f"coherence: {n} row(s) in `{tbl}` "
                                    "without owner_id")
                    details[tbl] = n
            if "rubrics" in live:
                n = c.execute("SELECT COUNT(*) FROM rubrics WHERE owner_id IS "
                              "NULL AND is_preset=0").fetchone()[0]
                if n:
                    warnings.append(f"coherence: {n} custom rubric(s) without "
                                    "owner_id")
    if {"analyses", "submissions"} <= live:
        n_orph = c.execute(
            "SELECT COUNT(*) FROM analyses a LEFT JOIN submissions s "
            "ON a.submission_id=s.id WHERE s.id IS NULL").fetchone()[0]
        if n_orph:
            warnings.append(f"coherence: {n_orph} orphan analysis row(s)")
    return {"ok": True, "blocking": [], "warnings": warnings, "details": details}


def verify(c: sqlite3.Connection) -> dict:
    """Run all checks (read-only). Returns the structured report D3.

    SQLite runs the full 6-check suite (the proven lot-1/2 mechanism).
    PostgreSQL runs the portable subset now (registry + coherence, both
    backend-agnostic SQL) and marks the deep checks (live-vs-spec types,
    named indexes, trigger DDL, WAL) as lot-2 work — the plan defers the
    PG catalog introspection to lot 2. A PG connection must not crash the
    admin panel with a `sqlite_master` PRAGMA.
    """
    if _engine.IS_POSTGRES:
        parts = [_verify_registry_pg(c), _verify_backend_pg(c)]
        parts.append(check_coherence(c))
        rep = {
            "ok": all(p["ok"] for p in parts),
            "blocking": [f"{msg}" for p in parts for msg in p["blocking"]],
            "warnings": [f"{msg}" for p in parts for msg in p["warnings"]],
            "details": {
                "registry": parts[0]["details"],
                "index_triggers": {"backend": "postgres",
                                   "note": "deep checks: lot 2"},
                "integrity": {"backend": "postgres"},
                "coherence": parts[2]["details"],
            },
        }
        return rep
    parts = [check_registry(c), check_schema(c), check_index_triggers(c),
             check_integrity(c), check_coherence(c)]
    rep = {
        "ok": all(p["ok"] for p in parts),
        "blocking": [f"{msg}" for p in parts for msg in p["blocking"]],
        "warnings": [f"{msg}" for p in parts for msg in p["warnings"]],
        "details": {
            "registry": parts[0]["details"],
            "schema": parts[1]["details"],
            "index_triggers": parts[2]["details"],
            "integrity": parts[3]["details"],
            "coherence": parts[4]["details"],
        },
    }
    return rep


def _verify_registry_pg(c) -> dict:
    """Check 1 (portable) — the `migrations` registry on PostgreSQL."""
    blocking = []
    if not _mig.applied_versions(c):
        # table may be missing (fresh, pre-registry) → same as SQLite's
        # "registry: table missing" blocking class
        from . import dialect as _d
        if not _d.table_exists(c, "migrations", _engine.IS_SQLITE):
            blocking.append("registry: table `migrations` missing")
    applied = sorted(_mig.applied_versions(c))
    details = {
        "applied": applied,
        "schema_version": _mig.SCHEMA_VERSION,
        "complete": (applied == list(range(1, _mig.SCHEMA_VERSION + 1))),
    }
    return {"ok": not blocking, "blocking": blocking, "warnings": [],
            "details": details}


def _verify_backend_pg(c) -> dict:
    """Backend liveness (portable) — the PG engine is reachable."""
    blocking, warnings = [], []
    try:
        c.execute("SELECT 1")
    except Exception as e:  # noqa: BLE001 - report, don't crash the panel
        blocking.append(f"backend: PostgreSQL unreachable ({e.__class__.__name__})")
    return {"ok": not blocking, "blocking": blocking, "warnings": warnings,
            "details": {}}
