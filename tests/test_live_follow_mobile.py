#!/usr/bin/env python3
"""2026-12-11 (tibo) mobile fix — live run view: CTA band + run-chip.

While the LIVE analysis card (#work, "Working…") is on screen, the mobile
CTA band (Analyser / Évaluer d'abord) must stay STATIC in flow — not
sticky-bottom floating over the stream the teacher is reading — and the
header run-chip must scroll to the LIVE stream, not the top of the form.

Live suite against :8090, mobile 390×844 touch context. No real LLM run:
the run state is simulated (RUNOBJ + #work .hide toggling), which is exactly
the DOM state the real SSE flow produces on start/finish.
"""
import sys
sys.path.insert(0, __import__("os").path.dirname(__file__))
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
    pg.wait_for_timeout(500)
    check("logged in", not pg.locator("#user-chip-wrap").evaluate(
        "el => el.classList.contains('hide')"),
        pg.evaluate("() => document.title"))
    pg.goto(BASE + "/#evaluator", wait_until="networkidle")
    pg.wait_for_timeout(600)

    # ---- 1) CTA band position tracks the live state via :has() ----
    r = pg.evaluate("""() => {
      const band = document.querySelector('#view-analyze .card.an-actions');
      const work = document.querySelector('#work');
      const cs = el => getComputedStyle(el);
      const out = {};
      out.workHidden = work.classList.contains('hide');
      out.bandPosIdle = cs(band).position;
      work.classList.remove('hide');
      out.bandPosLive = cs(band).position;
      out.workScrollMargin = cs(work).scrollMarginTop;
      work.classList.add('hide');
      out.bandPosIdleAfter = cs(band).position;
      return out;
    }""")
    check("band sticky when idle (bandPosIdle=sticky)",
          r["bandPosIdle"] == "sticky", str(r))
    check("band STATIC while #work live",
          r["bandPosLive"] == "static", str(r))
    check("band sticky again after run ends",
          r["bandPosIdleAfter"] == "sticky", str(r))
    check("#work scroll-margin-top set", r["workScrollMargin"] == "104px",
          str(r))

    # ---- 2) run-chip lands on the LIVE stream, not the top of the form ----
    # A real run has the stream already populated when the teacher taps the
    # chip, so fill #stream with enough lines to make the document scrollable.
    pg.evaluate("""() => {
      const w = document.querySelector('#work');
      w.classList.remove('hide');
      w.querySelector('#stream').textContent =
        Array(120).fill("L'IA rédige la matrice de preuve… [mm:ss] evidence "
          + "verbatim, critère, niveau, justifié par le texte de la copie.")
          .join('\\n');
      RUNOBJ.active = true; RUNOBJ.t0 = Date.now();
      runChipShow();
      window.scrollTo({top:0});
    }""")
    pg.wait_for_timeout(400)   # layout settles before the click
    check("run-chip visible while active", pg.locator("#run-chip").is_visible())
    pg.click("#run-chip")
    pg.wait_for_timeout(2200)  # smooth scroll settles
    m = pg.evaluate("""() => {
      const w = document.querySelector('#work');
      const rect = w.getBoundingClientRect();
      return {top: rect.top, scrollY: window.scrollY,
              docH: document.scrollingElement.scrollHeight,
              winH: window.innerHeight, chipActive: RUNOBJ.active};
    }""")
    print("chip landing:", m)
    check("document is scrollable in this state", m["docH"] > m["winH"],
          str(m))
    # #work is the LAST card in the document, so scrollIntoView can at most
    # bring it to scrollY = docH - winH; the guarantee is: the page scrolled
    # DOWN (not stuck at the top of the form) and the live card is on screen.
    check("chip scrolled the page down toward #work (scrollY > 0)",
          m["scrollY"] > 0, str(m))
    check("#work visible in the viewport after the chip",
          m["top"] < m["winH"], str(m))
    check("#work in the upper half of the viewport",
          m["top"] < m["winH"] * 0.5, str(m))
    b.close()

print("FAILURES:", FAIL)
sys.exit(1 if FAIL else 0)
