"""SSE dispatcher regression — terminal + no live stream regime.

Hermetic: uses a throwaway DB via BABELGRADE_DB_PATH, no live server.
The live-stream regime (claim wait + live events + terminal) is covered
end-to-end by test_p2_mock_llm_e2e.py (37/37 checks). This test focuses on
the OTHER dispatcher branch in routes_analyze._job_events: a job that has
already reached a terminal state AND whose in-memory stream has been
dropped (the GC'd case, > 15 min after completion). It must produce the
rebuild-from-DB sequence: `meta` → optional `result` → terminal event.

Run:  /home/tibo/.hermes/hermes-agent/venv/bin/python tests/test_sse_rebuild.py
"""
import json
import sys
import tempfile
from pathlib import Path

PROJ = str(Path(__file__).resolve().parent.parent)
sys.path.insert(0, PROJ)
sys.path.insert(0, PROJ + "/tests")

TMP = Path(tempfile.mkdtemp(prefix="elt_sse_rebuild_"))
import app.db as db  # noqa: E402
db.DB_PATH = TMP / "test.db"

import app.main as app_main  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from app import jobs  # noqa: E402

app = app_main.app
RESULTS = []


def check(name, cond, extra=""):
    RESULTS.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))


def sse_events(resp_lines):
    """Parse SSE text lines into a list of (event, data_dict)."""
    events, ev, data = [], None, []
    for ln in resp_lines:
        ln = ln.rstrip("\n")
        if ln.startswith("event:"):
            ev = ln[len("event:"):].strip()
        elif ln.startswith("data:"):
            data.append(ln[len("data:"):].strip())
        elif ln == "" and ev is not None:
            payload = "\n".join(data)
            try:
                parsed = json.loads(payload) if payload else {}
            except json.JSONDecodeError:
                parsed = {"_raw": payload}
            events.append((ev, parsed))
            ev, data = None, []
    return events


with TestClient(app, raise_server_exceptions=True) as client:
    # First-user registration (temp DB).
    r = client.post("/api/auth/register",
                    json={"username": "tibo", "password": "tibo-test-pw-1"})
    check("register first user", r.status_code == 200, r.text)

    # Owner scoping: every owned row we seed needs owner_id=1, because the
    # TestClient's GET runs inside a request context (owner_var=1) and
    # db.job_get / db.get_analysis apply owner scoping.
    from app.auth import owner_var  # noqa: E402
    octx = owner_var.set(1)
    try:
        # Seed: a custom written rubric + a submission + a DONE analysis.
        crits = [
            {"name": "Contenu", "description": "mock"},
            {"name": "Correction", "description": "mock"},
        ]
        r = client.post("/api/rubrics", json={
            "name": "MockRebuild", "mode": "written", "criteria": crits,
            "attestation": True, "modalite": "expression"})
        check("create rubric", r.status_code == 200, r.text)
        rid = r.json()["id"]

        sub_id = db.create_submission(kind="written", source_type="text",
                                      payload_path="", title="t", language="en")
        analysis_id = db.create_analysis(sub_id, rid, status="done")
        matrix = {"rubric_mapping": [
            {"criterion": "Contenu", "level": "B2",
             "evidence": ["a"], "strengths": [], "gaps": []},
            {"criterion": "Correction", "level": "B1",
             "evidence": ["b"], "strengths": [], "gaps": []},
        ]}
        db.update_analysis(analysis_id, status="done",
                           matrix_json=json.dumps(matrix),
                           raw_markdown="raw")
        job_id = db.create_job("analyze", {"kind": "written"},
                               submission_id=sub_id, analysis_id=analysis_id,
                               owner=1)
        # Put the job in the `done` state, as if the worker had finished it.
        db.job_update(job_id, status="done", finished=True)
        # Drop the in-memory stream (simulate GC after 15 min).
        jobs.drop_stream(job_id)

        # Hit the SSE endpoint for this terminal + no-stream job.
        with client.stream("GET", f"/api/jobs/{job_id}/events") as resp:
            check("GET /events -> 200", resp.status_code == 200,
                  str(resp.status_code))
            lines = list(resp.iter_lines())
    finally:
        owner_var.reset(octx)
    evs = sse_events(lines)
    evnames = [e for e, _ in evs]
    check("rebuild: got a meta event", "meta" in evnames, str(evnames))
    check("rebuild: terminal 'done' delivered", "done" in evnames, str(evnames))
    if "meta" in evnames and "done" in evnames:
        check("rebuild: order meta < done",
              evnames.index("meta") < evnames.index("done"), str(evnames))
    # The rebuild path should emit a `result` event carrying the matrix.
    check("rebuild: result event present", "result" in evnames, str(evnames))
    if "result" in evnames:
        rd = [d for e, d in evs if e == "result"][0]
        check("rebuild: result carries parsed flag",
              rd.get("parsed") is True or "data" in rd, str(rd)[:120])
    # The terminal event data carries the job id + elapsed_s.
    if "done" in evnames:
        dd = [d for e, d in evs if e == "done"][0]
        check("rebuild: done carries job_id", dd.get("job_id") == job_id, str(dd))

passed = sum(1 for _, ok in RESULTS if ok)
print()
print(f"{passed}/{len(RESULTS)} checks passed")
print("ALL PASS" if passed == len(RESULTS) else "SOME FAILED")
sys.exit(0 if passed == len(RESULTS) else 1)
