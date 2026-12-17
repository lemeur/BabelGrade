"""DB portability lot 3 — migration chain v1->v4 on PostgreSQL (in-process).

Companion to tests/test_db_migrations.py (the SQLite twin). Exercises the
VERSIONED MIGRATION CHAIN on the PostgreSQL backend:

  1. boot a fresh scratch DB (v4, registry stamped, trigger + all tables).
  2. seed era data (a user + a student + a submission + an analysis) — the
     shape a pre-batch-eval install actually carried.
  3. REGRESS the live schema to a v1-legacy (pre-batch-eval) state: drop the
     v2 additions (submissions.classroom + student_match_json), the v3 column
     (users.role), the v4 table (data_imports), and the migrations registry.
     The era data rows survive (columns dropped, rows kept).
  4. apply_migrations() — the runner must converge the v1 state up to v4:
     re-create classroom + student_match_json + role + data_imports, backfill
     users.role (min-id user -> admin), and stamp the registry [1..4].
  5. verify() is CLEAN on the migrated db (0 blocking, 0 warnings).
  6. post-migration RESTORE on PG: snapshot the v4 state, corrupt the live db,
     restore_pg() round-trips back to the snapshot (data + registry intact).
  7. fail-safe: a registry stamped NEWER than this image refuses boot on PG.

Hermetic + gated:
  * BABELGRADE_DB_URL unset (or sqlite://) -> SKIP with exit 0 (safe to list
    in the main CI in-process loop, which runs on SQLite).
  * BABELGRADE_DB_URL=postgresql... -> re-point at a scratch db and run.

Run:
    BABELGRADE_DB_URL=postgresql+psycopg://postgres:postgres@127.0.0.1:5433/babelgrade \\
        python tests/test_db_migrations_pg.py
"""
import os
import sys
import tempfile
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# --- gate: PG only ---------------------------------------------------------
_env_url = (os.environ.get("BABELGRADE_DB_URL") or "").strip()
if not _env_url or _env_url.lower().startswith("sqlite"):
    print("SKIP — no BABELGRADE_DB_URL (PostgreSQL) set; "
          "PostgreSQL migration-chain suite not applicable on this backend.")
    sys.exit(0)

# Snapshot volume: a dedicated temp dir (the suite must not litter data/).
SNAP_DIR = Path(tempfile.mkdtemp(prefix="bg_l3snap_"))
os.environ["BABELGRADE_SNAPSHOT_DIR"] = str(SNAP_DIR)

_scratch_db = "babelgrade_l3mig_" + uuid.uuid4().hex[:10]
_parts = _env_url.split("://", 1)
scheme, rest = _parts[0], _parts[1]
if "@" in rest:
    creds, hostdb = rest.split("@", 1)
else:
    creds, hostdb = "", rest
host, _dbname = hostdb.split("/", 1)
SCRATCH = f"{scheme}://{creds}@{host}/{_scratch_db}" if creds \
    else f"{scheme}://{host}/{_scratch_db}"

from app.db import engine as eng  # noqa: E402

eng.set_postgres_url(SCRATCH)
assert eng.IS_POSTGRES and eng.DB_PATH is None

import app.db as db  # noqa: E402
from app.db import migrations as _mig  # noqa: E402
from app.db import snapshots as _snap  # noqa: E402
from app.db import dialect as _d  # noqa: E402
from app.db.verify import verify  # noqa: E402

print("scratch DB:", SCRATCH)
print("snapshot dir:", SNAP_DIR)

ok = True
failures = []


def record(name, cond, extra=""):
    global ok
    print(("PASS " if cond else "FAIL ") + name
          + (f"  [{extra}]" if extra and not cond else ""))
    if not cond:
        ok = False
        failures.append(name)


def rows(q, args=None):
    with db.db_tx(commit=False) as c:
        return [tuple(r) for r in c.execute(q, args or []).fetchall()]


# ------------------------------------------------------------------ 1. boot
try:
    db.init_db()
    record("PG: init_db() boots the scratch database (v4)", True)
except Exception as e:  # noqa: BLE001
    record("PG: init_db() boots the scratch database (v4)", False, repr(e))
    print(f"\nFAILED: 1 check(s): {failures}")
    sys.exit(1)
with db.db_tx(commit=False) as c:
    reg = _mig.registry_state(c)
record("PG: registry stamped v1..v4 on boot",
       reg["complete"] and reg["applied"] == list(range(1, _mig.SCHEMA_VERSION + 1)),
       str(reg["applied"]))

# ------------------------------------------------------------------ 2. seed
# Era data, seeded in ONE db_tx exactly like test_db_restore_pg (the proven
# PG seed pattern). No explicit ids on users/students (identity sequences).
with db.db_tx() as c:
    c.execute("INSERT INTO users (username, username_lower, password_hash, "
              "created_at, role) VALUES (?,?,?,?,?)",
              ("tibo", "tibo", "x", "2026-01-01T00:00:00", "user"))
    c.execute("INSERT INTO students (name, classroom, created_at, owner_id) "
              "VALUES (?,?,?,1)", ("Camille Blanc", "2026/27-S8",
                                   "2026-01-01T00:00:00"))
    c.execute("INSERT INTO rubrics (id, name, mode, criteria_json, is_preset, "
              "created_at, owner_id) VALUES (?,?,?,?,1,'2026-01-01T00:00:00',1)",
              ("att-comp", "Attestation — Compréhension", "written", "{}"))
    c.execute("INSERT INTO submissions (id, kind, source_type, payload_path, "
              "created_at, owner_id) VALUES (?,?,?,?,?,1)",
              (1, "written", "text", "test_copy.png", "2026-01-02T00:00:00"))
    c.execute("INSERT INTO analyses (id, submission_id, rubric_id, "
              "overall_level, raw_markdown, status, created_at, owner_id) "
              "VALUES (?,?,?,?,?,?,?,1)",
              (1, 1, "att-comp", "B1", " rapport ", "done",
               "2026-01-02T01:00:00"))
    c.commit()
record("PG: era seed round-trip (user + student + submission + analysis)",
       rows("SELECT id, name FROM students ORDER BY id") ==
       [(1, "Camille Blanc")]
       and rows("SELECT overall_level FROM analyses WHERE id=1") == [("B1",)],
       f"students={rows('SELECT id,name FROM students ORDER BY id')}")

# ------------------------------------------------------------------ 3. regress
# Drop the v2/v3/v4 additions + the registry to land on a v1-legacy schema,
# keeping the era data. Each DDL in its own committed db_tx (proven to work on
# PG); the era rows survive the column drops.
REGRESSION = [
    "ALTER TABLE submissions DROP COLUMN classroom",
    "ALTER TABLE submissions DROP COLUMN student_match_json",
    "ALTER TABLE users DROP COLUMN role",
    "DROP TABLE data_imports",
    "DROP TABLE migrations",
]
for _st in REGRESSION:
    with db.db_tx() as c:
        c.execute(_st)
        c.commit()
with db.db_tx(commit=False) as c:
    sub_cols = _d.table_columns(c, "submissions", False)
    usr_cols = _d.table_columns(c, "users", False)
    has_di = _d.table_exists(c, "data_imports", False)
    has_reg = _d.table_exists(c, "migrations", False)
record("regress: v1 state — submissions.classroom gone",
       "classroom" not in sub_cols, str(sub_cols))
record("regress: v1 state — users.role gone",
       "role" not in usr_cols, str(usr_cols))
record("regress: v1 state — data_imports dropped", not has_di, str(has_di))
record("regress: v1 state — registry dropped", not has_reg, str(has_reg))
record("regress: era data survived the column drops",
       rows("SELECT overall_level FROM analyses WHERE id=1") == [("B1",)],
       str(rows("SELECT id,overall_level FROM analyses ORDER BY id")))

# ------------------------------------------------------------------ 4. chain
# The runner converges the v1 state up to v4.
with db.db_tx() as c:
    _mig.ensure_registry(c)
    applied = _mig.apply_migrations(c)
    c.commit()
record("chain: apply_migrations converges v1 -> v4",
       applied == list(range(1, _mig.SCHEMA_VERSION + 1)), str(applied))
with db.db_tx(commit=False) as c:
    sub_cols = _d.table_columns(c, "submissions", False)
    usr_cols = _d.table_columns(c, "users", False)
    has_di = _d.table_exists(c, "data_imports", False)
    reg = sorted(r[0] for r in c.execute("SELECT version FROM migrations"))
record("chain: v2 columns re-created (classroom + student_match_json)",
       "classroom" in sub_cols and "student_match_json" in sub_cols, str(sub_cols))
record("chain: v3 column re-created + backfill (min-id user -> admin)",
       "role" in usr_cols and rows(
           "SELECT role FROM users ORDER BY id LIMIT 1") == [("admin",)],
       str(rows("SELECT role FROM users ORDER BY id")))
record("chain: v4 table re-created (data_imports)", has_di, str(has_di))
record("chain: registry stamped v1..v4",
       reg == list(range(1, _mig.SCHEMA_VERSION + 1)), str(reg))
record("chain: era data intact after migration",
       rows("SELECT overall_level FROM analyses WHERE id=1") == [("B1",)]
       and rows("SELECT name FROM students WHERE id=1") == [("Camille Blanc",)],
       str(rows("SELECT id,name FROM students ORDER BY id")))

# ------------------------------------------------------------------ 5. verify
with db.db_tx(commit=False) as c:
    rep = verify(c)
record("chain: verify() clean on the migrated v4 db",
       rep["ok"] and not rep["blocking"] and not rep["warnings"],
       f"blocking={rep['blocking']} warnings={rep['warnings']}")

# ------------------------------------------------------------------ 6. restore
# Post-migration restore on PG: snapshot the v4 state, corrupt the live db,
# restore_pg() must round-trip back to the snapshot.
with db.db_tx() as c:
    c.execute("UPDATE students SET name='Renamed' WHERE id=1")
    c.commit()
snap_path = _snap.snapshot_before_pg(pre_version=_mig.SCHEMA_VERSION)
record("restore: a post-migration .pg/ snapshot was taken",
       snap_path is not None and snap_path.is_dir(), str(snap_path))
with db.db_tx() as c:
    c.execute("DELETE FROM students WHERE id=1")
    c.execute("UPDATE users SET username='corrompu' WHERE "
              "username_lower='tibo'")
    c.commit()
pre = _snap._read_version(snap_path) if snap_path else None
rep2 = _snap.restore_pg(snap_path, pre_version=pre)
record("restore: report shape (restored_from + verify_ok)",
       rep2["restored_from"] == snap_path.name and rep2["verify_ok"] is True,
       str({k: rep2.get(k) for k in ("restored_from", "verify_ok",
                                     "migrations_reapplied", "displaced")}))
record("restore: era data back to the snapshot state",
       rows("SELECT name FROM students WHERE id=1") == [("Renamed",)]
       and rows("SELECT overall_level FROM analyses WHERE id=1") == [("B1",)],
       f"students={rows('SELECT id,name FROM students ORDER BY id')}")
record("restore: user back to 'tibo' (corruption undone)",
       "corrompu" not in [r[0] for r in rows("SELECT username FROM users")],
       str(rows("SELECT username FROM users")))

# ------------------------------------------------------------------ 7. failsafe
with db.db_tx() as c:
    c.execute("INSERT INTO migrations (version, name, applied_at) "
              "VALUES (99, 'future', '2031-01-01T00:00:00')")
    c.commit()
refused = False
try:
    with db.db_tx() as c:
        _mig.apply_migrations(c)
        c.commit()
except RuntimeError as e:
    refused = "NEWER than this application image" in str(e)
record("fail-safe: registry NEWER than image refused on PG", refused)
import shutil  # noqa: E402
shutil.rmtree(SNAP_DIR, ignore_errors=True)

print()
if failures:
    print(f"FAILED: {len(failures)} check(s): {failures}")
    sys.exit(1)
print("ALL PASS — test_db_migrations_pg (scratch DB", _scratch_db, ")")
sys.exit(0)
