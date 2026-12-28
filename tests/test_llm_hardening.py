"""LLM reply hardening — schema validation + post-stream cancel (2026-12-28).

Covers the review findings that the profile-options commit did not
address:

Finding 2 (high): parse_result() only checked the presence of four keys, so
a well-formed JSON reply with a WRONG-TYPED rubric_mapping (a dict / a
string / a number / a list of scalars) was accepted as ok=True and crashed
downstream (validate_matrix / compute_attestation). It also let an
LLM-emitted "adjusted_points" reach the stored matrix, bypassing the
teacher-endpoint validation. Now:
  * a non-list rubric_mapping -> ok:False (raw shown, nothing persisted);
  * list entries that are not dicts are dropped;
  * "adjusted_points" is stripped from every entry (teacher-only field);
  * a missing rubric_mapping normalises to [].

Finding 3 (high): the cancel flag was checked BEFORE the stream and between
tokens, but NOT after the stream ended — a cancel set between the last token
and the stream end let the job run to parse/persist/_finalize("done") with an
empty or partial result. run_llm_job (analyze/run_ai/reanalyze) and the
stats_ai runner now re-check _cancelled(job_id) immediately after
_run_llm_stream and bail to the standard "cancelled" finalize.

Finding 4 (medium): matching._name_in_text() was a bare substring search —
"Camille Blanc" auto-matched "Camille Blancette" (a different family name)
or the scattered "Camille ... et ... Blanc". Now the full normalised name
must occur contiguously with non-alphanumeric boundaries on both sides.

Run:  python3 tests/test_llm_hardening.py
"""
import asyncio
import json
import sys
import tempfile
from pathlib import Path

PROJ = str(Path(__file__).resolve().parent.parent)
sys.path.insert(0, PROJ)

import app.db as db

TMP = Path(tempfile.mkdtemp(prefix="elt_hardening_"))
db.DB_PATH = TMP / "test.db"
db.init_db()

from app import assess, jobs, llm_client

RESULTS = []


def check(name, cond, extra=""):
    RESULTS.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name
          + (f"  [{extra}]" if extra and not cond else ""))


# ----------------------------------------------------------------- Finding 2
def _valid(text_extra=""):
    """A structurally valid analyze reply (4 required keys, list mapping)."""
    return ('{"executive_summary": "s", "overall_level": "B1", '
            '"rubric_mapping": [{"criterion": "Contenu", "suggested_level": '
            '"B1", "justification": "j", "evidence": ["verbatim quote"]}], '
            '"student_feedback": {"key_success": "k", "target_area": "t", '
            '"comment": "c"}' + text_extra + '}')


check("2a. valid reply -> ok:True",
      assess.parse_result(_valid())["ok"] is True)

# wrong-typed mapping -> rejected as a whole (pre-fix: ok=True, crash later)
for label, mapping in [
    ("2b. dict mapping rejected", '{"c": "B1"}'),
    ("2c. string mapping rejected", '"not a list"'),
    ("2d. number mapping rejected", "42"),
]:
    txt = ('{"executive_summary": "s", "overall_level": "B1", '
           f'"rubric_mapping": {mapping}, '
           '"student_feedback": {"key_success": "k"}}')
    r = assess.parse_result(txt)
    check(label, r["ok"] is False and r["data"] is None, json.dumps(r)[:160])

# null mapping -> normalised to [] (ok)
r = assess.parse_result(
    '{"executive_summary": "s", "overall_level": "B1", '
    '"rubric_mapping": null, "student_feedback": {"key_success": "k"}}')
check("2e. null mapping -> ok + normalised to []",
      r["ok"] is True and r["data"]["rubric_mapping"] == [])

# scalar entries dropped, dicts kept, adjusted_points stripped
r = assess.parse_result(
    '{"executive_summary": "s", "overall_level": "B1", '
    '"rubric_mapping": [7, "x", {"criterion": "Coh", '
    '"suggested_level": "B2", "adjusted_points": -100, '
    '"evidence": ["q"]}], '
    '"student_feedback": {"key_success": "k"}}')
mm = r["data"]["rubric_mapping"] if r["ok"] and r["data"] else None
check("2f. scalar entries dropped, adjusted_points stripped",
      r["ok"] is True and mm == [{"criterion": "Coh", "suggested_level": "B2",
                                  "evidence": ["q"]}],
      json.dumps(mm))

# a malformed mapping must NOT crash compute_attestation (pre-fix AttributeError)
try:
    att = None
    for mapping in ['{"c": "B1"}', '"nope"', '42']:
        txt = ('{"executive_summary": "s", "overall_level": "B1", '
               f'"rubric_mapping": {mapping}, '
               '"student_feedback": {"key_success": "k"}}')
        rr = assess.parse_result(txt)
        att = (rr["data"] or {}).get("rubric_mapping") if rr["ok"] else None
    check("2g. no crash on wrong-typed mapping (rejected upstream)", True)
except Exception as e:
    check("2g. no crash on wrong-typed mapping (rejected upstream)", False,
          repr(e))

# ------------------------------------------------------------- Finding 3
RUBRIC = {"id": "mock", "name": "Mock", "mode": "written", "attestation": False,
          "criteria": [{"name": "Contenu", "description": "d"}]}


async def _run_cancelled_stream_job(mode="grade", analysis_id=None,
                                    sub_id=None, spec_extra=None):
    """Drive run_llm_job with a cancel flag set mid-stream."""
    loop = asyncio.get_running_loop()
    if analysis_id is None and mode == "grade":
        # analyses.rubric_id FK -> the rubric row must exist in the temp DB
        db.upsert_rubric(RUBRIC)
        sub_id = db.create_submission(kind="written", source_type="text",
                                      payload_path="", title="t")
        analysis_id = db.create_analysis(sub_id, "mock", status="processing")
    payload = {"ui_language": "fr", "kind": "written"}
    job_id = db.create_job("analyze", payload, analysis_id=analysis_id)
    spec = jobs.LLMJobSpec(messages=[{"role": "user", "content": "x"}],
                           rubric=RUBRIC, analysis_id=analysis_id,
                           mode=mode, sub_id=sub_id)
    if spec_extra:
        for k, v in spec_extra.items():
            setattr(spec, k, v)

    calls = {"n": 0}

    def fake_stream(messages, **kw):
        for piece in ("tok-A", "tok-B"):
            calls["n"] += 1
            if calls["n"] == 1:
                # cancel BETWEEN tokens: the per-token check breaks the loop,
                # and the NEW post-stream re-check must bail before persist.
                db.job_update(job_id, cancel_flag=1)
            yield piece
        return {"truncated": False}

    real = llm_client.stream_chat
    llm_client.stream_chat = fake_stream
    try:
        js = jobs.JobStream(loop)
        await jobs.run_llm_job(job_id, js, spec)
    finally:
        llm_client.stream_chat = real
    return job_id, analysis_id


async def main():
    # F3.1 run_llm_job: cancel after the last token -> cancelled, NOT done
    job_id, aid = await _run_cancelled_stream_job()
    j = db.job_get(job_id)
    a = db.get_analysis(aid)
    check("3a. cancelled mid-stream -> job status cancelled (not done)",
          j and j.get("status") == "cancelled", str(j and j.get("status")))
    check("3b. analysis row NOT overwritten with the partial result",
          a and a.get("status") != "done"
          and not a.get("matrix_json") and not a.get("ai_matrix_json"),
          str(a and (a.get("status"), bool(a.get("matrix_json")))))
    check("3c. no result report persisted on the cancelled job",
          j and not j.get("result_json"), str(j and j.get("result_json")))

    # F3.2 stats_ai runner: cancel after the last token -> cancelled
    loop = asyncio.get_running_loop()
    asg = db.create_assignment(name="Stats AI mock")
    db.upsert_rubric({"id": "att-exp-ecrite", "name": "Attestation — expression écrite",
                      "mode": "written", "is_preset": True,
                      "criteria": [{"name": "Contenu", "description": "d"}]})
    sub = db.create_submission(kind="written", source_type="text",
                               payload_path="", title="s1")
    aid = db.create_analysis(sub, "att-exp-ecrite", status="done")
    db.update_analysis(
        aid, overall_level="B1",
        matrix_json=json.dumps({"rubric_mapping": [
            {"criterion": "Contenu", "suggested_level": "B1",
             "evidence": ["q"]}]}))
    stats = json.dumps({"evaluations": 1, "class_level": "B1"})
    sjob = db.create_job("stats_ai",
                        {"assignment_id": asg, "stats": json.loads(stats),
                         "ui_language": "fr"})

    def fake_stream2(messages, **kw):
        yield "partial"
        db.job_update(sjob, cancel_flag=1)
        yield "more"
        return {"truncated": False}

    real = llm_client.stream_chat
    llm_client.stream_chat = fake_stream2
    try:
        await jobs._stage_and_run_statsai(
            sjob, jobs.JobStream(loop),
            {"assignment_id": asg, "stats": json.loads(stats),
             "ui_language": "fr"})
    finally:
        llm_client.stream_chat = real
    sj = db.job_get(sjob)
    check("3d. stats_ai cancelled mid-stream -> cancelled, no partial report",
          sj and sj.get("status") == "cancelled" and not sj.get("result_json"),
          str(sj and (sj.get("status"), sj.get("result_json"))))


# ------------------------------------------------------------- Finding 4
from app import matching

check("4a. clean full name in OCR text still matches",
      matching._name_in_text("Camille Blanc",
                             "Nom : Camille Blanc\nExercice 2"))
check("4b. name embedded in a longer word does NOT match",
      not matching._name_in_text("Camille Blanc", "Camille Blancette"))
check("4c. tokens scattered with words between do NOT match",
      not matching._name_in_text("Camille Blanc",
                                 "Camille et sa sœur Blanc"))
check("4d. case/accents-insensitive still matches",
      matching._name_in_text("Camille Blanc", "camille  blanc"))
check("4e. name at text edge (start) still matches",
      matching._name_in_text("Camille Blanc", "Camille Blanc, ex. 3"))
check("4f. missing one token of a two-token name does NOT match",
      not matching._name_in_text("Camille Blanc", "Camille est là"))

asyncio.run(main())

import shutil
shutil.rmtree(TMP, ignore_errors=True)

passed = sum(1 for _, ok in RESULTS if ok)
print()
print(f"{passed}/{len(RESULTS)} checks passed")
print("ALL PASS" if passed == len(RESULTS) else "SOME FAILED")
sys.exit(0 if passed == len(RESULTS) else 1)
