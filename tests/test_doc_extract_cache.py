"""doc-extract-cache (2026-12-21) — in-process test, LLM mocked.

A subject whose source document is photos (or a scanned PDF) used to ship
the RAW images to the LLM on EVERY evaluation. This feature breaks the
loop: ONE `doc_extract` job transcribes the material and caches the text
on the assignment row; every evaluation then reads the cached text.

Exercised here (fresh DB, mock LLM, job workers in-process):
  * migration v6 — assignments.doc_extract_json / doc_view_mode present,
    schema version 6, verify() healthy;
  * jobs.doc_material_fingerprint — stable, changes with the material;
  * media._assignment_context_from_assignment — cache feeds the prompt
    text (photos dropped), view-mode 'photos' keeps the photos, no cache
    = unchanged;
  * jobs.chain_doc_extract — no-op without images / with fresh cache,
    enqueues otherwise;
  * HTTP — POST /api/assignments/{id}/doc-extract (job handle, 404, 422),
    PUT doc-view-mode (toggle + 422), GET doc-extract (status read);
  * end-to-end: an analyze job reads the CACHED TEXT and sends only the
    student's copy photo (not the document photos).

fix-doc-extract-questions (2026-12-22): the mock doc_extract reply now also
carries a non-empty `instruction` field (the real shape of subject 320: the
printed questions filed into `instruction` instead of `text`); section 10
checks that field is folded into the document text on every read path:
  * media.cached_doc_text — fold / dedupe / no-cache / bad-json;
  * _assignment_context_from_assignment — both view modes;
  * the evaluate prompt and the class-insight prompt actually carry it.

Run:  python3 tests/test_doc_extract_cache.py   (in-process, CI suite)
"""
import asyncio
import json
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import mock_llm_server as mms
mock = mms.MockLLMServer().start()
import os
os.environ["BABELGRADE_LLM_BASE"] = mock.base_url
os.environ["BABELGRADE_LLM_MODEL"] = "mock-llm"

TMP = Path(tempfile.mkdtemp(prefix="bg_docx_"))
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


def fake_photo(name):
    # minimal valid 1x1 JPEG (the mock LLM never decodes it; the job worker
    # only re-encodes it to a data-URL)
    p = cfg.UPLOAD_DIR / name
    p.write_bytes(
        b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
        + b"\xff\xdb\x00\x43\x00" + b"\x08" * 64
        + b"\xff\xc0\x00\x0b\x08\x00\x01\x00\x01\x01\x01\x01\x00\xff\xc1\x00"
        + b"\x10\x08\x00\x01\x00\x01\x05\x11\x00\xff\xda\x00\x08\x01\x01\x00"
        + b"\x00\x3f\x00\x7b\x40\xff\xd9"
    )
    return name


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
    check("1. doc_extract_json column present", "doc_extract_json" in cols)
    check("1. doc_view_mode column present", "doc_view_mode" in cols)
    check("1. pieces_json column present (v7)", "pieces_json" in cols)
    check("1. lots_json column present (v8)", "lots_json" in cols)
    rep = db.verify(db._conn())
    check("1. verify() healthy", rep["ok"], str(rep.get("blocking")))

    from app import media, jobs as app_jobs

    # --------------------------------------------------- 2. fingerprint
    base = {"instruction_photo_names": ["i1.jpg"],
            "document_photo_names": ["d1.jpg", "d2.jpg"],
            "document_pdf_page_names": []}
    fp0 = app_jobs.doc_material_fingerprint(base)
    check("2. fingerprint deterministic",
          fp0 == app_jobs.doc_material_fingerprint(base))
    other = dict(base, document_photo_names=["d3.jpg"])
    check("2. fingerprint changes with material",
          app_jobs.doc_material_fingerprint(other) != fp0)

    # --------------------------------------- 3. context from assignment
    a_plain = {"name": "x", "instruction": "", "document_text": "",
               "document_photo_names": [fake_photo("doc-1.jpg")],
               "doc_view_mode": None}
    ctx = media._assignment_context_from_assignment(a_plain)
    check("3. no cache -> photos re-attached",
          len(ctx["document_photo_urls"]) == 1 and ctx["doc_extract"] is None)

    cache_blob = {"text": "CACHED DOC TEXT", "material_fp": 1,
                  "warnings": [], "extracted_at": "now", "model": "mock"}
    a_cached = dict(a_plain, doc_extract_json=json.dumps(cache_blob))
    ctx = media._assignment_context_from_assignment(a_cached)
    check("3. cache -> text in prompt", "CACHED DOC TEXT" in ctx["document_text"])
    check("3. cache -> photos NOT attached",
          not ctx["document_photo_urls"] and not ctx["document_images"])
    check("3. cache object carried", ctx["doc_extract"] == cache_blob)

    a_photos = dict(a_cached, doc_view_mode="photos")
    ctx = media._assignment_context_from_assignment(a_photos)
    check("3. view-mode photos -> photos attached again (+ shared text)",
          len(ctx["document_photo_urls"]) == 1
          and "CACHED DOC TEXT" in ctx["document_text"],
          str(ctx["document_text"])[:120])

    a_mixed = dict(a_cached, document_text="BASE TEXT")
    ctx = media._assignment_context_from_assignment(a_mixed)
    check("3. base text + cache both present",
          "BASE TEXT" in ctx["document_text"]
          and "CACHED DOC TEXT" in ctx["document_text"])

    # --------------------------------------------- 4. chain_doc_extract
    # text-only subject -> never enqueues
    r = c1.post("/api/assignments", data={"name": "texte seul",
                                          "doc_text": "un document en texte"})
    asg_text = r.json()
    check("4. text-only subject created", r.status_code == 200, r.text)
    check("4. no extract job for text-only subject",
          app_jobs.chain_doc_extract(asg_text["id"]) is None)
    r = c1.get(f"/api/assignments/{asg_text['id']}/doc-extract")
    check("4. status: has_images false for text-only",
          r.json()["has_images"] is False, r.text)

    # photos subject -> enqueued on create
    r = c1.post("/api/assignments",
                data={"name": "doc en photos"},
                files=[("doc_photos", ("d1.jpg", fake_photo("doc-1.jpg"),
                                       "image/jpeg")),
                       ("doc_photos", ("d2.jpg", fake_photo("doc-2.jpg"),
                                       "image/jpeg"))])
    asg_img = r.json()
    asg_id = asg_img["id"]
    check("4. photos subject created", r.status_code == 200, r.text)
    js = c1.get("/api/jobs", params={"limit": 200}).json()["jobs"]
    de = [j for j in js if j.get("kind") == "doc_extract"
          and (j.get("payload") or {}).get("assignment_id") == asg_id]
    check("4. extraction enqueued on create", len(de) == 1, str(de))
    jfin = poll_job(c1, de[0]["id"]) if de else {}
    check("4. extraction job done", jfin.get("status") == "done",
          jfin.get("error") or str(jfin.get("status")))
    r = c1.get(f"/api/assignments/{asg_id}/doc-extract")
    cache1 = r.json()["cache"]
    p1_text = (((cache1 or {}).get("pieces") or {}).get("dph0") or {}).get(
        "text", "")
    check("4. cache written on the assignment (form 2, per-piece)",
          cache1 and cache1.get("form") == 2
          and "MOCK SOURCE DOCUMENT TEXT" in p1_text,
          str(cache1)[:200])
    check("4. cache material fp matches",
          cache1.get("material_fp")
          == app_jobs.doc_material_fingerprint(asg_img))
    check("4. no running job after done", r.json()["running_job"] is None)
    check("4. idempotent: same material -> no new job",
          app_jobs.chain_doc_extract(asg_id) is None)
    # re-extract endpoint: wipes the cache, enqueues a fresh pass
    r = c1.post(f"/api/assignments/{asg_id}/doc-extract")
    check("4. re-extract returns a job handle", r.status_code == 200
          and r.json().get("job_id"), r.text)
    js = c1.get("/api/jobs", params={"limit": 200}).json()["jobs"]
    de2 = [j for j in js if j.get("kind") == "doc_extract"
           and (j.get("payload") or {}).get("assignment_id") == asg_id]
    jfin2 = poll_job(c1, max(j["id"] for j in de2))
    check("4. re-extraction done", jfin2.get("status") == "done",
          jfin2.get("error") or str(jfin2.get("status")))

    # --------------------- 5. doc-view-mode endpoint REMOVED (lot B)
    # Phase 2 lot B (2026-12-22): the text|photos view radio + its endpoint
    # were removed (the per-piece re-read toggle replaced them). The route
    # must now 404; the legacy doc_view_mode column still drives the
    # derivation (a photos-mode legacy row derives re_read document pieces).
    r = c1.put(f"/api/assignments/{asg_id}/doc-view-mode",
               data={"mode": "photos"})
    check("5. doc-view-mode endpoint removed (404/405)",
          r.status_code in (404, 405), str(r.status_code))
    ctx = media._assignment_context_from_assignment(
        dict(asg_img, doc_view_mode="photos"))
    check("5. legacy photos column still maps to re_read pieces",
          len(ctx["document_photo_urls"]) == 2,
          str(ctx.get("document_photo_urls"))[:80])

    # --------------------------------------------- 6. re-extract guards
    r = c1.post("/api/assignments/99999/doc-extract")
    check("6. re-extract unknown -> 404", r.status_code == 404)
    r = c1.post(f"/api/assignments/{asg_text['id']}/doc-extract")
    check("6. re-extract text-only -> 422", r.status_code == 422, r.text)

    # ------------------- 7. end-to-end: an evaluation reads the cache
    copy = fake_photo("copy-7.jpg")
    r = c1.post("/api/analyze",
                data={"kind": "written", "rubric_id": "att-exp-ecrite",
                      "assignment_id": asg_id, "target_level": "B1"},
                files=[("images", ("page1.jpg", copy, "image/jpeg"))])
    check("7. analyze enqueued", r.status_code == 200, r.text)
    handle = r.json()
    jfin = poll_job(c1, handle["job_id"], timeout=90)
    check("7. analyze job done", jfin.get("status") == "done",
          jfin.get("error") or str(jfin.get("status")))
    # the mock LLM's recorded prompt must carry the CACHED document text
    # and hold only ONE image (the student's copy) — not the two doc photos
    analyze_reqs = [b for b in mms.REQUEST_LOG
                    if "RUBRIC: Attestation" in mms.user_text_of(b)]
    req = analyze_reqs[-1] if analyze_reqs else {}
    utext = mms.user_text_of(req)
    n_imgs = sum(1 for m in req.get("messages", [])
                 if isinstance(m.get("content"), list)
                 for p in m["content"] if p.get("type") == "image_url")
    check("7. cached doc text in the evaluation prompt",
          "MOCK SOURCE DOCUMENT TEXT" in utext, utext[:200])
    check("7. only the student's copy photo sent (1 image)",
          n_imgs == 1, str(n_imgs))
    sub = db.get_submission(handle["submission_id"])
    ctx_json = sub.get("context") or {}
    check("7. submission context snapshot stays name-based",
          "document_photo_names" in ctx_json
          and not ctx_json.get("document_photo_urls"))

    # ------------------- 8. runner edge cases
    # no image material between enqueue and run -> done + skipped
    r = c1.post("/api/assignments", data={"name": "sans image"})
    asg_noimg = r.json()
    with db.db_tx() as c:
        jid = c.execute(
            "INSERT INTO jobs (kind,status,payload_json,created_at,owner_id) "
            "VALUES ('doc_extract','queued','{}','2026-01-01',1)").lastrowid
        c.commit()
    js_obj = app_jobs._new_stream(jid)
    asyncio.run(app_jobs._run_doc_extract(
        jid, js_obj, {"assignment_id": asg_noimg["id"]}))
    j = db.job_get(jid)
    check("8. no-image run finalizes done (skipped)",
          j["status"] == "done", str(j.get("error")))

    # empty LLM text -> the runner raises (the cache must never hold empties)
    with db.db_tx() as c:
        jid2 = c.execute(
            "INSERT INTO jobs (kind,status,payload_json,created_at,owner_id) "
            "VALUES ('doc_extract','queued','{}','2026-01-01',1)").lastrowid
        c.commit()
    import app.llm_client as lc
    real_chat = lc.chat
    lc.chat = lambda *a, **k: {"content": "", "usage": {}, "raw": {},
                               "truncated": False}
    raised = False
    try:
        asyncio.run(app_jobs._run_doc_extract(
            jid2, app_jobs._new_stream(jid2),
            {"assignment_id": asg_id}))
    except ValueError:
        raised = True
    finally:
        lc.chat = real_chat
    check("8. empty extraction reply raises", raised)
    a2 = db.get_assignment(asg_id)
    check("8. previous cache kept on failure",
          a2.get("doc_extract_json") is not None)

    # ------------------- 8b. runner validates the role partition
    # feat-doc-segments: a VALID split (concatenation == full text) is
    # stored in the cache; a BROKEN split (a gap in the middle) is dropped
    # + a warning, and the cache holds no segments for the piece.
    def run_extract_with(reply_pieces, assignment_id):
        import app.llm_client as _lc
        real = _lc.chat
        payload = {"pieces": reply_pieces, "warnings": []}
        _lc.chat = lambda *a, **k: {"content": json.dumps(payload),
                                    "usage": {}, "raw": {},
                                    "truncated": False}
        try:
            with db.db_tx() as c:
                jid = c.execute(
                    "INSERT INTO jobs (kind,status,payload_json,"
                    "created_at,owner_id) "
                    "VALUES ('doc_extract','queued','{}','2026-01-01',1)"
                ).lastrowid
                c.commit()
            asyncio.run(app_jobs._run_doc_extract(
                jid, app_jobs._new_stream(jid),
                {"assignment_id": assignment_id}))
        finally:
            _lc.chat = real
        return jid
    # its own subject (2 photos -> derived pieces dph0/dph1), so the main
    # subject's cache (sections 9-10) stays untouched
    r = c1.post("/api/assignments", data={"name": "segments run"},
                files=[("doc_photos", ("sg1.jpg", fake_photo("seg-8b-1.jpg"),
                                       "image/jpeg")),
                       ("doc_photos", ("sg2.jpg", fake_photo("seg-8b-2.jpg"),
                                       "image/jpeg"))])
    asg_seg8 = r.json()
    full = ("TASK STATEMENT A\nARTICLE TEXT B\nTASK STATEMENT C"
            "\nARTICLE TEXT D")
    good = {"dph0": {"text": full,
                     "segments": [{"role": "instruction",
                                   "text": "TASK STATEMENT A\n"
                                           "ARTICLE TEXT B"},
                                  {"role": "document",
                                   "text": "TASK STATEMENT C\n"
                                           "ARTICLE TEXT D"}],
                     "roles": ["document", "instruction"], "warning": ""},
             "dph1": {"text": "PIECE TWO TEXT", "segments": [],
                      "roles": [], "warning": ""}}
    j_good = run_extract_with(good, asg_seg8["id"])
    a_g = db.get_assignment(asg_seg8["id"])
    cache_g = json.loads(a_g["doc_extract_json"])
    check("8b. valid partition stored in the cache (segments kept)",
          j_good is not None
          and cache_g["pieces"]["dph0"].get("segments", [])
          == good["dph0"]["segments"]
          and "segments" not in cache_g["pieces"]["dph1"],
          str(cache_g.get("pieces", {}).get("dph0"))[:160])
    bad = dict(good, dph0={"text": full,
                           "segments": [{"role": "instruction",
                                         "text": "TASK STATEMENT A"},
                                        {"role": "document",
                                         "text": "ARTICLE TEXT D"}],
                           "roles": ["document", "instruction"],
                           "warning": ""})
    run_extract_with(bad, asg_seg8["id"])
    a_b = db.get_assignment(asg_seg8["id"])
    cache_b = json.loads(a_b["doc_extract_json"])
    check("8b. broken partition DROPPED (no segments in cache)",
          "segments" not in cache_b["pieces"]["dph0"],
          str(cache_b.get("pieces", {}).get("dph0"))[:160])
    check("8b. broken partition -> cache warning",
          any("does not add up" in w for w in cache_b["warnings"]),
          str(cache_b.get("warnings")))

    # ------------------- 9. class-insight prompt reads the cache
    from app import assess
    a = db.get_assignment(asg_id)
    msgs = assess.build_class_insight_messages(
        assignment=a, stats={"evaluations": 1, "by_class": [],
                             "evaluations_detail": []})
    user_txt = msgs[-1]["content"]
    check("9. stats prompt carries the cached document text",
          "MOCK SOURCE DOCUMENT TEXT" in user_txt, user_txt[:200])

    # ------------------- 10. cached instruction fold-back (2026-12-22)
    # The mock doc_extract reply now carries a non-empty `instruction`
    # field — the real shape of subject 320, where the printed questions
    # were filed into `instruction` instead of `text` (and the field was
    # read NOWHERE). It must be folded into the document text on every
    # read path: helper, context builder (both view modes), the evaluate
    # prompt, and the class-insight prompt.
    fold_src = "MOCK PRINTED QUESTIONS — 1. Present the document"
    a_img = db.get_assignment(asg_id) or {}
    cached_full = media.cached_doc_text(a_img)
    check("10. cached_doc_text folds instruction into text",
          "MOCK SOURCE DOCUMENT TEXT" in cached_full and fold_src in cached_full,
          cached_full[:200])
    dup = {"text": "HEAD\nMOCK PRINTED QUESTIONS",
           "instruction": "MOCK PRINTED QUESTIONS"}
    check("10. cached_doc_text dedupes an already-embedded instruction",
          media.cached_doc_text({"doc_extract_json": json.dumps(dup)})
          == "HEAD\nMOCK PRINTED QUESTIONS")
    check("10. cached_doc_text empty without cache",
          media.cached_doc_text({"doc_extract_json": None}) == "")
    check("10. cached_doc_text tolerant to bad json",
          media.cached_doc_text({"doc_extract_json": "not-json"}) == "")
    ctx = media._assignment_context_from_assignment(
        dict(a_img, doc_view_mode="text"))
    check("10. context text-mode carries the folded questions",
          fold_src in ctx["document_text"], ctx["document_text"][:200])
    ctx = media._assignment_context_from_assignment(
        dict(a_img, doc_view_mode="photos"))
    check("10. context photos-mode ALSO carries the folded questions",
          fold_src in ctx["document_text"]
          and len(ctx["document_photo_urls"]) == 2,
          ctx["document_text"][:200])
    r = c1.post("/api/analyze",
                data={"kind": "written", "rubric_id": "att-exp-ecrite",
                      "assignment_id": asg_id, "target_level": "B1"},
                files=[("images", ("page10.jpg", fake_photo("copy-10.jpg"),
                                   "image/jpeg"))])
    check("10. analyze enqueued", r.status_code == 200, r.text)
    jfin = poll_job(c1, r.json()["job_id"], timeout=90)
    check("10. analyze job done", jfin.get("status") == "done",
          jfin.get("error") or str(jfin.get("status")))
    analyze_reqs = [b for b in mms.REQUEST_LOG
                    if "RUBRIC: Attestation" in mms.user_text_of(b)]
    check("10. evaluate prompt carries the folded questions",
          analyze_reqs and fold_src in mms.user_text_of(analyze_reqs[-1]),
          mms.user_text_of(analyze_reqs[-1])[:200] if analyze_reqs else "no analyze req")
    msgs = assess.build_class_insight_messages(
        assignment=a_img, stats={"evaluations": 1, "by_class": [],
                                 "evaluations_detail": []})
    check("10. class-insight prompt carries the folded questions",
          fold_src in msgs[-1]["content"], msgs[-1]["content"][:200])
    # regression (subject 320): the class insight had a "view mode" gate
    # that DROPPED the cache in photos mode even though it has no image
    # channel — it must read the cache in BOTH modes now.
    msgs = assess.build_class_insight_messages(
        assignment=dict(a_img, doc_view_mode="photos"),
        stats={"evaluations": 1, "by_class": [], "evaluations_detail": []})
    check("10. class-insight carries the cache in photos mode too",
          fold_src in msgs[-1]["content"], msgs[-1]["content"][:200])

    # ---------------- 11. Phase 2 per-piece routing (form 2)
    # A subject whose pieces_json declares multi-role pieces: one photo with
    # roles [document, instruction] (the McCartney comprehension sheet) + one
    # photo with the eval_notes role. The form-2 cache holds per-piece text.
    # The document AND instruction blocks must both carry the sheet's text;
    # the eval-notes block must carry the second piece's text; a re_read
    # piece keeps BOTH its text and its raw image.
    fake_photo("piece-11a.jpg")
    fake_photo("piece-11b.jpg")
    form2_cache = {"form": 2,
                   "pieces": {"p11a": {"text": "FORM2 SHEET TEXT"},
                              "p11b": {"text": "FORM2 NOTES TEXT"}},
                   "material_fp": 1, "warnings": [],
                   "extracted_at": "now", "model": "mock"}
    a_form2 = {"name": "f2", "instruction": "", "document_text": "",
               "eval_notes": "",
               "pieces_json": json.dumps([
                   {"id": "p11a", "kind": "photo",
                    "roles": ["document", "instruction"],
                    "re_read": False, "name": "piece-11a.jpg"},
                   {"id": "p11b", "kind": "photo",
                    "roles": ["eval_notes"], "re_read": True,
                    "name": "piece-11b.jpg"}])}
    a_form2["doc_extract_json"] = json.dumps(form2_cache)
    ctx = media._assignment_context_from_assignment(a_form2)
    check("11. multi-role piece lands in document AND instruction blocks",
          "FORM2 SHEET TEXT" in ctx["document_text"]
          and "FORM2 SHEET TEXT" in ctx["instruction"],
          ctx["document_text"][:80] + " | " + ctx["instruction"][:80])
    check("11. eval_notes piece text in the eval notes",
          "FORM2 NOTES TEXT"
          in media.role_block_text(a_form2, "eval_notes"))
    check("11. re_read piece keeps its raw image (+ its text)",
          len(ctx["eval_note_photo_urls"]) == 1
          and "FORM2 NOTES TEXT" in media.role_block_text(a_form2, "eval_notes"))
    check("11. doc_extract_warnings present in context",
          isinstance(ctx["doc_extract_warnings"], list))
    # class insight (no image channel) reads the per-piece texts too
    ci = assess.build_class_insight_messages(
        assignment=a_form2, stats={"evaluations_detail": []})
    ci_text = " ".join(m.get("content", "") for m in ci
                       if isinstance(m.get("content"), str))
    check("11. class insight carries the form-2 per-piece texts",
          "FORM2 SHEET TEXT" in ci_text and "FORM2 NOTES TEXT" in ci_text,
          ci_text[:160])
    # pieces endpoint exposes the parsed list
    r = c1.get(f"/api/assignments/{asg_id}")
    check("11. GET assignment exposes the derived pieces list",
          r.status_code == 200 and isinstance(r.json().get("pieces"), list),
          str(r.json().get("pieces"))[:120])

    # -------- 11b. feat-doc-segments: a validated split routes PER ROLE
    # The same multi-role piece now carries segments whose concatenation
    # reproduces the full text: each prompt block gets ONLY its role's
    # verbatim segment — no more full-text duplication across blocks.
    from app import pieces as pieces_mod
    sheet_instr = "SHEET TASK — answer the three questions in 100 words."
    sheet_doc = "SHEET ARTICLE — Once upon a time, in a far kingdom…"
    seg_cache = {"form": 2,
                 "pieces": {"p11a": {"text": sheet_instr + "\n" + sheet_doc,
                                     "segments": [
                                         {"role": "instruction",
                                          "text": sheet_instr},
                                         {"role": "document",
                                          "text": sheet_doc}]},
                            "p11b": {"text": "FORM2 NOTES TEXT"}},
                 "material_fp": 1, "warnings": [],
                 "extracted_at": "now", "model": "mock"}
    a_seg = dict(a_form2, doc_extract_json=json.dumps(seg_cache))
    check("11b. piece_segments() reads the validated split",
          pieces_mod.piece_segments(seg_cache, "p11a")
          == [{"role": "instruction", "text": sheet_instr},
              {"role": "document", "text": sheet_doc}]
          and pieces_mod.piece_segments(seg_cache, "p11b") == [])
    check("11b. piece_segments() ignores form-1 / unknown shapes",
          pieces_mod.piece_segments(cache_blob, "doc-1.jpg") == []
          and pieces_mod.piece_segments(None, "p11a") == [])
    ctx_s = media._assignment_context_from_assignment(a_seg)
    check("11b. document block carries ONLY the document segment",
          sheet_doc in ctx_s["document_text"]
          and sheet_instr not in ctx_s["document_text"],
          ctx_s["document_text"][:120])
    check("11b. instruction block carries ONLY the instruction segment",
          sheet_instr in ctx_s["instruction"]
          and sheet_doc not in ctx_s["instruction"],
          ctx_s["instruction"][:120])
    # the typed base of a block is still layered on top of its segments
    a_seg_typed = dict(a_seg, instruction="TYPED CONSIGNE BASE")
    ctx_t = media._assignment_context_from_assignment(a_seg_typed)
    check("11b. typed instruction base + segment coexist",
          "TYPED CONSIGNE BASE" in ctx_t["instruction"]
          and sheet_instr in ctx_t["instruction"]
          and sheet_doc not in ctx_t["instruction"])
    # a split MISSING one declared role falls back to the full text
    # for that role (+ a warning), never a hole.
    seg_missing = {"form": 2,
                   "pieces": {"p11a": {"text": sheet_instr + "\n" + sheet_doc,
                                       "segments": [
                                           {"role": "instruction",
                                            "text": sheet_instr}]},
                              "p11b": {"text": "FORM2 NOTES TEXT"}},
                   "material_fp": 1, "warnings": [],
                   "extracted_at": "now", "model": "mock"}
    ctx_m = media._assignment_context_from_assignment(
        dict(a_form2, doc_extract_json=json.dumps(seg_missing)))
    check("11b. missing segment -> full text in that role (+ warning)",
          sheet_doc in ctx_m["document_text"]
          and any("no matching" in w for w in
                  ctx_m["doc_extract_warnings"]),
          str(ctx_m["doc_extract_warnings"]))

    # ------------------- 12. Phase 2 lot B — the client ANNOTATION contract
    # The editor ships {id, roles, re_read} per piece id (it cannot know the
    # server-generated pg-… names); the save materialises it against the
    # effective file columns and stores the full pieces_json.
    r = c1.put(f"/api/assignments/{asg_id}",
               data={"name": "doc en photos",
                     "pieces": json.dumps([
                         {"id": "dph0", "roles": ["document", "instruction"],
                          "re_read": False, "auto_classified": True},
                         {"id": "dph1", "roles": ["eval_notes"],
                          "re_read": True, "auto_classified": False}])})
    check("12. PUT with pieces annotation stores materialised pieces_json",
          r.status_code == 200
          and r.json().get("pieces_json"), r.text[:200])
    stored = json.loads(r.json()["pieces_json"])
    by_id = {p["id"]: p for p in stored}
    check("12. dph0 materialised with real name + both roles",
          by_id["dph0"]["roles"] == ["document", "instruction"]
          and by_id["dph0"]["name"].endswith(".jpg")
          and by_id["dph0"]["re_read"] is False,
          str(by_id.get("dph0"))[:160])
    check("12. dph1 re_read + eval_notes role honoured",
          by_id["dph1"]["roles"] == ["eval_notes"]
          and by_id["dph1"]["re_read"] is True,
          str(by_id.get("dph1"))[:160])
    # re-annotation WITHOUT re-uploading the files: the names survive
    r = c1.put(f"/api/assignments/{asg_id}",
               data={"name": "doc en photos",
                     "pieces": json.dumps([
                         {"id": "dph0", "roles": ["document"],
                          "re_read": False, "auto_classified": False}])})
    stored = json.loads(r.json()["pieces_json"])
    check("12. re-annotation keeps the stored names, drops dph1 annotation",
          {p["id"]: p for p in stored}["dph0"]["name"].endswith(".jpg")
          and {p["id"]: p for p in stored}["dph1"]["roles"] == ["eval_notes"],
          str(stored)[:200])
    # broken JSON must reject the save (422) — never a half-corrupt list
    r = c1.put(f"/api/assignments/{asg_id}",
               data={"name": "doc en photos", "pieces": "{not-json"})
    check("12. broken pieces JSON -> 422", r.status_code == 422)
    # the extractor's suggested roles surface through the status endpoint
    r = c1.get(f"/api/assignments/{asg_id}/doc-extract")
    check("12. status exposes suggested_roles (advisory pre-fill)",
          isinstance(r.json().get("suggested_roles"), dict),
          str(r.json())[:200])
    check("12. status no longer exposes the removed view mode",
          "mode" not in r.json(), str(r.json())[:120])

    # ------------------------------------------------------------- summary
    n_fail = sum(1 for _, ok in RESULTS if not ok)
    print(f"\n{len(RESULTS) - n_fail}/{len(RESULTS)} checks passed")
    sys.exit(1 if n_fail else 0)
