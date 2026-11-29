#!/usr/bin/env python3
"""UX wave 9 — round 4 mobile: live report in the form view must un-stick the
accordion plan (#wz-steps) and the mobile CTA band (.card.an-actions);
re-entry to the evaluator and any fresh run restore the sticky form state.

Mobile 390 + desktop 1280, live FR server on :8090.
Uses "Évaluer d'abord" (#run-eval → POST /api/evaluate): skeleton report,
no LLM, fast + deterministic.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _testpw as TESTPW
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8090"
FAILS = []
PASSED = 0


def check(name, cond, extra=""):
    global PASSED
    if cond:
        PASSED += 1
        print(f"  PASS {name}")
    else:
        FAILS.append(name)
        print(f"  FAIL {name} {extra}")


def login(pg, lang="fr"):
    pg.add_init_script(f"localStorage.setItem('babelgrade-lang','{lang}')")
    pg.goto(BASE, wait_until="networkidle")
    pg.wait_for_selector("#auth-gate", state="attached", timeout=20000)
    pg.wait_for_timeout(400)
    if pg.evaluate("""() => { const g = document.getElementById('auth-gate');
        return g && !g.classList.contains('hide'); }"""):
        pg.wait_for_selector("#auth-username", state="visible")
        pg.fill("#auth-username", TESTPW.USERNAME)
        pg.fill("#auth-password", TESTPW.pw())
        pg.click("#auth-login-btn")
        pg.wait_for_function("""() => document.getElementById('auth-gate')
            .classList.contains('hide')""", timeout=20000)
    pg.wait_for_timeout(600)


GEO = """() => {
  const va = document.getElementById('view-analyze');
  return {
    open: va.classList.contains('report-open'),
    wzPos: getComputedStyle(document.getElementById('wz-steps')).position,
    ctaPos: getComputedStyle(document.querySelector('.card.an-actions')).position,
    ctaWaiting: document.querySelector('.card.an-actions').classList.contains('cta-waiting'),
    reportChildren: document.getElementById('report').children.length,
    attCard: !!document.querySelector('#report .att-card'),
  };
}"""


def fill_form(pg):
    pg.evaluate("""() => {
      const asg = document.getElementById('assignment');
      if (asg.options.length > 1) asg.selectedIndex = 1;
      asg.dispatchEvent(new Event('change', {bubbles: true}));
      const st = document.getElementById('student');
      if (st.options.length > 1) st.selectedIndex = 1;
      st.dispatchEvent(new Event('change', {bubbles: true}));
      const t = document.getElementById('written-text');
      t.value = 'Il a fait beau et nous sommes allés au parc.';
      t.dispatchEvent(new Event('input', {bubbles: true}));
      const s4 = document.getElementById('rubric');
      if (s4.options.length > 1) s4.selectedIndex = 1;
      s4.dispatchEvent(new Event('change', {bubbles: true}));
    }""")
    pg.wait_for_timeout(500)


with sync_playwright() as pw:
    b = pw.chromium.launch(args=["--no-sandbox"])

    # ---------- MOBILE 390 ----------
    print("== mobile 390 ==")
    ctx = b.new_context(viewport={"width": 390, "height": 844},
                        has_touch=True, is_mobile=True, device_scale_factor=2)
    pg = ctx.new_page()
    login(pg, "fr")
    pg.evaluate("() => { location.hash = '#evaluator'; }")
    pg.wait_for_selector("#view-analyze:not(.hide)", timeout=20000)
    pg.wait_for_timeout(400)

    g = pg.evaluate(GEO)
    check("M0 form: accordion sticky", g["wzPos"] == "sticky", str(g))
    check("M0 form: CTA band sticky", g["ctaPos"] == "sticky", str(g))
    check("M0 no report-open", not g["open"], str(g))

    fill_form(pg)
    pg.click("#run-eval")
    pg.wait_for_selector("#report .att-card", timeout=90000)
    pg.wait_for_timeout(800)
    pg.evaluate("() => scrollTo(0, 0)")
    g = pg.evaluate(GEO)
    check("M1 post-run: report-open set", g["open"], str(g))
    check("M1 post-run: accordion static", g["wzPos"] == "static", str(g))
    check("M1 post-run: CTA band static", g["ctaPos"] == "static", str(g))
    check("M1 post-run: report rendered", g["reportChildren"] > 0 and g["attCard"], str(g))
    # re-enabled after success (pre-existing bug fixed this session: the
    # handler returned before `disabled=false`)
    g = pg.evaluate(GEO)
    check("M1b #run-eval re-enabled after success",
          not pg.evaluate("() => document.getElementById('run-eval').disabled"), str(g))

    # re-entry: home then back to the evaluator
    pg.evaluate("() => { location.hash = '#home'; }")
    pg.wait_for_selector("#view-home:not(.hide)", timeout=20000)
    pg.wait_for_timeout(400)
    pg.evaluate("() => { location.hash = '#evaluator'; }")
    pg.wait_for_selector("#view-analyze:not(.hide)", timeout=20000)
    pg.wait_for_timeout(400)
    g = pg.evaluate(GEO)
    check("M2 re-entry: sticky restored (wz)", g["wzPos"] == "sticky", str(g))
    check("M2 re-entry: sticky restored (cta)", g["ctaPos"] == "sticky", str(g))
    check("M2 re-entry: report-open cleared", not g["open"], str(g))

    # fresh run: form filled again (re-entry cleared nothing form-wise, but
    # fill defensively). Wait for the CLEAR (old report gone) before looking
    # for the new one — otherwise the wait matches the stale card.
    fill_form(pg)
    pg.click("#run-eval")
    pg.wait_for_function("""() => {
        const r = document.getElementById('report');
        return r && r.children.length === 0;
      }""", timeout=30000)
    pg.wait_for_selector("#report .att-card", timeout=90000)
    pg.wait_for_function("""() => !document.getElementById('run-eval').disabled""",
                         timeout=30000)
    pg.wait_for_timeout(800)
    g = pg.evaluate(GEO)
    check("M3 fresh run: report-open set again", g["open"], str(g))
    check("M3 fresh run: accordion static again", g["wzPos"] == "static", str(g))
    ctx.close()

    # ---------- DESKTOP 1280 ----------
    print("== desktop 1280 ==")
    ctx = b.new_context(viewport={"width": 1280, "height": 900})
    pg = ctx.new_page()
    login(pg, "fr")
    pg.evaluate("() => { location.hash = '#evaluator'; }")
    pg.wait_for_selector("#view-analyze:not(.hide)", timeout=20000)
    pg.wait_for_timeout(400)
    g = pg.evaluate(GEO)
    check("D0 form: accordion sticky", g["wzPos"] == "sticky", str(g))
    check("D0 desktop: CTA band NOT sticky (base CSS)", g["ctaPos"] != "sticky", str(g))

    fill_form(pg)
    pg.click("#run-eval")
    pg.wait_for_selector("#report .att-card", timeout=90000)
    pg.wait_for_timeout(800)
    g = pg.evaluate(GEO)
    check("D1 post-run: report-open set", g["open"], str(g))
    check("D1 post-run: accordion static", g["wzPos"] == "static", str(g))
    ctx.close()
    b.close()

print(f"\n{PASSED} passed, {len(FAILS)} failed")
if FAILS:
    print("FAILED:", *FAILS, sep="\n  - ")
    sys.exit(1)
print("ALL GREEN")
