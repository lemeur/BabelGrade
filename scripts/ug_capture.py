#!/usr/bin/env python3
"""Userguide screenshots: capture + annotate live BabelGrade UI states.

Output: docs/assets/ug-<name>.png (raw) and docs/assets/ug-<name>-annot.png
Viewport 1280x900 CSS (dsf=2) except the mobile shot. Server on :8090.
Badges: MAGENTA #db2777 (NOT the app's accent blue #2563eb) + white ring +
thin black outline, so they stay readable over any UI component.
Badge modes: 'left' (left margin), 'right' (right margin), 'top' (top margin,
connector down to box top-centre). 'top' is preferred for tall targets
(columns/panes) and narrow full-width strips, where a left-margin connector
would cross the content.
Run: /tmp/bg_venv/bin/python scripts/ug_capture.py
"""
import os
import json

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import sys
sys.path.insert(0, os.path.join(ROOT, "tests"))
import _testpw as TESTPW
from PIL import Image, ImageDraw, ImageFont

ASSETS = os.path.join(ROOT, "docs", "assets")
os.makedirs(ASSETS, exist_ok=True)
BASE = "http://127.0.0.1:8090"
DSF = 2  # device scale factor

# badge palette: magenta, chosen to be outside the app palette
MAGENTA = (219, 39, 119)
RING_DARK = (20, 20, 25, 230)
RING_WHITE = (255, 255, 255, 255)


def find_font():
    cands = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    ]
    for c in cands:
        if os.path.exists(c):
            return c
    return None


FONT = find_font()


def seed_annotate_demo(ctx, sub_id: int) -> int:
    """Idempotently create the 2 demo annotations shown in the userguide §7
    shot (analysis 482 / submission 492 = synthetic fixture copy).

    The docs must NOT ship a real student's handwritten photo, so the §7
    screenshot uses the synthetic fixture copy. That shot only looks right
    when 2 repères are already saved (highlighted lines + a non-empty
    "Annotations (2)" list). This seeds them via the app's own API so the
    capture stays reproducible after a DB reset. No-op when >=2 annotations
    already exist on the submission.

    Spans are word-index based (global index into the page's word list, same
    order as the frontend tokenization); the quote is derived server-side.
    Returns the annotation count afterwards.
    """
    api = ctx.request
    r = api.get(f"{BASE}/api/submissions/{sub_id}/annotations")
    if r.status != 200:
        return 0
    cur = len(r.json().get("annotations", []))
    if cur >= 2:
        return cur
    demo = [
        {"span": {"page": 0, "start_word": 21, "end_word": 28}, "sticker": "thumbs-up",
         "level": "B1", "note": "Très belle nuance : « balanced tone » est bien repéré et nuancé."},
        {"span": {"page": 0, "start_word": 52, "end_word": 60}, "sticker": "star",
         "level": "B2", "note": "Belle analyse de la structure : le connecteur « yet » est identifié et justifié."},
    ]
    for d in demo:
        body = dict(d)
        body["kind"] = "written"
        api.post(f"{BASE}/api/submissions/{sub_id}/annotations",
                 data=json.dumps(body),
                 headers={"Content-Type": "application/json"})
    r = api.get(f"{BASE}/api/submissions/{sub_id}/annotations")
    return len(r.json().get("annotations", [])) if r.status == 200 else 0


def annotate(name, shots, boxes):
    """shots: list of (path, css_w, css_h); boxes: {n: (label, [x,y,w,h], mode)}
    Draws small numbered badges (no label chips) on the LAST shot; the legend
    lives in the userguide markdown below the figure.

    mode = 'left':     badge in the left  margin, connector to (x + w*0.5, y + h*0.35)
    mode = 'far-left': as 'left' but pushed into the far-left margin (for targets
                       that start near the middle of the screen, e.g. header pills)
    mode = 'right':    badge in the right margin, connector to (x + w, y + h*0.35)
    mode = 'top':      badge in the top   margin, connector to (x + w*0.5, y)
    mode = 'on':       badge centered ON the element (no connector) — for small
                       header pills where there is no free margin
    mode = 'below':    badge BELOW the element, connector up to (x + w*0.5, y + h)
    mode = 'edge':     badge on the element's RIGHT EDGE (no connector) — for wide
                       buttons whose label is centred, so the badge sits on the
                       button's empty right portion instead of covering the label
    """
    last = shots[-1]
    path, cw, ch = last
    im = Image.open(path)
    dr = ImageDraw.Draw(im, "RGBA")

    def px(v):
        return int(v * DSF)

    r = int(14 * DSF * 0.72)
    for n in sorted(boxes):
        label, box, mode = boxes[n]
        if not box:
            # Element not in the DOM / out of the captured viewport on this
            # re-shoot (e.g. an attestation card below the scroll line). Skip
            # the badge rather than crash the whole capture (2026-12-10: the
            # report-ai re-shoot returned a None box for .att-ess and the
            # unpack below raised, aborting every later shot).
            print(f"    [annotate {name}] skip badge {n}: no box rect "
                  f"({label!r})")
            continue
        x, y, w, h = box
        ty = px(y + h * 0.35)
        if mode == "on":
            cx = int(px(x + w * 0.5))
            cy = int(px(y + h * 0.5))
            cx = max(r + 4, min(im.width - r - 4, cx))
            cy = max(r + 4, min(im.height - r - 4, cy))
            dr.ellipse([cx - r - 7, cy - r - 7, cx + r + 7, cy + r + 7], fill=RING_DARK)
            dr.ellipse([cx - r - 3, cy - r - 3, cx + r + 3, cy + r + 3], fill=RING_WHITE)
            dr.ellipse([cx - r, cy - r, cx + r, cy + r], fill=MAGENTA + (255,))
            fnt = ImageFont.truetype(FONT, int(r * 1.15)) if FONT else ImageFont.load_default()
            bb = dr.textbbox((0, 0), str(n), font=fnt)
            dr.text((cx - (bb[2] - bb[0]) / 2, cy - (bb[3] - bb[1]) / 2 - bb[1]),
                    str(n), fill="white", font=fnt)
            continue
        if mode == "edge":
            # no connector; badge at the element's right edge, vertically centred
            cx = int(px(x + w) - 10 * DSF)
            cy = int(px(y + h * 0.5))
            cx = max(r + 4, min(im.width - r - 4, cx))
            cy = max(r + 4, min(im.height - r - 4, cy))
            dr.ellipse([cx - r - 7, cy - r - 7, cx + r + 7, cy + r + 7], fill=RING_DARK)
            dr.ellipse([cx - r - 3, cy - r - 3, cx + r + 3, cy + r + 3], fill=RING_WHITE)
            dr.ellipse([cx - r, cy - r, cx + r, cy + r], fill=MAGENTA + (255,))
            fnt = ImageFont.truetype(FONT, int(r * 1.15)) if FONT else ImageFont.load_default()
            bb = dr.textbbox((0, 0), str(n), font=fnt)
            dr.text((cx - (bb[2] - bb[0]) / 2, cy - (bb[3] - bb[1]) / 2 - bb[1]),
                    str(n), fill="white", font=fnt)
            continue
        if mode == "below":
            tx = px(x + w * 0.5)
            cx = max(r + 4, min(im.width - r - 4, tx))
            cy = px(y + h) + 36 * DSF
            cy = max(r + 4, min(im.height - r - 4, cy))
            ty = px(y + h)
            dr.line([(cx, cy), (tx, ty)], fill=MAGENTA + (255,), width=max(2, r // 5))
            dr.ellipse([cx - r - 7, cy - r - 7, cx + r + 7, cy + r + 7], fill=RING_DARK)
            dr.ellipse([cx - r - 3, cy - r - 3, cx + r + 3, cy + r + 3], fill=RING_WHITE)
            dr.ellipse([cx - r, cy - r, cx + r, cy + r], fill=MAGENTA + (255,))
            fnt = ImageFont.truetype(FONT, int(r * 1.15)) if FONT else ImageFont.load_default()
            bb = dr.textbbox((0, 0), str(n), font=fnt)
            dr.text((cx - (bb[2] - bb[0]) / 2, cy - (bb[3] - bb[1]) / 2 - bb[1]),
                    str(n), fill="white", font=fnt)
            continue
        cy = ty  # default: aligned with the connector target
        # connector target: for wide elements (cards, full-width strips) point
        # at the INNER EDGE (24 px in) so the connector stays short instead of
        # crossing the whole card; narrow elements are targeted at their centre.
        if mode == "right":
            tx = px(x + w - 24) if w >= 90 else px(x + w)
            cx = px(x + w) + 44 * DSF
            cx = min(cx, im.width - r - 4)
            cx = max(cx, px(x + w) + 10 * DSF)
        elif mode == "top":
            tx = px(x + w * 0.5)
            cx = tx
            cx = max(px(x + w * 0.05), min(px(x + w * 0.95), cx))
            cy = px(y) - 36 * DSF
            cy = max(r + 4, min(cy, px(y) - 18 * DSF))
            cx = max(r + 4, min(im.width - r - 4, cx))
        else:  # 'left'
            tx = px(x + 24) if w >= 90 else px(x + w * 0.5)
            cx = px(x) - 44 * DSF
            cx = max(r + 4, min(cx, px(x) - 10 * DSF))
        cy = max(r + 4, min(im.height - r - 4, cy))
        dr.line([(cx, cy), (tx, ty)], fill=MAGENTA + (255,), width=max(2, r // 5))
        dr.ellipse([cx - r - 7, cy - r - 7, cx + r + 7, cy + r + 7], fill=RING_DARK)
        dr.ellipse([cx - r - 3, cy - r - 3, cx + r + 3, cy + r + 3], fill=RING_WHITE)
        dr.ellipse([cx - r, cy - r, cx + r, cy + r], fill=MAGENTA + (255,))
        fnt = ImageFont.truetype(FONT, int(r * 1.15)) if FONT else ImageFont.load_default()
        txt = str(n)
        bb = dr.textbbox((0, 0), txt, font=fnt)
        dr.text((cx - (bb[2] - bb[0]) / 2, cy - (bb[3] - bb[1]) / 2 - bb[1]),
                txt, fill="white", font=fnt)
    out = path.replace(".png", "-annot.png")
    im.save(out, optimize=True)
    return out


def shoot(pg, name, w, h, scroll: "int | str" = 0):
    """screenshot the viewport; returns (path, css_w, css_h).

    scroll: int | str. int = absolute window.scrollTo(0, scroll) BEFORE the
    shot (the deep-link hash navigations do NOT reset the scroll position, so
    a view shot right after a scrolled one would otherwise inherit the old
    scrollY). 'target' = do NOT touch the scroll: the caller must have already
    positioned the view (e.g. scrollIntoView on the target element) so the
    badge targets are inside the viewport. Used for report shots where a
    fixed pixel scroll drifts when the report content changes.
    (2026-12-12: fixed pixel scroll + scrollIntoView conflict made badges
    clamp to the viewport bottom-left — the scrollIntoView was undone by
    scrollTo(0, scroll) inside shoot().)"""
    if scroll != 'target':
        pg.evaluate(f"window.scrollTo(0, {scroll})")
        pg.wait_for_timeout(300)
    path = os.path.join(ASSETS, f"ug-{name}.png")
    pg.screenshot(path=path)
    return path, w, h


def get_boxes(pg, exprs):
    """exprs: list of js expressions each returning a rect [x,y,w,h] list or
    None. Normalised to [x, y, w, h] float lists or None."""
    def norm(r):
        if not r:
            return None
        if isinstance(r, dict):
            try:
                return [r["x"], r["y"], r["width"], r["height"]]
            except (KeyError, TypeError):
                return None
        if isinstance(r, (list, tuple)):
            if len(r) == 4:
                return [float(v) for v in r]
            try:
                return [float(r[0]), float(r[1]), float(r[2]), float(r[3])]
            except (TypeError, IndexError, ValueError):
                return None
        return None
    out = []
    for e in exprs:
        out.append(norm(pg.evaluate(e)))
    return out


def capture_batch(ctx, pg, shots_log):
    """Userguide §12 « Évaluer par lot » — lot D/E UI (2026-12-06).

    Trois captures, toutes sur FIXTURES SYNTHÉTIQUES (classe 26/27-LOTF,
    2 élèves de test, 2 soumissions texte génériques) — pas une vraie copie
    d'élève ne doit apparaître dans les captures publiques.

    1. ug-batch-setup : modale « Démarrer un lot » (sujet + classe + CTA).
    2. ug-batch-band  : Évaluateur avec bande ambrée de session + CTA
       « Ajouter au lot » + champ élève volontairement vide.
    3. ug-batch-match : Évaluations filtrées sur « Sans élève » (pool
       attente) avec pastille 👤?, proposition IA et ✓/↪ boutons.

    Les fixtures de soumission/élève sont créées via l'API et supprimées en
    teardown (même shape que tests/test_batch_eval_ui_match.py).
    """
    import json as _json
    import sqlite3 as _sqlite3
    DB = os.path.join(ROOT, "data", "babelgrade.db")

    CLS = "26/27-LOTF"
    S1, S2 = "Un Alpha Lotf", "Deux Beta Lotf"
    subA = subB = None
    stu1 = stu2 = None

    def j(expr, arg=None):
        return pg.evaluate(expr, arg) if arg is not None else pg.evaluate(expr)

    def seed_audit(sub_id, audit):
        with _sqlite3.connect(DB) as c:
            c.execute("UPDATE submissions SET student_match_json=? WHERE id=?",
                      (_json.dumps(audit), sub_id))

    # ---------- fixtures : 2 élèves de la classe 26/27-LOTF ---------------
    stu1 = j("""async (p) => (await fetch('/api/students', {method:'POST',
      headers:{'Content-Type':'application/json'},
      body: JSON.stringify({name:p.n, classroom:p.cls})})).json()""",
             {"n": S1, "cls": CLS})
    stu2 = j("""async (p) => (await fetch('/api/students', {method:'POST',
      headers:{'Content-Type':'application/json'},
      body: JSON.stringify({name:p.n, classroom:p.cls})})).json()""",
             {"n": S2, "cls": CLS})
    print(f"batch fixtures: students {stu1.get('id')}, {stu2.get('id')} (cls {CLS})")

    # ---------- 1. modale setup ------------------------------------------
    # Rechargement complet pour repartir du home propre ; le datalist
    # #batch-classes est alimenté depuis STUDENTS au boot (donc nos 2
    # fixtures y apparaissent).
    pg.goto(BASE, wait_until="networkidle")
    pg.wait_for_selector("#user-chip-wrap:not(.hide)", timeout=20000)
    pg.wait_for_timeout(900)
    pg.evaluate("pieClose()")
    pg.wait_for_timeout(300)
    pg.evaluate("openMenu()")
    pg.wait_for_timeout(1100)
    # Évaluer (idx 0) → fan-out L1
    pg.evaluate("rPick(0,0)")
    pg.wait_for_timeout(900)
    pg.evaluate("rPick(1,1)")   # Par lot → openBatchSetup() via goEvaluateBatch()
    pg.wait_for_timeout(700)
    # S'assurer que la modale est ouverte (goEvaluateBatch → openBatchSetup
    # si aucune session active ; on force pour la capture) + pré-sélectionner
    # le 2ᵉ sujet (le 1ᵉᵉ est souvent un fixture ad-hoc « v5-c3 … ») pour que
    # la capture montre un vrai sujet plutôt que « — aucun — ».
    pg.evaluate("""() => {
      if (document.querySelector('#batch-setup-overlay').classList.contains('hide'))
        openBatchSetup();
      const s = document.getElementById('batch-asg');
      if (s && s.options.length > 2) s.selectedIndex = 2;
      else if (s && s.options.length === 1)
        s.innerHTML = '<option value="1">Écrit (fixture)</option>';
      const i = document.getElementById('batch-class');
      if (i) i.value = '26/27-LOTF';
    }""")
    pg.wait_for_timeout(400)
    path, w, h = shoot(pg, "batch-setup", 1280, 900)
    boxes = get_boxes(pg, [
        "(() => { const e = document.getElementById('batch-asg'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
        "(() => { const e = document.getElementById('batch-class'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
        "(() => { const e = document.getElementById('batch-start'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
    ])
    labels = {1: "Sujet (verrouillé pour la session)",
              2: "Classe (code, complété depuis la liste des élèves)",
              3: "Démarrer le lot"}
    annotate("batch-setup", [(path, w, h)],
             {k: (labels[k], boxes[k - 1], "left") for k in range(1, 4) if boxes[k - 1]})
    shots_log.append(("batch-setup", "Modale « Démarrer un lot »"))

    # Fermer proprement la modale pour ne pas laisser de session active.
    pg.evaluate("document.getElementById('batch-setup-cancel').click()")
    pg.wait_for_timeout(400)
    pg.evaluate("batchClear()")
    pg.wait_for_timeout(300)

    # ---------- 2. bande ambrée + CTA « Ajouter au lot » --------------
    # Active la session de lot directement (BATCH = {assignment, classroom})
    # puis navigue vers l'Évaluateur via goEvaluateBatch(). Le bandeau
    # sticky #batch-band est visible en haut ; le champ Élève reste volontairement
    # vide (le point du lot D/E) et le CTA #run est relabellisé « Ajouter au
    # lot ».
    pg.evaluate("""() => {
      const asgs = typeof ASSIGNMENTS !== 'undefined' ? ASSIGNMENTS : [];
      BATCH = {assignment: asgs[0] || {id: 1, name: 'Écrit (fixture)'},
               classroom: '26/27-LOTF'};
      batchPersist();
      batchRender();
      goEvaluateBatch();
    }""")
    pg.wait_for_timeout(1200)
    # Texte générique dans la copie (pas un vrai travail d'élève).
    pg.evaluate("""() => {
      if (KIND !== 'written') setMMode('copy', 'text');
      const t = document.getElementById('written-text');
      if (t && !t.value.trim()) t.value =
        'Copie de démonstration du mode lot. Ce texte synthétique ne correspond '
        'à aucune production réelle d\\u2019élève.';
      if (t) t.dispatchEvent(new Event('input', {bubbles: true}));
    }""")
    # Déplier l'étape 2 « Élève & niveau » pour que le select #student
    # (volontairement vide en mode lot) soit visible dans la capture ;
    # sinon le champ est dans l'accordéon replié et le badge 3 pointe
    # hors cible.
    pg.evaluate("wizOpen(2, false)")
    pg.wait_for_timeout(700)
    path, w, h = shoot(pg, "batch-band", 1280, 900, scroll=0)
    boxes = get_boxes(pg, [
        "(() => { const e = document.getElementById('batch-band'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
        "(() => { const e = document.getElementById('run'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
        "(() => { const e = document.getElementById('student'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
    ])
    labels = {1: "Bande de session de lot (sujet + classe verrouillés)",
              2: "« Ajouter au lot » — rangée sans élève",
              3: "Élève volontairement vide (on appairera ensuite)"}
    annotate("batch-band", [(path, w, h)],
             {k: (labels[k], boxes[k - 1], "left") for k in range(1, 4) if boxes[k - 1]})
    shots_log.append(("batch-band", "Session de lot — bande ambrée + CTA"))
    pg.evaluate("batchClear()")
    pg.wait_for_timeout(300)

    # ---------- 3. pool attente + ✓ / ↪ -------------------------------
    # Deux soumissions de la classe fixture : subA = statut `suggested`
    # (IA propose S1) → bouton ✓ Confirmer ; subB = statut `unmatched`
    # (pas de nom lisible) → bouton ↪ Changer.
    asg_id = j("""() => {
      const a = typeof ASSIGNMENTS !== 'undefined' ? ASSIGNMENTS : [];
      return (a[0] && a[0].id) || null; }""")
    if asg_id:
        subA = j("""async (p) => {
          const fd = new FormData();
          fd.append('kind','written'); fd.append('rubric_id','att-exp-ecrite');
          fd.append('classroom', p.cls); fd.append('assignment_id', String(p.asg));
          fd.append('language','en'); fd.append('ui_language','fr');
          fd.append('written_text','Copie lot F A (fixture) — travail sans élève.');
          const r = await fetch('/api/analyze/batch', {method:'POST', body: fd});
          return (await r.json()).submission_id; }""",
                 {"cls": CLS, "asg": asg_id})
        subB = j("""async (p) => {
          const fd = new FormData();
          fd.append('kind','written'); fd.append('rubric_id','att-exp-ecrite');
          fd.append('classroom', p.cls); fd.append('assignment_id', String(p.asg));
          fd.append('language','en'); fd.append('ui_language','fr');
          fd.append('written_text','Copie lot F B (fixture) — travail sans élève.');
          const r = await fetch('/api/analyze/batch', {method:'POST', body: fd});
          return (await r.json()).submission_id; }""",
                 {"cls": CLS, "asg": asg_id})
        print(f"batch pool: subA={subA}, subB={subB}")
        if subA:
            seed_audit(subA, {"status": "suggested", "method": "llm",
                              "confidence": 0.9, "suggested_student_id": stu1["id"],
                              "alternatives": [S2],
                              "evidence": "nom lu sur la copie",
                              "candidate_name": S1, "matched_by": "ai",
                              "matched_at": "2026-12-06T00:00:00+00:00"})
        if subB:
            seed_audit(subB, {"status": "unmatched", "method": "none",
                              "confidence": 0.0, "suggested_student_id": None,
                              "alternatives": [],
                              "evidence": "aucun nom exploitable détecté sur le travail",
                              "matched_by": "ai",
                              "matched_at": "2026-12-06T00:00:00+00:00"})

        # Naviguer vers Évaluations, activer le filtre « Sans élève ».
        pg.evaluate("navGo('history', null)")
        pg.wait_for_timeout(900)
        j("document.querySelector('#hist-unmatched').click()")
        pg.wait_for_timeout(900)
        path, w, h = shoot(pg, "batch-match", 1280, 900, scroll=0)
        boxes = get_boxes(pg, [
            "(() => { const e = document.querySelector('.match-await'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
            "(() => { const e = document.querySelector('[data-match-confirm]'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
            "(() => { const e = document.querySelector('[data-match-change]'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
            "(() => { const e = document.querySelector('#hist-unmatched'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
        ])
        labels = {1: "Pastille « En attente d'appairage » + proposition IA",
                  2: "✓ Confirmer / ↪ Changer l'élève",
                  3: "↪ Changer (autre ligne, sans proposition)",
                  4: "Filtre « Sans élève » (pool en attente)"}
        annotate("batch-match", [(path, w, h)],
                 {k: (labels[k], boxes[k - 1], "left") for k in range(1, 5) if boxes[k - 1]})
        shots_log.append(("batch-match", "Pool attente — confirmer / changer"))

    # ---------- teardown -------------------------------------------------
    if subA or subB:
        subs = [s for s in (subA, subB) if s]
        j("""(p) => (async () => {
          const jobs = (await (await fetch('/api/jobs')).json()).jobs;
          for (const x of jobs.filter(x => p.subs.includes(x.submission_id)
               && (x.status === 'queued' || x.status === 'running')))
            await fetch('/api/jobs/' + x.id + '/cancel', {method: 'POST'});
          return true; })()""", {"subs": subs})
        for s in subs:
            j("async (sub) => fetch('/api/submissions/' + sub, {method: 'DELETE'})", s)
        j("async () => { const j0 = (await (await fetch('/api/jobs')).json()).jobs; return true; }")
        pg.wait_for_timeout(600)
    for sid in (stu1 and stu1.get("id"), stu2 and stu2.get("id")):
        if sid:
            j("async (id) => fetch('/api/students/' + id, {method: 'DELETE'})", sid)
    pg.evaluate("batchClear()")
    pg.evaluate("navGo('home', null)")
    pg.wait_for_timeout(500)


def main():
    from playwright.sync_api import sync_playwright
    shots_log = []
    with sync_playwright() as pw:
        b = pw.chromium.launch(headless=True)
        ctx = b.new_context(viewport={"width": 1280, "height": 900},
                            device_scale_factor=DSF, locale="en-US")
        ctx.add_init_script("localStorage.setItem('babelgrade-lang','fr');")
        pg = ctx.new_page()
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))

        # ---- login
        pg.goto(BASE, wait_until="networkidle")
        pg.fill("#auth-username", "tibo")
        pg.fill("#auth-password", TESTPW.pw())
        pg.click("#auth-login-btn")
        pg.wait_for_timeout(1500)
        assert pg.evaluate("document.getElementById('auth-gate').classList.contains('hide')")

        # ---- 1. home radial (open, no selection)
        pg.evaluate("pieClose()")
        pg.wait_for_timeout(400)
        pg.evaluate("openMenu()")
        pg.wait_for_timeout(1100)
        path, w, h = shoot(pg, "home-radial", 1280, 900)
        boxes = get_boxes(pg, [
            # Évaluer sector (top, sector idx 0)
            "(() => { const t = document.querySelector('#rg-0 .sector[data-idx=\"0\"]'); const r = t.getBoundingClientRect(); return [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)]; })()",
            # Préparer sector (bottom-left, sector idx 2)
            "(() => { const t = document.querySelector('#rg-0 .sector[data-idx=\"2\"]'); const r = t.getBoundingClientRect(); return [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)]; })()",
            # Mode avancé button
            "(() => { const r = document.getElementById('home-advanced').getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; })()",
            # language pill (top-left)
            "(() => { const r = document.getElementById('lang-tgl').getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; })()",
        ])
        labels = {1: "Évaluer", 2: "Préparer", 3: "Mode avancé", 4: "Langue / compte"}
        annotate("home-radial", [(path, w, h)],
                 {1: (labels[1], boxes[0], "left"),
                  2: (labels[2], boxes[1], "left"),
                  3: (labels[3], boxes[2], "top"),
                  4: (labels[4], boxes[3], "on")})
        shots_log.append(("home-radial", "menu radial home"))

        # ---- 2. home radial: Évaluer selected + L1
        pg.evaluate("rPick(0,0)")
        pg.wait_for_timeout(1000)
        path, w, h = shoot(pg, "home-radial-eval", 1280, 900)
        boxes = get_boxes(pg, [
            "(() => { const s = document.querySelector('#rg-0 .sector[data-idx=\"0\"]'); const r = s.getBoundingClientRect(); return [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)]; })()",
            "(() => { const s = document.querySelector('#rg-1 .sector[data-idx=\"0\"]'); const r = s.getBoundingClientRect(); return [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)]; })()",
            "(() => { const s = document.querySelector('#rg-1 .sector[data-idx=\"1\"]'); const r = s.getBoundingClientRect(); return [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)]; })()",
        ])
        labels = {1: "Évaluer (sélectionné)", 2: "Un travail", 3: "Par lot"}
        annotate("home-radial-eval", [(path, w, h)],
                 {1: (labels[1], boxes[0], "left"),
                  2: (labels[2], boxes[1], "left"),
                  3: (labels[3], boxes[2], "right")})
        shots_log.append(("home-radial-eval", "sous-couronne Évaluer"))
        pg.evaluate("pieClose()")
        pg.wait_for_timeout(500)

        # ---- 3. evaluator, subject+grid mode (top)
        pg.evaluate("goEvaluateSub('subject')")
        pg.wait_for_timeout(900)
        pg.evaluate("(() => { const s = document.getElementById('assignment'); "
                    "[...s.options].forEach(o => { if (o.textContent.includes('CommonWealth')) s.value = o.value; }); "
                    "s.dispatchEvent(new Event('change')); })()")
        pg.wait_for_timeout(700)
        # docs shot: expand panels 1+2 (Sujet & grille + Élève & niveau) so the
        # subject row, its grid + the inherited level-target row are all visible
        # in one frame. 2026-12-09: the rubric now lives in step 1 ("Sujet et
        # grille"), so step 1 shows subject + grid together. Keep step 3
        # collapsed to stay within the 900px viewport.
        # 2026-12-12: also force-open ALL accordions (not just 1+2) so badges
        # 4/5/6 (niveau cible, aménagements, élève) don't float in the void when
        # step 2 is the one containing them.
        pg.evaluate("""() => { const s = document.createElement('style');
          s.id='ug-all-open';
          s.textContent='#view-analyze .acc-body{grid-template-rows:1fr!important}';
          document.head.appendChild(s); }""")
        path, w, h = shoot(pg, "evaluator-top", 1280, 900, scroll=0)
        boxes = get_boxes(pg, [
            "(() => { const e = document.querySelector('#view-analyze .wz-steps'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
            "(() => { const r = document.getElementById('assignment').getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; })()",
            "(() => { const r = document.getElementById('rubric').getBoundingClientRect(); return [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)]; })()",
            "(() => { const e = document.getElementById('lvl-inherit-lab'); if (!e) return null; const r = e.getBoundingClientRect(); return [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)]; })()",
            "(() => { const e = document.getElementById('who-opts'); if (!e) return null; const r = e.getBoundingClientRect(); return [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)]; })()",
            "(() => { const r = document.getElementById('student').getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; })()",
        ])
        labels = {1: "Assistant (étapes remplies)", 2: "Sujet",
                  3: "Grille d'évaluation (suggérée depuis le sujet)",
                  4: "Niveau cible (hérité du sujet)",
                  5: "Niveau spécifique et aménagements", 6: "Élève"}
        annotate("evaluator-top", [(path, w, h)],
                 {k: (labels[k], boxes[k - 1], "left") for k in range(1, 7) if boxes[k - 1]})
        shots_log.append(("evaluator-top", "Évaluateur étapes 1-2 (Sujet & grille + Élève)"))
        # restore the accordion (single open panel) for the following shots
        pg.evaluate("() => { const s = document.getElementById('ug-all-open'); if(s) s.remove(); wizOpen(1, false); }")
        pg.wait_for_timeout(300)

        # ---- 4. evaluator, work + CTAs (scrolled)
        # 2026-12-09: step 3 "Travail" is now the LAST step (the old rubric
        # step is gone — the grid moved into step 1). This shot shows step 3
        # (student work) + the CTA band. Step 3 must be OPEN: the restore above
        # left only step 1 open, and a collapsed step's #mfield-copy panel is
        # display:none (null rect) so its badge would float in the void.
        #
        # 2026-12-10: the CTA band is .cta-waiting (hidden) until wizFilled()
        # reports ALL 3 steps filled — step 1 (subject+grid) is set by the
        # top shot, but steps 2 (student) and 3 (work) are empty, so #run /
        # #run-eval stayed display:none and their badges floated in the void.
        # Pre-fill student + a line of pasted text here (docs state, synthetic
        # data only — RULE OF CONTENT) so the band shows up under the panel.
        pg.evaluate("() => { const s = document.getElementById('ug-all-open'); if(s) s.remove(); wizOpen(3, false); }")
        pg.evaluate("""() => {
          const st=document.getElementById('student');
          if(st.options.length>1)st.selectedIndex=1; st.dispatchEvent(new Event('change',{bubbles:true}));
          const w=document.getElementById('written-text');
          if(w&&!w.value){w.value='Texte de démonstration (données synthétiques, pas de copie réelle).';
            w.dispatchEvent(new Event('input',{bubbles:true}));}
        }""")
        pg.wait_for_timeout(500)
        pg.evaluate("document.querySelector('#view-analyze .card.an-actions')?.scrollIntoView({block:'end'})")
        pg.wait_for_timeout(300)
        path, w, h = shoot(pg, "evaluator-work", 1280, 900)
        boxes = get_boxes(pg, [
            "(() => { const e = document.querySelector('#mfield-copy'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
            "(() => { const r = document.getElementById('run').getBoundingClientRect(); return [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)]; })()",
            "(() => { const r = document.getElementById('run-eval').getBoundingClientRect(); return [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)]; })()",
        ])
        labels = {1: "Travail de l'élève (photo / PDF / texte)",
                  2: "Lancer l'analyse IA", 3: "Évaluer d'abord"}
        annotate("evaluator-work", [(path, w, h)],
                 {1: (labels[1], boxes[0], "left"),
                  2: (labels[2], boxes[1], "left"),
                  3: (labels[3], boxes[2], "right")})
        shots_log.append(("evaluator-work", "Évaluateur étape 3 (Travail) + CTA"))

        # ---- 5. AI report (UG-FIXTURE 1016) — attestation + note /20
        pg.goto(BASE + "/#history/1016", wait_until="networkidle")
        pg.wait_for_timeout(1600)
        # S'assurer que la carte d'attestation est visible avant de shooter
        pg.evaluate("(() => { const e = document.querySelector('#hist-report .att-card'); if(e) e.scrollIntoView({block:'start'}); })()")
        pg.wait_for_timeout(400)
        path, w, h = shoot(pg, "report-ai", 1280, 900, scroll='target')
        boxes = get_boxes(pg, [
            "(() => { const e = document.querySelector('#hist-report .att-ess, #report .att-ess'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
            "(() => { const e = document.querySelector('#hist-report .att-table, #report .att-table'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
            "(() => { const e = document.querySelector('#hist-report .note20-card, #report .note20-card'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
        ])
        labels = {1: "Synthèse : niveau, score /120, cible", 2: "Un niveau par critère (modifiable)",
                  3: "Note /20 (classe + voie)"}
        annotate("report-ai", [(path, w, h)],
                 {1: (labels[1], boxes[0], "left"),
                  2: (labels[2], boxes[1], "top"),
                  3: (labels[3], boxes[2], "right")})
        shots_log.append(("report-ai", "Rapport IA (attestation)"))

        # ---- 6. AI report: feedback + relancer + transcription (scrolled)
        # S'assurer que la carte feedback + le bouton relancer + la transcription
        # sont visibles. Le feedback est ancré sous la nav sticky : on le place
        # à ~120px du haut pour que le badge 1 (mode 'left', cible y+h*0.35)
        # tombe dans la carte et pas dans l'en-tête.
        pg.evaluate("""(() => { const e = document.querySelector('#hist-report .feedback');
          if (e) { const r = e.getBoundingClientRect();
            window.scrollTo(0, window.scrollY + r.top - 120); } })()""")
        pg.wait_for_timeout(400)
        path, w, h = shoot(pg, "report-ai-feedback", 1280, 900, scroll='target')
        boxes = get_boxes(pg, [
            "(() => { const e = document.querySelector('#hist-report .feedback, #report .feedback'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
            "(() => { const e = document.querySelector('#hist-report #ai-rerun, #report #ai-rerun, #ai-rerun'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
            "(() => { const e = document.querySelector('#hist-report .copytext-card, #report .copytext-card'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
        ])
        labels = {1: "Feedback pour l'élève (succès + axes)", 2: "Relancer l'avis IA (aveugle / au courant)",
                  3: "Transcription de la copie (OCR automatique)"}
        annotate("report-ai-feedback", [(path, w, h)],
                 {1: (labels[1], boxes[0], "left"),
                  2: (labels[2], boxes[1], "left"),
                  3: (labels[3], boxes[2], "left")})
        shots_log.append(("report-ai-feedback", "Rapport IA (feedback + actions)"))

        # ---- 7. teacher report with AI column (UG-FIXTURE 1017)
        pg.goto(BASE + "/#history/1017", wait_until="networkidle")
        pg.wait_for_timeout(1600)
        # S'assurer que le tableau d'évaluation est visible
        pg.evaluate("(() => { const e = document.querySelector('#att-eval'); if(e) e.scrollIntoView({block:'center'}); })()")
        pg.wait_for_timeout(400)
        path, w, h = shoot(pg, "report-teacher-ai", 1280, 900, scroll='target')
        boxes = get_boxes(pg, [
            "(() => { const e = document.querySelector('#att-eval'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
            "(() => { const e = document.querySelector('#hist-report th:nth-child(2), #report th:nth-child(2)'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
            "(() => { const e = document.querySelector('#hist-report th:nth-child(3), #report th:nth-child(3)'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
            "(() => { const e = document.querySelector('.ai-banner-card'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
        ])
        labels = {1: "Vos niveaux saisis (modifiable)", 2: "Revoir critère par critère",
                  3: "Avis IA : confirmer ou diverger (✓ / ≠)", 4: "Relancer l'avis IA"}
        annotate("report-teacher-ai", [(path, w, h)],
                 {1: (labels[1], boxes[1], "top"),
                  2: (labels[2], boxes[0], "left"),
                  3: (labels[3], boxes[2], "right"),
                  4: (labels[4], boxes[3], "left")})
        shots_log.append(("report-teacher-ai", "Évaluation enseignant + avis IA"))

        # ---- 8. criterion-by-criterion mode (desktop) on 672
        pg.evaluate("(() => { const b = document.getElementById('att-eval'); if (b) b.click(); })()")
        pg.wait_for_timeout(1400)
        path, w, h = shoot(pg, "eval-criterion", 1280, 900)
        boxes = get_boxes(pg, [
            "(() => { const e = document.querySelector('#ev-crit-name'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
            "(() => { const e = document.querySelector('#ev-cols .ev-col.center'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
            "(() => { const e = document.querySelector('#ev-cols .ev-col.center .desc'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
            "(() => { const e = document.querySelector('.ev-chips'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
        ])
        labels = {1: "Critère courant + score /120", 2: "Les 6 niveaux en cartes",
                  3: "Descripteur du niveau choisi", 4: "Les autres critères"}
        annotate("eval-criterion", [(path, w, h)],
                 {1: (labels[1], boxes[0], "left"),
                  2: (labels[2], boxes[1], "top"),
                  3: (labels[3], boxes[2], "left"),
                  4: (labels[4], boxes[3], "top")})
        shots_log.append(("eval-criterion", "Mode Évaluation (critère par critère)"))
        pg.evaluate("evRequestExit()")
        pg.wait_for_timeout(400)
        pg.evaluate("(() => { const b = document.querySelector('#ev-exit-discard'); if (b) b.click(); })()")
        pg.wait_for_timeout(500)

        # ---- 9. jobs view
        pg.goto(BASE + "/#jobs", wait_until="networkidle")
        pg.wait_for_timeout(900)
        path, w, h = shoot(pg, "jobs", 1280, 900)
        boxes = get_boxes(pg, [
            "(() => { const e = document.querySelector('#view-jobs [data-jfilter]'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
            "(() => { const e = document.querySelector('#jobs-counts'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
            "(() => { const e = document.querySelector('#view-jobs tbody tr td:nth-child(3)'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
            "(() => { const e = document.querySelector('#view-jobs tbody tr td:last-child button'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
        ])
        labels = {1: "Filtres (En attente / En cours / Toutes)", 2: "Compteurs en direct",
                  3: "Phase + durée de chaque tâche", 4: "Suivre une tâche en direct"}
        annotate("jobs", [(path, w, h)],
                 {1: (labels[1], boxes[0], "top"),
                  2: (labels[2], boxes[1], "left"),
                  3: (labels[3], boxes[2], "left"),
                  4: (labels[4], boxes[3], "right")})
        shots_log.append(("jobs", "Tâches (file de traitement)"))

        # ---- 10. assignments view
        pg.goto(BASE + "/#assignments", wait_until="networkidle")
        pg.wait_for_timeout(900)
        path, w, h = shoot(pg, "assignments", 1280, 900)
        boxes = get_boxes(pg, [
            "(() => { const e = document.getElementById('asg-new'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
            "(() => { const e = document.querySelector('#view-assignments tbody tr td:nth-child(3)'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
            "(() => { const e = document.querySelector('#view-assignments tbody tr td:nth-child(4)'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
            "(() => { const e = document.querySelector('#view-assignments tbody tr td:last-child'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
        ])
        labels = {1: "Nouveau sujet", 2: "Type d'exercice (compréhension/expression × écrit/oral)",
                  3: "Ressources jointes", 4: "Actions (stats · détails · évaluer · modifier · supprimer)"}
        annotate("assignments", [(path, w, h)],
                 {k: (labels[k], boxes[k - 1], "left") for k in range(1, 5) if boxes[k - 1]})
        shots_log.append(("assignments", "Sujets"))

        # ---- 10b. assignment editor — LOTS zone (Phase 2.5 lot B,
        #      userguide §9.1). SYNTHETIC fixture: one probe assignment with
        #      1 doc photo + 1 instruction photo, created via the API and
        #      deleted after the shot (no real student material, rule of
        #      content). Created WITHOUT the lots annotation → the backend
        #      derives the lots at read time: lot 0 = the doc photo
        #      (role document, ref dph0), lot 1 = the instruction photo
        #      (role instruction, ref iph0). The shot shows the lot cards
        #      with their role tags, the "no role" warning on lot 1 and
        #      the re-read toggle on lot 0.
        # build two tiny synthetic page images in-page (PIL not needed here:
        # we draw on a canvas and grab the PNG bytes)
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
            fd.append('name', 'UG-PIECES-FIXTURE');
            fd.append('target_level', 'B2');
            fd.append('skill', 'comprehension');
            fd.append('kind', 'written');
            fd.append('instruction', 'Comprendre le document source.');
            fd.append('doc_photos', new File([d], 'ug-doc.png', {type: 'image/png'}));
            fd.append('instruction_photos', new File([i], 'ug-instr.png', {type: 'image/png'}));
            const r = await fetch('/api/assignments', {method: 'POST', body: fd});
            const a = await r.json();
            return {status: r.status, id: a.id,
                    doc: (a.document_photo_names || [])[0] || '',
                    instr: (a.instruction_photo_names || [])[0] || ''};
        }""")
        check_ok = fixture.get("status") == 200 and fixture.get("id")
        print(f"ug-pieces fixture: id={fixture.get('id')} doc={fixture.get('doc')} "
              f"instr={fixture.get('instr')}")
        if check_ok:
            pg.evaluate("""async (id) => {
                await loadAssignments();
                openAssignmentEditor(id);
            }""", fixture["id"])
            pg.wait_for_selector("#assignment-edit-overlay:not(.hide)", timeout=8000)
            pg.wait_for_timeout(900)
            # lot 0: the derived document role stays; add eval_notes +
            #            re-read (the multi-role + re-read case)
            # lot 1: UNCHECK its derived instruction role → unclassified →
            #            the "no role" warning shows (badge 3 targets it)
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
            pg.evaluate("() => { const e = document.getElementById('asg-lots-wrap'); "
                        "if (e) e.scrollIntoView({block:'start'}); }")
            pg.wait_for_timeout(300)
            path, w, h = shoot(pg, "assignment-lots", 1280, 900)
            boxes = get_boxes(pg, [
                "(() => { const e = document.querySelector('#asg-lots-wrap > div:first-child'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
                "(() => { const e = document.querySelector('.alot[data-alot=\"0\"] .al-drop[data-act=\"add-photo\"]'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
                "(() => { const e = document.querySelector('.alot[data-alot=\"1\"] .al-norole'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
                "(() => { const e = document.querySelector('.alot[data-alot=\"0\"] [data-rr]'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
            ])
            labels = {1: "Documents du sujet (une carte par document)",
                      2: "La zone de dépôt pointillée EST l'affordance d'ajout (cliquer / glisser-déposer)",
                      3: "Aucun rôle coché → le document n'alimentera pas le prompt",
                      4: "Relire l'original : l'image brute rejoint le prompt"}
            annotate("assignment-lots", [(path, w, h)],
                     {k: (labels[k], boxes[k - 1], "left") for k in range(1, 5) if boxes[k - 1]})
            shots_log.append(("assignment-lots", "Éditeur sujet — documents du sujet"))
            pg.evaluate("closeAssignmentEditor()")
            pg.wait_for_timeout(300)
            # teardown: cancel the probe's doc_extract job(s), delete the
            # assignment (orphan media cleanup is done server-side) and,
            # just in case, remove the uploaded files directly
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
                try { await fetch('/api/assignments/' + o.id, {method: 'DELETE'}); }
                catch (e) {}
                return true;
            }""", {"id": fixture["id"]})
            for nm in (fixture.get("doc"), fixture.get("instr")):
                if nm:
                    fp = os.path.join(ROOT, "data", "uploads", os.path.basename(nm))
                    if os.path.exists(fp):
                        try: os.remove(fp)
                        except Exception: pass
        else:
            print("ug-pieces: fixture creation failed — skipping the shot")

        # ---- 11. students view
        pg.goto(BASE + "/#students", wait_until="networkidle")
        pg.wait_for_timeout(900)
        # cosmetic DOM trim for the doc screenshot: hide dev-test leftovers
        # (students without a classroom — residue of Playwright test suites).
        # Does NOT touch the database.
        pg.evaluate("""(() => {
          [...document.querySelectorAll('#students tbody tr')].forEach(tr => {
            const c = tr.querySelector('[data-class]');
            if (c && c.getAttribute('data-class') === '') tr.remove();
          });
        })()""")
        pg.wait_for_timeout(300)
        path, w, h = shoot(pg, "students", 1280, 900)
        boxes = get_boxes(pg, [
            "(() => { const e = document.getElementById('s-import-photos'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
            "(() => { const e = document.querySelector('#view-students tbody tr td:nth-child(2)'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
            "(() => { const e = document.querySelector('#view-students tbody tr td:last-child'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
        ])
        labels = {1: "Importer la classe (photo de la liste)", 2: "Code de classe",
                  3: "Actions par élève : historique · stats · retirer"}
        annotate("students", [(path, w, h)],
                 {k: (labels[k], boxes[k - 1], "left") for k in range(1, 4) if boxes[k - 1]})
        shots_log.append(("students", "Élèves"))

        # ---- 12. student stats (Hugo Bonnet, id 123)
        pg.goto(BASE + "/#ststats/123", wait_until="networkidle")
        pg.wait_for_timeout(1200)
        path, w, h = shoot(pg, "student-stats", 1280, 900)
        boxes = get_boxes(pg, [
            "(() => { const e = document.querySelector('#view-ststats svg'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
            "(() => { const h3s = document.querySelectorAll('#view-ststats h3'); const e = h3s[h3s.length - 1]; const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
        ])
        labels = {1: "Évolution des niveaux dans le temps (écrit/oral × comp/expr)",
                  2: "Détail par type d'évaluation"}
        annotate("student-stats", [(path, w, h)],
                 {k: (labels[k], boxes[k - 1], "left") for k in range(1, 3) if boxes[k - 1]})
        shots_log.append(("student-stats", "Stats élève"))

        # ---- 13. assignment stats (detail modal)
        pg.goto(BASE + "/#assignments", wait_until="networkidle")
        pg.wait_for_timeout(900)
        pg.evaluate("""(() => {
          const tr = [...document.querySelectorAll('#view-assignments tbody tr')]
            .find(r => r.textContent.includes('Writing — argumentative essay'));
          const b = tr && tr.querySelector('button[aria-label*=Stats], button[title*=Stats]');
          (b || (tr && tr.querySelectorAll('button')[0])) && b.click();
        })()""")
        pg.wait_for_timeout(2500)
        pg.evaluate("(() => { const s = document.querySelector('#asgd-stats .stat-class'); if (s) s.scrollIntoView({block:'center'}); })()")
        pg.wait_for_timeout(500)
        path, w, h = shoot(pg, "assignment-stats", 1280, 900)
        boxes = get_boxes(pg, [
            "(() => { const e = document.querySelector('#asgd-stats .stat-class'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
        ])
        labels = {1: "Distribution des niveaux par classe (histogrammes + μ / médiane / σ)"}
        annotate("assignment-stats", [(path, w, h)],
                 {1: (labels[1], boxes[0], "right")})
        shots_log.append(("assignment-stats", "Stats d'un sujet"))
        pg.evaluate("closeAssignmentDetail()")
        pg.wait_for_timeout(400)

        # ---- 14. oral report (UG-FIXTURE 1018)
        pg.goto(BASE + "/#history/1018", wait_until="networkidle")
        pg.wait_for_timeout(1600)
        # S'assurer que la bannière IA + fluence + transcription sont visibles
        pg.evaluate("(() => { const e = document.querySelector('#hist-report .ai-banner-card, #report .ai-banner-card'); if(e) e.scrollIntoView({block:'start'}); })()")
        pg.wait_for_timeout(400)
        path, w, h = shoot(pg, "report-oral", 1280, 900, scroll='target')
        boxes = get_boxes(pg, [
            "(() => { const e = document.querySelector('#hist-report .kv, #report .kv'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
            "(() => { const e = document.querySelector('.ai-banner-card'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
            "(() => { const e = document.querySelector('#hist-report .transcript, #report .transcript'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
        ])
        labels = {1: "Analyse IA (optionnelle)", 2: "Fluence mesurée (WPM, pauses, hésitations)",
                  3: "Transcription horodatée (corrigible via Annoter)"}
        annotate("report-oral", [(path, w, h)],
                 {1: (labels[1], boxes[1], "left"),
                  2: (labels[2], boxes[0], "left"),
                  3: (labels[3], boxes[2], "left")})
        shots_log.append(("report-oral", "Rapport oral"))

        # ---- 15. annoter dual pane (UG-FIXTURE 1019 = Camille Blanc, SYNTHETIC fixture
        #         copy + 2 pre-seeded annotations — docs must NOT ship a real
        #         student's handwritten photo; the old 660 was a real copy)
        n_ann = seed_annotate_demo(ctx, 1029)  # sub 1029 = UG-FIXTURE Camille Blanc
        print(f"seeded/checked demo annotations on sub 1029: {n_ann}")
        pg.goto(BASE + "/#history/1019", wait_until="networkidle")
        pg.wait_for_timeout(1600)
        pg.evaluate("(() => { const b = document.querySelector('[data-annot-open]'); if (b) b.click(); })()")
        pg.wait_for_timeout(1500)
        path, w, h = shoot(pg, "annotate", 1280, 900)
        boxes = get_boxes(pg, [
            "(() => { const e = document.querySelector('#an-written .ph-box, #an-written img, #an-written'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
            "(() => { const e = document.getElementById('an-note'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
            "(() => { const e = document.getElementById('an-save'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
        ])
        labels = {1: "Photo de la copie (lignes OCR cliquables)", 2: "Panneau d'annotation (niveau + note)",
                  3: "Enregistrer le repère"}
        annotate("annotate", [(path, w, h)],
                 {1: (labels[1], boxes[0], "left"),
                  2: (labels[2], boxes[1], "left"),
                  3: (labels[3], boxes[2], "edge")})
        shots_log.append(("annotate", "Annoter (double panneau)"))

        # ---- 15b. Évaluer par lot (batch D/E) — userguide §12
        #         3 captures sur fixtures synthétiques (pas de vraie copie)
        capture_batch(ctx, pg, shots_log)

        # ---- 16. mobile criterion picker (390 portrait, UG-FIXTURE 1017 context)
        mctx = b.new_context(viewport={"width": 390, "height": 844},
                             device_scale_factor=DSF, locale="en-US", is_mobile=True,
                             has_touch=True)
        mctx.add_init_script("localStorage.setItem('babelgrade-lang','fr');")
        mpg = mctx.new_page()
        mpg.goto(BASE, wait_until="networkidle")
        mpg.fill("#auth-username", "tibo")
        mpg.fill("#auth-password", TESTPW.pw())
        mpg.click("#auth-login-btn")
        mpg.wait_for_timeout(1500)
        mpg.goto(BASE + "/#history/1017", wait_until="networkidle")
        mpg.wait_for_timeout(1600)
        mpg.evaluate("(() => { const b = document.getElementById('att-eval'); if (b) b.click(); })()")
        mpg.wait_for_timeout(1400)
        path = os.path.join(ASSETS, "ug-eval-mobile.png")
        mpg.screenshot(path=path)
        boxes = get_boxes(mpg, [
            "(() => { const e = document.querySelector('#eval.ev-port .ev-port-grid, .ev-port-grid'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
            "(() => { const e = document.querySelector('.ev-port-desc'); const r = e ? e.getBoundingClientRect() : null; return r ? [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] : null; })()",
        ])
        labels = {1: "Grille des niveaux (1 critère à la fois)", 2: "Descripteur du niveau choisi"}
        annotate("eval-mobile", [(path, 390, 844)],
                 {k: (labels[k], boxes[k - 1], "left") for k in range(1, 3) if boxes[k - 1]})
        shots_log.append(("eval-mobile", "Mode critique mobile (portrait)"))
        mctx.close()

        b.close()

    print("ERRORS:", errs[:5] if errs else "none")
    for n, desc in shots_log:
        print(f"OK ug-{n}.png — {desc}")


if __name__ == "__main__":
    main()
