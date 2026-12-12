#!/usr/bin/env python3
"""Batch-eval lot D (UI lot) — live Playwright suite (server on :8090).

Covers the "Évaluer ▸ Par lot" session (2026-12-06, branch batch-eval,
backend lots A–C already live):

 1. radial Évaluer sub-crown = [Un travail, Par lot, Historique]; "Par lot"
    opens the batch-session SETUP modal (subject + class), does NOT start it.
 2. starting the session: the amber band appears on the sticky wizard plan
    with the locked subject + class; the subject select is disabled; the CTA
    button reads "Ajouter au lot"; "Évaluer d'abord" is hidden; step 2
    is GREEN WITHOUT a student (wizFilled batch rule).
 3. filing a work: run → POST /api/analyze/batch (no student, classroom set)
    → the submission is created with student_id NULL + the class; the media
    is REMISED (text cleared) so the next work can be filed; the run-chip
    follows the job; a success toast fires.
 4. persistence: reload → the session band is back (sessionStorage +
    loadAssignments re-hydration).
 5. "Terminer le lot" → band gone, subject re-enabled, CTA back to "Analyser
    avec l'IA".
 6. teardown: the batch submission + its job rows are deleted from the live
    DB so the suite leaves no residue (it writes through the real API).

2026-12-11 (tibo): the run-chip is the IMMEDIATE filing feedback — visible
right after the POST returns (queue position when the job is queued behind
other works, live clock when it runs) + the "⇱" hint: clicking it opens the
Tâches view with this job's live follow card (the batch flow does not open
the SSE stream the single-work flow follows). Covered by the new checks in
step 3.

Run:  /home/tibo/.cache/pwvenv/bin/python tests/test_batch_eval_ui.py
"""
import sys
import _testpw as TESTPW
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8090"
PASS, FAIL = [], []

def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (" | " + str(extra) if extra and not cond else ""))

def login(pg, lang="fr"):
    pg.add_init_script(f"localStorage.setItem('babelgrade-lang','{lang}')")
    pg.goto(BASE, wait_until="networkidle")
    pg.wait_for_selector("#auth-username", state="visible")
    pg.fill("#auth-username", "tibo"); pg.fill("#auth-password", TESTPW.pw())
    pg.click("#auth-login-btn")
    pg.wait_for_selector("#user-chip-wrap:not(.hide)", timeout=20000)

def sub_crown(pg, tries=6):
    """Évaluer sub-crown labels; retry: the L1 crown may still be mid-fan-out
    (sector labels render slightly after the crown builds)."""
    for _ in range(tries):
        got = pg.evaluate("""() => [...document.querySelectorAll('#rg-1 .sector')]
          .sort((a,b)=>+a.dataset.idx-+b.dataset.idx)
          .map(s=>(s.getAttribute('aria-label')||'').trim())""")
        if got:
            return got
        pg.wait_for_timeout(250)
    return []

def band(pg):
    return pg.evaluate("""() => ({
      visible: !document.querySelector('#batch-band').classList.contains('hide'),
      asg: document.querySelector('#batch-band-asg').textContent,
      cls: document.querySelector('#batch-band-class').textContent,
      lock: document.querySelector('#assignment').disabled,
      runLabel: document.querySelector('#run').textContent.trim(),
      runEvalHidden: document.querySelector('#run-eval').classList.contains('hide'),
      step2: document.querySelector('.acc-item[data-step="2"]').classList.contains('done'),
      note: !document.querySelector('#who-panel .batch-note').classList.contains('hide')
    })""")

with sync_playwright() as pw:
    browser = pw.chromium.launch(headless=True, args=["--no-sandbox", "--disable-gpu"])
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, locale="fr-FR")
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)[:200]))

    # capture the batch POSTs fired by this run (multipart body + nothing else
    # is needed: the backend row is located via /api/analyses?unmatched=1, the
    # job ids via /api/jobs — the app's own poller follows them the same way)
    batch_posts = []
    def on_batch_post(route):
        batch_posts.append(route.request.post_data or "")
        route.continue_()
    pg.route("**/api/analyze/batch**", on_batch_post)

    login(pg)
    pg.wait_for_timeout(1200)

    # --- a subject to lock the session on -------------------------------
    asg = pg.evaluate("""async () => {
      const r = await fetch('/api/assignments'); const a = await r.json();
      if (a.length) return {id: a[a.length-1].id, name: a[a.length-1].name};
      const c = await fetch('/api/assignments', {method:'POST',
        body: new URLSearchParams({name: 'Lot D — sujet de test'})});
      const x = await c.json(); return {id: x.id, name: x.name}; }""")
    check("fixture subject available", asg and asg["id"], asg)
    CLASS = "26/27-LOT-D"

    # --- 1. radial entry -------------------------------------------------
    pg.evaluate("navGo('home')"); pg.wait_for_timeout(500)
    pg.click("#rg-0 .sector[data-idx='0']"); pg.wait_for_timeout(500)
    check("radial Évaluer sub-crown = Un travail / Par lot / Historique",
          sub_crown(pg) == ["Un travail", "Par lot", "Historique"], sub_crown(pg))
    pg.click("#rg-1 .sector[data-idx='1']"); pg.wait_for_timeout(400)
    check("'Par lot' opens the setup modal (subject + class)",
          not pg.evaluate("document.querySelector('#batch-setup-overlay').classList.contains('hide')"))
    n_opts = pg.evaluate("document.querySelectorAll('#batch-asg option').length")
    check("setup modal lists the subjects", n_opts >= 2, n_opts)

    # --- 2. start the session -------------------------------------------
    pg.select_option("#batch-asg", str(asg["id"]))
    pg.fill("#batch-class", CLASS)
    pg.click("#batch-start"); pg.wait_for_timeout(500)
    check("evaluator entered after 'Démarrer le lot'",
          pg.evaluate("location.hash") == "#evaluator")
    b = band(pg)
    check("band visible + locked subject/class", b["visible"] and b["asg"] == asg["name"]
          and b["cls"] == CLASS and b["lock"], b)
    check("CTA = 'Ajouter au lot' + 'Évaluer d'abord' hidden",
          b["runLabel"] == "Ajouter au lot" and b["runEvalHidden"], b)
    check("step 2 GREEN without a student (batch rule)", b["step2"], b)
    check("batch note shown in step 2", b["note"])

    # --- 3. file a work (written, pasted text) ---------------------------
    pg.click('.acc-hd[data-wz-hd="3"]'); pg.wait_for_timeout(300)
    # card-3 copy field defaults to PHOTO mode (mode-field engine) — the
    # #written-text textarea lives in the hidden TEXT panel; switch first
    # (Playwright fill() refuses a control with a display:none ancestor).
    pg.evaluate("setMMode('copy','text')"); pg.wait_for_timeout(200)
    pg.fill("#written-text", "Copie de test lot D — premier texte du lot.")
    pg.wait_for_timeout(200)
    pg.click("#run"); pg.wait_for_timeout(1200)
    check("POST /api/analyze/batch fired (1×)", len(batch_posts) == 1, len(batch_posts))
    data = batch_posts[0] if batch_posts else ""
    # multipart: fields arrive as `Content-Disposition: form-data; name="…"`
    # + the value on the following line (NOT `key=value` urlencoded). The batch
    # CTA deliberately sends NO student_id (the AI links it afterwards).
    check("batch POST carries classroom + assignment, no student_id",
          ('name="classroom"' in data) and (CLASS in data)
          and ('name="assignment_id"' in data) and (str(asg["id"]) in data)
          and ("student_id" not in data), data[:300])
    check("media REMISED (work text cleared for the next work)",
          pg.evaluate("document.querySelector('#written-text').value") == "")
    check("success toast fired",
          pg.evaluate("!document.querySelector('#toast').classList.contains('hide')"))
    check("session still active after the run (band + lock)",
          band(pg)["visible"] and band(pg)["lock"])
    # 2026-12-11: IMMEDIATE feedback — the run-chip is visible + tracks the job
    # right after the POST returns (no wait for the LLM analysis to finish).
    chip = pg.evaluate("""() => ({
      visible: !document.querySelector('#run-chip-wrap').classList.contains('hide'),
      hint: document.querySelector('#run-chip').classList.contains('hint'),
      ico: document.querySelector('#run-chip .run-chip-ico').textContent,
      label: document.querySelector('#run-chip-label').textContent,
    })""")
    check("run-chip visible immediately after filing", chip["visible"], chip)
    check("run-chip has the 'hint' class (⇱ icon = Tâches target)", chip["hint"], chip)
    check("run-chip icon = '⇱'", chip["ico"] == "⇱", chip["ico"])
    check("run-chip label shows the analysis state (FR)",
          "Analyse IA en cours" in chip["label"] or "⏳" in chip["label"], chip["label"])
    # clicking the chip → Tâches view + live follow card for this job
    pg.click("#run-chip"); pg.wait_for_timeout(600)
    check("chip click → Tâches view (hash #jobs)", pg.evaluate("location.hash") == "#jobs")
    check("chip click → follow card is open",
          pg.evaluate("!document.querySelector('#job-follow').classList.contains('hide')"))
    # 2026-12-11 (tibo, bug 1): the live follow card LEADS the Tâches view
    # (above the queue table) — on a phone it was below the fold and the
    # chip's one-shot scrollIntoView raced the async table render.
    check("follow card is the FIRST card of the Tâches view (above the queue)",
          pg.evaluate("""() => {
            const v = document.querySelector('#view-jobs');
            const first = v.querySelector('.card');
            return first === document.querySelector('#job-follow'); }"""))
    # back to the evaluator (the persistence + teardown steps work there)
    pg.evaluate("navGo('evaluator',null,{scroll:true})"); pg.wait_for_timeout(400)
    check("no JS errors so far", not errs, errs[:3])

    # the backend row: student NULL + the class + the assignment (owner-scoped
    # read). The submission is created synchronously at STAGING, so the row is
    # present well before the (slow) LLM analysis finishes; poll briefly to
    # absorb any commit/visibility lag. We select the NEWEST row for CLASS
    # (each run files exactly one work; the classroom code is our marker). The
    # chained 'match' job is intentionally NOT asserted here — it is only
    # enqueued after the LLM analysis completes and belongs to lot B (its own
    # in-process test), not this UI test.
    def find_batch_rows():
        return pg.evaluate("""async (cls) => {
          const r = await fetch('/api/analyses?unmatched=1'); const a = await r.json();
          const m = a.filter(x => x.classroom === cls);
          if (!m.length) return [];
          m.sort((x, y) => (x.created_at < y.created_at ? 1 : -1));  /* newest first */
          return m.map(x => ({id: x.id, student: x.student_id,
                              cls: x.classroom, asg: x.assignment_name}));
        }""", CLASS)
    rows = []
    for _ in range(10):
        rows = find_batch_rows()
        if rows:
            break
        pg.wait_for_timeout(500)
    row = rows[0] if rows else None
    check("DB row: student NULL + class + assignment",
          row is not None and row["student"] in (None, 0, "")
          and row["cls"] == CLASS and row["asg"] == asg["name"], row)

    # --- 4. persistence across reload ------------------------------------
    pg.reload(); pg.wait_for_timeout(1500)
    b2 = band(pg)
    check("reload: batch session restored (band + lock + CTA)",
          b2["visible"] and b2["lock"] and b2["runLabel"] == "Ajouter au lot", b2)

    # --- 5. end the session ----------------------------------------------
    pg.click("#batch-end"); pg.wait_for_timeout(400)
    b3 = band(pg)
    check("'Terminer le lot' clears the session",
          not b3["visible"] and not b3["lock"]
          and b3["runLabel"] == "Analyser avec l’IA"
          and not b3["runEvalHidden"], b3)

    # --- teardown: cancel the in-flight analyze job(s) + delete the row(s)
    # The batch LLM analysis is still running when we leave — cancel it so it
    # stops, then delete the submission so the suite leaves no residue in the
    # live DB (it writes through the real API). All rows under this classroom
    # code are synthetic test works (never a real student), so clearing the
    # whole family also sweeps residue from earlier runs.
    subs = pg.evaluate("""async (cls) => {
      const r = await fetch('/api/analyses?unmatched=1'); const a = await r.json();
      return a.filter(x => x.classroom === cls).map(x => x.id);
    }""", CLASS)
    for sub_id in subs:
        jids = pg.evaluate("""async (sid) => {
          const j = await (await fetch('/api/jobs')).json();
          return j.jobs.filter(x => x.submission_id === sid
            && (x.status === 'queued' || x.status === 'running')).map(x => x.id);
        }""", sub_id)
        for jid in jids:
            try:
                pg.evaluate(
                    "async (j) => await fetch('/api/jobs/' + j + '/cancel', {method:'POST'})",
                    jid)
            except Exception:
                pass
        pg.evaluate("""async (sid) => await fetch('/api/submissions/' + sid, {method:'DELETE'})""", sub_id)
    check("teardown: batch submission(s) deleted", len(subs) >= 1, len(subs))

    check("no JS errors (final)", not errs, errs[:3])
    ctx.close(); browser.close()

print("=" * 40)
print(f"=== {len(PASS)} PASS / {len(FAIL)} FAIL ===")
if FAIL:
    print("FAILED:", FAIL)
    sys.exit(1)
print("ALL PASS — test_batch_eval_ui (batch-eval lot D)")
