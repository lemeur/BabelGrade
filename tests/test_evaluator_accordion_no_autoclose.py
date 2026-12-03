#!/usr/bin/env python3
"""Wave 8 (2026-11-28 round 4, tibo): the evaluator accordion NEVER auto-closes.

The round-2 auto-advance bounced the teacher out of the open step the instant
it became filled (root cause: _wizPrevFilled was set once at init and never
refreshed, so the "just became filled" guard was a no-op and _wizAuto fired on
every input/change/MutationObserver tick). Repro'd live pre-fix:

  - typing ONE char in the open work step closed it and jumped to the next
  - selecting a subject in step 1 kicked the user out to step 2
  - re-clicking a .done step-1 header bounced to step 2 (a filled section
    could not be re-entered and stayed on)

The new rule: ONLY the Next / Previous buttons and the chevron toggle open or
close a section; filling a field never closes it, and a filled (.done)
section stays freely re-openable. The .done badge + CTA band still repaint
on input.
"""
import _testpw as TESTPW
from playwright.sync_api import sync_playwright
BASE = "http://127.0.0.1:8090"
PASS, FAIL = [], []

def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (" | " + str(extra) if extra else ""))

def login(pg, lang="fr"):
    pg.add_init_script(f"localStorage.setItem('babelgrade-lang','{lang}')")
    pg.goto(BASE, wait_until="networkidle")
    pg.wait_for_selector("#auth-gate", state="attached", timeout=20000)
    pg.wait_for_timeout(400)
    if pg.evaluate("() => { const g=document.getElementById('auth-gate'); return g && !g.classList.contains('hide'); }"):
        pg.wait_for_selector("#auth-username", state="visible")
        pg.fill("#auth-username", "tibo"); pg.fill("#auth-password", TESTPW.pw())
        pg.click("#auth-login-btn")
        pg.wait_for_function("() => document.getElementById('auth-gate').classList.contains('hide')", timeout=20000)
    pg.wait_for_timeout(600)

def goto_eval(pg):
    pg.evaluate("() => { location.hash = '#evaluator'; }")
    pg.wait_for_timeout(1000)
    pg.wait_for_selector("#view-analyze:not(.hide)", timeout=20000)

def open_step(pg):
    return pg.evaluate("() => { const o=document.querySelector('.acc-item.open'); return o?+o.dataset.step:0; }")

with sync_playwright() as pw:
    b = pw.chromium.launch(args=["--no-sandbox"])
    ctx = b.new_context(viewport={"width":1280,"height":800})
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    login(pg, "fr")
    goto_eval(pg)

    # W1: typing ONE char in the open work step must NOT close it / advance
    pg.click('.acc-hd[data-wz-hd="3"]')
    pg.wait_for_timeout(300)
    check("W0: step 3 opens on chevron click", open_step(pg) == 3, open_step(pg))
    pg.evaluate("() => { const t=document.getElementById('written-text'); t.value='x'; t.dispatchEvent(new Event('input',{bubbles:true})); }")
    pg.wait_for_timeout(600)
    check("W1: one typed char in work keeps step 3 open (no auto-close)",
          open_step(pg) == 3, open_step(pg))
    check("W1b: .done badge still repaints on input (step 3 filled)",
          pg.evaluate("() => document.querySelector('.acc-item[data-step=\"3\"]').classList.contains('done')")
          is True, "")
    # clear the work again so the later asserts start clean
    pg.evaluate("() => { const t=document.getElementById('written-text'); t.value=''; t.dispatchEvent(new Event('input',{bubbles:true})); }")
    pg.wait_for_timeout(300)

    # W2: selecting a subject in step 1 must NOT kick the user out
    pg.click('.acc-hd[data-wz-hd="1"]')
    pg.wait_for_timeout(300)
    pg.evaluate("() => { const s=document.getElementById('assignment'); if(s.options.length>1)s.selectedIndex=1; s.dispatchEvent(new Event('change',{bubbles:true})); }")
    pg.wait_for_timeout(600)
    check("W2: selecting a subject keeps step 1 open (no auto-jump)",
          open_step(pg) == 1, open_step(pg))
    check("W2b: step 1 marked .done after subject selected",
          pg.evaluate("() => document.querySelector('.acc-item[data-step=\"1\"]').classList.contains('done')")
          is True, "")

    # W3: a filled (.done) section stays freely re-openable
    pg.click('.acc-hd[data-wz-hd="2"]')
    pg.wait_for_timeout(300)
    check("W3a: leaving the filled step 1 via chevron works", open_step(pg) == 2, open_step(pg))
    pg.click('.acc-hd[data-wz-hd="1"]')
    pg.wait_for_timeout(600)
    check("W3b: re-clicking the filled step-1 header STAYS on step 1 (no bounce)",
          open_step(pg) == 1, open_step(pg))

    # W4: the CTA band still gates on the 4 steps (display-only repaint intact)
    # (student FIRST — the #student change listener legitimately clears the
    #  previous work, so the work text must be set after it, as in
    #  test_evaluator_accordion_mobile.py.)
    pg.evaluate("() => { const st=document.getElementById('student'); if(st.options.length>1)st.selectedIndex=1; st.dispatchEvent(new Event('change',{bubbles:true})); "
                "const t=document.getElementById('written-text'); t.value='x'; t.dispatchEvent(new Event('input',{bubbles:true})); "
                "const s4=document.getElementById('rubric'); if(s4.options.length>1)s4.selectedIndex=1; s4.dispatchEvent(new Event('change',{bubbles:true})); }")
    pg.wait_for_timeout(700)
    bar = pg.evaluate("() => { const c=document.querySelector('.card.an-actions'); return {w:c.classList.contains('cta-waiting'), d:getComputedStyle(c).display}; }")
    check("W4: CTA band revealed when all 4 steps filled (repaint still live)",
          bar["w"] is False and bar["d"] != "none", bar)

    check("no JS errors", not errs, errs[:2])
    ctx.close(); b.close()

print(f"\n=== {len(PASS)} PASS / {len(FAIL)} FAIL ===")
if FAIL:
    print("FAILED:", FAIL)
    raise SystemExit(1)
