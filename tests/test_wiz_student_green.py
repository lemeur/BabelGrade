#!/usr/bin/env python3
"""Verify 2026-12-05 fix: step 2 (.done/green) must reflect STUDENT selection,
not a merely-inherited subject level.

Rules after the fix (wizFilled()[1]):
  - subject w/ inherited level, NO student  -> step2 NOT green  (THE BUG)
  - subject w/ inherited level + student    -> step2 green
  - subject + specific-override level, no student -> step2 green (explicit level)
  - no subject + explicit target carousel, no student -> step2 green (explicit)
  - no subject, no student, no target        -> step2 not green
Also confirm the CTA band gate + no JS errors.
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
    pg.wait_for_selector("#auth-gate", state="attached", timeout=20000)
    pg.wait_for_timeout(400)
    if pg.evaluate("() => { const g=document.getElementById('auth-gate'); return g && !g.classList.contains('hide'); }"):
        pg.wait_for_selector("#auth-username", state="visible")
        pg.fill("#auth-username", "tibo"); pg.fill("#auth-password", TESTPW.pw())
        pg.click("#auth-login-btn")
        pg.wait_for_function("() => document.getElementById('auth-gate').classList.contains('hide')", timeout=20000)

def step2_green(pg):
    return pg.evaluate("() => document.querySelector('.acc-item[data-step=\"2\"]').classList.contains('done')")

def reset_eval(pg):
    pg.evaluate("""() => {
      const a=document.getElementById('assignment'); a.value=''; a.dispatchEvent(new Event('change',{bubbles:true}));
      const s=document.getElementById('student'); s.value=''; s.dispatchEvent(new Event('change',{bubbles:true}));
      document.getElementById('target-level').value='';
      document.getElementById('target-override').value='';
      document.getElementById('lvl-override').checked=false;
    }""")
    pg.wait_for_timeout(300)

with sync_playwright() as pw:
    b = pw.chromium.launch(args=["--no-sandbox"])
    ctx = b.new_context(viewport={"width": 390, "height": 844}, locale="fr-FR", has_touch=True, is_mobile=True)
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    login(pg)
    pg.evaluate("navGo('evaluator',null,{scroll:true})")
    pg.wait_for_selector("#view-analyze:not(.hide)", timeout=20000)
    pg.wait_for_timeout(800)

    # find a subject that HAS an inherited level (' · Lv' in the option text)
    subj = pg.evaluate("""() => {
      const s=document.getElementById('assignment');
      for(const o of s.options){ if(o.value && /·/.test(o.text)){ s.value=o.value; s.dispatchEvent(new Event('change',{bubbles:true})); return o.value; } }
      s.selectedIndex=1; s.dispatchEvent(new Event('change',{bubbles:true})); return s.value;
    }""")
    print("subject used:", subj, "level=", pg.evaluate("() => effectiveTarget()"))

    # Case 1: subject (inherited level) + NO student -> step2 must NOT be green (THE FIX)
    reset_eval(pg)
    pg.evaluate(f"""() => {{ const s=document.getElementById('assignment'); s.value='{subj}'; s.dispatchEvent(new Event('change',{{bubbles:true}})); }}""")
    pg.wait_for_timeout(400)
    check("subject w/ inherited level, NO student -> step2 NOT green (bug fixed)",
          step2_green(pg) is False, f"green={step2_green(pg)} target={pg.evaluate('() => effectiveTarget()')}")

    # Case 2: + student -> green
    pg.evaluate("""() => { const s=document.getElementById('student'); s.selectedIndex=1; s.dispatchEvent(new Event('change',{bubbles:true})); }""")
    pg.wait_for_timeout(400)
    check("subject + student -> step2 green", step2_green(pg) is True)

    # Case 3: subject + specific-override level, no student -> green (explicit level)
    reset_eval(pg)
    pg.evaluate(f"""() => {{ const s=document.getElementById('assignment'); s.value='{subj}'; s.dispatchEvent(new Event('change',{{bubbles:true}})); }}""")
    pg.wait_for_timeout(300)
    pg.evaluate("""() => { document.getElementById('lvl-override').checked=true;
      const ov=document.getElementById('target-override'); ov.value='C1'; ov.dispatchEvent(new Event('change',{bubbles:true})); }""")
    pg.wait_for_timeout(400)
    check("subject + explicit override level, no student -> step2 green", step2_green(pg) is True)

    # Case 4: no subject + explicit plain target, no student -> green
    reset_eval(pg)
    pg.evaluate("""() => { document.getElementById('target-level').value='B1';
      document.querySelector('#lvl-plain-carousel button[data-lvl="B1"]').click(); }""")
    pg.wait_for_timeout(400)
    check("no subject + explicit target, no student -> step2 green", step2_green(pg) is True)

    # Case 5: nothing -> not green
    reset_eval(pg)
    check("no subject, no student, no target -> step2 NOT green", step2_green(pg) is False)

    # CTA gate still works: fill subject+student+work+rubric -> band visible
    pg.evaluate(f"""() => {{
      const s=document.getElementById('assignment'); s.value='{subj}'; s.dispatchEvent(new Event('change',{{bubbles:true}}));
      const st=document.getElementById('student'); st.selectedIndex=1; st.dispatchEvent(new Event('change',{{bubbles:true}}));
      const t=document.getElementById('written-text'); t.value='Il a fait beau et nous sommes allés au parc.'; t.dispatchEvent(new Event('input',{{bubbles:true}}));
      const r=document.getElementById('rubric'); if(r.options.length>1) r.selectedIndex=1; r.dispatchEvent(new Event('change',{{bubbles:true}}));
    }}""")
    pg.wait_for_timeout(500)
    bar = pg.evaluate("""() => { const c=document.querySelector('.card.an-actions');
      return {w:c.classList.contains('cta-waiting'), d:getComputedStyle(c).display, filled:wizFilled()}; }""")
    check("CTA band visible when all 4 filled (student path)", bar["w"] is False and bar["d"] != "none", bar)

    check("no JS errors", not errs, errs[:2])
    ctx.close(); b.close()

print(f"\n=== {len(PASS)} PASS / {len(FAIL)} FAIL ===")
if FAIL:
    print("FAILED:", FAIL)
    sys.exit(1)
