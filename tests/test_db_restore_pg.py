"""DB portability lot 2 — PostgreSQL snapshots + restore + verify (in-process).

Exercises the LOT-2 PG backend end-to-end against a throwaway scratch
database (same repoint pattern as test_db_portability_pg.py):

  1. boot: init_db() on a fresh scratch DB (v4, registry stamped).
  2. seed: a real account + students + a submission + an analysis.
  3. snapshot: `snapshot_before_pg(pre_version)` → a `.pg/` logical-dump
     directory (manifest + per-table CSVs) on the snapshot volume.
  4. corruption: drop a table + orphan rows in the LIVE db → `verify()`
     reports blocking.
  5. restore: `restore_pg(snapshot_dir)` → the live db is back to the
     snapshot state (data == snapshot, a `.pre-restore-*.pg` fallback kept,
     sequences resynced, `verify()` ok, no downgrade 409 error for a
     NEWER manifest).
  6. verify: the full 6-check suite on PG reports ok on the restored db,
     and `db_status(None)` reports the snapshot inventory.
  7. migration-snapshot hook: a fresh DB that still has pending migrations
     takes a PG snapshot before applying them (the `_snapshot_before` PG
     branch — the destructive-migration hard fail-safe path).

Hermetic + gated:
  * `BABELGRADE_DB_URL` unset (or `sqlite://`) → SKIP with exit 0 (safe to
    list in the main CI in-process loop, which runs on SQLite).
  * `BABELGRADE_DB_URL=postgresql…` → repoint at a scratch db and run.
  * The snapshot volume is a dedicated temp dir (`BABELGRADE_SNAPSHOT_DIR`)
    so the suite never touches `data/`.

Run:
    BABELGRADE_DB_URL=postgresql+psycopg://postgres:postgres@127.0.0.1:5433/babelgrade \
        python tests/test_db_restore_pg.py
"""
import json
import os
import shutil
import sys
import tempfile
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# --- gate: PG only ---------------------------------------------------------
_env_url = (os.environ.get("BABELGRADE_DB_URL") or "").strip()
if not _env_url or _env_url.lower().startswith("sqlite"):
    print("SKIP — no BABELGRADE_DB_URL (PostgreSQL) set; "
          "PostgreSQL restore suite not applicable on this backend.")
    sys.exit(0)

# Snapshot volume: a dedicated temp dir (the suite must not litter data/).
SNAP_DIR = Path(tempfile.mkdtemp(prefix="bg_l2snap_"))
os.environ["BABELGRADE_SNAPSHOT_DIR"] = str(SNAP_DIR)

_scratch_db = "babelgrade_l2restore_" + uuid.uuid4().hex[:10]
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
from app.db import snapshots as snap  # noqa: E402
from app.db import migrations as _mig  # noqa: E402
from app.db.verify import verify  # noqa: E402
from app.db.db_status import db_status  # noqa: E402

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


# 1 — boot a fresh scratch DB (create_all + trigger + registry v1..v4)
try:
    db.init_db()
    record("PG: init_db() boots the scratch database", True)
except Exception as e:  # noqa: BLE001
    record("PG: init_db() boots the scratch database", False, repr(e))
    print(f"\nFAILED: 1 check(s): {failures}")
    sys.exit(1)
with db.db_tx() as c:
    reg = _mig.registry_state(c)
record("PG: registry stamped v1..v4 on boot",
       reg["complete"] and reg["applied"] == list(range(1, _mig.SCHEMA_VERSION + 1)),
       str(reg["applied"]))

# 2 — seed a real account + data
with db.db_tx() as c:
    c.execute("INSERT INTO users (username, username_lower, password_hash, "
              "created_at, role) VALUES (?,?,?,?,?)",
              ("tibo", "tibo", "x", "2026-01-01T00:00:00", "admin"))
    c.execute("INSERT INTO students (id, name, classroom, created_at, owner_id) "
              "VALUES (?,?,?,?,1)", (1, "Camille Blanc", "2026/27-S8",
                                      "2026-01-01T00:00:00"))
    c.execute("INSERT INTO students (id, name, classroom, created_at, owner_id) "
              "VALUES (?,?,?,?,1)", (2, "Léo Martin", "2026/27-S8",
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
record("PG: seed round-trip (students/submission/analysis)",
       rows("SELECT id, name FROM students ORDER BY id")
       == [(1, "Camille Blanc"), (2, "Léo Martin")])
students_boot = rows("SELECT id, name, classroom FROM students ORDER BY id")
sub_boot = rows("SELECT id, kind, source_type FROM submissions ORDER BY id")

# healthy verify BEFORE the snapshot (the deep checks on a known-good db)
with db.db_tx() as c:
    healthy = verify(c)
record("PG: verify() ok on the healthy db",
       healthy["ok"], str(healthy["blocking"]))
record("PG: verify() details carry all 5 sections",
       set(healthy["details"]) == {"registry", "schema", "index_triggers",
                                   "integrity", "coherence"},
       str(sorted(healthy["details"])))

# 3 — snapshot (the pre-migration logical dump)
snap_path = snap.snapshot_before_pg(pre_version=_mig.SCHEMA_VERSION)
record("snapshot: a .pg/ directory was written",
       snap_path is not None and snap_path.is_dir(),
       str(snap_path))
manifest = snap_path / "manifest.json" if snap_path else None
man = json.loads(manifest.read_text()) if manifest and manifest.is_file() else {}
record("snapshot: manifest lists the app tables in FK-safe order",
       man.get("backend") == "postgresql"
       and man.get("version") == _mig.SCHEMA_VERSION
       and man.get("table_order", [None])[0] in ("migrations", "users")
       and "analyses" in man.get("table_order", []),
       str(man.get("table_order")))
record("snapshot: per-table CSVs exist for every dumped table",
       all((snap_path / f"{t}.csv").is_file() for t in man.get("tables", [])))
record("snapshot: LAST_SNAPSHOT flagged ok",
       snap.LAST_SNAPSHOT["status"] == "ok"
       and Path(snap.LAST_SNAPSHOT["path"]) == Path(str(snap_path)),
       str(snap.LAST_SNAPSHOT))

# 4 — corrupt the LIVE db → verify reports blocking. On PG the FK
# constraints are REAL (the MetaData DDL enforces them, unlike the legacy
# SQLite `analyses` rebuild), so the orphan-row scenario requires dropping
# the constraint first:
#   - data_imports dropped → check_schema blocking (missing table)
#   - sessions orphan (user_id → missing user, constraint removed) →
#     check_integrity blocking (1 FK violation)
#   - student 1 deleted + user renamed → the restore must bring both back
corrupt = (
    "DROP TABLE data_imports; "
    "ALTER TABLE sessions DROP CONSTRAINT sessions_user_id_fkey; "
    "INSERT INTO sessions (token, user_id, created_at) "
    "VALUES ('tok-orphan', 9999, '2026-01-03T00:00:00'); "
    "DELETE FROM students WHERE id=1; "
    "UPDATE users SET username='corrompu' WHERE id=1;"
)
with db.db_tx() as c:
    for stmt in corrupt.split(";"):
        if stmt.strip():
            c.execute(stmt)
    c.commit()
with db.db_tx() as c:
    broken = verify(c)
record("PG: verify() reports the corruption (blocking)",
       not broken["ok"] and any("data_imports" in b for b in broken["blocking"]),
       str(broken["blocking"]))

# 5 — restore from the snapshot
pre = snap._read_version(snap_path)
rep = snap.restore_pg(snap_path, pre_version=pre)
record("restore: report shape (restored_from + verify_ok)",
       rep["restored_from"] == snap_path.name and rep["verify_ok"] is True,
       str({k: rep.get(k) for k in ("restored_from", "verify_ok",
                                    "migrations_reapplied", "displaced")}))
record("restore: a .pre-restore-*.pg fallback was kept",
       any(p.name.endswith(".pg") and ".pre-restore-" in p.name
           for p in SNAP_DIR.iterdir()),
       str([p.name for p in SNAP_DIR.iterdir()]))
record("restore: students back to the snapshot state",
       rows("SELECT id, name, classroom FROM students ORDER BY id")
       == students_boot,
       f"got {rows('SELECT id, name FROM students ORDER BY id')}")
record("restore: submissions back to the snapshot state",
       rows("SELECT id, kind, source_type FROM submissions ORDER BY id")
       == sub_boot)
record("restore: the orphan session + corrupted rows are gone again",
       rows("SELECT COUNT(*) FROM sessions WHERE token='tok-orphan'") == [(0,)]
       and rows("SELECT username FROM users WHERE id=1") == [("tibo",)])
# sequences resynced: the next auto-assign must not collide with id 999
with db.db_tx() as c:
    c.execute("INSERT INTO students (name, created_at, owner_id) "
              "VALUES (?, ?, 1)", ("Nouveau", "2026-01-04T00:00:00"))
    new_id = c.execute("SELECT id FROM students WHERE name='Nouveau'").fetchone()[0]
    c.execute("DELETE FROM students WHERE name='Nouveau'")
    c.commit()
record("restore: identity sequences resynced (no collision past max id)",
       isinstance(new_id, int) and new_id > max(r[0] for r in students_boot),
       str(new_id))
# verify is back to ok on the restored db
with db.db_tx() as c:
    restored = verify(c)
record("PG: verify() ok after restore",
       restored["ok"], str(restored["blocking"]))

# 6 — db_status(None): the /api/health shape + the snapshot inventory
st = db_status(None)
record("PG: db_status reports the snapshot inventory",
       st["snapshots"]["count"] >= 1
       and st["snapshots"]["last"]["name"].endswith(".pg")
       and st["migrations"]["complete"],
       str(st["snapshots"]))

# 7 — no downgrade: a snapshot stamped NEWER than the image is refused
future = snap.snapshot_before_pg(pre_version=_mig.SCHEMA_VERSION)
man2 = json.loads((future / "manifest.json").read_text())
man2["version"] = _mig.SCHEMA_VERSION + 50
(future / "manifest.json").write_text(json.dumps(man2))
try:
    snap.restore_pg(future, pre_version=_mig.SCHEMA_VERSION + 50)
    record("restore: NEWER snapshot refused", False, "no exception raised")
except RuntimeError as e:
    record("restore: NEWER snapshot refused (409-class error)",
           "NEWER than this" in str(e), str(e))
students_now = rows("SELECT id, name FROM students ORDER BY id")
record("restore: live db untouched after the refused downgrade",
       [r[:2] for r in students_now] == [r[:2] for r in students_boot])

# 8 — migration-snapshot hook: a registry-less db takes a PG snapshot before
# applying the migrations (the `_snapshot_before` PG branch). Simulate by
# clearing the registry (the live tables keep their v4 shape; the runner
# will snapshot then re-stamp v1..v4).
with db.db_tx() as c:
    c.execute("DELETE FROM migrations")
    c.commit()
pre_count = len([p for p in SNAP_DIR.glob("*.pg") if p.is_dir()])
with db.db_tx() as c:
    applied = _mig.apply_migrations(c)
    c.commit()
post_count = len([p for p in SNAP_DIR.glob("*.pg") if p.is_dir()])
record("migration hook: a pre-migration PG snapshot was taken",
       applied == list(range(1, _mig.SCHEMA_VERSION + 1)) and post_count > pre_count,
       f"applied={applied} dirs {pre_count}→{post_count}")
record("migration hook: LAST_SNAPSHOT flagged ok",
       snap.LAST_SNAPSHOT["status"] == "ok", str(snap.LAST_SNAPSHOT))

shutil.rmtree(SNAP_DIR, ignore_errors=True)

print()
if failures:
    print(f"FAILED: {len(failures)} check(s): {failures}")
    sys.exit(1)
print("ALL PASS — test_db_restore_pg (scratch DB", _scratch_db, ")")
sys.exit(0)
