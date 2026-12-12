"""Test c3 (2026-12-07): transient LLM timeout -> retry in same job row.

In-process (no live LLM, no live server).  Monkey-patches:
  * app.jobs.asyncio.sleep       -> no-op (so backoff 30s/60s is instant)
  * app.jobs._stage_and_run_analyze -> a stub that fails N times then succeeds

Verifies:
  1. run_job retries a transient LLM timeout in the same job row
  2. jobs.retry_count is bumped per attempt
  3. a persistent failure (more failures than the retry budget) still
     lands in status=error with the rich LLM error message
"""
from __future__ import annotations

import asyncio
import os
import shutil
import sys
import tempfile

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# -- Isolate DB (env MUST be set BEFORE `import app.db`: DB_PATH is read at
#    module import time, so monkey-patching after import is too late).
_TMP = tempfile.mkdtemp(prefix="bg_c3_test_")
DB = os.path.join(_TMP, "test.db")
os.environ["BABELGRADE_DB_PATH"] = DB

from app import jobs, db  # noqa: E402
from app import logging_setup  # noqa: E402

logging_setup.setup()


def _fresh_db() -> None:
    if os.path.exists(DB):
        os.remove(DB)
    db.init_db()


# -- Patch the async sleep so backoff is instant
import unittest.mock as mock  # noqa: E402


async def _no_sleep(*_a, **_kw):
    return None


# ---------------------------------------------------------------------------
# Scenario 1: 2 timeouts then success -> job done, retry_count=2
# ---------------------------------------------------------------------------
def scenario_retry_then_succeed() -> None:
    _fresh_db()
    calls = {"n": 0}

    async def fake_analyze(job_id, js, payload):
        calls["n"] += 1
        if calls["n"] <= 2:
            raise RuntimeError(
                "LLM stream timed out after 600s mid-generation "
                "(received 0 chars in 0 chunks before the timeout; "
                "model=qwen38-27b; timeout=900s)")
        jobs._set_phase(job_id, "persisting", js)
        jobs._finalize(job_id, js, "done", report={"ok": True, "attempt": calls["n"]})

    async def main():
        jobs.set_loop(asyncio.get_running_loop())
        jid = db.create_job("analyze", {"kind": "written"}, submission_id=None)
        with mock.patch.object(jobs.asyncio, "sleep", _no_sleep), \
             mock.patch.dict(jobs._RUNNERS, {"analyze": fake_analyze}):
            await jobs.run_job(db.job_get(jid))
        return jid, calls["n"]

    jid, n_calls = asyncio.run(main())
    j = db.job_get(jid)
    assert j["status"] == "done", f"expected done, got {j['status']}"
    assert n_calls == 3, f"expected 3 runner calls, got {n_calls}"
    assert j["retry_count"] == 2, f"expected retry_count=2, got {j['retry_count']}"
    print(f"PASS scenario1: retry-then-succeed (status=done, retry_count=2, calls={n_calls})")
def scenario_persistent_failure() -> None:
    _fresh_db()
    calls = {"n": 0}

    async def fake_analyze_fail(job_id, js, payload):
        calls["n"] += 1
        raise RuntimeError(
            "LLM stream timed out after 900s waiting for a response "
            "(model=qwen38-27b http://127.0.0.1:8078/v1; no tokens received; "
            "timeout=900s)")

    async def main():
        jobs.set_loop(asyncio.get_running_loop())
        jid = db.create_job("analyze", {"kind": "written"}, submission_id=None)
        with mock.patch.object(jobs.asyncio, "sleep", _no_sleep), \
             mock.patch.dict(jobs._RUNNERS, {"analyze": fake_analyze_fail}):
            await jobs.run_job(db.job_get(jid))
        return jid, calls["n"]

    jid, n_calls = asyncio.run(main())
    j = db.job_get(jid)
    assert j["status"] == "error", f"expected error, got {j['status']}"
    # Initial call + 2 retries = 3 total attempts
    assert n_calls == 3, f"expected 3 attempts, got {n_calls}"
    assert j["retry_count"] == 2, f"expected retry_count=2, got {j['retry_count']}"
    assert "timed out" in j["error"], f"rich message lost: {j['error']!r}"
    print(f"PASS scenario2: persistent failure "
          f"(status=error, retry_count=2, attempts={n_calls})")


# ---------------------------------------------------------------------------
# Scenario 3: deterministic ValueError is NOT retried
# ---------------------------------------------------------------------------
def scenario_deterministic_not_retried() -> None:
    _fresh_db()
    calls = {"n": 0}

    async def fake_analyze_deterministic(job_id, js, payload):
        calls["n"] += 1
        raise ValueError("valid rubric_id required")

    async def main():
        jobs.set_loop(asyncio.get_running_loop())
        jid = db.create_job("analyze", {"kind": "written"}, submission_id=None)
        with mock.patch.object(jobs.asyncio, "sleep", _no_sleep), \
             mock.patch.dict(jobs._RUNNERS, {"analyze": fake_analyze_deterministic}):
            await jobs.run_job(db.job_get(jid))
        return jid, calls["n"]

    jid, n_calls = asyncio.run(main())
    j = db.job_get(jid)
    assert j["status"] == "error", f"expected error, got {j['status']}"
    assert n_calls == 1, f"expected 1 attempt (no retry for deterministic), got {n_calls}"
    assert j["retry_count"] == 0, f"expected retry_count=0, got {j['retry_count']}"
    print(f"PASS scenario3: deterministic not retried (attempts={n_calls}, retry_count=0)")


if __name__ == "__main__":
    scenario_retry_then_succeed()
    scenario_persistent_failure()
    scenario_deterministic_not_retried()
    print("\nALL 3 c3 SCENARIOS PASS")
    shutil.rmtree(_TMP, ignore_errors=True)
