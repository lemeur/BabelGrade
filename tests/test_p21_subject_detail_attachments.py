#!/usr/bin/env python3
"""2026-12-21 P21: subject detail modal — attachment rendering fix.

Bug: renderAssignmentDetail pushed *.pdf entries into the <img> media
list; Chromium cannot paint a PDF in an <img>, so énoncé/consignes
PDFs showed as broken/blank thumbnails in the subject detail modal
("pièces jointes disparues") while the evaluation history view showed
the same files fine (📄 links + page JPEGs). Also
eval_notes_photo_names / eval_notes_pdf_page_names were never pushed
to the media list at all → consignes photos silently dropped.

Fix under test (static/app.js, renderAssignmentDetail media block):
- *.pdf entries render as 📄 text links (a.res, href=/api/files/<name>)
  and are NOT <img> thumbnails
- image entries (jpg/png/jpeg) render as <img> thumbnails, all loaded
  (naturalWidth > 0)
- eval_notes_photo_names + eval_notes_pdf_page_names now included
- audio stays a 🎧 link

Seeding: one subject via multipart POST /api/assignments (shared
BrowserContext request → session cookie) with instruction PDF+2 photos
and eval-notes PDF+2 photos. Teardown: DELETE the subject + its
uploaded files.
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _testpw as TESTPW
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8090"
OUT = os.path.dirname(os.path.abspath(__file__))
PROBE = "P21 asgd files 2026-12-21"
PASS, FAIL = [], []

def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (f" | {extra}" if extra else ""))

def mk_img(path, text):
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (800, 600), "white")
    ImageDraw.Draw(im).text((60, 60), text, fill="black")
    im.save(path)

def mk_pdf(path, text):
    # single-page image-only PDF via PIL (test venv has no pymupdf)
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (1200, 1600), "white")
    ImageDraw.Draw(im).text((80, 120), text, fill="black")
    im.save(path, "PDF", resolution=100.0)

with sync_playwright() as p:
    b = p.chromium.launch(headless=True, args=["--no-sandbox"])
    ctx = b.new_context(viewport={"width": 1280, "height": 900})
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))

    pg.add_init_script("localStorage.setItem('babelgrade-lang','fr')")
    pg.goto(BASE, wait_until="networkidle")
    pg.wait_for_selector("#auth-username", state="visible")
    pg.fill("#auth-username", "tibo"); pg.fill("#auth-password", TESTPW.pw())
    pg.click("#auth-login-btn")
    pg.wait_for_selector("#user-chip-wrap:not(.hide)", timeout=20000)
    pg.wait_for_timeout(800)

    # clean leftovers
    pg.evaluate("""async n => {
        const list = await (await fetch('/api/assignments')).json();
        const ids = (Array.isArray(list)?list:list.items||[])
          .filter(a=>a.name===n).map(a=>a.id);
        await Promise.all(ids.map(id=>fetch('/api/assignments/'+id,{method:'DELETE'})));
    }""", PROBE)

    # fixtures
    tmp = os.path.join(OUT, "p21_fixtures"); os.makedirs(tmp, exist_ok=True)
    f_instr_pdf = f"{tmp}/p21_instr.pdf";  mk_pdf(f_instr_pdf, "INSTRUCTION PDF P21")
    f_eval_pdf  = f"{tmp}/p21_eval.pdf";   mk_pdf(f_eval_pdf,  "EVAL NOTES PDF P21")
    f_ip_a = f"{tmp}/p21_ipa.png";  mk_img(f_ip_a, "INSTR PHOTO A")
    f_ip_b = f"{tmp}/p21_ipb.png";  mk_img(f_ip_b, "INSTR PHOTO B")
    f_en_c = f"{tmp}/p21_enc.png";  mk_img(f_en_c, "EVAL NOTES PHOTO C")
    f_en_d = f"{tmp}/p21_end.jpg";  mk_img(f_en_d, "EVAL NOTES PHOTO D")

    # seed the subject via in-browser FormData (File objects from base64) —
    # the session cookie rides along automatically
    import base64
    def b64(path):
        return base64.b64encode(open(path, "rb").read()).decode()
    seeded = pg.evaluate("""async o => {
        const mk = async (b64, name, mime) => {
            const bin = atob(b64);
            const arr = new Uint8Array(bin.length);
            for (let i = 0; i < bin.length; i++) arr[i] = bin.charCodeAt(i);
            return new File([arr], name, {type: mime});
        };
        const fd = new FormData();
        fd.append('name', o.name);
        fd.append('target_level','B2');
        fd.append('skill','comprehension');
        fd.append('kind','written');
        fd.append('instruction','P21 instruction text');
        fd.append('eval_notes','P21 eval notes text');
        fd.append('instruction_pdf',  await mk(o.instrPdf,  'p21_instr.pdf', 'application/pdf'));
        fd.append('instruction_photos', await mk(o.ipA, 'p21_ipa.png','image/png'));
        fd.append('instruction_photos', await mk(o.ipB, 'p21_ipb.png','image/png'));
        fd.append('eval_notes_pdf',   await mk(o.evalPdf, 'p21_eval.pdf',  'application/pdf'));
        fd.append('eval_notes_photos', await mk(o.enC, 'p21_enc.png', 'image/png'));
        fd.append('eval_notes_photos', await mk(o.enD, 'p21_end.jpg', 'image/jpeg'));
        const r = await fetch('/api/assignments',{method:'POST',body:fd});
        return {status:r.status, data: await r.json().catch(()=>null)};
    }""", {
        "name": PROBE,
        "instrPdf": b64(f_instr_pdf), "evalPdf": b64(f_eval_pdf),
        "ipA": b64(f_ip_a), "ipB": b64(f_ip_b),
        "enC": b64(f_en_c), "enD": b64(f_en_d),
    })
    check("seed: POST /api/assignments = 200", seeded["status"] == 200, seeded["status"])
    asg = seeded.get("data") or {}
    asgid = asg.get("id")
    check("seed: all slots stored",
          asg.get("instruction_pdf_name") and asg.get("eval_notes_pdf_name")
          and len(asg.get("instruction_photo_names") or []) == 2
          and len(asg.get("eval_notes_photo_names") or []) == 2,
          {k: asg.get(k) for k in ("instruction_pdf_name","eval_notes_pdf_name",
                                   "instruction_photo_names","eval_notes_photo_names")})

    # open the detail modal and inspect the Files block
    pg.evaluate("navGo('assignments')")
    pg.wait_for_selector("#assignments tbody tr, #asg-cards .hcard", timeout=20000)
    pg.evaluate(f"openAssignmentDetail({asgid})")
    pg.wait_for_selector("#assignment-detail-overlay:not(.hide)", timeout=5000)
    pg.wait_for_timeout(600)
    st = pg.evaluate("""() => {
        const body = document.querySelector('#asgd-body');
        const imgs = [...body.querySelectorAll('img')].map(i => ({
            src: i.src.split('/').pop(),
            isPdf: /\\.pdf$/.test(i.src),
            ok: i.complete && i.naturalWidth > 0
        }));
        const pdfLinks = [...body.querySelectorAll('a.res')].filter(a =>
            /\\.pdf$/.test(a.getAttribute('href') || ''))
            .map(a => ({h: a.getAttribute('href').split('/').pop(),
                        txt: a.textContent.trim().slice(0, 60)}));
        const fileItems = [...body.querySelectorAll('a[href^="/api/files"]')]
            .filter(a => !a.closest('.btn') && !a.closest('[class*="action"]'))
            .map(a => (a.getAttribute('href') || '').split('/').pop());
        return {imgs, pdfLinks, fileItems, nAll: fileItems.length};
    }""")
    check("detail: NO pdf rendered as <img>",
          st and not any(i["isPdf"] for i in st["imgs"]), st["imgs"])
    check("detail: instruction PDF -> 📄 link",
          st and any("instruction" not in l["h"] and l["h"].endswith(".pdf")
                     for l in st["pdfLinks"]), st["pdfLinks"])
    check("detail: both PDFs are text links",
          st and len(st["pdfLinks"]) == 2, st["pdfLinks"])
    check("detail: all <img> thumbnails loaded (no broken boxes)",
          st and st["imgs"] and all(i["ok"] for i in st["imgs"]), st["imgs"])
    # 2 instruction photos + 2 eval-notes photos = 4 thumbnails
    check("detail: instruction + eval-notes photos all present (4 <img>)",
          st and len(st["imgs"]) == 4, f"n={len(st.get('imgs', []))}")
    check("detail: eval-notes photo files in the DOM",
          st and sum(1 for n in st["fileItems"]
                     if n and n.startswith('pg-')) >= 2, st["fileItems"])
    check("detail: total media items = 6 (2 pdf + 4 photos)",
          st and st["nAll"] == 6, st["nAll"])
    pg.screenshot(path=os.path.join(OUT, "p21_detail_files.png"))
    pg.keyboard.press("Escape")
    pg.wait_for_timeout(300)

    check("no JS page errors", not errs, errs[:3])

    # teardown: subject + its uploads
    d = ctx.request.delete(BASE + f"/api/assignments/{asgid}")
    check("teardown: DELETE subject = 200", d.status == 200, d.status)
    for name in (asg.get("instruction_pdf_name"), asg.get("eval_notes_pdf_name"),
                 *(asg.get("instruction_photo_names") or []),
                 *(asg.get("eval_notes_photo_names") or []),
                 *(asg.get("document_pdf_page_names") or [])):
        if name:
            pth = os.path.join(os.path.dirname(OUT), "data", "uploads", name)
            if os.path.exists(pth):
                os.remove(pth)
    shutil_rm = [f for f in os.listdir(tmp)]
    for f in shutil_rm:
        os.remove(os.path.join(tmp, f))
    os.rmdir(tmp)

    b.close()

print("=" * 40)
print(f"=== {len(PASS)} PASS / {len(FAIL)} FAIL ===")
if FAIL:
    print("FAILED:", FAIL)
    sys.exit(1)
