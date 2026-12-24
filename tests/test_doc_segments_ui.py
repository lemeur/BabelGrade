#!/usr/bin/env python3
"""feat-doc-segments (2026-12-24) — UI: the AI's per-role split of a
source-document piece, tinted in the subject detail + the job 👁.

When a subject's source document is ONE sheet carrying BOTH the document
and the task statement (the "McCartney" comprehension sheet), the
`doc_extract` job now asks the LLM to split the transcribed text into
contiguous, verbatim ROLE SEGMENTS (document / instruction). This suite
verifies the teacher can SEE that split — which part of the extracted text
is routed to which prompt block — in both display points:

 1. docxSegmentsHtml() (pure): a form-2 cache WITH segments renders one
    tinted card per role (data-role=document blue / instruction amber /
    eval_notes violet) with the verbatim text; the "no split" legend is
    present. A form-2 cache WITHOUT segments renders one NEUTRAL full-text
    card (the pre-segments look); a form-1 / empty cache returns null
    (caller falls back to the plain text block).
 2. docxViewerHtml() (pure, the job 👁 body): shows the tinted cards when
    the cache is segmented, else the plain <pre> full text.
 3. The REAL subject-detail modal: with the read-only doc-extract status
    endpoint intercepted to return a synthetic segmented cache, opening the
    detail + expanding the "Extracted text" preview shows the tinted
    .docx-seg cards in the live DOM (not just the pure function).
 4. i18n: the new `td.docxSegments` legend key exists ×4 and the role
    labels reuse the existing asg.role* keys (EN/FR spot-check).

Teardown deletes the probe assignment + its uploaded media.

Run:  /home/tibo/.cache/pwvenv/bin/python tests/test_doc_segments_ui.py
"""
import os, sys
import _testpw as TESTPW
from playwright.sync_api import sync_playwright
from PIL import Image, ImageDraw

BASE = "http://127.0.0.1:8090"
OUT = os.path.dirname(os.path.abspath(__file__))
PASS, FAIL = [], []


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name +
          ((" | " + str(extra)) if extra and not cond else ""))


def mk_img(path, text):
    im = Image.new("RGB", (700, 500), "white")
    ImageDraw.Draw(im).text((50, 50), text, fill="black")
    im.save(path)


def login(pg, lang="fr"):
    pg.add_init_script(f"localStorage.setItem('babelgrade-lang','{lang}')")
    pg.goto(BASE, wait_until="networkidle")
    pg.wait_for_selector("#auth-username", state="visible")
    pg.fill("#auth-username", "tibo")
    pg.fill("#auth-password", TESTPW.pw())
    pg.click("#auth-login-btn")
    pg.wait_for_selector("#user-chip-wrap:not(.hide)", timeout=20000)
    pg.wait_for_timeout(600)


SEG_CACHE = {
    "form": 2,
    "sources": ["dph0"],
    "pieces": {"dph0": {
        "text": "TASK STATEMENT — write a 150-word review.\n"
                "MOCK ARTICLE — Once upon a time, in a far kingdom…",
        "segments": [
            {"role": "instruction",
             "text": "TASK STATEMENT — write a 150-word review."},
            {"role": "document",
             "text": "MOCK ARTICLE — Once upon a time, in a far kingdom…"},
        ]}},
    "photo_names": {"dph0": ["pg-seg.jpg"]},
    "material_fp": 1, "warnings": [], "extracted_at": "now",
    "model": "mock",
}
PLAIN_CACHE = {
    "form": 2, "sources": ["dph0"],
    "pieces": {"dph0": {"text": "WHOLE PIECE TEXT (no split)"}},
    "photo_names": {"dph0": ["pg-seg.jpg"]}, "material_fp": 1,
    "warnings": [], "extracted_at": "now", "model": "mock",
}


def main():
    img = os.path.join(OUT, "doc_segments_probe.png")
    mk_img(img, "probe source sheet")

    asg_id = None
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1280, "height": 900},
                                  device_scale_factor=2)
        pg = ctx.new_page()
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        login(pg, "fr")

        # ---- create a photo subject via the API (probe media, synthetic)
        # Playwright fetch: only ONE of data/form/multipart — multipart
        # carries both the text fields (strings) and the file (object).
        r = ctx.request.post(f"{BASE}/api/assignments",
                            multipart={"name": "doc segments probe",
                                       "kind": "written",
                                       "skill": "comprehension",
                                       "doc_photos": {"name": "probe.png",
                                                     "mimeType": "image/png",
                                                     "buffer":
                                                     open(img, "rb").read()}})
        check("0. probe subject created", r.status == 200, r.text()[:200])
        asg_id = r.json().get("id")
        check("0. subject has a stored photo (doc block renders)",
              asg_id is not None)

        # ---- 1. docxSegmentsHtml() pure: segmented + fallback shapes
        seg = pg.evaluate("""() => {
            const segHtml = docxSegmentsHtml(%s);
            const plain = docxSegmentsHtml(%s);
            const form1 = docxSegmentsHtml({text: 'BODY', form: 1});
            const empty = docxSegmentsHtml(null);
            const read = (htmlStr) => {
                if (!htmlStr) return null;
                const host = document.createElement('div');
                host.innerHTML = htmlStr;
                return {
                    n: host.querySelectorAll('.docx-seg').length,
                    roles: [...host.querySelectorAll('.docx-seg[data-role]')]
                            .map(e => e.dataset.role),
                    tags: [...host.querySelectorAll('.docx-seg-tag')]
                            .map(e => e.textContent.trim()),
                    legend: (host.querySelector('.docx-segs .muted')||{}).textContent||'',
                    docTxt: (host.querySelector('[data-role=document] pre')||{}).textContent||'',
                    instrTxt: (host.querySelector('[data-role=instruction] pre')||{}).textContent||'',
                };
            };
            return {seg: read(segHtml), plain: read(plain),
                    form1: form1 === null, empty: empty === null};
        }""" % (jsdump(SEG_CACHE), jsdump(PLAIN_CACHE)))
        check("1. segmented cache -> 2 tinted cards (instruction + document)",
              seg["seg"] and seg["seg"]["n"] == 2
              and set(seg["seg"]["roles"]) == {"instruction", "document"},
              str(seg["seg"]))
        check("1. the verbatim segment text renders per role",
              seg["seg"] and "MOCK ARTICLE" in seg["seg"]["docTxt"]
              and "150-word review" in seg["seg"]["instrTxt"],
              str(seg["seg"]))
        check("1. segmented cache shows the 'how split' legend",
              seg["seg"] and "découpé" in seg["seg"]["legend"],
              str(seg["seg"]["legend"]) if seg["seg"] else "")
        check("1. no-segment form-2 -> null (plain-text fallback, same look)",
              seg["plain"] is None, str(seg["plain"]))
        check("1. form-1 / null cache -> null (plain-text fallback)",
              seg["form1"] is True and seg["empty"] is True, str(seg))

        # ---- 2. docxViewerHtml() pure: the job 👁 body
        viewer = pg.evaluate("""(args) => {
            const [segCache, plainCache] = args;
            const vs = docxViewerHtml(1, null, null, segCache, null);
            const vp = docxViewerHtml(1, null, null, plainCache, null);
            const read = (htmlStr) => {
                if (!htmlStr) return null;
                const host = document.createElement('div');
                host.innerHTML = htmlStr;
                return {
                    segs: host.querySelectorAll('.docx-seg').length,
                    pres: host.querySelectorAll('pre').length,
                    txt: host.textContent,
                };
            };
            const docS = document.createElement('div'); docS.innerHTML = vs;
            const docP = document.createElement('div'); docP.innerHTML = vp;
            return {seg: read(docS.innerHTML), plain: read(docP.innerHTML)};
        }""", [SEG_CACHE, PLAIN_CACHE])
        check("2. 👁 viewer shows tinted cards for a segmented cache",
              viewer["seg"]["segs"] == 2, str(viewer["seg"]))
        check("2. 👁 viewer falls back to a plain <pre> when unsplit",
              viewer["plain"]["segs"] == 0 and viewer["plain"]["pres"] >= 1
              and "WHOLE PIECE TEXT" in viewer["plain"]["txt"],
              str(viewer["plain"]))

        # ---- 3. the REAL subject-detail modal renders the tinted cards ---
        # Intercept the read-only doc-extract status endpoint to return the
        # synthetic segmented cache (deterministic; no live LLM, no DB write).
        def on_status(route):
            route.fulfill(status=200, content_type="application/json",
                          body=jsdump({"cache": SEG_CACHE,
                                       "running_job": None,
                                       "suggested_roles": {},
                                       "has_images": True}))
        pg.route(f"**/api/assignments/{asg_id}/doc-extract", on_status)
        pg.evaluate("() => { closeAssignmentDetail(); }")
        # the in-memory ASSIGNMENTS cache predates the probe subject —
        # reload it so openAssignmentDetail() finds the row
        pg.evaluate("() => loadAssignments()")
        pg.wait_for_timeout(300)
        pg.evaluate(f"() => openAssignmentDetail({asg_id})")
        pg.wait_for_selector("#assignment-detail-overlay:not(.hide)",
                             timeout=8000)
        pg.wait_for_timeout(300)
        # expand the "Extracted text" preview (starts collapsed)
        pg.click("#asgd-docx-toggle")
        pg.wait_for_timeout(250)
        live = pg.evaluate("""() => {
            const box = $('#asgd-docx-text');
            if (!box) return {box: false};
            const segs = [...box.querySelectorAll('.docx-seg')];
            return {
                box: true,
                visible: !box.classList.contains('hide'),
                n: segs.length,
                roles: segs.map(s => s.dataset.role),
                instrVisible: (box.querySelector('[data-role=instruction]')
                               || {}).offsetParent !== undefined,
                docTxt: (box.querySelector('[data-role=document] pre')||{}).textContent||'',
                instrTxt: (box.querySelector('[data-role=instruction] pre')||{}).textContent||'',
            };
        }""")
        check("3. detail modal preview is expanded + shows tinted cards",
              live.get("box") and live.get("visible") and live.get("n") == 2,
              str(live))
        check("3. the LIVE DOM carries both role segments (verbatim)",
              live.get("instrVisible") and "MOCK ARTICLE" in live.get("docTxt", "")
              and "150-word review" in live.get("instrTxt", ""),
              str(live))
        pg.evaluate("() => { closeAssignmentDetail(); }")
        pg.unroute(f"**/api/assignments/{asg_id}/doc-extract")

        # ---- 4. i18n: the legend key exists ×4, role labels reuse asg.role*
        i18n = pg.evaluate("""() => ({
            legendFr: I18N.fr['td.docxSegments'],
            legendEn: I18N.en['td.docxSegments'],
            legendEs: I18N.es['td.docxSegments'],
            legendDe: I18N.de['td.docxSegments'],
            roleDoc: I18N.fr['asg.roleDoc'],
            roleInstr: I18N.fr['asg.roleInstr'],
        })""")
        check("4. td.docxSegments defined in all 4 languages",
              all(i18n[k] for k in ("legendFr", "legendEn", "legendEs",
                                    "legendDe")), str(i18n))
        check("4. role labels reuse the existing asg.role* keys",
              bool(i18n["roleDoc"]) and bool(i18n["roleInstr"]), str(i18n))

        # ---- 5. teardown ---------------------------------------------
        try:
            ctx.request.delete(f"{BASE}/api/assignments/{asg_id}")
        except Exception as e:
            print("teardown delete warn:", e)
        if os.path.exists(img):
            os.remove(img)
        check("no JS errors during the suite", not errs, errs[:3])
        pg.close()
        browser.close()

    print("=" * 40)
    print(f"=== {len(PASS)} PASS / {len(FAIL)} FAIL ===")
    if FAIL:
        print("FAILED:", FAIL)
        sys.exit(1)
    print("ALL PASS — test_doc_segments_ui (feat-doc-segments)")


def jsdump(obj):
    import json
    return json.dumps(obj)


if __name__ == "__main__":
    main()
