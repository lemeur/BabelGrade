"""Cross-user isolation sweep (2026-12-12, tibo audit).

Complements test_multiuser_smoke (students/assignments/rubrics) and
test_media_ownership (files + analyses) with the REST of the API surface:
annotations, passage links, jobs (get/cancel/SSE), OCR, submissions
(get/delete/match), roster import commit, stats, batch-eval unmatched pool.

In-process TestClient against a throwaway DB — same recipe as the other
security suites: two users (tibo / marie), every foreign access must 404
(no existence oracle) and must not mutate the owner's rows.
"""
import io, json, math, struct, sys, tempfile, wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import app.db as db

TMP = Path(tempfile.mkdtemp(prefix="elt_iso_test_"))
db.DB_PATH = TMP / "test.db"
db._CONN = None

import app.config as cfg
cfg.UPLOAD_DIR = TMP / "uploads"
cfg.UPLOAD_DIR.mkdir(parents=True)

import app.whisper as _whisper
if not _whisper.model_status().get("available"):
    _whisper.transcribe = lambda p, language="en": {
        "text": "stub transcript for the oral copy", "language": "en",
        "language_probability": 0.99, "duration_s": 2.0, "elapsed_s": 0.0,
        "word_count": 5, "wpm": 0.0, "words": [], "segments": [],
    }

from fastapi.testclient import TestClient
from app import auth
import app.main as m

app = m.create_app()
ok = True

def check(name, cond, extra=""):
    global ok
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
    ok &= cond

c1 = TestClient(app, raise_server_exceptions=True)
c1.post("/api/auth/register", json={"username": "tibo", "password": "tibo-pw-iso-1"})
auth.create_user("marie", "marie-pw-iso-1")
c2 = TestClient(app, raise_server_exceptions=True)
c2.post("/api/auth/login", json={"username": "marie", "password": "marie-pw-iso-1"})

# silence tone (valid wav -> the oral analyze path persists a submission)
def tone_wav():
    buf = io.BytesIO()
    w = wave.open(buf, "wb")
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
    frames = b"".join(struct.pack("<h", int(math.sin(2*math.pi*440*i/16000)*12000))
                      for i in range(16000))
    w.writeframes(frames)
    w.close()
    return buf.getvalue()

PNG = b"\x89PNG fake"

# ---------------- tibo's fixtures -------------------------------------------
r = c1.post("/api/analyze", files={"image": ("pg.png", PNG, "image/png")},
            data={"kind": "written", "written_text": "Ligne un.\nLigne deux.",
                  "rubric_id": "att-exp-ecrite"})
check("tibo analyze written", r.status_code == 200, r.text[:200])
tibo_sub = r.json()["submission_id"]
tibo_job = r.json()["job_id"]
# the analyze job fills payload_path when it finishes; for the test give the
# stored text immediately so the annotation span validation (virtual pages
# from the stored text) has something to work with — unscoped system write.
db.update_submission(tibo_sub, payload_path="Ligne un.\nLigne deux.")

r = c1.post("/api/analyze", files={"audio": ("a.wav", tone_wav(), "audio/wav")},
            data={"kind": "oral", "rubric_id": "att-exp-orale"})
check("tibo analyze oral", r.status_code == 200, r.text[:200])
tibo_oral_sub = r.json()["submission_id"]
check("tibo oral job handle", isinstance(r.json().get("job_id"), int), r.text[:120])

r = c1.post("/api/students", json={"name": "Alice Dupont", "classroom": "26/27-ISO-1"})
alice = r.json()["id"]
check("tibo student created", r.status_code == 200, r.text[:120])

# written analysis for tibo (direct row, no AI run needed)
# NOTE: list rows carry `id` = the SUBMISSION id, `analysis_id` = the
# analyses row id (list_submissions flattens sub.* first).
tibo_analysis = None
for a in c1.get("/api/analyses").json():
    if a.get("id") == tibo_sub:
        tibo_analysis = a
        break
check("tibo analysis exists", tibo_analysis is not None,
      json.dumps([(a.get("id"), a.get("analysis_id")) for a in
                  c1.get("/api/analyses").json()]))
if tibo_analysis:
    tibo_analysis_id = tibo_analysis["analysis_id"]

    # annotations (written = virtual page from stored text, 2 lines)
    r = c1.post(f"/api/submissions/{tibo_sub}/annotations",
                json={"span": {"page": 0, "start_line": 0, "start_char": 0,
                               "end_line": 0, "end_char": 5}, "sticker": "ok"})
    check("tibo annotation created", r.status_code == 200, r.text[:200])
    tibo_ann = r.json()["id"]
    r = c1.get(f"/api/submissions/{tibo_sub}/annotations").json()
    check("tibo lists own annotation",
          any(a["id"] == tibo_ann for a in r["annotations"]), json.dumps(r)[:200])

    # passage link (criterion from the attestation rubric)
    rub = c1.get("/api/rubrics/att-exp-ecrite").json()
    crit = rub["criteria"][0]["name"]
    r = c1.post(f"/api/analyses/{tibo_analysis_id}/passage-links",
                json={"annotation_id": tibo_ann, "criterion": crit})
    check("tibo passage link created", r.status_code == 200, r.text[:200])
else:
    tibo_ann = None
    tibo_analysis_id = None

# roster photos (2x1 PNGs) — stage directly on disk; no LLM run is needed
# for the commit test: we forge a done job row via the API-less path.
cfg.UPLOAD_DIR.joinpath("roster-iso-1.png").write_bytes(PNG)
cfg.UPLOAD_DIR.joinpath("roster-iso-2.png").write_bytes(PNG)

# ---------------- foreign access attempts (marie) ---------------------------
# submissions
check("marie GET tibo written sub -> 404",
      c2.get(f"/api/submissions/{tibo_sub}").status_code == 404)
check("marie GET tibo oral sub -> 404",
      c2.get(f"/api/submissions/{tibo_oral_sub}").status_code == 404)
check("marie DELETE tibo sub -> 404",
      c2.delete(f"/api/submissions/{tibo_sub}").status_code == 404)

# annotations
r = c2.get(f"/api/submissions/{tibo_sub}/annotations")
check("marie lists tibo annotations -> 404 (foreign sub)", r.status_code == 404)
if tibo_ann:
    check("marie PUT tibo annotation -> 404",
          c2.put(f"/api/annotations/{tibo_ann}", json={"note": "x"}).status_code == 404)
    check("marie DELETE tibo annotation -> 404",
          c2.delete(f"/api/annotations/{tibo_ann}").status_code == 404)
    # tibo's annotation + link survived
    r = c1.get(f"/api/submissions/{tibo_sub}/annotations").json()
    check("tibo annotation survived marie",
          any(a["id"] == tibo_ann for a in r["annotations"]))
    r = c1.get(f"/api/analyses/{tibo_analysis_id}/passage-links").json()
    check("tibo passage link survived", len(r["links"]) == 1, json.dumps(r)[:200])

# batch-eval matching: marie tries to bind tibo's submission to marie's student
marie_sub_student = c2.post("/api/students", json={"name": "Bob Martin",
                                                   "classroom": "26/27-ISO-2"}).json()["id"]
r = c2.put(f"/api/submissions/{tibo_sub}/match",
           json={"student_id": marie_sub_student})
check("marie PUT tibo sub match -> 404", r.status_code == 404, str(r.status_code))
r = c1.get(f"/api/submissions/{tibo_sub}").json()
check("tibo sub match untouched", r.get("student_id") in (None,),
      json.dumps(r.get("student_match")))

# unmatched pool: tibo's unbound written submission is IN tibo's pool,
# NOT in marie's
mine = c1.get("/api/analyses", params={"unmatched": 1}).json()
hers = c2.get("/api/analyses", params={"unmatched": 1}).json()
check("tibo unmatched pool has own sub",
      any(a.get("id") == tibo_sub for a in mine), json.dumps(mine)[:200])
check("marie unmatched pool is empty", len(hers) == 0, json.dumps(hers)[:200])

# OCR: foreign OCR start + read
check("marie POST tibo sub ocr -> 404",
      c2.post(f"/api/submissions/{tibo_sub}/ocr").status_code == 404)
check("marie GET tibo sub .ocr -> 404",
      c2.get(f"/api/submissions/{tibo_sub}.ocr").status_code == 404)
check("tibo GET own sub .ocr -> 200",
      c1.get(f"/api/submissions/{tibo_sub}.ocr").status_code == 200)

# jobs
r = c2.get(f"/api/jobs/{tibo_job}")
check("marie GET tibo job -> 404", r.status_code == 404, str(r.status_code))
r = c2.post(f"/api/jobs/{tibo_job}/cancel")
check("marie cancel tibo job -> 404", r.status_code == 404, str(r.status_code))
r = c2.get(f"/api/jobs/{tibo_job}/events")
check("marie SSE tibo job -> 401/404", r.status_code in (401, 404), str(r.status_code))
check("tibo GET own job -> 200", c1.get(f"/api/jobs/{tibo_job}").status_code == 200)
# job list scoping
jl = c2.get("/api/jobs").json()
check("marie job list has no tibo jobs",
      all(j["id"] != tibo_job for j in jl["jobs"]), json.dumps(jl)[:200])

# students / stats / csv (no GET-by-id endpoint exists -> the
# read/mutate surface is PUT/DELETE, both 404-gated)
check("marie PUT tibo student -> 404",
      c2.put(f"/api/students/{alice}", json={"name": "Alice Renamed"}).status_code == 404)
check("marie DELETE tibo student -> 404",
      c2.delete(f"/api/students/{alice}").status_code == 404)
check("marie GET tibo student stats -> 404",
      c2.get(f"/api/students/{alice}/stats").status_code == 404)
csv_hers = c2.get("/api/students/csv").text
check("marie CSV export has no Alice", "Alice" not in csv_hers, csv_hers[:120])
csv_mine = c1.get("/api/students/csv").text
check("tibo CSV export has Alice", "Alice" in csv_mine, csv_mine[:120])

# roster commit: forge a done roster_import job FOR TIBO (system write,
# then marie must not be able to commit it).
with db._LOCK:
    c = db._conn()
    c.execute("DELETE FROM jobs WHERE kind='roster_import'")
    c.commit()
job_id = db.create_job("roster_import",
                       {"photo_names": ["roster-iso-1.png", "roster-iso-2.png"],
                        "class_code_hint": "", "ui_language": "fr"},
                       owner=1)
draft = {"school_name": "Collège ISO", "class_name": "1A",
         "class_code_hint": "26/27-ISO-1",
         "students": [{"first_name": "Jeanne", "last_name": "Roy"}]}
with db._LOCK:
    db._conn().execute(
        "UPDATE jobs SET status='done', result_json=? WHERE id=?",
        (json.dumps({"roster": draft}), job_id))
    db._conn().commit()
check("marie GET tibo roster job -> 404",
      c2.get(f"/api/students/import-photos/{job_id}").status_code == 404)
r = c2.post(f"/api/students/import-photos/{job_id}/commit",
            json={"classroom": "26/27-ISO-1",
                  "students": [{"first_name": "Jeanne", "last_name": "Roy",
                                "include": True}]})
check("marie commit tibo roster -> 404", r.status_code == 404, str(r.status_code))
names = [s["name"] for s in c1.get("/api/students").json()]
check("marie commit created nothing", "Jeanne Roy" not in names, str(names))
r = c1.post(f"/api/students/import-photos/{job_id}/commit",
            json={"classroom": "26/27-ISO-1",
                  "students": [{"first_name": "Jeanne", "last_name": "Roy",
                                "include": True}]})
check("tibo commit own roster -> 200", r.status_code == 200, r.text[:200])
check("tibo roster student created",
      "Jeanne Roy" in [s["name"] for s in c1.get("/api/students").json()])

# rubrics: foreign custom rubric
r = c1.post("/api/rubrics", json={"name": "ISO custom rubric", "mode": "written",
                                  "criteria": [{"name": "Iso crit"}]})
check("tibo custom rubric created", r.status_code in (200, 201), r.text[:120])
rub_id = r.json().get("id") or r.json().get("rubric", {}).get("id")
check("marie GET tibo custom rubric -> 404",
      c2.get(f"/api/rubrics/{rub_id}").status_code == 404)
check("marie DELETE tibo custom rubric -> 404",
      c2.delete(f"/api/rubrics/{rub_id}").status_code == 404)
check("tibo custom rubric survived",
      any(r_.get("id") == rub_id for r_ in c1.get("/api/rubrics").json()))

# reset-database: marie's RESET must not wipe tibo's rows
before = len(c1.get("/api/students").json())
r = c2.post("/api/admin/reset-database", json={"confirm": "RESET"})
check("marie reset own workspace -> 200", r.status_code == 200, r.text[:120])
after = len(c1.get("/api/students").json())
check("tibo's students survived marie's reset", before == after,
      f"before={before} after={after}")
# marie's own data was wiped
check("marie students wiped", len(c2.get("/api/students").json()) == 0)
check("marie analyses wiped", len(c2.get("/api/analyses").json()) == 0)

# media files: tibo's photo 404s for marie (covered by test_media_ownership,
# but re-assert with the real staged file here for the sweep)
photo = next(f.name for f in cfg.UPLOAD_DIR.iterdir()
             if f.name.startswith("pg-") or f.name.startswith("img-"))
check("marie /api/files tibo photo -> 404",
      c2.get(f"/api/files/{photo}").status_code == 404)
check("tibo /api/files own photo -> 200",
      c1.get(f"/api/files/{photo}").status_code == 200)

print()
print("ALL PASS" if ok else "FAILURES PRESENT")
sys.exit(0 if ok else 1)
