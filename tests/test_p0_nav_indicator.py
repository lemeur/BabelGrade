#!/usr/bin/env python3
"""P0.2b (rewritten 2026-11-29): the mobile bottom band is gone — nav is a ☰
FAB + bottom sheet. The "active indicator" now lives on the ACTIVE ROW inside
the sheet (accent colour, not a 3px underline that could clip at the edge).

Checks (390px mobile):
 1. the active row in the sheet shows the accent colour (clear indicator)
 2. the sheet header (title + ✕ close) is present and tappable
 3. no JS errors

Run: /tmp/bg_venv/bin/python tests/test_p0_nav_indicator.py
"""
import os
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
import _testpw as TESTPW
from playwright.sync_api import sync_playwright
BASE = "http://127.0.0.1:8090"
OUT = os.path.dirname(os.path.abspath(__file__))
PASS, FAIL = [], []

def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (" | " + str(extra) if extra else ""))

def login(pg):
    pg.add_init_script("localStorage.setItem('babelgrade-lang','fr')")
    pg.goto(BASE, wait_until="networkidle")
    pg.wait_for_selector("#auth-username", state="visible")
    pg.fill("#auth-username", "tibo"); pg.fill("#auth-password", TESTPW.pw())
    pg.click("#auth-login-btn")
    pg.wait_for_selector("#user-chip-wrap:not(.hide)", timeout=20000)
    pg.wait_for_timeout(1200)

with sync_playwright() as pw:
    b = pw.chromium.launch(args=["--no-sandbox"])
    ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                        user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15")
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    login(pg)
    # boot default = home (nav hidden) → open assignments first.
    pg.evaluate("navGo('assignments')")
    pg.wait_for_timeout(500)

    # open the sheet; the active row (assignments) must read clearly.
    pg.click("#nav-fab"); pg.wait_for_timeout(400)
    info = pg.evaluate("""() => {
      const btn = document.querySelector('#nav button.on');
      const cs = getComputedStyle(btn);
      const head = document.querySelector('.nav-sheet-head');
      const close = document.getElementById('nav-sheet-close');
      const r = close.getBoundingClientRect();
      // accent colour, normalized to rgb via a probe element (var(--acc) is a hex).
      const probe = document.createElement('span');
      probe.style.color = 'var(--acc)'; document.body.appendChild(probe);
      const acc = getComputedStyle(probe).color; probe.remove();
      const inactive = document.querySelector('#nav button[data-view]:not(.on)');
      const inCol = inactive ? getComputedStyle(inactive).color : '';
      return { color: cs.color, accent: acc, inactive: inCol,
               headVis: head ? getComputedStyle(head).display !== 'none' : false,
               closeW: Math.round(r.width), closeH: Math.round(r.height) };
    }""")
    # active row reads as the accent colour AND is distinct from an inactive row
    check("active sheet row uses the accent colour (≠ inactive)",
          info["color"] == info["accent"] and info["inactive"] and info["color"] != info["inactive"], info)
    check("sheet header (title + close) visible", info["headVis"], info)
    check("✕ close button tappable (>=44px)", info["closeW"]>=44 and info["closeH"]>=44, info)

    # switching the active row moves the indicator (no clip: it's a colour, not a border)
    pg.click('#nav button[data-view="students"]'); pg.wait_for_timeout(600)
    moved = pg.evaluate("document.querySelector('#nav button.on')?.dataset.view")
    check("indicator moves to the new active row", moved == "students", moved)
    pg.screenshot(path=os.path.join(OUT, "p02b_students_after.png"))
    check("no JS errors", not errs, errs[:2])
    b.close()

print(f"\n=== {len(PASS)} PASS / {len(FAIL)} FAIL ===")
if FAIL: print("FAILED:", FAIL); sys.exit(1)
