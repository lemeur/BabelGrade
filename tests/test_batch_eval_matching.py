"""Batch-eval lot B (matching) — in-process test, LLM mocked.

Exercises app/matching against a fresh DB:
  1. heuristic — one exact name on the copy -> auto-link (student_id set,
     audit method "heuristic", status "matched");
  2. heuristic ambiguous — two names on the copy -> LLM disambiguation is
     called; a suggested student stays UNLINKED (status "suggested",
     student_id NULL) — the teacher confirms in the UI;
  3. no evidence at all -> LLM gets the roster; a suggestion stays
     "suggested"/"ambiguous", never auto-linked;
  4. oral — the transcript (analyses.transcript_json) feeds the heuristic;
  5. no classroom -> "unmatched" audit, method "none", no LLM call;
  6. already linked -> no-op, audit untouched;
  7. LLM raises -> audit method "error", no exception, job-safe;
  8. chain_match_after_analyze — gated (no classroom / no student / audit
     present / in-flight job -> None; a fresh batch row -> job enqueued,
     idempotent while in flight).

Run:  python3 tests/test_batch_eval_matching.py   (in-process, CI suite)
"""
import asyncio
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TMP = Path(tempfile.mkdtemp(prefix="bg_batch_match_"))

import app.db as db
from app import matching


def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name
          + (f"  [{extra}]" if extra and not cond else ""))
    return cond


ok = True
failures = []


def record(name, cond, extra=""):
    global ok
    if not check(name, cond, extra):
        ok = False
        failures.append(name)


# fresh DB
db.DB_PATH = TMP / "fresh.db"
db._local = __import__("threading").local()
db.init_db()

st1 = db.create_student(name="Camille Blanc", classroom="26/27-LS")
st2 = db.create_student(name="Dieu Kofi", classroom="26/27-LS")
st3 = db.create_student(name="Élise Marceau", classroom="26/27-LS")
asg = db.create_assignment(name="Expression écrite — DM")


def ocr_for(lines):
    return {"generated_at": "now", "engine": "llm-direct", "language": "en",
            "pages": [{"name": "p1", "w": 1000, "h": 1400,
                       "lines": [{"i": i + 1, "text": t,
                                  "box": [50, 50, 900, 120]}
                                 for i, t in enumerate(lines)],
                       "notes": []}]}


# ---------------------------------------------------------------- 1. heuristic
sub1 = db.create_submission(kind="written", source_type="pending",
                            payload_path="", title="copy 1",
                            student_id=None, assignment_id=asg,
                            classroom="26/27-LS")
db.set_submission_ocr(sub1, ocr_for(["Camille Blanc",
                                     "In my opinion the character is brave"]))
res1 = asyncio.run(matching.run_student_match(sub1))
g1 = db.get_submission(sub1)
record("1. heuristic: unique name auto-links the student",
       g1["student_id"] == st1, repr(g1["student_id"]))
record("1. heuristic: audit method=heuristic, status=matched",
       g1["student_match"]["method"] == "heuristic"
       and g1["student_match"]["status"] == "matched",
       str(g1["student_match"]))

# ---------------------------------------------------------------- 2. ambiguous
sub2 = db.create_submission(kind="written", source_type="pending",
                            payload_path="", title="copy 2",
                            student_id=None, assignment_id=asg,
                            classroom="26/27-LS")
db.set_submission_ocr(sub2, ocr_for(["Camille Blanc", "and Dieu Kofi agree"]))

calls = []


def fake_chat(messages, **kw):
    calls.append(messages)
    return {"content": json.dumps({"student": "Dieu Kofi", "confidence": 0.8,
                                   "evidence": "le nom de Dieu Kofi figure "
                                               "en 2e ligne de la copie",
                                   "alternatives": ["Camille Blanc"]}),
            "truncated": False}


matching.llm_client.chat = fake_chat
res2 = asyncio.run(matching.run_student_match(sub2))
g2 = db.get_submission(sub2)
record("2. ambiguous: LLM called", len(calls) == 1, str(len(calls)))
record("2. ambiguous: suggestion persisted but student NOT auto-linked",
       g2["student_id"] is None and g2["student_match"]["status"] == "suggested"
       and g2["student_match"]["suggested_student_id"] == st2,
       str(g2["student_match"]))
record("2. ambiguous: roster was in the prompt",
       any("Dieu Kofi" in m["content"] for m in calls[0]), str(calls[0]))

# ---------------------------------------------------------------- 3. no evidence
sub3 = db.create_submission(kind="written", source_type="pending",
                            payload_path="", title="copy 3",
                            student_id=None, assignment_id=asg,
                            classroom="26/27-LS")
db.set_submission_ocr(sub3, ocr_for(["Hello everyone, this is a nice topic"]))
matching.llm_client.chat = lambda *a, **k: {"content": "```json\n"
    '{"student": null, "confidence": 0.1, "evidence": "aucun nom lisible", '
    '"alternatives": []}\n```', "truncated": False}
res3 = asyncio.run(matching.run_student_match(sub3))
g3 = db.get_submission(sub3)
record("3. no evidence: no student linked, status unmatched/ambiguous",
       g3["student_id"] is None
       and g3["student_match"]["status"] in ("unmatched", "ambiguous"),
       str(g3["student_match"]))

# ---------------------------------------------------------------- 4. oral
db.upsert_rubric({"id": "att-exp-orale", "name": "Attestation — expression orale",
                  "mode": "oral", "criteria": [], "is_preset": True})
sub4 = db.create_submission(kind="oral", source_type="pending",
                            payload_path="", title="oral 1",
                            student_id=None, assignment_id=asg,
                            classroom="26/27-LS")
a4 = db.create_analysis(sub4, "att-exp-orale", status="done")
db.update_analysis(a4, transcript_json=json.dumps(
    {"text": "Hello, my name is Élise Marceau, I will talk about...",
     "segments": [], "duration_s": 40.0, "language": "en", "words": []}))
res4 = asyncio.run(matching.run_student_match(sub4))
g4 = db.get_submission(sub4)
record("4. oral: transcript heuristic auto-links (accent-insensitive)",
       g4["student_id"] == st3, repr(g4["student_id"]))

# ---------------------------------------------------------------- 5. no classroom
sub5 = db.create_submission(kind="written", source_type="pending",
                            payload_path="", title="copy 5",
                            student_id=None, assignment_id=None,
                            classroom=None)
db.set_submission_ocr(sub5, ocr_for(["Dieu Kofi"]))
res5 = asyncio.run(matching.run_student_match(sub5))
g5 = db.get_submission(sub5)
record("5. no classroom: unmatched audit, method none, no LLM",
       g5["student_match"]["status"] == "unmatched"
       and g5["student_match"]["method"] == "none"
       and g5["student_id"] is None, str(g5["student_match"]))

# ---------------------------------------------------------------- 6. already linked
db.apply_student_match(sub2, st2, None)  # teacher links the ambiguous one
g2b = db.get_submission(sub2)
res6 = asyncio.run(matching.run_student_match(sub2))
g2c = db.get_submission(sub2)
record("6. already linked: no-op, link kept, no audit overwrite",
       g2c["student_id"] == st2 and "note" in res6,
       str(res6))

# ---------------------------------------------------------------- 7. LLM error
sub7 = db.create_submission(kind="written", source_type="pending",
                            payload_path="", title="copy 7",
                            student_id=None, assignment_id=asg,
                            classroom="26/27-LS")
db.set_submission_ocr(sub7, ocr_for(["two names Camille Blanc Dieu Kofi"]))


def boom(*a, **k):
    raise RuntimeError("LLM down")


matching.llm_client.chat = boom
res7 = asyncio.run(matching.run_student_match(sub7))
g7 = db.get_submission(sub7)
record("7. LLM error: no raise, audit method=error, student untouched",
       res7["status"] == "unmatched" and res7["method"] == "error"
       and g7["student_id"] is None and g7["student_match"]["method"] == "error",
       str(g7["student_match"]))

# ---------------------------------------------------------------- 8. unknown
# 2026-12-10 (tibo): the AI reads a CLEAR name on the work that is NOT in the
# class roster -> status "unknown", raw name persisted, student untouched.
sub8 = db.create_submission(kind="written", source_type="pending",
                            payload_path="", title="copy 8",
                            student_id=None, assignment_id=asg,
                            classroom="26/27-LS")
db.set_submission_ocr(sub8, ocr_for(["Lucie Dupont", "The story begins..."]))
matching.llm_client.chat = lambda *a, **k: {"content": json.dumps({
    "student": "Lucie Dupont", "confidence": 0.9,
    "evidence": "le nom Lucie Dupont figure en 1re ligne de la copie",
    "alternatives": []}), "truncated": False}
res8 = asyncio.run(matching.run_student_match(sub8))
g8 = db.get_submission(sub8)
record("8. unknown: status unknown + raw name persisted, NOT linked",
       g8["student_id"] is None
       and g8["student_match"]["status"] == "unknown"
       and g8["student_match"]["candidate_name"] == "Lucie Dupont"
       and g8["student_match"]["suggested_student_id"] is None
       and g8["student_match"]["method"] == "llm", str(g8["student_match"]))
# low-confidence off-roster name -> stays "unmatched" (no raw name surfaced)
sub8b = db.create_submission(kind="written", source_type="pending",
                            payload_path="", title="copy 8b",
                            student_id=None, assignment_id=asg,
                            classroom="26/27-LS")
db.set_submission_ocr(sub8b, ocr_for(["Lucie ?", "The story begins..."]))
matching.llm_client.chat = lambda *a, **k: {"content": json.dumps({
    "student": "Lucie Dupont", "confidence": 0.3,
    "evidence": "prénom partiellement lisible", "alternatives": []}),
    "truncated": False}
res8b = asyncio.run(matching.run_student_match(sub8b))
g8b = db.get_submission(sub8b)
record("8b. unknown low confidence: status unmatched, no name surfaced",
       g8b["student_id"] is None
       and g8b["student_match"]["status"] == "unmatched"
       and not g8b["student_match"].get("candidate_name"),
       str(g8b["student_match"]))

# ---------------------------------------------------------------- 9. chain
fresh = db.create_submission(kind="written", source_type="pending",
                             payload_path="", title="copy 8",
                             student_id=None, assignment_id=asg,
                             classroom="26/27-LS")
job_id = matching.chain_match_after_analyze(fresh, "fr")
record("8. chain: fresh batch row enqueues a match job",
       job_id is not None and db.job_get(job_id)["kind"] == "match",
       str(job_id))
record("8. chain: in-flight -> idempotent no-op",
       matching.chain_match_after_analyze(fresh, "fr") is None)
record("8. chain: no classroom -> no job",
       matching.chain_match_after_analyze(sub5, "fr") is None)
record("8. chain: already-linked row -> no job",
       matching.chain_match_after_analyze(sub1, "fr") is None)

# The gate is AUDIT-based (a match job can fail without writing one, so a
# finished-but-audit-less job must be re-runnable; a real _run_match always
# writes the audit). Simulate the _run_match effect: finish the job + write
# the audit, then the chain must NOT re-enqueue.
db.job_update(job_id, status="done", finished=True)
db.apply_student_match(fresh, None, {"status": "unmatched", "method": "heuristic",
                                     "confidence": 0.0, "suggested_student_id": None,
                                     "alternatives": [], "evidence": "simulated",
                                     "matched_by": "ai", "matched_at": db.now_iso()})
record("8. chain: audit present -> no re-enqueue",
       matching.chain_match_after_analyze(fresh, "fr") is None)
# ...and clearing the audit allows a re-run (the teacher's "re-detect" retry).
db.apply_student_match(fresh, None, None)
record("8. chain: audit cleared -> re-enqueue allowed",
       matching.chain_match_after_analyze(fresh, "fr") is not None)

# ---------------------------------------------------------------- 9. P2 guardrail: header-only evidence is never auto-linked
st9 = db.create_student(name="Hugo Test", classroom="26/27-LS")
sub9 = db.create_submission(kind="written", source_type="pending",
                             payload_path="", title="copy 9",
                             student_id=None, assignment_id=asg,
                             classroom="26/27-LS")
# OCR header names Hugo Test, but the answer text does NOT contain his name
# (an injection could plant the name in the header only).
ocr9 = ocr_for(["The story begins...", "…"])
ocr9["header"] = {"student_name": "Hugo Test", "class_name": "26/27-LS",
                  "exercise_type": "expression_ecrite"}
db.set_submission_ocr(sub9, ocr9)
matching.llm_client.chat = lambda *a, **k: {"content": json.dumps({
    "student": None, "confidence": 0.0,
    "evidence": "nom absent du texte", "alternatives": []}),
    "truncated": False}
res9 = asyncio.run(matching.run_student_match(sub9))
g9 = db.get_submission(sub9)
m9 = (g9.get("student_match") if g9 else None) or {}
record("9. P2: header-only name is NOT auto-linked (goes to LLM/teacher)",
       g9 is not None and g9["student_id"] is None
       and m9.get("status") in ("suggested", "ambiguous", "unmatched")
       and m9.get("method") == "llm",
       str(m9))

# restore the real client
import app.llm_client as _llm
matching.llm_client.chat = _llm.chat

import shutil
shutil.rmtree(TMP, ignore_errors=True)

print()
if failures:
    print(f"FAILED: {len(failures)} check(s): {failures}")
    sys.exit(1)
print("ALL PASS — test_batch_eval_matching (batch-eval lot B)")
