"""Per-owner data export / import round-trip (2026-12-12, step 3).

In-process TestClient against a throwaway DB + throwaway upload dir. Covers:
* GET /api/data/export builds a zip with manifest + data/*.json + media/
* POST /api/data/import remaps ids, re-owns every row to the importing
  account, keeps preset rubric refs, copies media, and stamps the registry
* re-import of the SAME backup for the SAME account → 409 (idempotent)
* a DIFFERENT account importing the same backup gets fresh rows (export_id
  registry is per-owner)
* a teacher can never export another teacher's data (owner scoping)
"""
import io, json, sys, tempfile, zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import app.db as db
import app.auth as auth

TMP = Path(tempfile.mkdtemp(prefix="elt_dataio_test_"))
db.DB_PATH = TMP / "test.db"

import app.config as cfg
cfg.UPLOAD_DIR = TMP / "uploads"
cfg.UPLOAD_DIR.mkdir(parents=True)

import app.main as m
from fastapi.testclient import TestClient
import app.dataio as dataio

app = m.create_app()

ok = True
def check(name, cond, extra=""):
    global ok
    print(("PASS " if cond else "FAIL ") + name +
          (f"  [{extra}]" if extra and not cond else ""))
    ok &= cond

# ---- two accounts ----------------------------------------------------------
c1 = TestClient(app, raise_server_exceptions=True)
r = c1.post("/api/auth/register", json={"username": "tibo",
                                        "password": "tibo-pw-data-1"})
check("tibo register (first account = admin)", r.status_code == 200, r.text[:200])
auth.create_user("marie", "marie-pw-data-1")
c2 = TestClient(app, raise_server_exceptions=True)
r = c2.post("/api/auth/login", json={"username": "marie",
                                     "password": "marie-pw-data-1"})
check("marie login", r.status_code == 200, r.text[:200])

tibo = db._conn().execute("SELECT id FROM users WHERE username='tibo'").fetchone()[0]
marie = db._conn().execute("SELECT id FROM users WHERE username='marie'").fetchone()[0]

# ---- build tibo's fixtures under his owner context -------------------------
auth.owner_var.set(tibo)
# a real media file so the export's media/ layer has something to carry.
media_name = "med-EXPORTED-COPY.png"
(cfg.UPLOAD_DIR / media_name).write_bytes(b"\x89PNG fake-export-bytes")

sid = db.create_student("Alice Dupont", "26/27-DIO-1")
aid = db.create_assignment(name="Résumé (écrit)", skill="expression",
                           kind="written", target_level="B1",
                           instruction="Raconte ton week-end.")
subid = db.create_submission(kind="written", source_type="image",
                             payload_path="(transcribed)", title="copy-1",
                             student_id=sid, assignment_id=aid,
                             payload_meta={"page_paths": [media_name],
                                           "page_count": 1},
                             context={"instruction": "Raconte ton week-end."})
anid = db.create_analysis(subid, "att-exp-ecrite", status="done")
db.update_analysis(anid, overall_level="B1",
                   matrix_json=json.dumps({"rubric_mapping": []}))
annid = db.create_annotation(submission_id=subid, kind="written",
                             span={"page": 0, "start_line": 0, "start_char": 0,
                                   "end_line": 0, "end_char": 5},
                             quote="mon", level="B1")
db.link_passage(anid, annid, "Vocabulaire")
# a CUSTOM rubric owned by tibo (exported + re-keyed on collision)
db.upsert_rubric({"id": "custom-TIBOGRID01", "name": "Ma grille",
                  "mode": "written",
                  "criteria": [{"name": "Contenu", "level": "B1"}]})
auth.owner_var.set(None)

# marie also has a student (must NOT leak into tibo's export)
auth.owner_var.set(marie)
marie_sid = db.create_student("Bob Martin", "26/27-DIO-2")
auth.owner_var.set(None)

# ================= EXPORT (tibo) ============================================
r = c1.get("/api/data/export")
check("GET /api/data/export 200", r.status_code == 200, r.text[:200])
check("export is a zip",
      r.headers.get("content-type") == "application/zip",
      r.headers.get("content-type"))
blob = r.content
check("export non-trivial size", len(blob) > 300, f"{len(blob)}")

zf = zipfile.ZipFile(io.BytesIO(blob))
names = set(zf.namelist())
check("export has manifest.json", "manifest.json" in names, str(names))
for t in ("students", "assignments", "submissions", "analyses",
          "annotations", "rubrics", "passage_links"):
    check(f"export has data/{t}.json", f"data/{t}.json" in names, str(names))
check("export carries the media file", f"media/{media_name}" in names,
      str([n for n in names if n.startswith('media/')]))

manifest = json.loads(zf.read("manifest.json").decode())
check("manifest format tag", manifest.get("format") == "babelgrade-export",
      manifest.get("format"))
export_id = manifest.get("export_id")
check("manifest has export_id", bool(export_id), str(manifest)[:120])
check("manifest counts correct",
      manifest["counts"] == {"students": 1, "assignments": 1, "submissions": 1,
                             "analyses": 1, "annotations": 1, "rubrics": 1,
                             "passage_links": 1},
      json.dumps(manifest.get("counts")))
exp_students = json.loads(zf.read("data/students.json").decode())
check("exported student is tibo's (scoping)",
      [s["name"] for s in exp_students] == ["Alice Dupont"],
      json.dumps(exp_students))
check("export does NOT include marie's student",
      all(s["name"] != "Bob Martin" for s in exp_students),
      json.dumps(exp_students))
exp_subs = json.loads(zf.read("data/submissions.json").decode())
check("exported sub keeps ORIGINAL media name (no JSON surgery needed)",
      json.loads(exp_subs[0]["payload_meta_json"])["page_paths"] == [media_name],
      exp_subs[0]["payload_meta_json"])
exp_ana = json.loads(zf.read("data/analyses.json").decode())
check("exported analysis references the PRESET rubric (att-exp-ecrite)",
      exp_ana[0]["rubric_id"] == "att-exp-ecrite", exp_ana[0]["rubric_id"])

# ================= IMPORT (marie) ===========================================
# marie's pre-import student id must survive untouched.
marie_before = marie_sid

r = c2.post("/api/data/import",
            files={"file": ("backup.zip", blob, "application/zip")})
check("POST /api/data/import (marie) 200", r.status_code == 200, r.text[:300])
res = r.json()
check("import echoes export_id", res.get("export_id") == export_id,
      str(res)[:200])
check("import reports counts",
      res.get("counts", {}).get("submissions") == 1, json.dumps(res))
check("import copied/skipped media (present on disk under original name)",
      (cfg.UPLOAD_DIR / media_name).is_file(), json.dumps(res))

# --- verify marie now owns a fresh, remapped copy ---------------------------
auth.owner_var.set(marie)
marie_students = db.list_students()
names = sorted(s["name"] for s in marie_students)
check("marie now has BOTH her student + imported Alice",
      names == ["Alice Dupont", "Bob Martin"], json.dumps(names))
# find the imported submission by title within marie's owner scope
imported = [db.get_submission(db._conn().execute(
    "SELECT id FROM submissions WHERE owner_id=? AND title='copy-1'",
    (marie,)).fetchone()[0])
    for _ in range(1)]
marie_sub = next((s for s in imported if s), None)
check("imported submission exists and is re-owned to marie",
      marie_sub is not None and marie_sub["owner_id"] == marie,
      json.dumps(marie_sub)[:200] if marie_sub else "None")
check("imported submission got a NEW id (not tibo's)",
      marie_sub is not None and marie_sub["id"] != subid,
      f"new={marie_sub and marie_sub['id']} old={subid}")
check("imported sub kept its student link (remapped)",
      marie_sub is not None and marie_sub["student_id"] is not None,
      str(marie_sub and marie_sub["student_id"]))
check("imported sub kept its assignment link (remapped)",
      marie_sub is not None and marie_sub["assignment_id"] is not None,
      str(marie_sub and marie_sub["assignment_id"]))
# the media filename is unchanged → the copy is servable by name
media_on_disk = (cfg.UPLOAD_DIR / media_name)
check("imported media exists on disk under original name",
      media_on_disk.is_file(), media_on_disk.name)
# marie's original student id is intact (never touched)
still = db.get_student(marie_before)
check("marie's pre-existing student id untouched",
      still is not None and still["id"] == marie_before
      and still["name"] == "Bob Martin", json.dumps(still))
# preset rubric ref preserved on the imported analysis
imported_ana = db.latest_analysis_for_submission(marie_sub["id"])
check("imported analysis kept preset rubric ref",
      imported_ana is not None
      and imported_ana.get("rubric_id") == "att-exp-ecrite",
      json.dumps(imported_ana)[:160] if imported_ana else "None")
auth.owner_var.set(None)

# --- tibo's original rows are INTACT (import didn't clobber his data) --------
auth.owner_var.set(tibo)
tibo_sub2 = db.get_submission(subid)
check("tibo's original submission still there", tibo_sub2 is not None, "")
check("tibo's original sub id unchanged", tibo_sub2["id"] == subid, "")
auth.owner_var.set(None)

# ================= IDEMPOTENCY ==============================================
r = c2.post("/api/data/import",
            files={"file": ("backup.zip", blob, "application/zip")})
check("re-import same backup → 409", r.status_code == 409, f"{r.status_code} {r.text[:120]}")

# ================= IMPORT BY TIBO (a 3rd account re-using the backup) =======
# tibo importing his OWN export: export_id registry is per-owner, and his
# rows already exist → the ids would collide, so the import must still be
# safe: integer ids are remapped above current max, media skip-if-exists.
r = c1.post("/api/data/import",
            files={"file": ("backup.zip", blob, "application/zip")})
check("tibo importing own backup → 200 (remaps above existing)",
      r.status_code == 200, r.text[:200])
check("tibo import skipped existing media (no clobber)",
      r.json().get("media_skipped_existing") == 1, json.dumps(r.json()))
auth.owner_var.set(tibo)
cnt = db._conn().execute("SELECT COUNT(*) FROM students WHERE owner_id=?",
                         (tibo,)).fetchone()[0]
check("tibo now has 2 Alice Dupont rows (original + imported remap)",
      cnt == 2, f"count={cnt}")
auth.owner_var.set(None)

# ================= BAD INPUTS ==============================================
r = c2.post("/api/data/import",
            files={"file": ("x.zip", b"not a zip at all", "application/zip")})
check("import of non-zip → 422", r.status_code == 422, f"{r.status_code} {r.text[:120]}")
# a zip without the manifest tag
bad = io.BytesIO()
with zipfile.ZipFile(bad, "w") as zz:
    zz.writestr("manifest.json", json.dumps({"format": "other", "export_id": "x"}))
r = c2.post("/api/data/import",
            files={"file": ("bad.zip", bad.getvalue(), "application/zip")})
check("import of wrong-format manifest → 422", r.status_code == 422,
      f"{r.status_code} {r.text[:120]}")

# ================= SCOPING: marie's export is HER rows only ================
# (marie imported Alice earlier, so she now owns both Bob + Alice — both must
# carry her owner_id, and NO row from tibo's account may leak in.)
auth.owner_var.set(marie)
marie_blob = dataio.export_data(marie, cfg.UPLOAD_DIR)
mzf = zipfile.ZipFile(io.BytesIO(marie_blob))
m_students = json.loads(mzf.read("data/students.json").decode())
check("marie's export rows are all owned by marie (no tibo leak)",
      len(m_students) >= 1
      and all(s["owner_id"] == marie for s in m_students),
      json.dumps(m_students))
check("marie's export includes her original Bob Martin",
      any(s["name"] == "Bob Martin" for s in m_students),
      json.dumps([s["name"] for s in m_students]))
auth.owner_var.set(None)

print("\n" + ("ALL PASS ✔" if ok else "SOME FAILED ✘"))
sys.exit(0 if ok else 1)
