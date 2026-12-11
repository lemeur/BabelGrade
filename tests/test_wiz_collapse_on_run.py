#!/usr/bin/env python3
"""2026-12-11 (tibo): step 3 (and every accordion step) must COLLAPSE when
'Analyser avec l'IA' is clicked, and REOPEN on terminal state. Live suite,
no real LLM run — the run state is simulated via the real handlers' guards."""
import sys
sys.path.insert(0, "/home/tibo/babelgrade/tests")
import _testpw as TESTPW
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8090"
FAIL = 0


def check(name, cond, extra=""):
    global FAIL
    print(("PASS " if cond else "FAIL ") + name
          + ((" — " + extra) if (extra and not cond) else ""))
    if not cond:
        FAIL += 1


with sync_playwright() as p:
    b = p.chromium.launch(headless=True, args=["--no-sandbox", "--disable-gpu"])
    ctx = b.new_context(viewport={"width": 390, "height": 844}, locale="fr-FR",
                        device_scale_factor=2, is_mobile=True, has_touch=True)
    pg = ctx.new_page()
    pg.add_init_script("localStorage.setItem('babelgrade-lang','fr')")
    pg.goto(BASE, wait_until="networkidle")
    pg.wait_for_selector("#auth-username", state="visible")
    pg.fill("#auth-username", TESTPW.USERNAME)
    pg.fill("#auth-password", TESTPW.pw())
    pg.click("#auth-login-btn")
    pg.wait_for_selector("#user-chip-wrap:not(.hide)", timeout=20000)
    pg.goto(BASE + "/#evaluator", wait_until="networkidle")
    pg.wait_for_timeout(600)

    open_states = pg.evaluate("""() => {
      const out = {};
      const steps = [...document.querySelectorAll('#view-analyze .acc-item')];
      out.init = steps.map(s => ({step: s.dataset.step, open: s.classList.contains('open')}));
      // force step 3 open like after a real filing (wizOpen(3))
      wizOpen(3,false);
      out.afterWizOpen3 = steps.map(s => s.classList.contains('open'));
      // 2026-12-11 (tibo): clicking 'Analyser avec l'IA' collapses EVERYTHING.
      // Simulate the run start exactly like the #run handler does after its guards:
      _wizForceClosed=true; wizSync();
      out.afterRunStart = steps.map(s => s.classList.contains('open'));
      out.flag = _wizForceClosed;
      // terminal state releases the collapse
      finishRunClock(true);
      out.afterTerminal = steps.map(s => s.classList.contains('open'));
      out.flagAfter = _wizForceClosed;
      // persisted preference survives (never overwritten by the collapse)
      out.persisted = localStorage.getItem('babelgrade-wiz-step');
      return out;
    }""")
    print("states:", open_states)
    check("wizOpen(3) opens step 3 alone",
          open_states["afterWizOpen3"] == [False, False, True], str(open_states["afterWizOpen3"]))
    check("after run start: ALL steps collapsed",
          open_states["afterRunStart"] == [False, False, False], str(open_states["afterRunStart"]))
    check("collapse flag set during run", open_states["flag"] is True, str(open_states))
    check("after terminal: accordion reopens (persisted step 3)",
          open_states["afterTerminal"] == [False, False, True], str(open_states["afterTerminal"]))
    check("collapse flag released on terminal", open_states["flagAfter"] is False, str(open_states))
    check("persisted step preference = 3 (never overwritten)",
          open_states["persisted"] == "3", str(open_states))

    # explicit step click during a run lifts the collapse (teacher can edit)
    r = pg.evaluate("""() => {
      _wizForceClosed=true; wizSync();
      const collapsed = [...document.querySelectorAll('#view-analyze .acc-item')].every(s=>!s.classList.contains('open'));
      // teacher taps step 1 header mid-run
      document.querySelector('[data-wz-hd="1"]').click();
      return {collapsed,
              lifted: !_wizForceClosed,
              step1Open: document.querySelectorAll('#view-analyze .acc-item')[0].classList.contains('open')};
    }""")
    check("run collapse applies", r["collapsed"] is True, str(r))
    check("explicit step click lifts the collapse", r["lifted"] is True, str(r))
    check("tapped step opens", r["step1Open"] is True, str(r))
    b.close()

print("FAILURES:", FAIL)
sys.exit(1 if FAIL else 0)
