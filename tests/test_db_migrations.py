"""Versioned migrations + verify() (plan-migrations.md lot 1) — in-process.

Exercises, against deterministic SYNTHETIC fixtures (tests/fixtures/):
  1. db-v010-era.db — pre-rename "tasks"-era DB, no registry: the FULL
     legacy one-shot chain must converge to the v1 schema (rename, FK
     rebuild, NOT NULL relax, ALTER backfills, owner backfill, kind
     backfill) and stamp the registry; era data survives intact.
  2. db-v020-era.db — current released schema, no registry: the clean
     stamp path (the shape of every real install today, incl. prod).
  3. fresh DB — direct creation + stamp.
  4. idempotence — a second init_db() boot is a no-op.
  5. verify() — ok on healthy DBs; catches a hand-damaged DB
     (DROPPED column + orphan FK) with the right blocking classes.
  6. registry guard — a DB stamped NEWER than this image refuses boot.

Run:  python3 tests/test_db_migrations.py   (in-process, CI suite)
"""
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TMP = Path(tempfile.mkdtemp(prefix="bg_mig_"))
FIX = ROOT / "tests" / "fixtures"

import app.db as db
from app.db import migrations as _mig
from app.db.verify import verify as verify_db  # the check fn (module is shadowed)


def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name
          + (f"  [{extra}]" if extra and not cond else ""))
    return cond


def fresh_app(db_file: Path):
    """Point the app package at db_file and run a clean init_db()."""
    db.DB_PATH = db_file
    db._local = __import__("threading").local()  # fresh connection cache
    db.init_db()
    return db


def rows(c, q):
    return [tuple(r) for r in c.execute(q).fetchall()]


ok = True
failures = []


def record(name, cond, extra=""):
    global ok
    if not check(name, cond, extra):
        ok = False
        failures.append(name)


# ------------------------------------------------------------------ 1+4
# v0.1.0 era: full one-shot chain, then stamp; data survives.
db1 = TMP / "v010.db"
shutil.copy(FIX / "db-v010-era.db", db1)
app1 = fresh_app(db1)
c = app1._conn()
reg = rows(c, "SELECT version, name FROM migrations ORDER BY version")
record("v010: registry stamped to current schema version",
       [r[0] for r in reg] == list(range(1, _mig.SCHEMA_VERSION + 1)), str(reg))
record("v010: tasks table renamed away",
       "tasks" not in {r[0] for r in rows(c,
        "SELECT name FROM sqlite_master WHERE type='table'")})
sub_cols = {r[1] for r in rows(c, "PRAGMA table_info(submissions)")}
record("v010: submissions has assignment_id (task_id gone)",
       "assignment_id" in sub_cols and "task_id" not in sub_cols, str(sub_cols))
# the FK must point at assignments, not tasks
sub_fk = {f[3]: f[2] for f in rows(c, "PRAGMA foreign_key_list(submissions)")}
record("v010: submissions FK re-pointed to assignments",
       sub_fk.get("assignment_id") == "assignments", str(sub_fk))
info = {r[1]: r for r in rows(c, "PRAGMA table_info(analyses)")}
record("v010: analyses.raw_markdown NOT NULL relaxed",
       info.get("raw_markdown") and info["raw_markdown"][3] == 0,
       str(info.get("raw_markdown")))
record("v010: era data survives (1 assignment 'Expression écrite (written)')",
       rows(c, "SELECT name FROM assignments WHERE id=1") ==
       [("Expression écrite (written)",)],
       str(rows(c, "SELECT name FROM assignments")))
record("v010: era submission id=1 linked to assignment 1",
       rows(c, "SELECT assignment_id FROM submissions WHERE id=1") == [(1,)],
       str(rows(c, "SELECT assignment_id FROM submissions")))
record("v010: era analysis kept (submission 1, level B1)",
       rows(c, "SELECT overall_level FROM analyses WHERE id=1") == [("B1",)])
record("v010: owner backfill (students owner_id=1)",
       rows(c, "SELECT owner_id FROM students WHERE id=1") == [(1,)],
       str(rows(c, "SELECT id, owner_id FROM students")))
record("v010: kind backfill from name convention",
       rows(c, "SELECT kind FROM assignments WHERE id=1") == [("written",)],
       str(rows(c, "SELECT kind FROM assignments")))
rep1 = verify_db(c)
record("v010: verify() ok", rep1["ok"], str(rep1["blocking"]))
record("v010: verify() registry complete",
       rep1["details"]["registry"].get("complete") is True,
       str(rep1["details"]["registry"]))
# idempotence: second boot = no-op (no new rows, no error)
before = len(rows(c, "SELECT version FROM migrations"))
app1.init_db()
record("v010: re-boot is a no-op (registry row count unchanged)",
       len(rows(c, "SELECT version FROM migrations")) == before ==
       _mig.SCHEMA_VERSION)

# ------------------------------------------------------------------ 2
# v0.2.0 era: current schema, no registry → clean stamp.
db2 = TMP / "v020.db"
shutil.copy(FIX / "db-v020-era.db", db2)
app2 = fresh_app(db2)
c = app2._conn()
record("v020: registry stamped to current schema version",
       [r[0] for r in rows(c, "SELECT version FROM migrations ORDER BY version")]
       == list(range(1, _mig.SCHEMA_VERSION + 1)))
record("v020: data intact (assignment + analysis + owner)",
       rows(c, "SELECT owner_id FROM assignments WHERE id=1") == [(1,)]
       and rows(c, "SELECT overall_level FROM analyses WHERE id=1") == [("B1",)])
record("v020: verify() ok", verify_db(c)["ok"])

# ------------------------------------------------------------------ 3
# Fresh DB: created from scratch, stamped in the same boot.
db3 = TMP / "fresh.db"
app3 = fresh_app(db3)
c = app3._conn()
reg = rows(c, "SELECT version FROM migrations ORDER BY version")
record("fresh: registry stamped to current schema version on first boot",
       [r[0] for r in reg] == list(range(1, _mig.SCHEMA_VERSION + 1)))
rep3 = verify_db(c)
record("fresh: verify() ok", rep3["ok"], str(rep3["blocking"]))

# ------------------------------------------------------------------ 5
# Hand-damaged DB → verify() must detect it with the right classes.
db5 = TMP / "damaged.db"
shutil.copy(FIX / "db-v020-era.db", db5)
dam = fresh_app(db5)
cd = dam._conn()
cd.execute("ALTER TABLE analyses DROP COLUMN ai_matrix_json")  # schema drift
cd.execute("INSERT INTO users (id, username, username_lower, password_hash, "
           "created_at) VALUES (9, 'ghost', 'ghost', 'x', '2026-01-01T00:00:00')")
cd.execute("UPDATE analyses SET submission_id=424242 WHERE id=1")  # orphan
cd.commit()
rep5 = verify_db(cd)
joined = " | ".join(rep5["blocking"] + rep5["warnings"])
record("damaged: verify() NOT ok", not rep5["ok"])
record("damaged: missing column flagged blocking",
       any("ai_matrix_json" in m for m in rep5["blocking"]), str(rep5["blocking"]))
record("damaged: orphan analysis flagged",
       any("orphan" in w for w in rep5["warnings"]), str(rep5["warnings"]))
del joined
# integrity: real FK violation — insert an orphan annotation row (a
# submission that does not exist) with FK enforcement disabled, the way
# a corrupted legacy DB can look. foreign_key_check must catch it.
db5b = TMP / "damaged2.db"
shutil.copy(FIX / "db-v020-era.db", db5b)
dam2 = fresh_app(db5b)
cd2 = dam2._conn()
cd2.execute("PRAGMA foreign_keys=OFF")
cd2.execute("INSERT INTO annotations (submission_id, analysis_id, kind, "
            "span_json, created_at) VALUES (999, 1, 'written', '{}', "
            "'2026-09-01T09:00:00+00:00')")
cd2.execute("PRAGMA foreign_keys=ON")
cd2.commit()
rep5b = verify_db(cd2)
record("damaged2: FK violation blocking",
       not rep5b["ok"] and any("foreign key" in m for m in rep5b["blocking"]),
       str(rep5b["blocking"]))

# ------------------------------------------------------------------ 6
# Registry ahead of the image → boot must refuse.
db6 = TMP / "future.db"
shutil.copy(FIX / "db-v020-era.db", db6)
app6 = fresh_app(db6)
c6 = app6._conn()
c6.execute("INSERT INTO migrations (version, name, applied_at) "
           "VALUES (99, 'some-future', '2031-01-01T00:00:00')")
c6.commit()
refused = False
try:
    app6.init_db()
except RuntimeError as e:
    refused = "NEWER than this application image" in str(e)
record("future: boot refused when registry > image version", refused)

shutil.rmtree(TMP, ignore_errors=True)

print()
if failures:
    print(f"FAILED: {len(failures)} check(s): {failures}")
    sys.exit(1)
print("ALL PASS — test_db_migrations")
sys.exit(0)
