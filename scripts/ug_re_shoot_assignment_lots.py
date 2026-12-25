#!/usr/bin/env python3
"""Re-shoot ONLY the userguide §9.1.1 'Documents du sujet' capture
(2026-12-25 drop-zone rework) — targeted re-shoot so the other 15+ committed
shots are NOT re-rendered (ug_capture.py re-shoots everything; pitfall).

Reuses ug_capture's shoot/annotate/get_boxes helpers. Synthetic fixture only
(rule of content): doc photo + instruction PDF, created via the API and
deleted after the shot.

Run: /home/tibo/.cache/pwvenv/bin/python scripts/ug_re_shoot_assignment_lots.py
"""
import os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "tests"))
import _testpw as TESTPW
from playwright.sync_api import sync_playwright
import ug_capture as UG
from PIL import Image

NAME = "assignment-lots"  # keep the committed asset name (§9.1.1 reference)


def main():
    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(viewport={"width": 1280, "height": 900},
                            device_scale_factor=UG.DSF)
        pg = ctx.new_page()
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.add_init_script("localStorage.setItem('babelgrade-lang','fr')")
        pg.goto(UG.BASE, wait_until="networkidle")
        pg.fill("#auth-username", "tibo")
        pg.fill("#auth-password", TESTPW.pw())
        pg.click("#auth-login-btn")
        pg.wait_for_selector("#user-chip-wrap:not(.hide)", timeout=20000)
        pg.evaluate("navGo('assignments')")
        pg.wait_for_timeout(400)

        # ---- synthetic fixture: 1 doc photo (role document) + 1 instruction
        #      photo (role instruction). NO real student material.
        fixture = pg.evaluate("""async () => {
            const mkPng = (label) => new Promise(res => {
                const c = document.createElement('canvas'); c.width = 640; c.height = 420;
                const x = c.getContext('2d');
                x.fillStyle = '#fff'; x.fillRect(0, 0, 640, 420);
                x.fillStyle = '#111'; x.font = '28px sans-serif';
                x.fillText(label, 40, 80);
                x.fillStyle = '#666'; x.font = '16px sans-serif';
                x.fillText('BabelGrade synthetic doc page (no real material)', 40, 120);
                c.toBlob(b => res(b), 'image/png');
            });
            const [d, i] = await Promise.all([mkPng('DOCUMENT — source text'),
                                              mkPng('INSTRUCTION — consigne')]);
            const fd = new FormData();
            fd.append('name', 'UG-DOCSPIN-FIXTURE');
            fd.append('target_level', 'B2');
            fd.append('skill', 'comprehension');
            fd.append('kind', 'written');
            fd.append('instruction', 'Comprendre le document source.');
            fd.append('instruction_photos', new File([i], 'ug-instr.png',
                {type: 'image/png'}));
            fd.append('doc_photos', new File([d], 'ug-doc.png',
                {type: 'image/png'}));
            const r = await fetch('/api/assignments', {method: 'POST', body: fd});
            const a = await r.json();
            return {status: r.status, id: a.id};
        }""")
        ok = fixture.get("status") == 200 and fixture.get("id")
        print(f"fixture: id={fixture.get('id')} status={fixture.get('status')}")
        if not ok:
            print("FATAL: fixture not created")
            b.close(); sys.exit(1)
        asg = fixture["id"]
        # the server may still be queueing a doc_extract job for the new
        # material — the GET detail + the editor fetch are read-only, so the
        # shot is fine; cancel the job on teardown.

        try:
            pg.evaluate("""async (id) => {
                await loadAssignments();
                openAssignmentEditor(id);
            }""", asg)
            pg.wait_for_selector("#assignment-edit-overlay:not(.hide)",
                                 timeout=8000)
            pg.wait_for_selector("#asg-lots .alot, #asg-lots .alot-none",
                                 timeout=8000)
            pg.wait_for_timeout(900)
            # doc 0: the derived DOCUMENT role stays; add eval_notes +
            #      re-read (the multi-role + re-read case, badge 4).
            # doc 1: UNCHECK its derived instruction role -> unclassified
            #      -> the "no role" warning shows (badge 3).
            pg.evaluate("""() => {
                const d = document.querySelector(".alot[data-alot='0']");
                if (d) {
                    const c = d.querySelector("[data-role='eval_notes']");
                    if (c && !c.checked) { c.checked = true;
                        c.dispatchEvent(new Event('change', {bubbles:true})); }
                    const rr = d.querySelector("[data-rr]");
                    if (rr && !rr.checked) { rr.checked = true;
                        rr.dispatchEvent(new Event('change', {bubbles:true})); }
                }
                const i = document.querySelector(".alot[data-alot='1']");
                if (i) i.querySelectorAll("[data-role]").forEach(c => {
                    if (c.checked) { c.checked = false;
                        c.dispatchEvent(new Event('change', {bubbles:true})); } });
            }""")
            pg.wait_for_timeout(300)
            pg.evaluate("""() => { const e = document.getElementById('asg-lots-wrap');
                if (e) e.scrollIntoView({block:'start'}); }""")
            pg.wait_for_timeout(300)
            path, w, h = UG.shoot(pg, NAME, 1280, 900)
            boxes = UG.get_boxes(pg, [
                # 1: the zone title row ("Documents du sujet" + button)
                "(() => { const e = document.querySelector('#asg-lots-wrap > div:first-child'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
                # 2: the doc-0 PHOTO drop-zone (the add affordance)
                "(() => { const e = document.querySelector('.alot[data-alot=\"0\"] .al-drop[data-act=\"add-photo\"]'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
                # 3: the no-role warning on doc 1 (instruction role unchecked)
                "(() => { const e = document.querySelector('.alot[data-alot=\"1\"] .al-norole'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
                # 4: the re-read toggle on doc 0
                "(() => { const e = document.querySelector('.alot[data-alot=\"0\"] [data-rr]'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
            ])
            labels = {
                1: "Documents du sujet (une carte par document)",
                2: "La zone de dépôt pointillée EST l'affordance d'ajout (cliquer / glisser-déposer)",
                3: "Aucun rôle coché → le document n'alimentera pas le prompt",
                4: "Relire l'original : l'image brute rejoint le prompt"}
            UG.annotate(NAME, [(path, w, h)],
                        {k: (labels[k], boxes[k - 1], "left")
                         for k in range(1, 5) if boxes[k - 1]})
            im = Image.open(os.path.join(UG.ASSETS, f"ug-{NAME}-annot.png"))
            print(f"annot shot: {im.size}")
            print("OK re-shoot ug-" + NAME)
            pg.evaluate("closeAssignmentEditor()")
        finally:
            # teardown: cancel the probe's doc_extract job(s), delete the
            # assignment (orphan media cleanup server-side)
            pg.evaluate("""async (o) => {
                const jobs = await (await fetch('/api/jobs?limit=200')).json();
                for (const x of (jobs.jobs || [])) {
                    if (x.kind !== 'doc_extract') continue;
                    if (x.status !== 'queued' && x.status !== 'running') continue;
                    let aid = null;
                    try { aid = (JSON.parse(x.payload_json || '{}') || {}).assignment_id; }
                    catch (e) { continue; }
                    if (String(aid) !== String(o.id)) continue;
                    try { await fetch('/api/jobs/' + x.id + '/cancel', {method: 'POST'}); }
                    catch (e) {}
                }
                try { await fetch('/api/assignments/' + o.id, {method: 'DELETE'}); } catch (e) {}
            }""", {"id": asg})
            pg.wait_for_timeout(400)
        print("JS errors:", errs[:3] if errs else "none")
        pg.close()
        b.close()


if __name__ == "__main__":
    main()
