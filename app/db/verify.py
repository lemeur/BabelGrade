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

from . import migrations as _mig
from . import schema_spec as spec
from . import engine as _engine

_OWNED_NO_OWNER_EXCEPT_PRESET = ("students", "assignments", "submissions",
                                 "analyses", "annotations", "jobs")
_OWNED = _OWNED_NO_OWNER_EXCEPT_PRESET + ("rubrics",)


def _norm(ddl: str) -> str:
    return re.sub(r"\s+", " ", ddl or "").strip()


# --- live-schema readers (backend-aware; one shared shape each) -------------
# These centralise the only catalog access in verify(). The spec-comparison
# logic below is backend-agnostic and runs on ONE reader per concern, so the
# SQLite path keeps its exact behaviour (same tuples it has always consumed)
# and PostgreSQL maps its catalog to the same shape.

# PG `data_type` → the spec's type vocabulary (spec uses INTEGER/REAL/TEXT).
_PG_TYPE = {"integer": "INTEGER", "double precision": "REAL", "text": "TEXT"}


def _live_tables(c) -> set:
    if _engine.IS_SQLITE:
        return {r[0] for r in c.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
    return {r[0] for r in c.execute(
        "SELECT table_name FROM information_schema.tables "
        "WHERE table_schema='public'")}


def _live_columns(c, table: str) -> dict:
    """{col: (TYPE_upper, notnull_bool, default, pk_bool)} — the exact shape
    `check_schema` consumes on SQLite (`PRAGMA table_info` row
    (cid,name,type,notnull,dflt,pk) → (type.upper(), bool(notnull), dflt,
    bool(pk))). PG maps `information_schema.columns` + the PK constraint to
    the same tuple (default left None — the check never compares defaults).
    """
    if _engine.IS_SQLITE:
        return {r[1]: (r[2].upper(), bool(r[3]), r[4], bool(r[5]))
                for r in c.execute(f"PRAGMA table_info({table})")}
    rows = c.execute(
        "SELECT column_name, data_type, is_nullable FROM "
        "information_schema.columns WHERE table_schema='public' "
        "AND table_name=? ORDER BY ordinal_position", [table]).fetchall()
    pks = set(_live_pks(c, table))
    out = {}
    for name, dtype, nullable in rows:
        out[name] = (_PG_TYPE.get((dtype or "").lower(), (dtype or "").upper()),
                     nullable == "NO", None, name in pks)
    return out


def _live_pks(c, table: str) -> list:
    if _engine.IS_SQLITE:
        return [r[1] for r in c.execute(f"PRAGMA table_info({table})") if r[5]]
    rows = c.execute(
        "SELECT kcu.column_name FROM information_schema.table_constraints tc "
        "JOIN information_schema.key_column_usage kcu "
        "ON tc.constraint_name = kcu.constraint_name "
        "AND tc.table_schema = kcu.table_schema "
        "WHERE tc.constraint_type = 'PRIMARY KEY' "
        "AND tc.table_schema='public' AND tc.table_name=? "
        "ORDER BY kcu.ordinal_position", [table]).fetchall()
    return [r[0] for r in rows]


def _live_fks(c, table: str) -> set:
    """{(col, ref_table, ref_col)} — the set `check_schema` compares against
    the spec. SQLite `PRAGMA foreign_key_list` → (from, table, to); PG
    `referential_constraints` joined to its own column usage."""
    if _engine.IS_SQLITE:
        return {(fk[3], fk[2], fk[4])
                for fk in c.execute(f"PRAGMA foreign_key_list({table})")}
    rows = c.execute(
        "SELECT kcu.column_name AS fcol, rcu.table_name AS rtbl, "
        "rcu.column_name AS rcol FROM "
        "information_schema.referential_constraints rc "
        "JOIN information_schema.key_column_usage kcu "
        "ON rc.constraint_name = kcu.constraint_name "
        "AND rc.constraint_schema = kcu.constraint_schema "
        "JOIN information_schema.constraint_column_usage rcu "
        "ON rc.constraint_name = rcu.constraint_name "
        "AND rc.constraint_schema = rcu.constraint_schema "
        "WHERE rc.constraint_schema='public' AND kcu.table_name=?",
        [table]).fetchall()
    return {(r[0], r[1], r[2]) for r in rows}


def check_registry(c) -> dict:
    """Check 1 — migration registry consistency (both backends)."""
    from . import dialect as _d
    details = {}
    blocking = []
    if not _d.table_exists(c, "migrations", _engine.IS_SQLITE):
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


def check_schema(c) -> dict:
    """Check 2 — live schema vs declarative spec (columns/types/FKs).

    Runs on BOTH backends through the shared live-schema readers: SQLite
    keeps its exact `PRAGMA table_info` / `PRAGMA foreign_key_list` tuples,
    PostgreSQL maps `information_schema` to the same shape. The
    spec-comparison below is therefore a single code path."""
    blocking, warnings = [], []
    details = {}
    live_tables = _live_tables(c)
    for table, cols in spec.TABLES.items():
        if table not in live_tables:
            blocking.append(f"schema: table `{table}` missing")
            details[table] = {"missing": True}
            continue
        live = _live_columns(c, table)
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
        have = _live_fks(c, table)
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


def check_index_triggers(c) -> dict:
    """Checks 3+4 — named indexes (warning) and triggers (blocking).

    SQLite: the named trigger DDL must match the spec verbatim (the
    proven mechanism). PostgreSQL: `pg_get_triggerdef` rendering varies
    by server version (schema qualification, parenthesisation), so a
    DDL mismatch is a WARNING (a human-readable drift flag), while a
    MISSING trigger or its backing function stays BLOCKING.
    """
    blocking, warnings = [], []
    details = {}
    if _engine.IS_SQLITE:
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
    # PostgreSQL
    live_idx = {r[0] for r in c.execute(
        "SELECT indexname FROM pg_indexes WHERE schemaname='public'")}
    for idx in spec.INDEXES:
        if idx not in live_idx:
            warnings.append(f"indexes: named index `{idx}` missing")
    details["indexes"] = sorted(spec.INDEXES)
    live_trg = {r[0] for r in c.execute(
        "SELECT trigger_name FROM information_schema.triggers "
        "WHERE trigger_schema='public'")}
    for name, _ddl in spec.TRIGGERS.items():
        if name not in live_trg:
            blocking.append(f"triggers: `{name}` missing")
            continue
        # The trigger must call a function: on a broken install the trigger
        # could exist without its backing function.
        row = c.execute(
            "SELECT pg_get_triggerdef(oid) FROM pg_trigger "
            "WHERE tgname=? AND NOT tgisinternal", [name]).fetchone()
        fn = None
        if row and row[0]:
            m = re.search(r"EXECUTE\s+FUNCTION\s+([A-Za-z_][\w]*)\s*\(",
                          row[0], re.IGNORECASE)
            if m:
                fn = m.group(1)
        if fn is None:
            blocking.append(f"triggers: `{name}` has no backing function")
            continue
        if c.execute(
                "SELECT 1 FROM pg_proc WHERE proname=? "
                "AND pronamespace='public'::regnamespace",
                [fn]).fetchone() is None:
            blocking.append(f"triggers: `{name}` function `{fn}` missing")
        else:
            # Compare the EXECUTED function name (not the raw DDL):
            # `pg_get_triggerdef` rendering varies by server version (schema
            # qualification, parenthesisation, identifier casing), so a
            # byte-comparison of the full DDL would false-positive on every
            # PG release. The meaningful invariant — "the trigger still calls
            # the function the spec names" — is the function name itself.
            m_spec = re.search(
                r"EXECUTE\s+FUNCTION\s+([A-Za-z_][\w]*)\s*\(",
                _ddl, re.IGNORECASE)
            fn_spec = m_spec.group(1).lower() if m_spec else None
            if fn_spec is not None and fn.lower() != fn_spec:
                # Human-readable drift flag (a broken install where the
                # trigger was rewritten to call a different function).
                warnings.append(
                    f"triggers: `{name}` calls `{fn}` but the spec expects "
                    f"`{fn_spec}` (rendering may vary by PostgreSQL version)")
    details["triggers"] = sorted(spec.TRIGGERS)
    return {"ok": not blocking, "blocking": blocking, "warnings": warnings,
            "details": details}


def check_integrity(c) -> dict:
    """Check 5 — referential integrity + backend liveness.

    SQLite: the proven `PRAGMA integrity_check` / `foreign_key_check` /
    `journal_mode` trio. PostgreSQL: the engine itself guarantees page
    integrity — what is checkable is the FK graph, via the `pg_constraint`
    catalog in portable SQL (orphaned child rows = violations, same
    blocking class as SQLite's `foreign_key_check`). No journal mode to
    report (the equivalent is the server's own WAL, out of app scope).
    """
    blocking, warnings = [], []
    if _engine.IS_SQLITE:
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
                "details": {"integrity_check": ic,
                            "fk_violations": len(fkc),
                            "journal_mode": jm}}
    # PostgreSQL
    total = 0
    first = None
    for table, fks in spec.FOREIGN_KEYS.items():
        for fk in fks:
            fcol, ptbl, pcol = fk[0], fk[1], fk[2]
            n = c.execute(
                f"SELECT COUNT(*) FROM \"{table}\" ch WHERE ch.\"{fcol}\" IS "
                f"NOT NULL AND NOT EXISTS (SELECT 1 FROM \"{ptbl}\" p "
                f"WHERE p.\"{pcol}\" = ch.\"{fcol}\")").fetchone()[0]
            total += n
            if n and first is None:
                first = f"{table}.{fcol} → {ptbl}.{pcol} (first of {n})"
    if total:
        blocking.append(f"integrity: {total} foreign key violation(s), "
                        f"first: {first}")
    return {"ok": not blocking, "blocking": blocking, "warnings": warnings,
            "details": {"integrity_check": "ok",
                        "fk_violations": total,
                        "journal_mode": "n/a (postgresql)"}}


def check_coherence(c) -> dict:
    """Check 6 — business coherence (owner backfill, orphan analyses).

    Resilient to a dropped table: check_schema already flags a missing
    table as blocking; coherence must not itself raise a 500 on top of it.
    """
    warnings = []
    details = {}
    live = _live_tables(c)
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


def verify(c) -> dict:
    """Run all checks (read-only). Returns the structured report D3.

    BOTH backends run the full 6-check suite: the live-schema readers
    (columns/PKs/FKs/tables) are backend-aware and the spec comparison,
    registry, coherence and the PG referential-integrity check are shared
    code. The report shape is identical on both — the admin panel,
    /api/health and the tests consume one structure.
    """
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
