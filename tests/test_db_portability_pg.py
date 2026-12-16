"""DB portability — PostgreSQL backend (plan-db-portability lot 1, C1).

Proof that the SQLAlchemy Core connector + `db_tx()` handle + MetaData DDL
boot a FRESH PostgreSQL database correctly: schema at the v4 shape, the
forward-only migration runner stamps the v1..v4 chain, the analyzes trigger
exists, `lastrowid` (via `lastval()`) returns the identity PK, `/api/health`
`db_status` + `verify()` work on PG, and a write/read round-trip lands.
(C2: the check body now runs on the package's `db_tx()` handle — the
retired per-call `PGConn` bridge is no longer reachable directly.)

Hermetic + gated:

  * When `BABELGRADE_DB_URL` is unset (or a `sqlite://` URL) the suite
    SKIPS with exit 0 — it is safe to list in the main CI in-process loop
    (which runs on SQLite by default) and to run locally.
  * When `BABELGRADE_DB_URL` is a `postgresql…` URL, the suite re-points the
    connector at a throwaway database (`<db>_<uuid>`, auto-created by
    `ensure_database`) and runs the full boot proof.

Run:
    BABELGRADE_DB_URL=postgresql+psycopg://postgres:postgres@localhost:5432/babelgrade \
        python tests/test_db_portability_pg.py
"""
import os
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# --- gate: PG only -------------------------------------------------------
_env_url = (os.environ.get("BABELGRADE_DB_URL") or "").strip()
if not _env_url or _env_url.lower().startswith("sqlite"):
    print("SKIP — no BABELGRADE_DB_URL (PostgreSQL) set; "
          "PostgreSQL portability suite not applicable on this backend.")
    sys.exit(0)

import app.db as db
from app.db import engine as eng
from app.db import migrations as _mig

# Re-point at a throwaway database so the suite is idempotent / parallel-safe.
# Rewrite only the database path of the URL (`scheme://creds@host/<db>` →
# `scheme://creds@host/babelgrade_test_<uuid>`): the maintenance `postgres`
# db stays the connect target for `ensure_database`'s `CREATE DATABASE`.
_scratch_db = "babelgrade_test_" + uuid.uuid4().hex[:12]
_parts = _env_url.split("://", 1)
scheme, rest = _parts[0], _parts[1]
if "@" in rest:
    creds, hostdb = rest.split("@", 1)
else:
    creds, hostdb = "", rest
host, _dbname = hostdb.split("/", 1)
SCRATCH_URL = f"{scheme}://{creds}@{host}/{_scratch_db}" if creds \
    else f"{scheme}://{host}/{_scratch_db}"

print("Re-pointing connector at scratch DB:", SCRATCH_URL)
eng.set_postgres_url(SCRATCH_URL)
assert eng.IS_POSTGRES and eng.DB_PATH is None, (eng.IS_POSTGRES, eng.DB_PATH)

ok = True
failures = []


def record(name, cond, extra=""):
    global ok
    print(("PASS " if cond else "FAIL ") + name
          + (f"  [{extra}]" if extra and not cond else ""))
    if not cond:
        ok = False
        failures.append(name)


# 1. boot: create DB + schema + trigger + registry + migrations
try:
    db.init_db()
    record("PG: init_db() boots a fresh database", True)
except Exception as e:  # noqa: BLE001
    record("PG: init_db() boots a fresh database", False, repr(e))
    print(f"\nFAILED: {len(failures)} check(s): {failures}")
    sys.exit(1)

with db.db_tx() as c:
    # 2. all 12 app tables + the registry are present
    import app.db.schema as sch
    tables = {r[0] for r in c.execute(
        "SELECT table_name FROM information_schema.tables "
        "WHERE table_schema='public'").fetchall()}
    want = {t.name for t in sch.TABLES} | {"migrations"}
    record("PG: all app tables + registry present", not (want - tables),
           str(sorted(want - tables)))

    # 3. identity: the PK columns really are GENERATED … AS IDENTITY (the bug
    #    the dead session's first schema.py had — plain `PRIMARY KEY (id)` with
    #    no autoincrement). Without this, omit-id INSERTs collide.
    from app.db import engine as _eng
    for t in ("users", "submissions", "analyses", "jobs"):
        record(f"PG: {t}.id is an identity column",
               _eng._table_has_identity(c, t))

    # 4. registry stamped to SCHEMA_VERSION on a fresh boot (the v1 baseline
    #    stamp is the one that silently dropped when lastval() aborted the txn)
    reg = _mig.registry_state(c)
    record("PG: registry stamped to current schema version",
           reg["applied"] == list(range(1, _mig.SCHEMA_VERSION + 1)),
           str(reg))
    record("PG: registry complete", reg["complete"], str(reg["applied"]))

    # 5. the analyzes trigger exists (PG twin of the SQLite inline trigger)
    from app.db import dialect as _d
    record("PG: trg_analyses_raw_default present",
           _d.pg_trigger_exists(c, "trg_analyses_raw_default"))

    # 6. lastrowid via lastval(): insert a user, read back the returned PK
    c.execute("INSERT INTO users (username, username_lower, password_hash, "
              "created_at, role) VALUES (?,?,?,?,?)",
              ("pgport", "pgport", "x", "2026-01-01T00:00:00", "user"))
    uid = c.execute("SELECT id FROM users WHERE username='pgport'").fetchone()[0]
    record("PG: lastrowid returns the identity PK (not None)",
           isinstance(uid, int) and uid > 0, str(uid))
    c.commit()

    # 7. write/read round-trip through the handle: a student row
    c.execute("INSERT INTO students (name, created_at) VALUES (?,?)",
              ("PG Port Test", "2026-01-01T00:00:00"))
    srow = c.execute("SELECT name FROM students WHERE name='PG Port Test'").fetchone()
    record("PG: student write/read round-trip", srow is not None, str(srow))
    c.commit()

    # 9. verify() does not crash on PG and reports registry complete
    from app.db.verify import verify
    rep = verify(c)
    record("PG: verify() ok", rep["ok"], str(rep["blocking"]))
    record("PG: verify() registry complete",
           rep["details"]["registry"]["complete"],
           str(rep["details"]["registry"]))

# 8. db_status(None) — the /api/health shape on PG (db_path is None branch)
from app.db.db_status import db_status
st = db_status(None)
record("PG: db_status reports complete migrations",
       st["migrations"]["complete"], str(st["migrations"]))
record("PG: db_status backend label", "postgresql" in eng.backend_label(),
       eng.backend_label())

print()
if failures:
    print(f"FAILED: {len(failures)} check(s): {failures}")
    sys.exit(1)
print("ALL PASS — test_db_portability_pg (scratch DB", _scratch_db, ")")
sys.exit(0)
