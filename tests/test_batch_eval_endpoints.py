"""Batch-eval lot C (endpoints) — in-process test, LLM + Whisper mocked.

Exercises the two new batch-eval HTTP endpoints against a throwaway DB with
the in-process mock LLM (tests/mock_llm_server.py):

    POST /api/analyze/batch          — file a work INTO A CLASS, no student
    PUT  /api/submissions/{id}/match — bind / re-bind / unbind a student

Covered:
  1. validation (422: missing classroom / missing / unknown assignment /
     no work content);
  2. a batch analyze enqueues + runs to done; the submission is filed with
     student_id NULL + the classroom; it appears in the `unmatched` filter;
     the chained 'match' job runs after the analysis and (mock LLM) produces
     a `suggested` audit WITHOUT auto-linking the student;
  3. an oral batch runs through the same pipeline (Whisper stubbed when the
     model is unavailable);
  4. PUT /match — bind (matched_by=teacher), re-bind, unbind back to the
     awaiting pool, 422 on unknown student, 404 on a foreign submission;
  5. multi-user scoping: user #2 cannot see / batch-analyze user #1's
     classroom.

Run:  python3 tests/test_batch_eval_endpoints.py   (in-process, CI suite)
"""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

PROJ = str(Path(__file__).resolve().parent.parent)
sys.path.insert(0, PROJ)
sys.path.insert(0, PROJ + "/tests")

import mock_llm_server as mms
mock = mms.MockLLMServer().start()
os.environ["BABELGRADE_LLM_BASE"] = mock.base_url
os.environ["BABELGRADE_LLM_MODEL"] = "mock-llm"

# Whisper: use the real offline model when it is cached locally; otherwise
# stub transcribe with a deterministic value (same guard as
# test_media_ownership.py) so the suite stays hermetic in CI.
import app.db as db
db.DB_PATH = Path(tempfile.mkdtemp(prefix="bg_batch_ep_")) / "test.db"
import app.whisper as _whisper
if not _whisper.model_status().get("available"):
    _whisper.transcribe = lambda p, language="en": {
        "text": "Bonjour, je me présente, c'est un enregistrement de test.",
        "language": "fr", "language_probability": 0.9, "duration_s": 1.0,
        "elapsed_s": 0.0, "word_count": 1, "wpm": 0.0, "words": [],
        "segments": [],
    }

import app.main as app_main
from fastapi.testclient import TestClient
from app import auth

app = app_main.app

RESULTS = []


def check(name, cond, extra=""):
    RESULTS.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name
          + (f"  [{extra}]" if extra and not cond else ""))


def poll_job(client, job_id, timeout=90.0):
    t0 = time.time()
    last = None
    while time.time() - t0 < timeout:
        r = client.get(f"/api/jobs/{job_id}")
        last = r.json()
        if last.get("status") in ("done", "error", "cancelled"):
            return last
        time.sleep(0.2)
    return last


def match_jobs(client, sub_id):
    js = client.get("/api/jobs", params={"limit": 200}).json()["jobs"]
    return [j for j in js if j.get("kind") == "match"
            and j.get("submission_id") == sub_id]


with TestClient(app, raise_server_exceptions=True) as c1:
    # --- auth: two users ----------------------------------------------------
    r = c1.post("/api/auth/register",
                json={"username": "tibo", "password": "tibo-test-pw-1"})
    check("register first user (tibo)", r.status_code == 200, r.text)
    uid2 = auth.create_user("marie", "marie-test-pw-1")
    c2 = TestClient(app, raise_server_exceptions=True)
    r = c2.post("/api/auth/login",
                json={"username": "marie", "password": "marie-test-pw-1"})
    check("second user logs in (marie)", r.status_code == 200, r.text)

    # --- tibo's class + subject ---------------------------------------------
    st1 = c1.post("/api/students",
                  json={"name": "Camille Blanc", "classroom": "26/27-LS"})
    check("create student 1", st1.status_code == 200, st1.text)
    sid1 = st1.json()["id"]
    st2 = c1.post("/api/students",
                  json={"name": "Dieu Kofi", "classroom": "26/27-LS"})
    sid2 = st2.json()["id"]
    r = c1.post("/api/assignments", data={"name": "Lot C — devoir"})
    check("create assignment", r.status_code == 200, r.text)
    asg = r.json()
    asg_id = asg["id"]

    # --- 1. validation -------------------------------------------------------
    r = c1.post("/api/analyze/batch", data={
        "kind": "written", "rubric_id": "att-exp-ecrite",
        "written_text": "bonjour le monde", "assignment_id": asg_id})
    check("batch without classroom -> 422", r.status_code == 422, r.text[:160])
    r = c1.post("/api/analyze/batch", data={
        "kind": "written", "rubric_id": "att-exp-ecrite",
        "written_text": "bonjour le monde", "classroom": "26/27-LS"})
    check("batch without assignment -> 422", r.status_code == 422, r.text[:160])
    r = c1.post("/api/analyze/batch", data={
        "kind": "written", "rubric_id": "att-exp-ecrite",
        "written_text": "bonjour le monde", "classroom": "26/27-LS",
        "assignment_id": 999999})
    check("batch with unknown assignment -> 422", r.status_code == 422,
          r.text[:160])
    r = c1.post("/api/analyze/batch", data={
        "kind": "written", "rubric_id": "att-exp-ecrite",
        "classroom": "26/27-LS", "assignment_id": asg_id})
    check("batch with no work content -> 422", r.status_code == 422,
          r.text[:160])

    # --- 2. written batch -> analyze -> chained match -----------------------
    r = c1.post("/api/analyze/batch", data={
        "kind": "written", "rubric_id": "att-exp-ecrite",
        "written_text": "Il fait beau aujourd'hui, donc les habitants sortent "
                        "se promener dans les parcs de la ville.",
        "classroom": "26/27-LS", "assignment_id": asg_id,
        "target_level": "B1", "ui_language": "fr",
        "title": "Lot C — copie écrite"})
    check("written batch accepted", r.status_code == 200
          and r.json().get("enqueued") is True, r.text[:200])
    h = r.json()
    # 2026-12-11: the handle carries the queue position (the batch CTA shows
    # the waiting position IMMEDIATELY — the batch flow does not open the
    # SSE stream whose `meta` event is the only other carrier of queue_pos).
    check("batch handle carries queue_pos (None or a 1-based int)",
          "queue_pos" in h and (h["queue_pos"] is None
                                or isinstance(h["queue_pos"], int)
                                and h["queue_pos"] >= 1),
          json.dumps(h))
    sub_w = h["submission_id"]
    sub = db.get_submission(sub_w)
    check("batch submission has student_id NULL", sub and sub["student_id"] is None,
          json.dumps(sub and sub.get("student_id")))
    check("batch submission is filed with the classroom",
          sub and sub.get("classroom") == "26/27-LS")

    j_an = poll_job(c1, h["job_id"])
    check("batch analyze job reached done",
          j_an and j_an.get("status") == "done", json.dumps(j_an)[:300]
          if j_an else "no job")
    sub = db.get_submission(sub_w)
    check("analyze persisted classroom on the submission",
          sub.get("classroom") == "26/27-LS")

    rows = c1.get("/api/analyses", params={"unmatched": 1}).json()
    check("unmatched filter lists the batch submission",
          any(x["id"] == sub_w for x in rows),
          json.dumps([x["id"] for x in rows]))

    mjobs = match_jobs(c1, sub_w)
    check("exactly one chained 'match' job", len(mjobs) == 1, str(len(mjobs)))
    if mjobs:
        jm = poll_job(c1, mjobs[0]["id"])
        check("match job reached done", jm and jm.get("status") == "done",
              json.dumps(jm)[:200] if jm else "no job")
    sub = db.get_submission(sub_w)
    audit = sub.get("student_match") or {}
    check("match audit written by the AI", audit.get("matched_by") == "ai",
          json.dumps(audit))
    check("match stayed 'suggested' (never auto-linked)",
          audit.get("status") in ("suggested", "ambiguous")
          and audit.get("method") == "llm", json.dumps(audit))
    check("match did NOT link a student", sub.get("student_id") is None,
          json.dumps(sub.get("student_id")))

    # --- 3. oral batch (Whisper real-or-stubbed) -----------------------------
    audio = str(Path(PROJ) / "tests" / "fixtures" / "test_tone.wav")
    with open(audio, "rb") as f:
        r = c1.post("/api/analyze/batch", data={
            "kind": "oral", "rubric_id": "att-exp-orale",
            "classroom": "26/27-LS", "assignment_id": asg_id,
            "target_level": "B1", "ui_language": "fr",
            "title": "Lot C — oral"},
            files={"audio": ("oral-1.wav", f, "audio/wav")})
    check("oral batch accepted", r.status_code == 200
          and r.json().get("enqueued") is True, r.text[:200])
    h2 = r.json()
    sub_o = h2["submission_id"]
    j_oral = poll_job(c1, h2["job_id"], timeout=180.0)
    check("oral batch analyze reached done",
          j_oral and j_oral.get("status") == "done",
          json.dumps(j_oral)[:300] if j_oral else "no job")
    mjobs_o = match_jobs(c1, sub_o)
    if mjobs_o:
        jm2 = poll_job(c1, mjobs_o[0]["id"], timeout=90.0)
        check("oral match job reached done",
              jm2 and jm2.get("status") == "done",
              json.dumps(jm2)[:200] if jm2 else "no job")
    sub_o_row = db.get_submission(sub_o)
    check("oral batch kept student_id NULL",
          sub_o_row.get("student_id") is None,
          json.dumps(sub_o_row.get("student_id")))
    check("oral match audit present (LLM pass, not auto-linked)",
          (sub_o_row.get("student_match") or {}).get("matched_by") == "ai",
          json.dumps(sub_o_row.get("student_match")))

    # --- 4. PUT /api/submissions/{id}/match ----------------------------------
    r = c1.put(f"/api/submissions/{sub_w}/match",
               json={"student_id": sid1, "classroom": "26/27-LS"})
    check("bind a student -> 200", r.status_code == 200, r.text[:200])
    sub = db.get_submission(sub_w)
    check("bind linked the student", sub.get("student_id") == sid1,
          json.dumps(sub.get("student_id")))
    check("bind audit = teacher / matched / confidence 1.0",
          (sub.get("student_match") or {}).get("matched_by") == "teacher"
          and (sub.get("student_match") or {}).get("status") == "matched"
          and (sub.get("student_match") or {}).get("confidence") == 1.0
          and (sub.get("student_match") or {}).get("candidate_name")
          == "Camille Blanc",
          json.dumps(sub.get("student_match")))
    rows = c1.get("/api/analyses", params={"unmatched": 1}).json()
    check("bound submission left the unmatched pool",
          not any(x["id"] == sub_w for x in rows))

    r = c1.put(f"/api/submissions/{sub_w}/match", json={"student_id": sid2})
    sub = db.get_submission(sub_w)
    check("re-bind to another student", sub.get("student_id") == sid2,
          json.dumps(sub.get("student_id")))

    r = c1.put(f"/api/submissions/{sub_w}/match", json={"student_id": None})
    check("unbind -> 200", r.status_code == 200, r.text[:160])
    sub = db.get_submission(sub_w)
    check("unbind cleared the student", sub.get("student_id") is None,
          json.dumps(sub.get("student_id")))
    rows = c1.get("/api/analyses", params={"unmatched": 1}).json()
    check("unbound submission is back in the awaiting pool",
          any(x["id"] == sub_w for x in rows))

    r = c1.put(f"/api/submissions/{sub_w}/match",
               json={"student_id": 424242})
    check("bind unknown student -> 422", r.status_code == 422, r.text[:160])
    r = c2.put(f"/api/submissions/{sub_w}/match", json={"student_id": 1})
    check("match on a FOREIGN submission -> 404", r.status_code == 404,
          r.text[:160])

    # --- 5. multi-user scoping ------------------------------------------------
    r = c2.post("/api/analyze/batch", data={
        "kind": "written", "rubric_id": "att-exp-ecrite",
        "written_text": "un texte de marie", "classroom": "26/27-LS",
        "assignment_id": asg_id})
    check("foreign assignment rejected for user #2 -> 422",
          r.status_code == 422, r.text[:160])
    rows = c2.get("/api/analyses", params={"unmatched": 1}).json()
    check("user #2 does not see user #1's batch rows",
          not any(x["id"] in (sub_w, sub_o) for x in rows),
          json.dumps([x["id"] for x in rows]))

# --- close ------------------------------------------------------------------
failures = [n for n, ok in RESULTS if not ok]
print()
if failures:
    print(f"FAILED: {len(failures)} check(s): {failures}")
    sys.exit(1)
print(f"ALL PASS — test_batch_eval_endpoints (batch-eval lot C, {len(RESULTS)} checks)")
