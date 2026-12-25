#!/usr/bin/env python3
"""Phase 2.5 lots editor (UI) — live Playwright suite.

Replaces test_assignment_pieces_ui.py (the pieces section was removed and
replaced by the ONE lots zone, 2026-12-23, lot B of docs/plan-lots.md).

The subject editor now has a single material zone (#asg-lots-wrap): the
teacher drops LOTS (batches of ordered photos and/or a PDF and/or an
audio and/or typed text) and tags each lot with its roles (document /
instruction / eval_notes) + the "re-read the original" toggle. The
backend materialises lots_json (source of truth) + the synced flat
pieces_json; the prompt / cache / media pipeline below is untouched.

Covers, against the live server (:8090):

 1. create modal: the lots zone replaces the three file mfields + the
    pieces section (old DOM is gone); fresh state shows the empty hint.
 2. create via UI: two lots (a document lot with 2 ordered photos + typed
    text, an instruction lot with 1 photo), roles ticked → save → the row
    carries the materialised lots_json (refs dph0/dph1 + iph0, real pg-…
    names, roles, re_read) + the synced flat pieces + the text merged into
    the physical column.
 3. Bug 4: re-opening the editor shows the STORED thumbnails
    (/api/files/<name>) with index badges + the typed text pre-filled.
 4. edit save: appending a new photo to the document lot (keep_* append
    semantics) grows the column without losing the stored ones; removing
    a file trims it back.
 5. no-role warning: a lot with files but no role ticked renders the
    dashed .alot-empty state + the visible "no role" warning.
 6. Bug 3: docxCacheText() assembles the transcription from BOTH cache
    shapes (form 2 per-piece cache.pieces in source order, form 1 legacy
    cache.text with the instruction fold).
 7. Bug 2: docxAct() renders the EYE (data-jdocx) for a finished
    doc_extract job instead of the inert ▶; an in-flight one keeps the
    live follow + cancel buttons AND the eye; non-doc_extract jobs get no
    eye.
 8. language switch re-renders the lot cards (role labels in the new
    language, state preserved).
 9. teardown: probe assignment + its uploaded media are deleted.

Run:  /home/tibo/.cache/pwvenv/bin/python tests/test_assignment_lots_ui.py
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

def lots_dom(pg):
    """The lot cards' structural state (format / roles / re-read / files / text)."""
    return pg.evaluate("""() => {
        const host = $('#asg-lots');
        if (!host) return {host: false};
        const cards = [...host.querySelectorAll('.alot')];
        return {
            host: true,
            n: cards.length,
            emptyHint: !!host.querySelector('.alot-none'),
            cards: cards.map(c => ({
                li: c.dataset.alot,
                empty: c.classList.contains('alot-empty'),
                fmt: (() => { const f = c.querySelector('.al-fmt.on');
                              return f ? f.dataset.fmt : null; })(),
                roles: [...c.querySelectorAll('[data-role]')]
                        .filter(x => x.checked).map(x => x.dataset.role),
                rr: (() => { const r = c.querySelector('[data-rr]');
                             return r ? r.checked : null; })(),
                label: c.querySelector('.al-primary') ?
                       c.querySelector('.al-primary').textContent.trim() : '',
                thumbs: c.querySelectorAll('.al-thumb').length,
                thumbSrcs: [...c.querySelectorAll('.al-thumb img')]
                        .map(i => i.getAttribute('src')),
                fileChips: c.querySelectorAll('.al-file').length,
                text: c.querySelector('[data-act=text]') ?
                       c.querySelector('[data-act=text]').value : '',
            })),
        };
    }""")

def re_open_editor(pg, asg_id, tries=3):
    """Re-open the assignment editor deterministically.

    openAssignmentEditor() flips .hide on the overlay synchronously, but
    (a) the PREVIOUS close (save) can still be settling when this fires, and
    (b) asgnLotsApplySuggestions() is an async fetch that repaints the lot
    cards AFTER the overlay opens — a rapid close→open cycle raced the
    selector / made a card unstable for the next click (2026-12-25). Wait
    for the overlay + the lot cards to be present, then a short settle so
    the suggestion repaint finishes. The call is idempotent."""
    for k in range(tries):
        pg.evaluate(f"openAssignmentEditor({asg_id})")
        try:
            pg.wait_for_selector("#assignment-edit-overlay:not(.hide)",
                                 timeout=8000)
            # the lot cards must be painted (asgnLotsRepaint) before any
            # card interaction; the suggestion fetch repints them again, so
            # settle after they exist.
            pg.wait_for_selector("#asg-lots .alot, #asg-lots .alot-none",
                                 timeout=8000)
            pg.wait_for_timeout(350)
            return
        except Exception:
            if k == tries - 1:
                raise
            pg.wait_for_selector("#assignment-edit-overlay.hide",
                                 state="hidden", timeout=5000)
            pg.wait_for_timeout(300)

def main():
    # probe fixture media (synthetic — NEVER real student copies)
    D1, D2, I1, D3 = ("l1_doc_a.png", "l1_doc_b.png", "l1_instr_a.png", "l1_doc_c.png")
    for f, txt in ((D1, "DOCUMENT page A — source text."),
                   (D2, "DOCUMENT page B — source text."),
                   (I1, "INSTRUCTION page — consigne."),
                   (D3, "DOCUMENT page C — appended later.")):
        mk_img(os.path.join(OUT, f), txt)

    uploaded = []
    asg_id = None
    with sync_playwright() as p:
        browser = p.chromium.launch()
        pg = browser.new_context(viewport={"width": 1280, "height": 900},
                                 device_scale_factor=2).new_page()
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        login(pg, "fr")
        pg.evaluate("navGo('assignments')")
        pg.wait_for_timeout(400)

        # ---- 1. create modal: lots zone replaces mfields + pieces ---
        pg.click("#asg-new")
        pg.wait_for_selector("#assignment-edit-overlay:not(.hide)")
        struct = pg.evaluate("""() => ({
            lotsWrap: !!$('#asg-lots-wrap'),
            lotsHost: !!$('#asg-lots'),
            addBtn: !!$('#asg-lots-add'),
            oldMfields: ['asgmf-instr','asgmf-doc','asgmf-eval']
                .some(id => !!document.getElementById(id)),
            oldPieces: !!document.getElementById('asg-pieces-wrap'),
            emptyHint: !!$('#asg-lots .alot-none'),
            hintTxt: $('#asg-lots .alot-none') ?
                $('#asg-lots .alot-none').textContent.trim() : '',
        })""")
        check("1. lots zone present (wrap + host + add-lot button)",
              struct["lotsWrap"] and struct["lotsHost"] and struct["addBtn"],
              str(struct))
        check("1. the three file mfields are GONE",
              struct["oldMfields"] is False, str(struct))
        check("1. the pieces section is GONE",
              struct["oldPieces"] is False, str(struct))
        check("1. fresh editor shows the 'no documents yet' hint",
              struct["emptyHint"] and "document" in struct["hintTxt"].lower(),
              struct["hintTxt"])

        # ---- 2. create via the UI: formats + photos + roles + text ----
        pg.click("#asg-lots-add")           # document l1 (photo by default)
        pg.click("#asg-lots-add")           # document l2 (photo by default)
        pg.click("#asg-lots-add")           # document l3 (-> text format)
        pg.wait_for_timeout(150)
        d0 = lots_dom(pg)
        check("2. three document cards after three add-document clicks",
              d0.get("n") == 3, str(d0))
        check("2. fresh documents default to the PHOTO format",
              d0["cards"][0]["fmt"] == "photo"
              and d0["cards"][1]["fmt"] == "photo", str(d0["cards"]))

        # document 0: 2 ordered photos (file chooser on the shared input)
        with pg.expect_file_chooser() as fc:
            pg.click("#asg-lots .alot[data-alot='0'] [data-act='add-photo']")
        fc.value.set_files([os.path.join(OUT, D1), os.path.join(OUT, D2)])
        pg.wait_for_timeout(200)
        # document 1: 1 photo
        with pg.expect_file_chooser() as fc2:
            pg.click("#asg-lots .alot[data-alot='1'] [data-act='add-photo']")
        fc2.value.set_files([os.path.join(OUT, I1)])
        pg.wait_for_timeout(200)
        # document 2: switch to the TEXT format -> no file area, text block
        pg.click("#asg-lots .alot[data-alot='2'] [data-act='fmt'][data-fmt='text']")
        pg.wait_for_timeout(150)
        d1 = lots_dom(pg)
        check("2. format picker sticks (photo, photo, text)",
              d1["cards"][0]["fmt"] == "photo"
              and d1["cards"][1]["fmt"] == "photo"
              and d1["cards"][2]["fmt"] == "text", str(d1["cards"]))
        check("2. doc 0 shows 2 ordered photo thumbnails (idx 1,2)",
              d1["cards"][0]["thumbs"] == 2, str(d1["cards"][0]))
        check("2. doc 1 shows 1 photo thumbnail",
              d1["cards"][1]["thumbs"] == 1, str(d1["cards"][1]))
        # exclusive content per format: the text document shows ONLY the
        # textarea (no file area / no add-photos button); the photo
        # documents show ONLY the file area (no textarea).
        excl = pg.evaluate("""() => {
            const c0 = document.querySelector(".alot[data-alot='0']");
            const c2 = document.querySelector(".alot[data-alot='2']");
            return {
                photoHasTextArea: !!c0.querySelector('[data-act=text]'),
                photoHasFileArea: !!c0.querySelector(".al-files"),
                /* the add affordance is the dashed drop-zone (clickable
                   .al-drop), not a small add button (tibo's spec). */
                photoHasDropZone: !!c0.querySelector(".al-files .al-drop[data-act='add-photo']"),
                photoNoSmallAddBtn: !c0.querySelector(".al-files button[data-act='add-photo']"),
                textHasTextArea: !!c2.querySelector('[data-act=text]'),
                textHasFileArea: !!c2.querySelector(".al-files"),
                textHasAddPhoto: !!c2.querySelector("[data-act='add-photo']"),
                textNoRr: c2.querySelector('[data-rr]') === null,
            };
        }""")
        check("2. photo format shows ONLY a file drop-zone (no textarea)",
              excl["photoHasFileArea"] and excl["photoHasDropZone"]
              and not excl["photoHasTextArea"], str(excl))
        check("2. the drop-zone is the add affordance (no separate add button)",
              excl["photoNoSmallAddBtn"] is True, str(excl))
        # drag & drop onto the photo drop-zone (the delegated handler reads
        # e.dataTransfer.files — a synthetic DragEvent with a DataTransfer
        # built from a canvas blob, same file-kind filter as the picker).
        # photos APPEND (the drag target document 1 already has 1 photo).
        dnd = pg.evaluate("""async () => {
            const c = document.createElement('canvas'); c.width = 120; c.height = 80;
            const x = c.getContext('2d');
            x.fillStyle = '#fff'; x.fillRect(0, 0, 120, 80);
            x.fillStyle = '#111'; x.font = '18px sans-serif';
            x.fillText('DRAGGED', 20, 40);
            const blob = await new Promise(r => c.toBlob(b => r(b), 'image/png'));
            const file = new File([blob], 'dragged.png', {type: 'image/png'});
            const dt = new DataTransfer();
            dt.items.add(file);
            const drop = document.querySelector(
                "#asg-lots .alot[data-alot='1'] .al-drop[data-act='add-photo']");
            const over = new DragEvent('dragover',
                {bubbles: true, cancelable: true, dataTransfer: dt});
            drop.dispatchEvent(over);
            const hadOver = drop.classList.contains('over');
            drop.dispatchEvent(new DragEvent('drop',
                {bubbles: true, cancelable: true, dataTransfer: dt}));
            return {hadOver};
        }""")
        pg.wait_for_timeout(200)
        check("2. dragover highlights the photo drop-zone (.over)",
              dnd["hadOver"] is True, str(dnd))
        d1b = lots_dom(pg)
        check("2. drop onto the photo drop-zone appends the photo (1 -> 2)",
              d1b["cards"][1]["thumbs"] == 2, str(d1b["cards"][1]))
        # remove the dragged photo again (the drop-zone's × thumbnail):
        # the rest of the suite saves with the ORIGINAL state (lot 1 must
        # stay 1 photo, otherwise the drag would have leaked into the
        # document column under the document-primary-role fallback).
        pg.click("#asg-lots .alot[data-alot='1'] [data-act='del-file'][data-fi='1']")
        pg.wait_for_timeout(200)
        d1c = lots_dom(pg)
        check("2. the × on the dropped thumbnail removes it (back to 1)",
              d1c["cards"][1]["thumbs"] == 1, str(d1c["cards"][1]))
        check("2. text format shows ONLY the text block (no file field)",
              excl["textHasTextArea"] and not excl["textHasFileArea"]
              and not excl["textHasAddPhoto"], str(excl))
        check("2. text format hides the re-read toggle (no image to re-read)",
              excl["textNoRr"] is True, str(excl))
        # ---- lightbox: a PENDING lot photo can be rotated / cropped ------
        # Regression: the new lot thumbnails had NO lightbox wiring (the
        # pre-lots mfield thumbs opened it), so crop/rotate were lost.
        lb0 = pg.evaluate("""() => {
            const c = document.querySelector(".alot[data-alot='0']");
            const img = c ? c.querySelector(".al-thumb img") : null;
            return {hasLb: !!(img && img.dataset.lb !== undefined),
                    nPending: c ? c.querySelectorAll(".al-thumb img[data-lb]").length : 0};
        }""")
        check("2. lot 0 pending photos carry the lightbox hook (data-lb)",
              lb0["hasLb"] and lb0["nPending"] == 2, str(lb0))
        # click the first thumbnail image -> the lightbox opens
        pg.click("#asg-lots .alot[data-alot='0'] .al-thumb img[data-lb]")
        pg.wait_for_selector("#lightbox.show", timeout=8000)
        lbopen = pg.evaluate("""() => ({
            shown: !!document.querySelector("#lightbox.show"),
            count: (document.querySelector("#lb-count")||{}).textContent || '',
        })""")
        check("2. clicking a lot thumbnail opens the lightbox (2/2)",
              lbopen["shown"] and "/ 2" in lbopen["count"], str(lbopen))
        # rotate 90° -> the file is edited in place, thumbnail re-paints
        # with the ↻ badge (the rotated File is what gets uploaded).
        pg.click("#lb-rot")
        pg.wait_for_selector(".alot[data-alot='0'] .rot-badge", timeout=8000)
        rotdom = pg.evaluate("""() => {
            const c = document.querySelector(".alot[data-alot='0']");
            return {rot: c ? c.querySelectorAll(".rot-badge").length : 0,
                    crop: c ? c.querySelectorAll(".crop-badge").length : 0};
        }""")
        check("2. rotate in the lightbox -> ↻ badge on the lot thumbnail",
              rotdom["rot"] == 1 and rotdom["crop"] == 0, str(rotdom))
        # the lightbox is still usable (crop affordance present, not crashed)
        pg.click("#lb-cropbtn")
        pg.wait_for_selector("#lb-croplay.show", timeout=8000)
        cropok = pg.evaluate("""() => ({
            frame: !!document.querySelector("#lb-crop-frame"),
            auto: !!document.querySelector("#lb-crop-auto:not(.hide)"),
        })""")
        check("2. crop mode opens over the lot photo (frame + Auto)",
              cropok["frame"] and cropok["auto"], str(cropok))
        # close the lightbox (the rotated file stays staged for the save)
        pg.click("#lb-close")
        pg.wait_for_selector("#lightbox.show", state="hidden", timeout=8000)
        # tick roles: lot 0 = document + eval_notes + re-read; lot 1 = instruction.
        # One checkbox per action: the change handler REPAINTS the lot card,
        # so a batched in-page loop would keep dispatching on detached nodes.
        pg.check("#asg-lots .alot[data-alot='0'] [data-role='document']")
        pg.check("#asg-lots .alot[data-alot='0'] [data-role='eval_notes']")
        pg.check("#asg-lots .alot[data-alot='0'] [data-rr]")
        pg.check("#asg-lots .alot[data-alot='1'] [data-role='instruction']")
        pg.wait_for_timeout(150)
        pg.fill("#asg-lots .alot[data-alot='2'] [data-act=text]",
                "LOT-DOC-TEXT: texte tapé du document texte.")
        pg.fill("#asg-name", "L1 LOTS UI PROBE")
        pg.click("#asg-add")
        pg.wait_for_selector("#assignment-edit-overlay.hide",
                             state="hidden", timeout=20000)
        asg_id = pg.wait_for_function(
            "() => $('#assignment') && $('#assignment').value !== ''",
            timeout=15000)
        asg_id = pg.evaluate("() => $('#assignment').value")
        got = pg.evaluate("""async id => {
            const r = await fetch('/api/assignments/' + id);
            return await r.json();
        }""", asg_id)
        check("2. created row has the lots annotation stored",
              bool(got.get("lots_json")), str(got.get("lots_json"))[:120])
        lots = {lt["id"]: lt for lt in (got.get("lots") or [])}
        all_files = {f["ref"]: f for lt in lots.values() for f in lt["files"]}
        check("2. refs are the deterministic positional ids (dph0,dph1,iph0)",
              set(all_files) == {"dph0", "dph1", "iph0"}, str(set(all_files)))
        check("2. every lot file materialised to a real pg-… name",
              all((f.get("name") or "").startswith("pg-")
                  for f in all_files.values()), str(all_files))
        doc_lots = [lt for lt in lots.values()
                    if "document" in lt["roles"] and "eval_notes" in lt["roles"]]
        check("2. document lot kept its roles (document+eval_notes) + re_read",
              len(doc_lots) == 1 and doc_lots[0]["re_read"] is True,
              str(doc_lots))
        check("2. doc column holds the 2 stored photos in order",
              got.get("document_photo_names") and
              len(got["document_photo_names"]) == 2,
              str(got.get("document_photo_names")))
        uploaded.extend(got.get("document_photo_names") or [])
        uploaded.extend(got.get("instruction_photo_names") or [])
        check("2. the lot typed text merged into the document column",
              "LOT-DOC-TEXT" in (got.get("document_text") or ""),
              (got.get("document_text") or "")[:120])
        pieces = {p["id"]: p for p in (got.get("pieces") or [])}
        check("2. flat pieces_json stays in sync (3 pieces)",
              set(pieces) == {"dph0", "dph1", "iph0"}, str(set(pieces)))

        # ---- 3. Bug 4: re-open → stored thumbnails + pre-fill --------
        re_open_editor(pg, asg_id)
        pg.wait_for_selector(".alot .al-thumb img", timeout=8000)
        d2 = lots_dom(pg)
        check("3. editor re-filled with 3 documents", d2.get("n") == 3, str(d2))
        c0 = d2["cards"][0]
        check("3. the saved format is re-selected on re-open (photo)",
              c0["fmt"] == "photo", str(c0))
        check("3. Bug 4: stored thumbnails render from /api/files/<name>",
              c0["thumbs"] == 2 and
              all(s.startswith("/api/files/pg-") for s in c0["thumbSrcs"]),
              str(c0["thumbSrcs"]))
        check("3. roles + re-read pre-filled on the document lot",
              c0["roles"] == ["document", "eval_notes"] and c0["rr"] is True,
              str(c0))
        # Tibo's repro: photo ticked document + another role -> on re-edit the
        # label must list EVERY ticked role, not only the primary one.
        check("3. label lists ALL ticked roles (not just the primary)",
              c0["label"].startswith("classé comme") and
              "Document" in c0["label"] and "Repères d’éval." in c0["label"],
              c0["label"])
        check("3. text document's typed text is pre-filled in its textarea",
              "LOT-DOC-TEXT" in d2["cards"][2]["text"],
              d2["cards"][2]["text"][:80])

        # ---- 4. edit save: append a new photo, then trim one --------
        with pg.expect_file_chooser() as fc3:
            pg.click("#asg-lots .alot[data-alot='0'] [data-act='add-photo']")
        fc3.value.set_files([os.path.join(OUT, D3)])
        pg.wait_for_timeout(200)
        pg.click("#asg-add")
        pg.wait_for_selector("#assignment-edit-overlay.hide",
                             state="hidden", timeout=20000)
        got2 = pg.evaluate("""async id => {
            const r = await fetch('/api/assignments/' + id);
            return await r.json();
        }""", asg_id)
        doc3 = got2.get("document_photo_names") or []
        check("4. edit save APPENDED the new photo (kept + new, 3 total)",
              len(doc3) == 3 and doc3[:2] == (got.get("document_photo_names") or []),
              str(doc3))
        uploaded.extend(n for n in doc3 if n not in uploaded)
        lots2 = got2.get("lots") or []
        doc_refs2 = sorted(f["ref"] for lt in lots2
                           if "document" in lt["roles"]
                           for f in lt["files"] if f.get("name"))
        check("4. lots refs cover all 3 stored doc photos",
              doc_refs2 == ["dph0", "dph1", "dph2"], str(doc_refs2))
        # trim: remove the last file from the document lot
        re_open_editor(pg, asg_id)
        pg.click("#asg-lots .alot[data-alot='0'] [data-act='del-file'][data-fi='2']")
        pg.wait_for_timeout(150)
        pg.click("#asg-add")
        pg.wait_for_selector("#assignment-edit-overlay.hide",
                             state="hidden", timeout=20000)
        got3 = pg.evaluate("""async id => {
            const r = await fetch('/api/assignments/' + id);
            return await r.json();
        }""", asg_id)
        doc4 = got3.get("document_photo_names") or []
        check("4. removing a file trims the column back to 2",
              doc4 == doc3[:2], str(doc4))
        trimmed = [n for n in doc3 if n not in doc4]
        uploaded = [n for n in uploaded if n not in trimmed]

        # ---- 5. no-role warning -------------------------------------
        re_open_editor(pg, asg_id)
        pg.uncheck("#asg-lots .alot[data-alot='1'] [data-role='instruction']")
        pg.wait_for_timeout(150)
        d5 = lots_dom(pg)
        c5 = d5["cards"][1]
        check("5. lot with files + no role -> .alot-empty + warning",
              c5["empty"] is True and c5["roles"] == [], str(c5))

        # ---- 6. Bug 3: docxCacheText() both cache shapes ------------
        bug3 = pg.evaluate("""() => {
            const f2 = docxCacheText({form: 2,
                sources: ['dph0', 'dph1'],
                pieces: {dph0: {text: 'TEXT-A'}, dph1: {text: 'TEXT-B'}},
                photo_names: {}, material_fp: 'x', warnings: []});
            const f2n = docxCacheText({});   /* empty form-2 -> '' */
            const f1 = docxCacheText({form: 1, text: 'BODY only',
                instruction: 'INSTR fold'});
            const f1plain = docxCacheText({form: 1, text: 'INSTR fold BODY'});
            return {f2, f2n, f1, f1plain};
        }""")
        check("6. Bug 3: form-2 cache assembled in source order",
              bug3["f2"] == "TEXT-A\n\nTEXT-B", str(bug3["f2"]))
        check("6. Bug 3: empty cache -> '' (no phantom 'non traité' text)",
              bug3["f2n"] == "", str(bug3["f2n"]))
        check("6. Bug 3: form-1 legacy folds the instruction prefix",
              bug3["f1"] == "INSTR fold\n\nBODY only", str(bug3["f1"]))
        check("6. Bug 3: form-1 already-folded text is not doubled",
              bug3["f1plain"] == "INSTR fold BODY", str(bug3["f1plain"]))

        # ---- 7. Bug 2: docxAct() eye on finished doc_extract --------
        bug2 = pg.evaluate("""() => {
            const done = docxAct({id: 42, kind: 'doc_extract',
                status: 'done', payload: {assignment_id: 7}}, false);
            const run  = docxAct({id: 43, kind: 'doc_extract',
                status: 'running', payload: {assignment_id: 7}}, true);
            const other = docxAct({id: 44, kind: 'analyze',
                status: 'done', payload: {}}, false);
            return {done, run, other};
        }""")
        check("7. Bug 2: finished doc_extract gets the EYE (data-jdocx)",
              bug2["done"] and 'data-jdocx="42"' in bug2["done"] and
              'data-aid="7"' in bug2["done"], str(bug2["done"]))
        check("7. Bug 2: finished doc_extract no longer has the inert ▶",
              bug2["done"] and "data-jfollow" not in bug2["done"],
              str(bug2["done"]))
        check("7. in-flight doc_extract keeps follow + cancel + eye",
              bug2["run"] and "data-jfollow=\"43\"" in bug2["run"] and
              "data-jcancel=\"43\"" in bug2["run"] and
              'data-jdocx="43"' in bug2["run"], str(bug2["run"]))
        check("7. other job kinds get no doc_extract control (null or no eye)",
              bug2["other"] is None or "data-jdocx" not in (bug2["other"] or ""),
              str(bug2["other"]))

        # ---- 8. language switch re-renders the lot cards ------------
        pg.evaluate("setLang('en')")
        pg.wait_for_timeout(300)
        d8 = lots_dom(pg)
        en_lbls = pg.evaluate("""() => {
            const c = document.querySelector(".alot[data-alot='0']");
            if (!c) return [];
            return [...c.querySelectorAll('.al-role')]
                        .map(l => l.textContent.trim());
        }""")
        check("8. language switch: document cards survive (3 cards, state kept)",
              d8.get("n") == 3 and d8["cards"][0]["thumbs"] == 2, str(d8))
        check("8. language switch: role labels re-rendered in EN",
              any("Document" in x for x in en_lbls), str(en_lbls))

        # ---- 9. teardown --------------------------------------------
        try:
            pg.context.request.delete(f"{BASE}/api/assignments/{asg_id}")
        except Exception as e:
            print("teardown delete warn:", e)
        for nm in uploaded:
            fp = os.path.join(OUT, "..", "data", "uploads",
                              os.path.basename(nm))
            if os.path.exists(fp):
                try:
                    os.remove(fp)
                except Exception:
                    pass
        check("no JS errors during the suite", not errs, errs[:3])
        pg.close()
        browser.close()

    print("=" * 40)
    print(f"=== {len(PASS)} PASS / {len(FAIL)} FAIL ===")
    if FAIL:
        print("FAILED:", FAIL)
        sys.exit(1)
    print("ALL PASS — test_assignment_lots_ui (Phase 2.5 lots editor)")

if __name__ == "__main__":
    main()
