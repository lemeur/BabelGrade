"""Assignment lots (Phase 2.5, 2026-12-23, feat-assignment-lots) — in-process
test, LLM mocked.

The teacher's mental model is LOTS, not pieces: "I drop a batch of sheets and
I tag the batch" (document / instruction / repères), one drop-zone with an
"add lot" button and a list of the tagged lots; a lot may also carry typed
text; the photos within a lot are ordered. This backend lot adds:

  * migration v8 — assignments.lots_json present, schema version 8;
  * app.lots — normalize_lot / parse_lots_json / lots_to_pieces /
    pieces_to_lots / lots_from_assignment / materialize_lots /
    lots_to_text_columns / lots_fingerprint;
  * pieces.pieces_from_assignment — prefers lots_json, falls back to
    pieces_json, then the legacy columns (the prompt/cache/media pipeline is
    untouched — it reads the flat piece list either way);
  * HTTP — POST/PUT /api/assignments accept the `lots` field and materialise
    lots_json + the synced pieces_json against the effective file columns;
    the lot typed text lands in the physical text column; GET exposes `lots`;
  * retro-compat: a subject saved WITHOUT lots (pieces annotation or legacy
    columns only) still serves `lots` derived at read time;
  * doc_extract: the flat pieces (same ids/kinds as before) keep the
    material fingerprint + the form-2 per-piece cache stable.

Run:  python3 tests/test_assignment_lots.py   (in-process, CI suite)
"""
import json
import sys
import tempfile
from pathlib import Path
from io import BytesIO

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import mock_llm_server as mms
mock = mms.MockLLMServer().start()
import os
os.environ["BABELGRADE_LLM_BASE"] = mock.base_url
os.environ["BABELGRADE_LLM_MODEL"] = "mock-llm"

TMP = Path(tempfile.mkdtemp(prefix="bg_lots_"))
import app.db as db
db.DB_PATH = TMP / "test.db"

import app.config as cfg
cfg.UPLOAD_DIR = TMP / "uploads"
cfg.UPLOAD_DIR.mkdir(parents=True)

import app.main as app_main
from fastapi.testclient import TestClient

app = app_main.app
RESULTS = []


def check(name, cond, extra=""):
    RESULTS.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name
          + (f"  [{extra}]" if extra and not cond else ""))


def fake_photo_bytes(name="x.jpg"):
    # minimal valid 1x1 JPEG (the job worker only re-encodes it to a data-URL)
    return (b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
            + b"\xff\xdb\x00\x43\x00" + b"\x08" * 64
            + b"\xff\xc0\x00\x0b\x08\x00\x01\x00\x01\x01\x01\x01\x00\xff\xc1\x00"
            + b"\x10\x08\x00\x01\x00\x01\x05\x11\x00\xff\xda\x00\x08\x01\x01\x00"
            + b"\x00\x3f\x00\x7b\x40\xff\xd9")


with TestClient(app, raise_server_exceptions=True) as c1:
    r = c1.post("/api/auth/register",
                json={"username": "tibo", "password": "tibo-test-pw-1"})
    check("register user", r.status_code == 200, r.text)

    # ---------------------------------------------------------- 1. migration
    from app.db import migrations as mig
    check("1. schema version is 10", mig.SCHEMA_VERSION == 10,
          str(mig.SCHEMA_VERSION))
    st = mig.registry_state(db._conn())
    check("1. all migrations applied", st.get("complete") is True, str(st))
    with db.db_tx() as c:
        cols = {r[1] for r in c.execute("PRAGMA table_info(assignments)")}
    check("1. lots_json column present (v8)", "lots_json" in cols)
    check("1. pieces_json column still present (v7)", "pieces_json" in cols)
    rep = db.verify(db._conn())
    check("1. verify() healthy", rep["ok"], str(rep.get("blocking")))

    from app import lots, pieces

    # ----------------------------- 2. lots module round-trips (pure)
    lots_blob = [
        {"id": "l1", "roles": ["document", "instruction"], "re_read": True,
         "auto_classified": True, "text": "doc typed",
         "files": [{"ref": "dph0", "kind": "photo", "name": "a.jpg"},
                   {"ref": "dph1", "kind": "photo", "name": "b.jpg"},
                   {"ref": "iph0", "kind": "photo", "name": "c.jpg"}]},
        {"id": "l2", "roles": ["eval_notes"], "re_read": False,
         "auto_classified": False, "text": "",
         "files": [{"ref": "epdf", "kind": "pdf", "name": "r.pdf"},
                   {"ref": "eph0", "kind": "photo", "name": "e.jpg"}]},
    ]
    flat = lots.lots_to_pieces(lots_blob)
    check("2. lots_to_pieces count", len(flat) == 5, str(flat))
    check("2. flat piece keeps lot roles",
          flat[0]["roles"] == ["document", "instruction"], str(flat[0]))
    check("2. flat piece inherits re_read", flat[0]["re_read"] is True)
    check("2. flat piece id == file ref", flat[0]["id"] == "dph0")
    check("2. photo order preserved in a lot",
          [f["name"] for f in lots_blob[0]["files"]] == ["a.jpg", "b.jpg", "c.jpg"])
    back = lots.parse_lots_json(json.dumps(lots_blob))
    check("2. parse_lots_json round-trip",
          [(lt["id"], lt["roles"]) for lt in back]
          == [("l1", ["document", "instruction"]), ("l2", ["eval_notes"])],
          str(back))
    check("2. lots_to_pieces is a pure projection (no text pieces)",
          all(p["kind"] != "text" for p in flat), str([p["kind"] for p in flat]))
    check("2. empty lots_json -> parse None",
          lots.parse_lots_json(None) is None and lots.parse_lots_json("{}") is None)
    check("2. primary_role default is document",
          lots.primary_role([]) == "document")
    check("2. primary_role picks the first canonical role",
          lots.primary_role(["eval_notes", "instruction"]) == "instruction")
    # text column routing
    tc = lots.lots_to_text_columns(lots_blob)
    check("2. lot text routes to primary role column",
          tc["document_text"] == "doc typed" and tc["instruction"] == ""
          and tc["eval_notes"] == "", str(tc))
    # fingerprint
    fp = lots.lots_fingerprint(lots_blob)
    check("2. lots_fingerprint deterministic", fp == lots.lots_fingerprint(lots_blob))
    check("2. lots_fingerprint changes with material",
          fp != lots.lots_fingerprint([dict(lots_blob[0], files=[{"ref": "dph9",
                              "kind": "photo", "name": "z.jpg"}])]))

    # ------------------------- 3. pieces_from_assignment priority
    legacy = {"document_photo_names": ["d1.jpg", "d2.jpg"],
              "instruction_photo_names": ["i1.jpg"], "pieces_json": None,
              "lots_json": None}
    p1 = pieces.pieces_from_assignment(legacy)
    check("3. legacy columns -> pieces (unchanged)",
          [p["id"] for p in p1] == ["dph0", "dph1", "iph0"], str(p1))
    lots_cols = dict(legacy, lots_json=json.dumps(lots_blob))
    p2 = pieces.pieces_from_assignment(lots_cols)
    check("3. lots_json wins over legacy columns",
          [p["id"] for p in p2] == ["dph0", "dph1", "iph0", "epdf", "eph0"],
          str([p["id"] for p in p2]))
    # a subject stored with pieces_json but no lots_json still serves pieces
    pj = [{"id": "dph0", "kind": "photo", "roles": ["document"], "re_read": False,
           "name": "d1.jpg", "text": "", "auto_classified": False}]
    p3 = pieces.pieces_from_assignment(
        {"pieces_json": json.dumps(pj), "lots_json": None})
    check("3. pieces_json fallback", [p["id"] for p in p3] == ["dph0"],
          str(p3))
    # lots derived at read time from the legacy columns
    ld = lots.lots_from_assignment(legacy)
    check("3. lots_from_assignment derives 2 lots from legacy",
          [lt["roles"] for lt in ld] == [["document"], ["instruction"]], str(ld))
    # lots derived from a stored pieces_json
    ld2 = lots.lots_from_assignment({"pieces_json": json.dumps(pj), "lots_json": None})
    check("3. lots derived from pieces_json",
          [lt["roles"] for lt in ld2] == [["document"]] and ld2[0]["files"][0]["ref"] == "dph0",
          str(ld2))

    # --------------------- 4. materialize_lots (ref -> real name/kind)
    eff = {"doc_view_mode": "text",
           "instruction_pdf_name": "instr.pdf",
           "instruction_photo_names": ["iq.jpg"],
           "document_pdf_name": None, "document_pdf_page_names": None,
           "document_photo_names": ["pg1.jpg", "pg2.jpg"],
           "document_audio_name": None,
           "eval_notes_pdf_name": "rep.pdf", "eval_notes_photo_names": ["ep.jpg"]}
    ann = [{"id": "l1", "roles": ["document"], "re_read": True,
            "auto_classified": False, "text": "tt",
            "files": [{"ref": "dph0"}, {"ref": "dph1"}]},
           {"id": "l2", "roles": ["eval_notes"], "re_read": False,
            "auto_classified": True, "text": "",
            "files": [{"ref": "epdf"}, {"ref": "eph0"}]}]
    mat = lots.materialize_lots(eff, ann)
    check("4. materialize resolves real names",
          mat[0]["files"][0]["name"] == "pg1.jpg"
          and mat[1]["files"][0]["name"] == "rep.pdf", str(mat))
    check("4. materialize resolves kinds",
          mat[0]["files"][0]["kind"] == "photo"
          and mat[1]["files"][0]["kind"] == "pdf", str(mat))
    check("4. materialize keeps roles/text/re_read",
          mat[0]["roles"] == ["document"] and mat[0]["text"] == "tt"
          and mat[0]["re_read"] is True, str(mat[0]))
    check("4. materialize drops unknown refs",
          lots.materialize_lots(eff, [{"id": "l", "roles": ["document"],
                                       "re_read": False, "auto_classified": False,
                                       "text": "", "files": [{"ref": "zzz9"}]}])
          == [dict(id="l", roles=["document"], re_read=False,
                   auto_classified=False, text="", files=[], format="")])
    mat_fmt = lots.materialize_lots(eff, [{"id": "l", "roles": ["document"],
                                          "re_read": False, "auto_classified": False,
                                          "text": "", "format": "photo",
                                          "files": [{"ref": "dph0"}]}])
    check("4. materialize honours the document format (photo)",
          mat_fmt and mat_fmt[0]["format"] == "photo", str(mat_fmt))

    # ------------------------- 5. HTTP — create via lots
    lots_field = json.dumps([
        {"id": "l1", "roles": ["document"], "re_read": True,
         "auto_classified": False, "text": "",
         "files": [{"ref": "dph0"}, {"ref": "dph1"}]},
        {"id": "l2", "roles": ["instruction"], "re_read": False,
         "auto_classified": False, "text": "", "files": [{"ref": "iph0"}]},
    ])
    r = c1.post("/api/assignments",
                data={"name": "Lots A", "description": "", "target_level": "B1",
                      "skill": "comprehension", "kind": "written",
                      "instruction": "", "doc_text": "", "eval_notes": "",
                      "lots": lots_field},
                files=[("doc_photos", ("a.jpg", BytesIO(fake_photo_bytes()), "image/jpeg")),
                       ("doc_photos", ("b.jpg", BytesIO(fake_photo_bytes()), "image/jpeg")),
                       ("instruction_photos", ("c.jpg", BytesIO(fake_photo_bytes()), "image/jpeg"))])
    check("5. create with lots -> 200", r.status_code == 200, r.text[:300])
    a = r.json()
    aid = a["id"]
    check("5. created lots echoed",
          [lt["roles"] for lt in a.get("lots", [])] == [["document"], ["instruction"]],
          str(a.get("lots")))
    check("5. created lots carry server names",
          a["lots"][0]["files"][0]["name"].endswith(".jpg"), str(a["lots"][0]))
    with db.db_tx() as c:
        row = c.execute("SELECT lots_json, pieces_json FROM assignments WHERE id=?",
                        (aid,)).fetchone()
    check("5. lots_json persisted", bool(row[0]), str(row[0]))
    check("5. pieces_json persisted (synced)", bool(row[1]), str(row[1]))
    stored_pieces = json.loads(row[1])
    check("5. pieces_json == flat projection of lots",
          [p["id"] for p in stored_pieces]
          == [f["ref"] for lt in json.loads(row[0]) for f in lt["files"]],
          str(stored_pieces))

    # GET exposes lots
    r = c1.get(f"/api/assignments/{aid}")
    check("5. GET exposes lots",
          [lt["roles"] for lt in r.json().get("lots", [])]
          == [["document"], ["instruction"]], str(r.json().get("lots")))

    # --------------------- 6. HTTP — update via lots (re-tag a lot)
    lots2 = json.dumps([
        {"id": "l1", "roles": ["document", "instruction"], "re_read": False,
         "auto_classified": False, "text": "",
         "files": [{"ref": "dph0"}, {"ref": "dph1"}]},
    ])
    fd2 = {"name": "Lots A edited", "target_level": "B1",
           "instruction": "", "doc_text": "", "eval_notes": "",
           "lots": lots2}
    r = c1.put(f"/api/assignments/{aid}", data=fd2)
    check("6. update with lots -> 200", r.status_code == 200, r.text[:300])
    a2 = r.json()
    check("6. updated lots re-tagged to one multi-role lot",
          len(a2.get("lots", [])) == 1
          and a2["lots"][0]["roles"] == ["document", "instruction"],
          str(a2.get("lots")))
    with db.db_tx() as c:
        row = c.execute("SELECT lots_json, pieces_json, document_photo_names "
                        "FROM assignments WHERE id=?", (aid,)).fetchone()
    check("6. lots_json updated", bool(row[0]) and json.loads(row[0])[0]["roles"]
          == ["document", "instruction"], str(row[0]))
    check("6. pieces_json re-synced to the flat projection",
          json.loads(row[1])[0]["roles"] == ["document", "instruction"],
          str(row[1]))
    check("6. physical columns unchanged (photos still there)",
          len(json.loads(row[2])) == 2, str(row[2]))

    # --------------------- 7. lot typed text lands in the text column
    fd3 = {"name": "Lots A text", "target_level": "B1", "instruction": "",
           "doc_text": "", "eval_notes": "",
           "lots": json.dumps([
               {"id": "l1", "roles": ["instruction"], "re_read": False,
                "auto_classified": False, "text": "CONSIGNE TAPÉE LOTS",
                "files": [{"ref": "iph0"}]},
           ])}
    r = c1.put(f"/api/assignments/{aid}", data=fd3)
    check("7. update with lot text -> 200", r.status_code == 200, r.text[:300])
    a3 = r.json()
    check("7. lot text merged into the instruction column",
          "CONSIGNE TAPÉE LOTS" in (a3.get("instruction") or ""),
          str(a3.get("instruction")))
    # round-trip: saving the SAME text again must not duplicate it
    r = c1.put(f"/api/assignments/{aid}", data=fd3)
    a4 = r.json()
    check("7. re-saving the same lot text does not duplicate",
          (a4.get("instruction") or "").count("CONSIGNE TAPÉE LOTS") == 1,
          str(a4.get("instruction")))

    # --------------------- 8. retro-compat: save WITHOUT lots (legacy UI)
    r = c1.post("/api/assignments",
                data={"name": "Legacy pieces", "description": "",
                      "target_level": "A2", "skill": "comprehension",
                      "kind": "written", "instruction": "", "doc_text": "",
                      "eval_notes": "",
                      "pieces": json.dumps([{"id": "dph0", "roles": ["document"],
                                             "re_read": False, "auto_classified": False}])},
                files=[("doc_photos", ("ld1.jpg", BytesIO(fake_photo_bytes()), "image/jpeg"))])
    check("8. legacy pieces-only create -> 200", r.status_code == 200,
          r.text[:300])
    la = r.json()
    check("8. legacy subject still serves derived lots",
          [lt["roles"] for lt in la.get("lots", [])] == [["document"]],
          str(la.get("lots")))
    with db.db_tx() as c:
        row = c.execute("SELECT lots_json, pieces_json FROM assignments "
                        "WHERE id=?", (la["id"],)).fetchone()
    check("8. lots_json stays NULL (no annotation written)", row[0] is None,
          str(row[0]))
    check("8. pieces_json still materialised (v7 path intact)", bool(row[1]),
          str(row[1]))

    # --------------------- 9. doc_extract works on lots-based material
    from app import jobs as app_jobs
    # the flat pieces a lots subject reads through are id-compatible with
    # the pre-lots derive order (dph0/dph1/iph0…), so the material
    # fingerprint is STABLE across the transition: a subject stored with
    # lots_json covering the same files/roles reads the SAME pieces as the
    # pure legacy-column derivation -> same fingerprint (no spurious
    # re-extraction just because the shape changed lots<->pieces).
    base = {"document_photo_names": ["p1.jpg", "p2.jpg"],
            "instruction_photo_names": ["i1.jpg"], "lots_json": None}
    ann = [{"id": "l1", "roles": ["document"], "re_read": False,
            "auto_classified": False, "text": "",
            "files": [{"ref": "dph0"}, {"ref": "dph1"}]},
           {"id": "l2", "roles": ["instruction"], "re_read": False,
            "auto_classified": False, "text": "", "files": [{"ref": "iph0"}]}]
    mat = lots.materialize_lots(base, ann)
    lots_row = dict(base, lots_json=json.dumps(mat))
    check("9. lots pieces == legacy-derived pieces (same ids)",
          [p["id"] for p in pieces.pieces_from_assignment(lots_row)]
          == [p["id"] for p in pieces.derive_pieces(base)],
          str([p["id"] for p in pieces.pieces_from_assignment(lots_row)]))
    check("9. fingerprint stable across lots transition",
          app_jobs.doc_material_fingerprint(lots_row)
          == app_jobs.doc_material_fingerprint(base),
          f"{app_jobs.doc_material_fingerprint(lots_row)} vs "
          f"{app_jobs.doc_material_fingerprint(base)}")
    # the doc_extract status endpoint still reports the form-2 cache + the
    # extractor's suggested roles for the lots' pieces
    r = c1.get(f"/api/assignments/{aid}/doc-extract")
    check("9. doc-extract status endpoint works on a lots subject",
          r.status_code == 200 and "cache" in r.json(), r.text[:200])
    check("9. suggested_roles keyed by the flat piece refs",
          all(k in ("dph0", "dph1", "iph0") for k in
              (r.json().get("suggested_roles") or {})) or
          not (r.json().get("suggested_roles")),
          str(r.json().get("suggested_roles")))

    # ---------------- 10. keep_*_photos + new upload: append, never drop
    #   (2026-12-23, Bug 4 "édition = champs vides, pas de vignette"): the
    #   lots editor keeps the stored photos while ADDING new ones — the client
    #   ships keep_doc_photos (stored names, desired order) together with the
    #   new upload. Effective column must be kept + new (append), and the lots
    #   annotation's refs (positional dph0..dphN after the merge) must resolve
    #   to ALL of them. Regression: a trailing `elif keep_doc_photos:` branch
    #   used to clobber the column back to `kept` alone, silently dropping the
    #   new photo from the column AND from lots_json (its ref dphN vanished).
    row = c1.get(f"/api/assignments/{aid}").json()
    stored_doc = row["document_photo_names"] or []
    keep_doc = json.dumps(stored_doc)
    lots_ann = json.dumps([
        {"id": "l1", "roles": ["document"], "re_read": False,
         "auto_classified": False, "text": "",
         "files": [{"ref": "dph0"}, {"ref": "dph1"}, {"ref": "dph2"}]},
        {"id": "l2", "roles": ["instruction"], "re_read": False,
         "auto_classified": False, "text": "", "files": [{"ref": "iph0"}]}])
    r = c1.put(f"/api/assignments/{aid}",
               data={"name": "Lots A keep", "description": "",
                     "target_level": "B1", "instruction": "", "doc_text": "",
                     "eval_notes": "", "keep_doc_photos": keep_doc,
                     "lots": lots_ann},
               files=[("doc_photos",
                       ("new.jpg", BytesIO(fake_photo_bytes()), "image/jpeg"))])
    check("10. PUT keep_* + new photo -> 200", r.status_code == 200,
          r.text[:300])
    doc_after = r.json()["document_photo_names"]
    check("10. column is kept + new (append, stored names retained)",
          doc_after[:len(stored_doc)] == stored_doc
          and len(doc_after) == len(stored_doc) + 1,
          f"stored={stored_doc} after={doc_after}")
    doc_refs = [f["ref"] for lt in r.json()["lots"]
                if "document" in lt["roles"] for f in lt["files"]]
    check("10. lots refs cover all stored + new photos",
          doc_refs == ["dph0", "dph1", "dph2"], str(doc_refs))
    check("10. every lot file resolved to a real stored name",
          all(f["name"] for lt in r.json()["lots"] for f in lt["files"]),
          str(r.json()["lots"]))
    # keep list ALONE (no new upload) reorders / trims the stored photos
    r = c1.put(f"/api/assignments/{aid}",
               data={"keep_doc_photos": json.dumps([doc_after[1]])})
    check("10b. keep-only PUT -> 200", r.status_code == 200, r.text[:300])
    doc_trim = r.json()["document_photo_names"]
    check("10b. keep-only trims the column to the kept names",
          doc_trim == [doc_after[1]], str(doc_trim))

# ------------------------------------------------------- summary
n_ok = sum(1 for _, ok in RESULTS if ok)
print(f"\n== test_assignment_lots: {n_ok}/{len(RESULTS)} passed ==")
sys.exit(0 if n_ok == len(RESULTS) else 1)
