"""DB restore + snapshot fail-safe (plan-migrations lot 2) — in-process.

Exercises the LOT-2 backend against a throwaway DB (TestClient + a
synthetic v0.2.0-era fixture that represents an EXISTING install — it
already has an account, students, an assignment, a submission, an
analysis and a finished job, and NO `migrations` registry).

Ordering matters: the fixture is copied onto `dbfile` BEFORE `app.main`
is imported, because `main.py` runs `db.init_db()` at import time. If we
imported first, `init_db()` would build the schema on an EMPTY file and
leave a `-wal`/`-shm` that `shutil.copy` would not clear — the app's
connection would then replay that stale WAL onto the fixture and clobber
its rows. Copying first means the very first `init_db()` runs on the
fixture (registry stamps to all migration versions + a pre-migration
snapshot is taken, and the synthetic rows survive).

Scenarios:
  1. boot on the fixture → registry stamped to all versions + a
     pre-migration snapshot + the fixture data intact.
  2. /api/admin/db/status → schema_version, migrations, snapshot list.
  3. /api/admin/db/verify → ok on the healthy migrated DB.
  4. corrupt the live DB (DROP a table + FK-off orphan) → verify() reports
     blocking → POST /api/admin/db/restore {snapshot, confirm:RESTORE} →
     the DB is back to the snapshot state (data == snapshot, a
     `.pre-restore-*` file kept, verify ok). Restore swaps the file via
     os.replace, so the session minted before it is dropped — re-auth.
  5. D4.2 no-downgrade: a snapshot STAMPED NEWER than the image → 409,
     DB untouched.

Auth: the fixture already has user `tibo` (id 1), so `/api/auth/register`
is closed (403). We mint a session token for the existing user and inject
it as the `elt_session` cookie — re-minting after a restore (which drops
the pre-migration sessions table).

Run:  python3 tests/test_db_restore.py   (in-process, CI suite)
"""
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TMP = Path(tempfile.mkdtemp(prefix="bg_restore_"))
dbfile = TMP / "babelgrade.db"
FIX = ROOT / "tests/fixtures"

# Point the connector at the throwaway file and copy the fixture onto it
# BEFORE app.main is imported (see module docstring: the ordering is
# load-bearing).
import app.db as db
db.DB_PATH = dbfile
db._local = __import__("threading").local()
import app.config as cfg
from app.db.migrations import MIGRATIONS, SCHEMA_VERSION

ALL_VERSIONS = [m.version for m in MIGRATIONS]  # boot on a registry-less fixture applies all
cfg.UPLOAD_DIR = TMP / "uploads"
cfg.UPLOAD_DIR.mkdir(parents=True)

shutil.copy(FIX / "db-v020-era.db", dbfile)

# NOW import the app — init_db() runs on the fixture at import time.
from fastapi.testclient import TestClient
from app.main import app as fastapi_app
from app import auth
from app.db import snapshots as snap

client = TestClient(fastapi_app, raise_server_exceptions=False)


def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
    return cond


def rows(q, conn=None):
    c = conn or db._conn()
    return [tuple(r) for r in c.execute(q).fetchall()]


def fresh_conn():
    db._local = __import__("threading").local()
    return db._conn()


def set_auth_session():
    """Mint a session for the pre-existing user (id 1) and pin it on the
    client's cookie jar. Returns the token (for diagnostics)."""
    tok = auth.create_session(1)
    client.cookies.set(auth.SESSION_COOKIE, tok)
    return tok


ok = True
failures = []


def record(name, cond, extra=""):
    global ok
    if not check(name, cond, extra):
        ok = False
        failures.append(name)


# ------------------------------------------------------------------ setup
with client:  # lifespan: jobs.start_workers()/recover_orphans()
    c = fresh_conn()
    record("boot: registry stamped to all versions",
           rows("SELECT version FROM migrations", c) == [(v,) for v in ALL_VERSIONS],
           str(rows("SELECT version FROM migrations", c)))
    record("boot: fixture user present (existing install)",
           rows("SELECT id FROM users", c) == [(1,)],
           str(rows("SELECT id FROM users", c)))

    snaps_boot = snap.list_snapshots(dbfile)
    record("boot: a pre-migration snapshot was taken (v0 fixture had no registry)",
           any(s["kind"] == "snapshot" for s in snaps_boot),
           str(snaps_boot))

    students_boot = rows("SELECT id, name FROM students ORDER BY id", c)
    record("boot: fixture data intact (1 student)",
           len(students_boot) == 1, str(students_boot))
    assignments_boot = rows("SELECT id, name FROM assignments ORDER BY id", c)

    set_auth_session()

    # ------------------------------------------------------------------ 2
    r = client.get("/api/admin/db/status")
    record("status: 200", r.status_code == 200, str(r.status_code))
    if r.status_code == 200:
        j = r.json()
        record("status: schema_version == SCHEMA_VERSION", j.get("schema_version") == SCHEMA_VERSION,
               str(j.get("schema_version")))
        record("status: migrations complete",
               j.get("migrations", {}).get("complete") is True, str(j.get("migrations")))
        record("status: snapshots list has >=1 entry",
               len(j.get("snapshots", {}).get("list", [])) >= 1,
               str(len(j.get("snapshots", {}).get("list", []))))

    # ------------------------------------------------------------------ 3
    r = client.get("/api/admin/db/verify")
    record("verify: 200 on healthy DB", r.status_code == 200, str(r.status_code))
    if r.status_code == 200:
        record("verify: healthy DB -> ok", r.json().get("ok") is True,
               str(r.json().get("blocking")))

    # ------------------------------------------------------------------ 4
    snap_list = client.get("/api/admin/db/status").json()["snapshots"]["list"]
    snap_name = next(s["name"] for s in snap_list if s["kind"] == "snapshot")
    snap_path = dbfile.parent / snap_name
    record("restore: snapshot file exists on disk", snap_path.is_file(), snap_name)

    # corrupt the live DB (FK off) so a restore is actually needed
    c2 = fresh_conn()
    c2.execute("PRAGMA foreign_keys=OFF")
    c2.execute("DROP TABLE students")
    c2.execute("INSERT INTO annotations (submission_id, analysis_id, kind, span_json, "
               "created_at) VALUES (999, 1, 'written', '{}', '2026-09-01T09:00:00+00:00')")
    c2.execute("PRAGMA foreign_keys=ON")
    c2.commit()
    c3 = fresh_conn()
    tables = {r[0] for r in c3.execute(
        "SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    record("corrupt: students table gone + orphan annotation present",
           "students" not in tables and "annotations" in tables, str(sorted(tables)))
    r = client.get("/api/admin/db/verify")
    record("corrupt: verify() now reports NOT ok",
           r.status_code == 200 and r.json().get("ok") is False,
           str(r.json().get("blocking") if r.status_code == 200 else r.status_code))

    # restore via the API (confirm: RESTORE)
    r = client.post("/api/admin/db/restore", json={"name": snap_name, "confirm": "RESTORE"})
    record("restore: 200", r.status_code == 200,
           str(r.status_code) + " " + (r.text[:200] if r.status_code != 200 else ""))
    if r.status_code == 200:
        rep = r.json()
        record("restore: report verify_ok true", rep.get("verify_ok") is True,
               str(rep.get("verify_blocking")))
        record("restore: re-migrated the snapshot forward to SCHEMA_VERSION",
               rep.get("now_version") == SCHEMA_VERSION
               and rep.get("migrations_reapplied") == ALL_VERSIONS,
               str({k: rep.get(k) for k in ("now_version", "migrations_reapplied", "pre_version")}))
        record("restore: a .pre-restore-* file was kept (fallback)",
               any(p.name.startswith(dbfile.name + ".pre-restore-") for p in TMP.iterdir()),
               str([p.name for p in TMP.iterdir()]))

    c4 = fresh_conn()
    students_after = rows("SELECT id, name FROM students ORDER BY id", c4)
    record("restore: students table + data back to snapshot",
           students_after == students_boot, f"got {students_after}, want {students_boot}")
    assignments_after = rows("SELECT id, name FROM assignments ORDER BY id", c4)
    record("restore: assignments data back to snapshot",
           assignments_after == assignments_boot,
           f"got {assignments_after}, want {assignments_boot}")
    record("restore: registry still all versions",
           rows("SELECT version FROM migrations", c4) == [(v,) for v in ALL_VERSIONS])

    # restore swapped the file out from under the session that was minted
    # before it — the pre-migration snapshot has no such token, so the old
    # cookie is now invalid. Prove it, then re-mint.
    r = client.get("/api/admin/db/verify")
    record("restore: pre-migration session dropped (old cookie now 401)",
           r.status_code == 401, str(r.status_code))
    set_auth_session()
    r = client.get("/api/admin/db/verify")
    record("restore: verify() ok after re-auth",
           r.status_code == 200 and r.json().get("ok") is True,
           str(r.json().get("blocking") if r.status_code == 200 else r.status_code))

    # ------------------------------------------------------------------ 5
    # D4.2: a snapshot NEWER than the image must be refused (409), DB
    # untouched. snapshot_before() names the file with the pre_version we
    # pass (99) and writes the CURRENT live contents; we then re-stamp the
    # registry inside the snapshot to v99 so _read_version() reports 99.
    future = snap.snapshot_before(dbfile, 99)
    if future is not None:
        cf = sqlite3.connect(str(future))
        cf.execute("INSERT OR REPLACE INTO migrations (version, name, applied_at) "
                   "VALUES (99, 'some-future', '2031-01-01T00:00:00')")
        cf.commit()
        cf.close()
        students_pre = rows("SELECT id, name FROM students ORDER BY id", fresh_conn())
        r = client.post("/api/admin/db/restore", json={"name": future.name,
                                                       "confirm": "RESTORE"})
        record("restore: future snapshot (v99 > image) -> 409", r.status_code == 409,
               str(r.status_code) + " " + (r.text[:160] if r.status_code != 409 else ""))
        students_post = rows("SELECT id, name FROM students ORDER BY id", fresh_conn())
        record("restore: DB untouched after refused downgrade",
               students_pre == students_post, f"{students_pre} vs {students_post}")
    else:
        record("restore: build future snapshot", False, "snapshot_before returned None")

shutil.rmtree(TMP, ignore_errors=True)

print()
if failures:
    print(f"FAILED: {len(failures)} check(s): {failures}")
    sys.exit(1)
print("ALL PASS — test_db_restore")
sys.exit(0)
