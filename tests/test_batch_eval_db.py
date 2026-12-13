"""Batch-eval lot A (DB) — in-process test.

Exercises, against a fresh DB and the v0.2.0-era fixture (tests/fixtures/):
  1. fresh DB — registry reaches v2, `submissions.classroom` +
     `student_match_json` columns exist.
  2. v0.2.0-era DB (registry v1) — boot converges: migration v2 adds the two
     additive columns and stamps the registry to v2; data survives.
  3. idempotence — a second init_db() boot applies nothing.
  4. CRUD — create_submission(classroom=, student_match=) persists both;
     get_submission parses student_match; list_submissions exposes the parsed
     `student_match` + `unmatched` flag + COALESCEd classroom; the
     `unmatched` filter and the classroom-prefix filter (on a student-less
     submission) work.
  5. apply_student_match — binds a student + writes the audit; a None
     student_id unlinks back to the awaiting pool.

Run:  python3 tests/test_batch_eval_db.py   (in-process, CI suite)
"""
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TMP = Path(tempfile.mkdtemp(prefix="bg_batch_db_"))
FIX = ROOT / "tests" / "fixtures"

import app.db as db
from app.db import migrations as _mig


def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name
          + (f"  [{extra}]" if extra and not cond else ""))
    return cond


def fresh_app(db_file: Path):
    """Point the app package at db_file and run a clean init_db()."""
    db.DB_PATH = db_file
    db._local = __import__("threading").local()
    db.init_db()
    return db


def col_names(app, table):
    return {r[1] for r in app._conn().execute(f"PRAGMA table_info({table})")}


ok = True
failures = []


def record(name, cond, extra=""):
    global ok
    if not check(name, cond, extra):
        ok = False
        failures.append(name)


# ---------------------------------------------------------------- 1. fresh
db_f = TMP / "fresh.db"
app1 = fresh_app(db_f)
cols = col_names(app1, "submissions")
record("fresh: submissions.classroom column", "classroom" in cols, str(cols))
record("fresh: submissions.student_match_json column",
       "student_match_json" in cols)
reg = [r[0] for r in app1._conn()
       .execute("SELECT version FROM migrations ORDER BY version")]
# Schema is forward-migrated to the current SCHEMA_VERSION on every boot —
# lot A only asserts that the v2 migration is part of the applied set.
record("fresh: registry stamped through v2",
       _mig.SCHEMA_VERSION in reg and 2 in reg, str(reg))

# ---------------------------------------------------------------- 2. v0.2.0 era
db_e = TMP / "era.db"
shutil.copy(FIX / "db-v020-era.db", db_e)
app2 = fresh_app(db_e)
cols2 = col_names(app2, "submissions")
record("era: v2 migration added the two columns",
       {"classroom", "student_match_json"} <= cols2, str(sorted(cols2)))
reg2 = [r[0] for r in app2._conn()
        .execute("SELECT version FROM migrations ORDER BY version")]
# The v0.2.0-era base (registry [1]) must converge forward to the CURRENT
# schema version on boot — v2 (lot A's columns) included. Assert dynamically
# so future migrations don't stale this suite (same convention as
# test_db_restore.py, which uses SCHEMA_VERSION rather than a hard-coded list).
record("era: registry converges to the current schema version",
       reg2 == list(range(1, _mig.SCHEMA_VERSION + 1)), str(reg2))
# era data survives (the fixture's submissions are intact)
n_subs = app2._conn().execute(
    "SELECT COUNT(*) FROM submissions").fetchone()[0]
record("era: pre-existing submissions intact", n_subs > 0, f"n={n_subs}")

# ---------------------------------------------------------------- 3. idempotence
applied_now = _mig.apply_migrations(app2._conn())
record("idempotent: second boot applies nothing", applied_now == [],
       str(applied_now))

# ---------------------------------------------------------------- 4. CRUD
app3 = fresh_app(TMP / "crud.db")
st1 = app3.create_student(name="Camille Blanc", classroom="26/27-LS")
st2 = app3.create_student(name="Dieu Kofi", classroom="26/27-LS")
asg = app3.create_assignment(name="Expression écrite — devoir maison")

match = {
    "status": "suggested", "method": "heuristic", "confidence": 0.86,
    "candidate_name": "Camille Blanc", "suggested_student_id": st1,
    "alternatives": [], "evidence": "nom lisible en haut de la page 1",
    "matched_by": "ai",
}
sub_a = app3.create_submission(
    kind="written", source_type="pending", payload_path="",
    title="Batch copy 1", student_id=None, assignment_id=asg,
    classroom="26/27-LS", student_match=match)
sub_b = app3.create_submission(
    kind="oral", source_type="pending", payload_path="",
    title="Batch oral 1", student_id=st2, assignment_id=asg,
    classroom="26/27-LS")

got = app3.get_submission(sub_a)
record("crud: get_submission parses student_match",
       got["student_match"] == match, str(got.get("student_match")))
record("crud: get_submission exposes filed classroom",
       got["classroom"] == "26/27-LS")
record("crud: student-less submission has no student_name",
       got["student_name"] in (None, ""), repr(got["student_name"]))

rows = app3.list_submissions(assignment_id=asg)
record("crud: list exposes student_match + unmatched on every row",
       all("student_match" in r and "unmatched" in r for r in rows))
by_id = {r["id"]: r for r in rows}
record("crud: unmatched flag set only on the student-less row",
       by_id[sub_a]["unmatched"] is True and by_id[sub_b]["unmatched"] is False)
record("crud: classroom fallback = filed classroom when no student",
       by_id[sub_a]["classroom"] == "26/27-LS")
record("crud: classroom fallback = student's class when linked",
       by_id[sub_b]["classroom"] == "26/27-LS")

only_unmatched = app3.list_submissions(unmatched=True)
record("crud: unmatched filter returns only the student-less rows",
       [r["id"] for r in only_unmatched] == [sub_a], str([r["id"] for r in only_unmatched]))

cls_filtered = app3.list_submissions(classroom_prefix="26/27")
record("crud: classroom-prefix filter matches BOTH filed-class and linked rows",
       {r["id"] for r in cls_filtered} == {sub_a, sub_b},
       str(sorted(r["id"] for r in cls_filtered)))

# ---------------------------------------------------------------- 5. apply_student_match
app3.apply_student_match(sub_a, st1, {
    "status": "matched", "method": "teacher", "confidence": 1.0,
    "candidate_name": "Camille Blanc", "suggested_student_id": st1,
    "alternatives": [], "evidence": "confirmé par l'enseignant",
    "matched_by": "teacher",
})
g2 = app3.get_submission(sub_a)
record("apply: student_id bound", g2["student_id"] == st1, repr(g2["student_id"]))
record("apply: audit written with matched_by teacher",
       g2["student_match"]["matched_by"] == "teacher"
       and g2["student_match"]["status"] == "matched")
record("apply: row no longer 'unmatched' in the list",
       not app3.list_submissions(unmatched=True)
       or all(r["id"] != sub_a for r in app3.list_submissions(unmatched=True)))

# unlink back to the pool
app3.apply_student_match(sub_a, None, None, classroom=None)
g3 = app3.get_submission(sub_a)
record("apply: None unlinks the student", g3["student_id"] is None,
       repr(g3["student_id"]))
record("apply: unlink keeps it in the awaiting pool",
       any(r["id"] == sub_a for r in app3.list_submissions(unmatched=True)))

shutil.rmtree(TMP, ignore_errors=True)

print()
if failures:
    print(f"FAILED: {len(failures)} check(s): {failures}")
    sys.exit(1)
print("ALL PASS — test_batch_eval_db (batch-eval lot A)")
