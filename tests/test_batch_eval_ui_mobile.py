#!/usr/bin/env python3
"""Batch-eval mobile regression — the CTA stays tappable after a filing.

2026-12-06 (tibo, live on a phone): after filing the first work in a batch
session, the "Ajouter au lot" button could no longer be tapped on mobile.
Root cause: on mobile the success toast is a full-width strip
(``.toast`` `left:14px;right:14px;bottom:84px;z-index:50`) that overlaps the
sticky CTA band (`.card.an-actions`, `bottom:56px;z-index:40`), and the
hidden toast (opacity:0) kept `pointer-events:auto` — so it intercepted taps
on the CTA BOTH while it was up AND after it faded out. Desktop never saw
it (the toast is a small bottom-right box at 1280px).

Fix under test: `.toast{pointer-events:none}` (the toast is never
interactive).

Covers (390×844 touch context):
 1. the CTA is tappable before any toast exists (hit-test at button centre
    resolves to #run, not a toast layer).
 2. filing work #1 → the toast shows up AND the CTA stays tappable while it
    is up (work #2 is filed without waiting for the fade).
 3. after the toast has faded (opacity 0, still in the DOM), a hit-test at
    the button centre does NOT resolve to #toast — the invisible strip no
    longer blocks taps (this was the "ne me permet plus de cliquer" state).
 4. the new CTA label "Ajouter au lot" (lot F rename) renders on mobile too.

Run:  /home/tibo/.cache/pwvenv/bin/python tests/test_batch_eval_ui_mobile.py
"""
import sys
sys.path.insert(0, __import__("os").path.dirname(__file__))
import _testpw as TESTPW
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8090"
PASS, FAIL = [], []

def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + ((" | " + str(extra)) if extra and not cond else ""))

def hit_test(pg):
    """elementFromPoint at the #run centre + the toast's computed pointer-events."""
    return pg.evaluate("""() => {
      const run = document.querySelector('#run');
      const c = run.getBoundingClientRect();
      const t = document.querySelector('#toast');
      const tcs = getComputedStyle(t);
      const el = document.elementFromPoint(
        Math.round((c.left + c.right) / 2), Math.round((c.top + c.bottom) / 2));
      return {
        toastShown: t.classList.contains('show'),
        toastPointerEvents: tcs.pointerEvents,
        topEl: el ? (el.id || el.tagName) : null,
        runReceivesTap: el === run || (run.contains(el)) ||
                       (document.querySelector('#view-analyze .card.an-actions')
                        && document.querySelector('#view-analyze .card.an-actions').contains(el)
                        && !t.contains(el)),
      };
    }""")

def teardown_rows(pg, cls):
    pg.evaluate("""async (cls) => {
      const a = await (await fetch('/api/analyses?unmatched=1')).json();
      for (const x of a.filter(x => x.classroom === cls)) {
        const j = await (await fetch('/api/jobs')).json();
        for (const job of j.jobs.filter(j => j.submission_id === x.id
              && (j.status === 'queued' || j.status === 'running')))
          { try { await fetch('/api/jobs/' + job.id + '/cancel', {method:'POST'}); } catch (_) {} }
        await fetch('/api/submissions/' + x.id, {method:'DELETE'});
      }
    }""", cls)

with sync_playwright() as pw:
    browser = pw.chromium.launch(headless=True, args=["--no-sandbox", "--disable-gpu"])
    # phone context: 390px wide → both the full-width toast and the sticky
    # CTA band come from the @media (max-width:760px) rules.
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, locale="fr-FR",
                              device_scale_factor=2, is_mobile=True, has_touch=True)
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)[:200]))

    pg.add_init_script("localStorage.setItem('babelgrade-lang','fr')")
    pg.goto(BASE, wait_until="networkidle")
    pg.wait_for_selector("#auth-username", state="visible")
    pg.fill("#auth-username", "tibo"); pg.fill("#auth-password", TESTPW.pw())
    pg.click("#auth-login-btn")
    pg.wait_for_selector("#user-chip-wrap:not(.hide)", timeout=20000)
    pg.wait_for_timeout(800)

    asg = pg.evaluate("""async () => {
      const r = await fetch('/api/assignments'); const a = await r.json();
      if (a.length) return {id: a[a.length-1].id, name: a[a.length-1].name};
      const c = await fetch('/api/assignments', {method:'POST',
        body: new URLSearchParams({name: 'Lot mobile — sujet de test'})});
      const x = await c.json(); return {id: x.id, name: x.name}; }""")
    CLASS = "26/27-LOT-MOB"

    # start a batch session (subject + class)
    pg.evaluate("openBatchSetup()"); pg.wait_for_timeout(300)
    pg.select_option("#batch-asg", str(asg["id"]))
    pg.fill("#batch-class", CLASS)
    pg.click("#batch-start"); pg.wait_for_timeout(600)

    # 1. CTA tappable BEFORE any toast has ever been shown. The band is only
    #    visible once the work step is filled (cta-waiting rule) — so file the
    #    form state first (work #1), THEN hit-test the button centre.
    pg.evaluate("setMMode('copy','text')"); pg.wait_for_timeout(200)
    pg.fill("#written-text", "Copie test mobile — travail 1 du lot.")
    pg.evaluate("window.scrollTo(0, document.body.scrollHeight)")
    pg.wait_for_timeout(400)
    h0 = hit_test(pg)
    check("CTA tappable before any toast (hit-test = #run / band)",
          h0["runReceivesTap"], h0)
    check("CTA label = 'Ajouter au lot' (lot F rename, mobile)",
          pg.evaluate("document.querySelector('#run').textContent.trim()") == "Ajouter au lot",
          pg.evaluate("document.querySelector('#run').textContent"))

    # 2. file work #1, then immediately file work #2 (toast still up)
    pg.evaluate("setMMode('copy','text')"); pg.wait_for_timeout(200)
    pg.fill("#written-text", "Copie test mobile — travail 1 du lot.")
    pg.wait_for_timeout(300)
    pg.click("#run", timeout=5000)
    pg.wait_for_timeout(800)
    h1 = hit_test(pg)
    check("toast is up after filing (shown)", h1["toastShown"], h1)
    check("toast no longer captures pointer events (fix)",
          h1["toastPointerEvents"] == "none", h1)
    pg.evaluate("setMMode('copy','text')"); pg.wait_for_timeout(150)
    pg.fill("#written-text", "Copie test mobile — travail 2 du lot.")
    pg.wait_for_timeout(300)
    try:
        pg.click("#run", timeout=5000)
        ok2 = True
    except Exception as e:
        ok2 = False
        print("   click#2:", str(e).splitlines()[0])
    check("2nd filing succeeds WHILE the toast is up (no tap theft)", ok2, "")
    posted = pg.evaluate("""async () => {
      const a = await (await fetch('/api/analyses?unmatched=1')).json();
      return a.filter(x => x.classroom === '26/27-LOT-MOB').length; }""")
    check("both works filed to the batch pool", posted >= 2, posted)

    # 3. after the fade: the invisible strip must not block the CTA
    pg.wait_for_timeout(4000)
    h2 = hit_test(pg)
    check("toast faded (hidden)", not h2["toastShown"], h2)
    check("faded toast does NOT sit over the CTA (hit-test clear)",
          h2["topEl"] != "toast" and h2["runReceivesTap"], h2)
    check("CTA band STILL visible after the remise (batch rule, mobile)",
          pg.evaluate("!document.querySelector('#view-analyze .card.an-actions')"
                      ".classList.contains('cta-waiting')"))

    teardown_rows(pg, CLASS)
    check("no JS errors", not errs, errs[:3])
    ctx.close(); browser.close()

print("=" * 40)
print(f"=== {len(PASS)} PASS / {len(FAIL)} FAIL ===")
if FAIL:
    print("FAILED:", FAIL)
    sys.exit(1)
print("ALL PASS — test_batch_eval_ui_mobile (CTA tappable after filing)")
