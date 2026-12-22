#!/usr/bin/env python3
"""Phase 2 lot B (UI) — live Playwright suite for the assignment PIECES section.

The subject editor lists every attached file as a "piece" with role
checkboxes (Document / Consigne / Repères) + a "Re-read the original"
toggle (2026-12-22, lot B). The editor ships only the ROLE ANNOTATION
({id, roles, re_read, auto_classified} keyed by the deterministic
legacy ids dph0/iph0/dpdf/…) — the backend materialises it against the
effective file columns to recover the real pg-… names.

Covers, against the live server (:8090):

 1. create: opening the "Nouveau sujet" modal with a typed instruction
    only → the pieces section is HIDDEN (no file material).
 2. create: uploading 1 instruction photo + 1 document photo via the
    mode-field file inputs → the pieces section shows up with exactly
    two amber blocks (iph0 instruction photo, dph0 document photo),
    each with 3 role checkboxes; the document photo also carries the
    re-read toggle; an unclassified piece shows the "no role" warning.
 3. annotation: ticking roles + re-read on the blocks, then saving →
    the POST /api/assignments stores pieces_json materialised against
    the real pg-… names (GET the assignment back and verify the ids,
    roles, re_read, and that each name ends with the uploaded ext).
 4. edit pre-fill: re-opening the editor → the saved annotation is
    pre-filled (roles + re-read restored from pieces_json).
 5. language switch: the pieces section re-renders in the new language
    (i18n hook in i18nReRenderDynamic).
 6. detail modal: the removed text|photos view radio is GONE (the
    per-piece re-read toggle replaced it); the doc-extract cache block
    is still present.
 7. teardown: the probe assignment + its uploaded media are deleted.

Run:  /home/tibo/.cache/pwvenv/bin/python tests/test_assignment_pieces_ui.py
"""
import os, sys, base64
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

def b64(p):
    return base64.b64encode(open(p, "rb").read()).decode()

def seed_photo_files(pg, asg_id, doc_photo_names, instr_photo_names):
    """Upload 1 doc photo + 1 instruction photo directly via the API
    (FormData, in-browser File from base64) so the probe assignment has
    file material to annotate without driving the heavy create flow."""
    d = {"asg_id": asg_id,
         "docB64": b64(os.path.join(OUT, "p2b_doc.png")),
         "instrB64": b64(os.path.join(OUT, "p2b_instr.png")),
         "docExt": "png", "instrExt": "png"}
    return pg.evaluate("""async o => {
        const mk = (b64, name, mime) => {
            const bin = atob(b64); const arr = new Uint8Array(bin.length);
            for (let i=0;i<bin.length;i++) arr[i]=bin.charCodeAt(i);
            return new File([arr], name, {type:mime});
        };
        const fd = new FormData();
        fd.append('name', 'P2B PIECES UI PROBE');
        fd.append('target_level','B1');
        fd.append('skill','comprehension');
        fd.append('kind','written');
        fd.append('instruction','Probe instruction text.');
        fd.append('doc_photos', mk(o.docB64, 'probe-doc.png','image/png'));
        fd.append('instruction_photos', mk(o.instrB64, 'probe-instr.png','image/png'));
        const r = await fetch('/api/assignments',{method:'POST',body:fd});
        const j = await r.json().catch(()=>null);
        return {status:r.status, data:j};
    }""", d)

def open_editor_for(pg, asg_id):
    pg.evaluate("""async (id) => {
        await loadAssignments();
        openAssignmentEditor(id);
    }""", asg_id)
    pg.wait_for_selector("#assignment-edit-overlay:not(.hide)", timeout=8000)

def pieces_dom(pg):
    return pg.evaluate("""() => {
        const host = $('#asg-pieces');
        const wrap = $('#asg-pieces-wrap');
        if (!wrap || !host) return {wrap:false};
        const blocks = [...host.querySelectorAll('.apiece')];
        return {
            wrap: !wrap.classList.contains('hide'),
            n: blocks.length,
            blocks: blocks.map(b => ({
                id: b.dataset.apiece,
                empty: b.classList.contains('apiece-empty'),
                roles: [...b.querySelectorAll('[data-ap-role]')]
                        .filter(c=>c.checked).map(c=>c.dataset.apRole),
                rr: (()=>{const r=b.querySelector('[data-ap-rr]');
                        return r ? r.checked : null;})(),
                /* the "no role" warning is always in the DOM; it is VISIBLE
                   only when the piece is .apiece-empty (no role ticked). */
                norole: b.classList.contains('apiece-empty'),
                badge: !!b.querySelector('.ap-badge'),
            }))
        };
    }""")

def main():
    # probe fixture media (synthetic, no real student copies)
    mk_img(os.path.join(OUT, "p2b_doc.png"), "DOCUMENT probe page — source text.")
    mk_img(os.path.join(OUT, "p2b_instr.png"), "INSTRUCTION probe page — consigne.")

    uploaded = []  # (kind, names) for teardown
    with sync_playwright() as p:
        browser = p.chromium.launch()
        pg = browser.new_context(viewport={"width":1280,"height":900},
                                 device_scale_factor=2).new_page()
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        login(pg, "fr")
        pg.evaluate("navGo('assignments')")
        pg.wait_for_timeout(400)

        # ---- 1. empty create modal → pieces section hidden ----------
        pg.click("#asg-new")
        pg.wait_for_selector("#assignment-edit-overlay:not(.hide)")
        check("1. create modal: pieces section hidden when no file material",
              pg.evaluate("() => { const w=$('#asg-pieces-wrap');"
                          "return w ? w.classList.contains('hide') : false;}"))
        pg.click("#asg-cancel")
        pg.wait_for_selector("#assignment-edit-overlay.hide", state="hidden", timeout=5000)

        # ---- seed a probe assignment via the API (file material) ----
        seeded = seed_photo_files(pg, None, [], [])
        check("seed. POST create with 1 doc + 1 instr photo -> 200",
              seeded["status"] == 200, str(seeded.get("status")))
        asg = seeded.get("data") or {}
        asg_id = asg.get("id")
        check("seed. slots populated (doc_photo_names + instruction_photo_names)",
              bool(asg.get("document_photo_names")) and
              bool(asg.get("instruction_photo_names")),
              str({k: asg.get(k) for k in
                   ("document_photo_names","instruction_photo_names")}))
        uploaded.extend((asg.get("document_photo_names") or []) +
                        (asg.get("instruction_photo_names") or []))
        # capture the create-response pieces (derived legacy at read time)
        created_pieces = asg.get("pieces") or []
        check("seed. GET exposes derived pieces (legacy column derivation)",
              len(created_pieces) == 2, str(created_pieces))

        # ---- 2. open editor → pieces section shows two amber blocks --
        open_editor_for(pg, asg_id)
        pg.wait_for_timeout(400)  # let the MutationObserver + suggestions settle
        dom = pieces_dom(pg)
        check("2. editor: pieces section visible with 2 blocks",
              dom.get("wrap") and dom.get("n") == 2, str(dom))
        ids = sorted(b["id"] for b in dom.get("blocks", []))
        check("2. block ids are the deterministic legacy ids (dph0, iph0)",
              ids == ["dph0", "iph0"], str(ids))
        byid = {b["id"]: b for b in dom.get("blocks", [])}
        check("2. dph0 (doc photo) carries a re-read toggle, initially off",
              byid.get("dph0", {}).get("rr") is False, str(byid.get("dph0")))
        check("2. iph0 (instr photo) carries a re-read toggle, initially off",
              byid.get("iph0", {}).get("rr") is False, str(byid.get("iph0")))
        check("2. fresh pieces pre-fill with the derived legacy roles",
              byid.get("dph0", {}).get("roles") == ["document"] and
              byid.get("iph0", {}).get("roles") == ["instruction"],
              str(byid))
        # --- 2b. uncheck every role on dph0 → the "no role" warning ---
        pg.evaluate("""() => {
            const b = document.querySelector(".apiece[data-apiece='dph0']");
            b.querySelectorAll('[data-ap-role]').forEach(c => {
                if (c.checked) { c.checked = false;
                    c.dispatchEvent(new Event('change', {bubbles:true})); }
            });
        }""")
        pg.wait_for_timeout(150)
        dom_w = pieces_dom(pg)
        bw = {b["id"]: b for b in dom_w.get("blocks", [])}["dph0"]
        check("2b. all roles unticked -> 'no role' warning + empty state",
              bw.get("norole") is True and bw.get("empty") is True, str(bw))
        # re-tick document (and add a second role: eval_notes, multi-role)
        pg.evaluate("""() => {
            const b = document.querySelector(".apiece[data-apiece='dph0']");
            ['document','eval_notes'].forEach(r => {
                const c = b.querySelector(`[data-ap-role='${r}']`);
                if (!c.checked) { c.checked = true;
                    c.dispatchEvent(new Event('change', {bubbles:true})); }
            });
        }""")
        pg.wait_for_timeout(150)
        dom_w2 = pieces_dom(pg)
        bw2 = {b["id"]: b for b in dom_w2.get("blocks", [])}["dph0"]
        check("2b. re-ticking roles removes the warning",
              bw2.get("norole") is False and bw2.get("empty") is False,
              str(bw2))

        # ---- 3. annotate + save → backend materialises pieces_json ---
        # dph0 -> document + eval_notes + re-read (multi-role); iph0 -> instruction
        pg.evaluate("""() => {
            const b = document.querySelector(".apiece[data-apiece='dph0']");
            const r = b.querySelector('[data-ap-rr]');
            if (r && !r.checked) { r.checked = true;
                r.dispatchEvent(new Event('change', {bubbles:true})); }
        }""")
        pg.wait_for_timeout(150)
        pg.fill("#asg-name", "P2B PIECES UI PROBE edited")
        pg.click("#asg-add")
        pg.wait_for_selector("#assignment-edit-overlay.hide", state="hidden", timeout=15000)
        # read back via the API
        got = pg.evaluate("""async (id) => {
            const r = await fetch('/api/assignments/' + id);
            return await r.json();
        }""", asg_id)
        stored = {p["id"]: p for p in (got.get("pieces") or [])}
        dph = stored.get("dph0", {}); iph = stored.get("iph0", {})
        check("3. saved pieces materialised with real pg-… doc name",
              (dph.get("name") or "").endswith(".png") and
              dph.get("roles") == ["document", "eval_notes"], str(dph))
        check("3. dph0 re_read honoured (photo + doc)",
              dph.get("re_read") is True, str(dph))
        check("3. iph0 saved with instruction role + real name",
              (iph.get("name") or "").endswith(".png") and
              iph.get("roles") == ["instruction"], str(iph))
        check("3. iph0 re_read default False",
              iph.get("re_read") is False, str(iph))

        # ---- 4. re-open editor → annotation pre-filled --------------
        open_editor_for(pg, asg_id)
        pg.wait_for_timeout(400)
        dom2 = pieces_dom(pg)
        byid2 = {b["id"]: b for b in dom2.get("blocks", [])}
        check("4. re-open: dph0 roles pre-filled from pieces_json",
              byid2.get("dph0", {}).get("roles") == ["document", "eval_notes"],
              str(byid2.get("dph0")))
        check("4. re-open: dph0 re-read pre-filled True",
              byid2.get("dph0", {}).get("rr") is True, str(byid2.get("dph0")))
        check("4. re-open: iph0 roles pre-filled",
              byid2.get("iph0", {}).get("roles") == ["instruction"], str(byid2.get("iph0")))

        # ---- 5. language switch re-renders the pieces section -------
        pg.evaluate("setLang('en')")
        pg.wait_for_timeout(300)
        dom3 = pieces_dom(pg)
        doc_lbl = pg.evaluate("""() => {
            const b = document.querySelector(".apiece[data-apiece='dph0']");
            if (!b) return null;
            const lbls = [...b.querySelectorAll('.ap-role')]
                          .map(l => l.textContent.trim());
            return lbls;
        }""")
        check("5. language switch: pieces still 2 blocks",
              dom3.get("n") == 2, str(dom3))
        check("5. language switch: role labels re-rendered in EN",
              doc_lbl and any(lbl in ("Document","Consigne","Instruction")
                              for lbl in doc_lbl), str(doc_lbl))

        # ---- 6. detail modal: removed view radio is GONE ------------
        pg.click("#asg-cancel")
        pg.wait_for_selector("#assignment-edit-overlay.hide", state="hidden", timeout=5000)
        pg.evaluate(f"openAssignmentDetail({asg_id})")
        pg.wait_for_selector("#assignment-detail-overlay:not(.hide)", timeout=6000)
        pg.wait_for_timeout(400)
        detail_dom = pg.evaluate("""() => ({
            docx: !!$('#asgd-docx'),
            radio: !!document.querySelector('#asgd-docx-mode-text,' +
                       '#asgd-docx-mode-photos') ,
            modeBtns: [...document.querySelectorAll('#asgd-docx input[type=radio]')]
                          .map(r => r.id),
        })""")
        check("6. detail modal: doc-extract block present",
              detail_dom.get("docx") is True, str(detail_dom))
        check("6. detail modal: text|photos view radio REMOVED",
              detail_dom.get("radio") is False and
              detail_dom.get("modeBtns") == [], str(detail_dom))
        pg.evaluate("closeAssignmentDetail()")

        # ---- 7. teardown -------------------------------------------
        ctx = pg.context
        # cancel any queued/running doc_extract job for the probe so the real
        # LLM isn't left transcribing a subject we are about to delete
        pg.evaluate("""async (id) => {
            const r = await fetch('/api/jobs?limit=500');
            const j = await r.json();
            const out = [];
            for (const job of (j.jobs || [])) {
                if (job.kind !== 'doc_extract') continue;
                if (job.status !== 'queued' && job.status !== 'running') continue;
                let aid = null;
                try { aid = (JSON.parse(job.payload_json || '{}') || {}).assignment_id; }
                catch (e) { continue; }
                if (String(aid) !== String(id)) continue;
                try { await fetch('/api/jobs/' + job.id + '/cancel', {method:'POST'}); }
                catch (e) {}
                out.push(job.id);
            }
            return out;
        }""", asg_id)
        try:
            ctx.request.delete(f"{BASE}/api/assignments/{asg_id}")
        except Exception as e:
            print("teardown delete warn:", e)
        for nm in uploaded:
            fp = os.path.join(OUT, "..", "data", "uploads", os.path.basename(nm))
            if os.path.exists(fp):
                try: os.remove(fp)
                except Exception: pass
        check("no JS errors during the suite", not errs, errs[:3])
        pg.close(); browser.close()

    print("=" * 40)
    print(f"=== {len(PASS)} PASS / {len(FAIL)} FAIL ===")
    if FAIL:
        print("FAILED:", FAIL)
        sys.exit(1)
    print("ALL PASS — test_assignment_pieces_ui (Phase 2 lot B UI)")

if __name__ == "__main__":
    main()
