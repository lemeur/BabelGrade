#!/usr/bin/env python3
"""Mobile nav (2026-11-29): the 93px fixed bottom band is REPLACED by a
floating ☰ menu button + a bottom sheet.

Regression checks (390px mobile):
 1. the ☰ FAB is present, fixed bottom-right, tappable; NOT a full-width band
 2. the sheet is CLOSED by default (nav translated off-screen, no `.open`)
 3. the FAB opens the sheet: `.open` + dimmer backdrop + 5 views + Docs
 4. the sheet items stack VERTICALLY, one full-width row each (tibo 2026-11-29)
 5. picking a destination navigates AND closes the sheet
 6. Esc / backdrop-tap / ✕ close the sheet
 7. content is not covered: main's bottom padding clears the FAB
 8. toasts are no longer hidden behind a bottom band (sit in the clear zone)
 9. no JS errors

The old test (fixed band, 6 tabs, full width) is obsolete by design.

Run (live server on :8090 required):
  /tmp/bg_venv/bin/python tests/test_p0_bottom_nav.py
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
    (PASS if cond else FAIL).append(name); print(("PASS " if cond else "FAIL ")+name+((" | "+str(extra)) if extra else ""))

def login(pg):
    pg.add_init_script("localStorage.setItem('babelgrade-lang','fr')")
    pg.goto(BASE, wait_until="networkidle")
    pg.wait_for_selector("#auth-username", state="visible")
    pg.fill("#auth-username","tibo"); pg.fill("#auth-password",TESTPW.pw())
    pg.click("#auth-login-btn")
    pg.wait_for_selector("#user-chip-wrap:not(.hide)", timeout=20000)
    pg.wait_for_timeout(1000)

def fabbox(pg):
    return pg.evaluate("""()=>{const f=document.getElementById('nav-fab');const r=f.getBoundingClientRect();
      return{pos:getComputedStyle(f).display,position:getComputedStyle(f).position,r:Math.round(r.right),b:Math.round(r.bottom),w:Math.round(r.width)};}""")

with sync_playwright() as pw:
    b = pw.chromium.launch(args=["--no-sandbox"])
    ctx = b.new_context(viewport={"width":390,"height":844}, device_scale_factor=2,
                        user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15")
    pg = ctx.new_page()
    errs=[]
    pg.on("pageerror", lambda e: errs.append(str(e)))
    login(pg)
    H = 844
    # boot default is home where the nav is hidden → open assignments first.
    pg.evaluate("navGo('assignments')"); pg.wait_for_timeout(800)

    # 1) FAB present + fixed bottom-right; NOT a full-width band.
    fb = fabbox(pg)
    check("FAB visible + fixed bottom-right", fb["pos"]!="none" and fb["position"]=="fixed"
          and fb["w"]<=72 and fb["r"]<=390 and fb["b"]<H, fb)
    # the band itself is off-screen (closed sheet): its box bottom is far below 0
    navoff = pg.evaluate("""()=>{const n=document.getElementById('nav');const r=n.getBoundingClientRect();
      return{open:n.classList.contains('open'),top:Math.round(r.top),bottom:Math.round(r.bottom)};}""")
    check("sheet closed by default (off-screen, no .open)", not navoff["open"] and navoff["top"]>=H-2, navoff)

    # 2) open the sheet via the FAB
    pg.click("#nav-fab"); pg.wait_for_timeout(400)
    op = pg.evaluate("""()=>{const n=document.getElementById('nav');const bd=document.getElementById('nav-sheet-bd');
      const f=document.getElementById('nav-fab');const r=n.getBoundingClientRect();
      return{open:n.classList.contains('open'),bd:bd?getComputedStyle(bd).display:'x',
        exp:f.getAttribute('aria-expanded'),top:Math.round(r.top),bottom:Math.round(r.bottom)};}""")
    check("FAB opens sheet (.open + backdrop + aria-expanded)", op["open"] and op["exp"]=="true" and op["bd"]!="none", op)
    check("sheet sits at the bottom (top < viewport bottom)", op["top"]<H and op["bottom"]>=H-2, op)

    # 3) all 5 views + Docs present & tappable in the sheet
    rows = pg.evaluate("""()=>[...document.querySelectorAll('#nav button[data-view]')]
      .map(b=>{const r=b.getBoundingClientRect();return{v:b.dataset.view,w:Math.round(r.width),h:Math.round(r.height),vis:getComputedStyle(b).display!=='none'};})""")
    views = [r["v"] for r in rows]
    check("sheet lists 5 views", set(views)=={"assignments","history","rubrics","students","jobs"}, views)
    check("sheet rows tappable (>=44px, visible)", all(r["vis"] and r["h"]>=44 for r in rows), [ (r["v"],r["h"]) for r in rows])
    docs = pg.evaluate("""()=>{const a=document.querySelector('#nav a.ext-docs');
      const r=a.getBoundingClientRect();return{vis:getComputedStyle(a).display!=='none',h:Math.round(r.height)};}""")
    check("Docs link present in sheet", docs["vis"] and docs["h"]>=44, docs)
    # 3b) tibo 2026-11-29: the sheet items stack VERTICALLY (one per full-width
    # row), not in one horizontal row — the base nav flex-direction is row
    # (desktop strip) and used to let the row run off the right edge.
    col = pg.evaluate("""()=>{const n=document.getElementById('nav');
      return{dir:getComputedStyle(n).flexDirection,
        rows:[...n.querySelectorAll('button[data-view]')].map(b=>{const r=b.getBoundingClientRect();
          return{y:Math.round(r.top),w:Math.round(r.width)};})};}""")
    ys = [r["y"] for r in col["rows"]]
    check("sheet items vertical: column direction", col["dir"] == "column", col["dir"])
    check("sheet items vertical: distinct rows, full width",
          len(set(ys)) == len(ys) and all(r["w"] >= 350 for r in col["rows"]), col["rows"])
    pg.screenshot(path=os.path.join(OUT,"p02_assignments.png"))

    # 4) picking a destination navigates + closes the sheet
    pg.click('#nav button[data-view="students"]'); pg.wait_for_timeout(900)
    after = pg.evaluate("""()=>({open:document.getElementById('nav').classList.contains('open'),
      view:document.querySelector('#nav button.on')?.dataset.view})""")
    check("pick closes sheet + switches view", after["view"]=="students" and not after["open"], after)

    # 5) Esc closes; ✕ closes; backdrop tap closes
    pg.click("#nav-fab"); pg.wait_for_timeout(300)
    pg.keyboard.press("Escape"); pg.wait_for_timeout(300)
    check("Esc closes sheet", not pg.evaluate("document.getElementById('nav').classList.contains('open')"))
    pg.click("#nav-fab"); pg.wait_for_timeout(300)
    pg.click("#nav-sheet-close"); pg.wait_for_timeout(300)
    check("✕ closes sheet", not pg.evaluate("document.getElementById('nav').classList.contains('open')"))
    pg.click("#nav-fab"); pg.wait_for_timeout(300)
    pg.click("#nav-sheet-bd", position={"x":200,"y":300}); pg.wait_for_timeout(300)
    check("backdrop tap closes sheet", not pg.evaluate("document.getElementById('nav').classList.contains('open')"))

    # 6) content not covered: main bottom padding clears the FAB height+gap
    pad = pg.evaluate("()=>getComputedStyle(document.querySelector('main')).paddingBottom")
    fab_h = fb["w"]
    check("main bottom pad clears the FAB", int(pad.rstrip('px')) >= fab_h, pad)

    # 7) toasts are not hidden behind a bottom band
    to = pg.evaluate("""()=>{toast('test-toast',2000);const el=document.querySelector('.toast');
      const r=el.getBoundingClientRect();const cs=getComputedStyle(el);
      return{vis:cs.display!=='none',bottom:Math.round(r.bottom),top:Math.round(r.top)};}""")
    check("toast present in clear zone above bottom", to["vis"] and to["bottom"]>H-120 and to["top"]<H-20, to)
    pg.screenshot(path=os.path.join(OUT,"p02_students_after.png"))

    # home view: the FAB is hidden with the nav (radial owns the screen)
    pg.evaluate("navGo('home')"); pg.wait_for_timeout(600)
    check("home: FAB hidden with the nav", pg.evaluate("getComputedStyle(document.getElementById('nav-fab')).display")=="none")

    check("no JS errors", not errs, errs[:2])
    b.close()

print(f"\n=== {len(PASS)} PASS / {len(FAIL)} FAIL ===")
if FAIL: print("FAILED:", FAIL); sys.exit(1)
