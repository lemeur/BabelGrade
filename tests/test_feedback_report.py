"""Student feedback report (2026-12-30, feat/feedback-report-pdf) —
in-process test (CI suite).

Covers the DIFFUSE-TO-STUDENT feedback report:
  * migration v10 — schema version 10, analyses.feedback_report_json present;
  * prefill — GET merges the AI draft (exec summary / student_feedback
    comment / strong points / areas) + the LIVE per-criterion grid
    (re-derived from the stored validated attestation, never stored);
  * save — PUT persists the teacher's edited text (per field), the grid
    stays re-derived; validation caps (422 on bad types / oversized);
  * reset — DELETE clears the saved text back to the AI prefill;
  * PDF — GET .pdf renders the saved report via PyMuPDF Story (A4, labels
    in the report language), owner-scoped;
  * multi-user — a second account cannot read/save/export a foreign report.

Run:  python3 tests/test_feedback_report.py   (in-process, CI suite)
"""
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import mock_llm_server as mms
mock = mms.MockLLMServer().start()
import os
os.environ["BABELGRADE_LLM_BASE"] = mock.base_url
os.environ["BABELGRADE_LLM_MODEL"] = "mock-llm"

TMP = Path(tempfile.mkdtemp(prefix="bg_fr_"))
import app.db as db
db.DB_PATH = TMP / "test.db"

import app.config as cfg
cfg.UPLOAD_DIR = TMP / "uploads"
cfg.UPLOAD_DIR.mkdir(parents=True)

import app.main as app_main
from fastapi.testclient import TestClient
import app.auth as auth
import app.db.migrations as mig

app = app_main.app
RESULTS = []


def check(name, cond, extra=""):
    RESULTS.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name
          + (f"  [{extra}]" if extra and not cond else ""))


client = TestClient(app, raise_server_exceptions=True)

# --- user A ---------------------------------------------------------------
r = client.post("/api/auth/register", json={"username": "tibo",
                                            "password": "pw-a-123"})
check("A register -> 200", r.status_code == 200, r.text[:200])

rub = client.get("/api/rubrics/att-exp-ecrite").json()
crit = [c["name"] for c in rub["criteria"]]
levels = ["B1", "B1", "B2", "B2"]          # -> expression score 5+5+10+10 = 30
mapping = [{"criterion": n, "suggested_level": lv,
            "justification": "j", "evidence": ["v"]} for n, lv in zip(crit, levels)]
matrix = {
    "executive_summary": "AI EXEC SUMMARY: consistent B1 written work.",
    "overall_level": "B1", "versus_target": "n/a", "confidence": "high",
    "strong_points": [
        {"quote": "In my opinion, online learning has many advantages.",
         "type": "task", "level": "B1",
         "note": "Answers all the instructions clearly."},
        {"quote": "The author explains the benefits of remote work.",
         "type": "cohesion", "level": "B1", "note": ""},
    ],
    "areas_for_improvement": [
        {"pattern": "subject-verb agreement slips", "domain": "morphosyntax",
         "evidence": ["she growing up", "her actions is created"]},
    ],
    "rubric_mapping": mapping,
    "student_feedback": {"key_success": "a", "target_area": "b",
                         "comment": "AI FEEDBACK: solid work, keep going."},
}

stu = client.post("/api/students",
                  json={"name": "Camille Blanc",
                        "classroom": "26/27-LMY-8"}).json()
# Seed the analysis DIRECTLY in the DB (no LLM job, no race): the feedback
# report feature only reads the stored matrix + attestation.
# owner_var is normally set per-request by the auth gate; when we insert rows
# straight through db.* we must set it to user A (id 1) or they land
# owner_id=NULL and are invisible to A's scoped reads (404).
auth.owner_var.set(1)
sub = db.create_submission(kind="written", source_type="text",
                           payload_path="My written work text.",
                           title="FR PROBE", student_id=stu["id"],
                           classroom="26/27-LMY-8")
aid = db.create_analysis(sub, "att-exp-ecrite")
db.update_analysis(aid, status="done",
                   matrix_json=json.dumps(matrix, ensure_ascii=False),
                   overall_level="B1",
                   feedback=json.dumps(matrix["student_feedback"],
                                       ensure_ascii=False),
                   validated_at=db.now_iso(),
                   report_lang="fr")
sid = sub
auth.owner_var.set(None)          # back to no owner (requests set their own)
check("seeded analysis done+validated",
      db.get_analysis(aid).get("status") == "done"
      and db.get_analysis(aid).get("validated_at"))

# --- 1. schema ------------------------------------------------------------
check("1. schema version is 10", mig.SCHEMA_VERSION == 10,
      str(mig.SCHEMA_VERSION))
import sqlite3
_c = sqlite3.connect(TMP / "test.db")
cols = {r[1] for r in _c.execute("PRAGMA table_info(analyses)")}
_c.close()
check("2. analyses.feedback_report_json column present",
      "feedback_report_json" in cols, str(sorted(cols)))

# --- 3. GET prefill ---------------------------------------------------------
r = client.get(f"/api/analyses/{aid}/feedback-report")
check("3. GET prefill -> 200", r.status_code == 200, r.text[:200])
rep = r.json()
check("3a. exec summary pre-filled from AI",
      rep["executive_summary"].startswith("AI EXEC SUMMARY"))
check("3b. feedback pre-filled from student_feedback.comment",
      rep["feedback"] == "AI FEEDBACK: solid work, keep going.",
      rep["feedback"][:80])
check("3c. strong points pre-filled as bullet lines",
      isinstance(rep["strong_points"], list)
      and rep["strong_points"][0].startswith("task · B1:")
      and "“In my opinion" in rep["strong_points"][0],
      json.dumps(rep["strong_points"][:1])[:150])
check("3d. areas pre-filled with domain + 2 quotes",
      len(rep["areas_for_improvement"]) == 1
      and rep["areas_for_improvement"][0].startswith("morphosyntax:")
      and "“she growing up”" in rep["areas_for_improvement"][0]
      and "“her actions is created”" in rep["areas_for_improvement"][0],
      json.dumps(rep["areas_for_improvement"])[:150])
check("3e. lang = report_lang (fr)", rep["lang"] == "fr", str(rep["lang"]))
check("3f. grid re-derived from the VALIDATED attestation",
      rep["grid"] and rep["grid"]["level"] == "B1"
      and rep["grid"]["score"] == 30 and rep["grid"]["score_max"] == 120
      and [x["criterion"] for x in rep["grid"]["rows"]] == crit
      and [x["level"] for x in rep["grid"]["rows"]] == levels,
      json.dumps(rep.get("grid"))[:200])
check("3g. context carries student/class/date",
      rep["context"]["student"] == "Camille Blanc"
      and rep["context"]["classroom"] == "26/27-LMY-8"
      and rep["context"]["date"], json.dumps(rep["context"]))

# --- 4. PUT save ------------------------------------------------------------
new = {
    "executive_summary": "TEACHER EDITED SUMMARY.",
    "feedback": "Teacher's own feedback, edited.",
    "strong_points": ["kept point one", "added point two", "  "],
    "areas_for_improvement": ["work on agreement"],
    "lang": "en",
}
r = client.put(f"/api/analyses/{aid}/feedback-report", json=new)
check("4. PUT save -> 200", r.status_code == 200, r.text[:200])
saved = r.json()
check("4a. saved text echoed back",
      saved["executive_summary"] == "TEACHER EDITED SUMMARY."
      and saved["feedback"] == "Teacher's own feedback, edited."
      and saved["strong_points"] == ["kept point one", "added point two"]
      and saved["areas_for_improvement"] == ["work on agreement"],
      json.dumps(saved)[:200])
check("4b. lang + updated_at persisted",
      saved["lang"] == "en" and bool(saved["updated_at"]))
r = client.get(f"/api/analyses/{aid}/feedback-report")
check("4c. GET now serves the SAVED text",
      r.json()["executive_summary"] == "TEACHER EDITED SUMMARY."
      and r.json()["lang"] == "en")
row = client.get(f"/api/analyses/{aid}").json()
check("4d. GET /api/analyses/{id} hydrates feedback_report",
      row.get("feedback_report")
      and row["feedback_report"]["executive_summary"]
      == "TEACHER EDITED SUMMARY.")
check("4e. the grid is UNCHANGED by a save (re-derived, not stored)",
      r.json()["grid"]["score"] == 30 and r.json()["grid"]["level"] == "B1")

# --- 5. PUT validation -------------------------------------------------------
bad = dict(new, strong_points="not a list")
r = client.put(f"/api/analyses/{aid}/feedback-report", json=bad)
check("5a. strong_points not a list -> 422", r.status_code == 422,
      r.text[:120])
bad = dict(new, strong_points=["x" * 2001])
r = client.put(f"/api/analyses/{aid}/feedback-report", json=bad)
check("5b. oversized bullet -> 422", r.status_code == 422, r.text[:120])
bad = dict(new, executive_summary="x" * 12001)
r = client.put(f"/api/analyses/{aid}/feedback-report", json=bad)
check("5c. oversized exec -> 422", r.status_code == 422, r.text[:120])
r = client.put(f"/api/analyses/{aid}/feedback-report", json={"feedback": 5})
check("5d. non-string text -> 422", r.status_code == 422, r.text[:120])

# --- 6. DELETE reset ---------------------------------------------------------
r = client.delete(f"/api/analyses/{aid}/feedback-report")
check("6. DELETE -> cleared", r.status_code == 200
      and r.json()["cleared"] is True, r.text[:120])
r = client.get(f"/api/analyses/{aid}/feedback-report")
check("6a. GET back to AI prefill after reset",
      r.json()["executive_summary"].startswith("AI EXEC SUMMARY")
      and r.json()["lang"] == "fr")
r = client.delete(f"/api/analyses/{aid}/feedback-report")
check("6b. second DELETE is a no-op (cleared:false)",
      r.json()["cleared"] is False, r.text[:120])

# --- 7. PDF ------------------------------------------------------------------
client.put(f"/api/analyses/{aid}/feedback-report",
           json={**new, "lang": "fr"})
r = client.get(f"/api/analyses/{aid}/feedback-report.pdf")
check("7. PDF -> 200 application/pdf", r.status_code == 200
      and r.headers.get("content-type") == "application/pdf",
      f"{r.status_code} {r.headers.get('content-type')}")
check("7a. Content-Disposition attachment with student slug",
      "attachment" in r.headers.get("content-disposition", "")
      and "Camille" in r.headers.get("content-disposition", ""),
      r.headers.get("content-disposition"))
body = r.content
check("7b. starts with %PDF", body[:4] == b"%PDF", body[:8].decode("latin1"))
import pymupdf
import unicodedata
pdf = pymupdf.open("pdf", body)
# MuPDF applies typographic ligatures (ﬁ ﬀ ﬃ) in the text layer; NFKC folds
# them back to their plain letters so we can match prose reliably.
text = unicodedata.normalize(
    "NFKC", "".join((pg.get_text() for pg in pdf)))
check("7c. PDF has the title + saved text + grid level",
      "Rapport de feedback" in text
      and "TEACHER EDITED SUMMARY." in text
      and "B1" in text and "Camille" in text,
      text[:300])
check("7d. PDF footer disclaims it is not an official certificate",
      "pas une attestation officielle" in text)

# --- 8. multi-user -----------------------------------------------------------
# user B is created via the ADMIN API (register is first-account-only), then
# logs in on its own client.
r = client.post("/api/users", json={"username": "marie",
                                    "password": "pw-b-123",
                                    "role": "user"})
check("8. B created via admin -> 200", r.status_code == 200, r.text[:150])
c2 = TestClient(app, raise_server_exceptions=True)
r = c2.post("/api/auth/login", json={"username": "marie",
                                     "password": "pw-b-123"})
check("8b. B login -> 200", r.status_code == 200, r.text[:150])
r = c2.get(f"/api/analyses/{aid}/feedback-report")
check("8a. B cannot GET A's report (404)", r.status_code == 404,
      str(r.status_code))
r = c2.put(f"/api/analyses/{aid}/feedback-report", json=new)
check("8b. B cannot PUT A's report (404)", r.status_code == 404,
      str(r.status_code))
r = c2.get(f"/api/analyses/{aid}/feedback-report.pdf")
check("8c. B cannot export A's PDF (404)", r.status_code == 404,
      str(r.status_code))

# --- teardown -----------------------------------------------------------------
mock.stop()
fails = [n for n, ok in RESULTS if not ok]
print(f"\n{len(RESULTS) - len(fails)}/{len(RESULTS)} passed")
if fails:
    print("FAILED:", fails)
    sys.exit(1)
print("OK")
