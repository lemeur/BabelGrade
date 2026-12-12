#!/usr/bin/env python3
"""2026-12-05 (tibo): evaluator accordion steps must still open after a radial
round-trip — regression for the wizInit listener-stacking bug.

Symptom (mobile, 390×844): select a subject (step 1) + student (step 2), leave
to another tab via the radial menu (Analyser > Grilles), re-enter via
Évaluer > Un travail → NO accordion step can be opened anymore.

Root cause: wizInit() (app.js) is called on EVERY evaluator re-entry
(_evaluatorEnter → ui-nav.js) and re-attached a NEW delegated click handler +
2 input listeners + a MutationObserver on #view-analyze each time. Anonymous
arrows are never deduped by addEventListener, so after one round-trip TWO
identical click handlers fired per tap: the chevron toggle ran open→close and
every header click ended on the closed state (the persisted wiz-step
localStorage looked "stuck").

Fix: the handlers are delegated on #view-analyze and survive view swaps /
mode-field re-renders, so they are attached ONCE (guarded by the module-level
_WIZ_WIRED flag); re-entries only re-run wizSync() to repaint .done/.cur/.open.

Checks (after TWO re-entries, so pre-fix it would have stacked 3×):
- a single header tap fires the delegated handler exactly ONCE
- clicking a closed step header OPENS it again
- the chevron toggle still closes the open step (round-2 behaviour intact)
- the .done badges + CTA band still repaint on input
- no JS errors
"""
import _testpw as TESTPW
from playwright.sync_api import sync_playwright
import sys

BASE = "http://127.0.0.1:8090"
PASS, FAIL = [], []


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + ((" | " + str(extra) if extra else "")))


def login(pg):
    pg.add_init_script("localStorage.setItem('babelgrade-lang','fr')")
    pg.goto(BASE, wait_until="networkidle")
    pg.wait_for_selector("#auth-username", state="visible")
    pg.fill("#auth-username", "tibo"); pg.fill("#auth-password", TESTPW.pw())
    pg.click("#auth-login-btn")
    pg.wait_for_selector("#user-chip-wrap:not(.hide)", timeout=20000)


def open_step(pg):
    return pg.evaluate("() => { const o=document.querySelector('#wz-steps .acc-item.open'); return o?+o.dataset.step:0; }")


with sync_playwright() as pw:
    b = pw.chromium.launch(args=["--no-sandbox"])
    ctx = b.new_context(viewport={"width": 390, "height": 844}, locale="fr-FR",
                        has_touch=True, is_mobile=True)
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    login(pg)

    # instrument: count how many times the delegated click handler fires per
    # physical click, by wrapping the global wizOpen() it calls
    pg.evaluate("""() => {
      if (window.__instrumented) return;
      window.__instrumented = true;
      window.__wizOpenCalls = 0;
      const orig = window.wizOpen;
      window.wizOpen = function(n, scroll){ window.__wizOpenCalls++; return orig(n, scroll); };
    }""")

    # 1) enter evaluator via radial "Évaluer > Un travail" (_evaluatorEnter #1)
    pg.evaluate("goEvaluateSub('subject')")
    pg.wait_for_timeout(1000)
    pg.wait_for_selector("#view-analyze:not(.hide)", timeout=20000)
    check("A0: entered evaluator via radial 'Un travail'",
          pg.evaluate("() => location.hash") == "#evaluator")

    # 2) fill step 1 (subject) then step 2 (student) — the user's exact flow
    pg.click('.acc-hd[data-wz-hd="1"]'); pg.wait_for_timeout(300)
    pg.evaluate("""() => { const s=document.getElementById('assignment');
      if(s.options.length>1){s.selectedIndex=1;s.dispatchEvent(new Event('change',{bubbles:true}));} }""")
    pg.wait_for_timeout(400)
    pg.click('.acc-hd[data-wz-hd="2"]'); pg.wait_for_timeout(300)
    pg.evaluate("""() => { const s=document.getElementById('student');
      if(s.options.length>1){s.selectedIndex=1;s.dispatchEvent(new Event('change',{bubbles:true}));} }""")
    pg.wait_for_timeout(400)
    check("A1: step 2 open after selecting student", open_step(pg) == 2, open_step(pg))
    check("A1b: step 1 marked .done (badge repaint intact)",
          pg.evaluate("() => document.querySelector('.acc-item[data-step=\"1\"]').classList.contains('done')")
          is True)

    # 3+4) leave to another tab via the radial menu, then re-enter — twice, so
    # pre-fix code would have stacked THREE click handlers by now
    for i in (1, 2):
        pg.evaluate("navGo('rubrics',null,{scroll:true})")
        pg.wait_for_timeout(600)
        pg.evaluate("goEvaluateSub('subject')")
        pg.wait_for_timeout(900)
        pg.wait_for_selector("#view-analyze:not(.hide)", timeout=20000)
        check(f"A2.{i}: re-entered evaluator via radial round-trip #{i}",
              pg.evaluate("() => location.hash") == "#evaluator")

    # 5) a single tap on a CLOSED step header must fire the handler exactly ONCE
    #    and OPEN the step (pre-fix: fired 3× → open/close/open = still closed
    #    after an odd number... actually open/close/open = open for 3; 2 → shut)
    pg.evaluate("window.__wizOpenCalls = 0")
    pg.click('.acc-hd[data-wz-hd="3"]')
    pg.wait_for_timeout(400)
    calls = pg.evaluate("() => window.__wizOpenCalls")
    check("A3: exactly ONE delegated handler fires per header tap after 2 round-trips",
          calls == 1, calls)
    check("A4: clicking closed step-3 header OPENS it again", open_step(pg) == 3, open_step(pg))

    # 6) the chevron toggle still CLOSES the open step (round-2 behaviour)
    pg.click('.acc-hd[data-wz-hd="3"]')
    pg.wait_for_timeout(400)
    check("A5: re-clicking the open step-3 header still CLOSES it (n=0)",
          open_step(pg) == 0, open_step(pg))

    # 7) .done badges / CTA band still repaint on input (display-only path)
    pg.click('.acc-hd[data-wz-hd="3"]'); pg.wait_for_timeout(300)
    pg.evaluate("""() => { const t=document.getElementById('written-text');
      t.value='Il a fait beau et nous sommes allés au parc.';
      t.dispatchEvent(new Event('input',{bubbles:true})); }""")
    pg.wait_for_timeout(500)
    check("A6: .done badge repaints on input after round-trips",
          pg.evaluate("() => document.querySelector('.acc-item[data-step=\"3\"]').classList.contains('done')")
          is True)

    check("no JS errors", not errs, errs[:2])
    ctx.close(); b.close()

print(f"\n=== {len(PASS)} PASS / {len(FAIL)} FAIL ===")
if FAIL:
    print("FAILED:", FAIL)
    sys.exit(1)
