"""feat-eval-language (2026-12-29) — in-process E2E of the report-translation
job, against a MOCK LLM (tests/mock_llm_server.py, routed on the prompt
marker "CURRENT REPORT (JSON to translate):").

The mock echoes back the CURRENT REPORT embedded in the prompt with the prose
fields stamped `TR- …` AND deliberately DRIFTED invariants (every
suggested_level -> C2, evidence replaced, overall_level -> C1,
versus_target -> above, confidence -> low, strong-point quotes -> drifted).
The app's _enforce_translation_invariants must re-anchor ALL of those from
the stored original, so:

  * the prose is "translated" (TR- marker survives in
    executive_summary / justifications / student_feedback.comment /
    strong-points notes),
  * every invariant is byte-stable (levels, evidence, overall_level,
    versus_target, confidence, strong-point quote/type/level, areas
    evidence) -> the /120 attestation score is UNCHANGED after the
    translation,
  * analyses.report_lang + submissions.report_lang are persisted (badge in
    the history list),
  * an INVALID (non-JSON) translation reply FAILS the job and the existing
    report is kept untouched,
  * route guards: 422 unknown target language, 422 no structured report,
    404 unknown analysis, 409 a job already running on this report.

Run:  python3 tests/test_translate_report.py
(In-process: throwaway sqlite + in-process mock LLM. No Whisper, no real
LLM, no network beyond 127.0.0.1 — CI suite, see .github/workflows/ci.yml.)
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

TMP = Path(tempfile.mkdtemp(prefix="elt_translate_"))
import app.db as db
db.DB_PATH = TMP / "test.db"          # temp DB, BEFORE app.main boots it

import app.main as app_main           # create_app() runs init_db on the temp DB
from fastapi.testclient import TestClient

app = app_main.app

RESULTS = []
def check(name, cond, extra=""):
    RESULTS.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name
          + (f"  [{extra}]" if extra and not cond else ""))


def poll_job(client, job_id, timeout=60.0):
    t0 = time.time()
    last = None
    while time.time() - t0 < timeout:
        r = client.get(f"/api/jobs/{job_id}")
        last = r.json()
        if last.get("status") in ("done", "error", "cancelled"):
            return last
        time.sleep(0.2)
    return last


with TestClient(app, raise_server_exceptions=True) as client:
    # --- auth (fresh temp DB: first-user registration) --------------------
    r = client.post("/api/auth/register",
                    json={"username": "tibo", "password": "tibo-tr-pw-1"})
    check("register first user", r.status_code == 200, r.text)

    # --- a custom attestation rubric with known criteria -------------------
    crits = [
        {"name": "Qualité du contenu", "description": "mock description 1"},
        {"name": "Cohérence du discours", "description": "mock description 2"},
        {"name": "Correction morphosyntaxique", "description": "mock description 3"},
        {"name": "Richesse lexicale", "description": "mock description 4"},
    ]
    r = client.post("/api/rubrics", json={
        "name": "Tr Written", "mode": "written", "criteria": crits,
        "attestation": True, "modalite": "expression"})
    check("create custom rubric", r.status_code == 200, r.text)
    rid = r.json()["id"]
    # A2 + A2 + B1 + B2 = 3 + 3 + 5 + 10 = 21 points -> B1 / expression
    mms.DEFAULT_LEVELS = {
        crits[0]["name"]: "A2",
        crits[1]["name"]: "A2",
        crits[2]["name"]: "B1",
        crits[3]["name"]: "B2",
    }

    # =======================================================================
    # 0. a structured report to translate (analyze in FR — the "source" lang)
    # =======================================================================
    r = client.post("/api/analyze", data={
        "kind": "written", "rubric_id": rid, "student_id": 0,
        "written_text": "The mock essay whose report will be translated.",
        "title": "Tr Source", "target_level": "B1", "ui_language": "fr"})
    check("analyze enqueues a job", r.status_code == 200
          and r.json().get("enqueued") is True, r.text[:200])
    a1 = r.json()["analysis"]["id"]
    j1 = r.json()["job_id"]
    job1 = poll_job(client, j1)
    check("analyze job reached done", job1 and job1.get("status") == "done",
          json.dumps(job1)[:300])
    r = client.get(f"/api/analyses/{a1}")
    src = r.json()
    s_mat = src.get("matrix") or {}
    src_levels = [m.get("suggested_level") for m in s_mat.get("rubric_mapping", [])]
    src_ev0 = list((s_mat.get("rubric_mapping") or [{}])[0].get("evidence") or [])
    src_fb = (s_mat.get("student_feedback") or {}).get("comment") or ""
    src_att = src.get("attestation") or {}
    check("source report persisted (levels A2/A2/B1/B2)",
          src_levels == ["A2", "A2", "B1", "B2"], json.dumps(src_levels))
    check("source: grade-mode report_lang persisted (fr)",
          src.get("report_lang") == "fr", json.dumps(src.get("report_lang")))
    # the submission mirror (sub_report_lang) only rides on the LIST endpoint
    # (list_submissions SELECTs both a.report_lang and sub.report_lang so the
    # history list can badge without loading the analysis blob).
    lrow = next((x for x in client.get("/api/analyses").json()
                 if x.get("analysis_id") == a1), {})
    check("source: submission mirrors report_lang (history-list badge)",
          lrow.get("sub_report_lang") == "fr" and lrow.get("report_lang") == "fr",
          json.dumps({k: lrow.get(k) for k in ("report_lang", "sub_report_lang")}))
    check("source: attestation computed (score 21 -> B1)",
          src_att.get("score") == 21 and src_att.get("attestation") == "B1",
          json.dumps({k: src_att.get(k) for k in ("score", "attestation")}))

    # =======================================================================
    # 1. guards on POST /api/analyses/{id}/translate-report
    # =======================================================================
    r = client.post(f"/api/analyses/{a1}/translate-report", json={})
    check("translate: missing language -> 422", r.status_code == 422,
          str(r.status_code))
    r = client.post(f"/api/analyses/{a1}/translate-report",
                    json={"ui_language": "xx"})
    check("translate: unknown language -> 422", r.status_code == 422,
          str(r.status_code))
    r = client.post("/api/analyses/99999/translate-report", json={"ui_language": "en"})
    check("translate: unknown analysis -> 404", r.status_code == 404,
          str(r.status_code))
    # teacher-first skeleton (no LLM run yet, matrix_json = empty skeleton? ->
    # the skeleton DOES have rubric_mapping... so build the 422 case on a
    # deleted/absent matrix instead: the evaluate skeleton has a mapping list,
    # the 422 "no structured report" fires when matrix_json is NULL / invalid.
    r = client.post("/api/evaluate", data={
        "kind": "written", "rubric_id": rid, "student_id": 0,
        "written_text": "Mock essay B (skeleton, no LLM).",
        "title": "Tr Skeleton"})
    check("evaluate enqueues a job", r.status_code == 200
          and r.json().get("enqueued") is True, r.text[:200])
    b1 = r.json()["analysis"]["id"]
    poll_job(client, r.json()["job_id"])
    # a skeleton has a rubric_mapping list (blank levels) -> translatable.
    # The 422 "no structured report" case is an analysis whose matrix_json is
    # absent: simulate it directly with a raw DB row the API can still serve.
    with db.db_tx() as c:
        c.execute("UPDATE analyses SET matrix_json=NULL, raw_markdown='raw only' "
                  "WHERE id=?", (b1,))
        c.commit()
    r = client.post(f"/api/analyses/{b1}/translate-report",
                    json={"ui_language": "en"})
    check("translate: no structured report -> 422", r.status_code == 422,
          str(r.status_code) + " " + r.text[:120])

    # =======================================================================
    # 2. the happy path: translate the FR source report -> EN
    # =======================================================================
    # hold the reply open 1.5 s so the job is DETERMINISTICALLY in-flight when
    # the guard POST lands (the mock sleeps TRANSLATE_DELAY on the reply).
    mms.TRANSLATE_DELAY = 1.5
    mms.TRANSLATE_OVERRIDE = None
    r = client.post(f"/api/analyses/{a1}/translate-report",
                    json={"ui_language": "en"})
    check("translate enqueues a job", r.status_code == 200
          and r.json().get("enqueued") is True, r.text[:200])
    check("translate job kind is 'translate'",
          r.json().get("job_kind") == "translate",
          json.dumps(r.json().get("job_kind")))
    jt = r.json()["job_id"]
    # while the (delayed) reply is in flight a SECOND job is rejected
    time.sleep(0.3)          # let the worker claim + hit the delayed mock
    r2 = client.post(f"/api/analyses/{a1}/translate-report",
                     json={"ui_language": "de"})
    check("translate: a job already running -> 409", r2.status_code == 409,
          str(r2.status_code) + " " + r2.text[:120])
    mms.TRANSLATE_DELAY = 0.0
    jobt = poll_job(client, jt)
    check("translate job reached done", jobt and jobt.get("status") == "done",
          json.dumps(jobt)[:300])

    r = client.get(f"/api/analyses/{a1}")
    t = r.json()
    t_mat = t.get("matrix") or {}
    t_levels = [m.get("suggested_level") for m in t_mat.get("rubric_mapping", [])]
    check("translate: CEFR levels UNCHANGED (invariants re-anchored)",
          t_levels == ["A2", "A2", "B1", "B2"], json.dumps(t_levels))
    check("translate: verbatim evidence UNCHANGED (byte-stable)",
          list((t_mat.get("rubric_mapping") or [{}])[0].get("evidence") or []) == src_ev0
          and all("TR-" not in e for m in t_mat.get("rubric_mapping", [])
                  for e in (m.get("evidence") or [])),
          json.dumps((t_mat.get("rubric_mapping") or [{}])[0].get("evidence")))
    check("translate: overall_level / versus_target / confidence UNCHANGED",
          t_mat.get("overall_level") == s_mat.get("overall_level")
          and t_mat.get("versus_target") == s_mat.get("versus_target")
          and t_mat.get("confidence") == s_mat.get("confidence"),
          json.dumps({k: t_mat.get(k) for k in
                      ("overall_level", "versus_target", "confidence")}))
    check("translate: the /120 attestation score is UNCHANGED",
          (t.get("attestation") or {}).get("score") == src_att.get("score")
          and (t.get("attestation") or {}).get("attestation") == src_att.get("attestation"),
          json.dumps({k: (t.get("attestation") or {}).get(k)
                      for k in ("score", "attestation")}))
    check("translate: prose WAS rewritten (TR- marker in the summary)",
          (t_mat.get("executive_summary") or "").startswith("TR-"),
          (t_mat.get("executive_summary") or "")[:80])
    check("translate: justifications rewritten (TR- marker)",
          all((m.get("justification") or "").startswith("TR-")
              for m in t_mat.get("rubric_mapping", [])),
          json.dumps([m.get("justification") for m in t_mat.get("rubric_mapping", [])]))
    check("translate: student feedback comment rewritten (TR- marker)",
          ((t_mat.get("student_feedback") or {}).get("comment") or "").startswith("TR-"),
          json.dumps((t_mat.get("student_feedback") or {})))
    check("translate: strong-point quote re-anchored (drifted quote discarded)",
          all("TR-" not in (s.get("quote") or "")
              for s in t_mat.get("strong_points", [])),
          json.dumps(t_mat.get("strong_points")))
    check("translate: strong-point note rewritten (prose may be translated)",
          all((s.get("note") or "").startswith("TR-")
              for s in t_mat.get("strong_points", []) if s.get("note")),
          json.dumps(t_mat.get("strong_points")))
    check("translate: analysis report_lang updated to 'en'",
          t.get("report_lang") == "en", json.dumps(t.get("report_lang")))
    lrow2 = next((x for x in client.get("/api/analyses").json()
                  if x.get("analysis_id") == a1), {})
    check("translate: submission mirror updated to 'en' (history badge)",
          lrow2.get("sub_report_lang") == "en" and lrow2.get("report_lang") == "en",
          json.dumps({k: lrow2.get(k) for k in ("report_lang", "sub_report_lang")}))
    check("translate: status back to done, no error",
          t.get("status") == "done" and not (t.get("error") or ""),
          json.dumps(t.get("status")))

    # =======================================================================
    # 3. a DRIFTED-then-invalid reply: the report must be kept untouched
    # =======================================================================
    before = client.get(f"/api/analyses/{a1}").json()
    mms.TRANSLATE_OVERRIDE = "NOT A JSON OBJECT — the model rambled in prose."
    r = client.post(f"/api/analyses/{a1}/translate-report",
                    json={"ui_language": "de"})
    check("translate (invalid reply) enqueues a job", r.status_code == 200
          and r.json().get("enqueued") is True, r.text[:200])
    jb = r.json()["job_id"]
    jobbad = poll_job(client, jb)
    mms.TRANSLATE_OVERRIDE = None   # the worker has consumed the override now
    check("translate (invalid reply) job reached ERROR",
          jobbad and jobbad.get("status") == "error",
          json.dumps(jobbad)[:300])
    check("translate (invalid reply) error explains the report was kept",
          jobbad and "kept unchanged" in (jobbad.get("error") or ""),
          (jobbad or {}).get("error") or "")
    after = client.get(f"/api/analyses/{a1}").json()
    check("translate (invalid reply): the report was KEPT (matrix untouched)",
          (after.get("matrix") or {}) == (before.get("matrix") or {})
          and after.get("report_lang") == "en",
          json.dumps(after.get("report_lang")))
    check("translate (invalid reply): attestation score still unchanged",
          (after.get("attestation") or {}).get("score") == src_att.get("score"),
          json.dumps((after.get("attestation") or {}).get("score")))

    # =======================================================================
    # 4. the prompt actually carried the target language + teacher levels
    # =======================================================================
    translate_reqs = [b for b in mms.REQUEST_LOG
                      if "CURRENT REPORT (JSON to translate):"
                      in mms.user_text_of(b)]
    # exactly TWO mock translate calls: the happy path + the invalid-reply
    # case. The 409 POST is rejected before enqueuing -> no mock call.
    check("mock received the translate prompt (marker routed)",
          len(translate_reqs) == 2, str(len(translate_reqs)))
    tgt = mms.user_text_of(translate_reqs[0])
    check("translate prompt: TARGET LANGUAGE en mandatory",
          "TARGET LANGUAGE: English" in tgt, tgt[:200])
    check("translate prompt: teacher's final levels injected as authority",
          "TEACHER'S FINAL LEVELS" in tgt and "Qualité du contenu: A2" in tgt,
          tgt[:400])
    check("translate prompt: the current report JSON is embedded",
          "CURRENT REPORT (JSON to translate):" in tgt
          and "executive_summary" in tgt, "")

mock.stop()

passed = sum(1 for _, ok in RESULTS if ok)
print()
print(f"{passed}/{len(RESULTS)} checks passed")
print("ALL PASS" if passed == len(RESULTS) else "SOME FAILED")
sys.exit(1 if passed != len(RESULTS) else 0)
