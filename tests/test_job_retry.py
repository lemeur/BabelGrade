"""Manual job retry (2026-12-29, feat/job-retry-error).

A job that FINISHED in `error` (or `cancelled`) can be re-run from the Jobs
view: the teacher clicks the ⟳ button, the SAME job row is flipped back to
`queued` (run-specific columns reset) and the scheduler re-runs it with its
stored payload — the runner re-stages idempotently (no new job row, no new
submission/analysis row).

In-process (throwaway DB + mock LLM). The `analyze` runner is stubbed to FAIL
deterministically on its first attempt (a non-transient ValueError, so no 30 s
LLM backoff) and SUCCEED on the second, which lets us prove the whole
error -> retry -> done cycle through the real scheduler + SSE contract.

Run:  /home/tibo/.hermes/hermes-agent/venv/bin/python tests/test_job_retry.py
"""
import json
import os
import sys
import tempfile
import time
import unittest.mock as mock
from pathlib import Path

PROJ = str(Path(__file__).resolve().parent.parent)
sys.path.insert(0, PROJ)
sys.path.insert(0, PROJ + "/tests")

import mock_llm_server as mms  # noqa: E402

# Point the LLM client at the mock BEFORE the app imports it (llm_client reads
# BABELGRADE_LLM_BASE/MODEL at import time).
mock_srv = mms.MockLLMServer().start()
os.environ["BABELGRADE_LLM_BASE"] = mock_srv.base_url
os.environ["BABELGRADE_LLM_MODEL"] = "mock-llm"

TMP = Path(tempfile.mkdtemp(prefix="elt_job_retry_"))
import app.db as db  # noqa: E402
db.DB_PATH = TMP / "test.db"

import app.main as app_main  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from app import jobs  # noqa: E402

app = app_main.app
RESULTS = []


def check(name, cond, extra=""):
    RESULTS.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name
          + (f"  [{extra}]" if extra and not cond else ""))


def poll_job(client, job_id, want, timeout=60.0):
    """GET /api/jobs/{id} until it reaches one of the `want` terminal states."""
    t0 = time.time()
    last = None
    while time.time() - t0 < timeout:
        r = client.get(f"/api/jobs/{job_id}")
        last = r.json()
        if last.get("status") in want:
            return last
        time.sleep(0.2)
    return last


attempts = {"analyze": 0}


async def fake_analyze(job_id, js, payload):
    attempts["analyze"] += 1
    if attempts["analyze"] == 1:
        # Non-transient deterministic failure -> no 30s/60s LLM backoff, and
        # run_job finalizes 'error' + marks the linked analysis 'error'.
        raise ValueError("deterministic first-attempt failure (mock)")
    jobs._set_phase(job_id, "persisting", js)
    jobs._finalize(job_id, js, "done",
                   report={"ok": True, "attempt": attempts["analyze"],
                           "data": {"overall_level": "B1"}})


with mock.patch.dict(jobs._RUNNERS, {"analyze": fake_analyze}), \
        TestClient(app, raise_server_exceptions=True) as client:
    # --- auth --------------------------------------------------------------
    r = client.post("/api/auth/register",
                    json={"username": "tibo", "password": "tibo-test-pw-1"})
    check("register first user", r.status_code == 200, r.text)

    # --- a custom written attestation rubric -------------------------------
    crits = [
        {"name": "Qualité du contenu", "description": "mock description 1"},
        {"name": "Cohérence du discours", "description": "mock description 2"},
    ]
    r = client.post("/api/rubrics", json={
        "name": "Mock Written", "mode": "written", "criteria": crits,
        "attestation": True, "modalite": "expression"})
    check("create custom rubric", r.status_code == 200, r.text)
    rid = r.json()["id"]

    # =======================================================================
    # 1. Enqueue an analyze job that fails deterministically -> error
    # =======================================================================
    r = client.post("/api/analyze", data={
        "kind": "written", "rubric_id": rid, "student_id": 0,
        "written_text": "The weather in Paris has been surprisingly mild "
                        "this autumn, which the residents have welcomed.",
        "title": "Retry Essay", "target_level": "B1", "ui_language": "fr"})
    check("analyze enqueues a job", r.status_code == 200
          and r.json().get("enqueued") is True, r.text[:200])
    handle = r.json()
    jid = handle["job_id"]
    aid = handle["analysis"]["id"]

    jerr = poll_job(client, jid, {"error"})
    check("first attempt lands in status=error",
          jerr and jerr.get("status") == "error", json.dumps(jerr)[:300])
    check("error carries the deterministic message",
          jerr and "deterministic first-attempt failure" in (jerr.get("error") or ""),
          jerr.get("error"))
    check("failed attempt did not auto-retry (retry_count=0)",
          jerr and jerr.get("retry_count") == 0, json.dumps(jerr.get("retry_count")))

    r = client.get(f"/api/analyses/{aid}")
    arow = r.json()
    check("linked analysis marked 'error' after the failure",
          arow.get("status") == "error", json.dumps(arow.get("status")))

    # =======================================================================
    # 2. Guard rails: 404 unknown, 409 not-terminal
    # =======================================================================
    r = client.post("/api/jobs/999999/retry")
    check("retry unknown job -> 404", r.status_code == 404, str(r.status_code))

    # =======================================================================
    # 3. Retry the failed job -> re-queued, re-run, done
    # =======================================================================
    r = client.post(f"/api/jobs/{jid}/retry")
    check("retry returns 200 + status=queued",
          r.status_code == 200 and r.json().get("status") == "queued", r.text)

    jdone = poll_job(client, jid, {"done", "error"})
    check("re-run reaches status=done (success on 2nd attempt)",
          jdone and jdone.get("status") == "done", json.dumps(jdone)[:300])
    check("the re-run reused the SAME job id", jdone and jdone.get("id") == jid,
          json.dumps(jdone.get("id")))
    check("re-run reset retry_count to 0 (fresh run)",
          jdone and jdone.get("retry_count") == 0, json.dumps(jdone.get("retry_count")))
    check("runner was invoked exactly twice (fail + success)",
          attempts["analyze"] == 2, str(attempts["analyze"]))

    jrow = db.job_get(jid) or {}
    try:
        jres = json.loads(jrow["result_json"]) if jrow.get("result_json") else None
    except (json.JSONDecodeError, TypeError):
        jres = None
    check("re-run persisted a result report on the job row",
          jrow.get("status") == "done" and isinstance(jres, dict)
          and jres.get("data", {}).get("overall_level") == "B1",
          json.dumps({k: jrow.get(k) for k in ("status", "elapsed_s")}))

    # The linked analysis is back to processing, then done after the re-run.
    r = client.get(f"/api/analyses/{aid}")
    arow2 = r.json()
    check("linked analysis no longer 'error' after retry",
          arow2.get("status") != "error", json.dumps(arow2.get("status")))

    # =======================================================================
    # 4. A done job is NOT retryable -> 409
    # =======================================================================
    r = client.post(f"/api/jobs/{jid}/retry")
    check("retry a done job -> 409", r.status_code == 409,
          f"{r.status_code} {r.text[:120]}")

mock_srv.stop()

passed = sum(1 for _, ok in RESULTS if ok)
print()
print(f"{passed}/{len(RESULTS)} checks passed")
print("ALL PASS" if passed == len(RESULTS) else "SOME FAILED")
sys.exit(0 if passed == len(RESULTS) else 1)
