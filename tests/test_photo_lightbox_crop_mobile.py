#!/usr/bin/env python3
"""Photo lightbox CROP — mobile touch regression (390×844, is_mobile, has_touch).

2026-12-08 (tibo, live on an iPhone): the crop frame in the photo lightbox
(✂) did not move or resize on touch at all. Root cause: the crop wiring was
mouse-only — mousedown on the frame/handles + document mousemove/mouseup.
On a phone no mousedown ever fires, and the 14×14px handles were far below
the ~44px a finger needs. Desktop (mouse) was always fine.

Fix under test (static/app.js + static/style.css):
 - pointerdown / pointermove / pointerup (Pointer Events unify mouse + touch),
   with setPointerCapture so off-box moves still land on the grab element;
 - pointercancel ends a drag cleanly;
 - touch-action:none on frame + handles so the page scroll never steals the
   gesture;
 - @media (pointer:coarse): each 14px handle gets a 44×44px transparent hit
   zone via ::after (visual unchanged).

Covers (390×844 touch context, real pixel fixture):
 1. context really is touch (pointer:coarse) and the CSS fix is in effect
    (touch-action:none on frame + handles, hit zone present on coarse).
 2. the 44px hit target of the 'e' handle is hit-testable around the 14px box
    (elementFromPoint +15px → handle; −15px → frame, not handle).
 3. a TOUCH drag (CDP touchStart/Move/End on the frame centre) moves the
    selection: LBC shifts by ~+0.05 and clamps at the image bounds.
 4. a TOUCH drag on the 'e' handle widens the frame (x1 grows ~+0.07).
 5. a TOUCH drag on the 's' handle extends it downward (y1 grows ~+0.04).
 6. no pointer handlers left dangling after each gesture (LBdrag/LBresize).

No LLM / no analysis endpoints — pure UI, safe to run any time.
Run:  /home/tibo/.cache/pwvenv/bin/python tests/test_photo_lightbox_crop_mobile.py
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


def make_fixtures(tmp):
    """page.jpg: 800x1000 white, black text block x[160,640] y[300,700]
    (same fixture as the desktop crop suite)."""
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (800, 1000), "white")
    d = ImageDraw.Draw(im)
    for y in range(300, 701, 40):
        d.rectangle([160, y, 640, y + 10], fill="black")
    im.save(str(tmp / "page.jpg"), quality=90)


with sync_playwright() as pw:
    browser = pw.chromium.launch(headless=True, args=["--no-sandbox"])
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, locale="fr-FR",
                              device_scale_factor=2, is_mobile=True, has_touch=True)
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)[:200]))
    cdp = ctx.new_cdp_session(pg)

    def touch_drag(x0, y0, x1, y1, steps=5):
        """One touch gesture from (x0,y0) to (x1,y1) in `steps` moves."""
        cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x0, "y": y0}]})
        for i in range(1, steps + 1):
            x = x0 + (x1 - x0) * i / steps
            y = y0 + (y1 - y0) * i / steps
            cdp.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": x, "y": y}]})
            pg.wait_for_timeout(30)
        cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
        pg.wait_for_timeout(150)

    import tempfile
    tmpdir = __import__("pathlib").Path(tempfile.mkdtemp(prefix="bg_crop_m_"))
    make_fixtures(tmpdir)
    PAGE = str(tmpdir / "page.jpg")

    pg.add_init_script("localStorage.setItem('babelgrade-lang','fr')")
    pg.goto(BASE, wait_until="networkidle")
    pg.wait_for_selector("#auth-username", state="visible")
    pg.fill("#auth-username", "tibo"); pg.fill("#auth-password", TESTPW.pw())
    pg.click("#auth-login-btn")
    pg.wait_for_selector("#user-chip-wrap:not(.hide)", timeout=20000)
    pg.wait_for_timeout(500)
    check("boot no pageerror", not errs, errs[:3])

    pg.evaluate("navGo('evaluator')")
    pg.wait_for_timeout(300)
    pg.set_input_files("#img-file", [PAGE])
    pg.wait_for_timeout(300)
    check("photo loaded into store", pg.evaluate("currenasgnFiles.length") == 1)

    pg.evaluate("document.querySelector('#mfield-copy .mthumb img').click()")
    pg.wait_for_timeout(200)
    check("lightbox opens", pg.evaluate("$('#lightbox').classList.contains('show')"))

    pg.evaluate("lbCropStart()")
    pg.wait_for_timeout(100)
    check("crop mode on", pg.evaluate("LBC.on"))

    # --- 1. touch context + CSS fix in effect ------------------------------
    css = pg.evaluate("""() => {
      const frame = $('#lb-crop-frame'), h = document.querySelector('#lb-croplay .lb-ch');
      return {
        coarse: matchMedia('(pointer:coarse)').matches,
        frameTA: getComputedStyle(frame).touchAction,
        handleTA: getComputedStyle(h).touchAction,
        zoneW: getComputedStyle(h, '::after').width,
      };
    }""")
    check("context is coarse pointer (mobile)", css["coarse"], css)
    check("frame touch-action:none", css["frameTA"] == "none", css)
    check("handle touch-action:none", css["handleTA"] == "none", css)
    check("coarse hit zone 44px on handle ::after", css["zoneW"] == "44px", css)

    # --- 2. 44px hit target of the 'e' handle ------------------------------
    hit = pg.evaluate("""() => {
      const h = document.querySelector('#lb-croplay .lb-ch[data-ch=e]');
      const c = h.getBoundingClientRect();
      const cx = Math.round((c.left + c.right) / 2), cy = Math.round((c.top + c.bottom) / 2);
      const at = (dx) => { const el = document.elementFromPoint(cx + dx, cy);
                           return el ? (el.id || el.className || el.tagName) : null; };
      return {cx, cy, plus15: at(15), minus15: at(-15), plus30: at(30), centre: at(0)};
    }""")
    check("handle ±15px hit-tests to the handle (44px zone, symmetric)",
          "lb-ch" in (hit["plus15"] or "") and "lb-ch" in (hit["minus15"] or ""), hit)
    check("handle +30px is OUTSIDE the 44px zone (bounded, not infinite)",
          "lb-ch" not in (hit["plus30"] or ""), hit)
    check("handle centre hit-tests to the handle", "lb-ch" in (hit["centre"] or ""), hit)

    # --- auto-detect lands the frame on the ink ----------------------------
    pg.evaluate("lbCropAuto()")
    pg.wait_for_timeout(300)
    b = pg.evaluate("({x0:LBC.x0,y0:LBC.y0,x1:LBC.x1,y1:LBC.y1})")
    check("auto x0 in [0.10,0.30]", 0.10 <= b["x0"] <= 0.30, b)
    check("auto y1 in [0.60,0.80]", 0.60 <= b["y1"] <= 0.80, b)

    # --- 3. TOUCH DRAG moves the frame -------------------------------------
    fr = pg.evaluate("""() => {
      const r = $('#lb-img').getBoundingClientRect();
      const f = $('#lb-crop-frame').getBoundingClientRect();
      return {ix: r.left, iy: r.top, iw: r.width, ih: r.height,
              cx: (f.left + f.right) / 2, cy: (f.top + f.bottom) / 2};
    }""")
    check("frame is on screen (390px)", 0 < fr["cx"] < 390 and 0 < fr["cy"] < 844, fr)
    before = pg.evaluate("({x0:LBC.x0,y0:LBC.y0,x1:LBC.x1,y1:LBC.y1})")
    iw = fr["iw"]  # rendered image width in px — the drag delta is in px, so
    # the expected fraction is dx/iw (robust to any layout width)
    dx = 40
    touch_drag(fr["cx"], fr["cy"], fr["cx"] + dx, fr["cy"])
    after = pg.evaluate("({x0:LBC.x0,y0:LBC.y0,x1:LBC.x1,y1:LBC.y1})")
    expected = dx / iw
    check(f"touch drag moved frame right (Δ≈{expected:.3f} = {dx}px/{iw:.0f}px)",
          abs((after["x0"] - before["x0"]) - expected) < 0.02,
          f"{before} -> {after} (expected Δ≈{expected:.3f})")
    check("touch drag kept width stable", abs((after["x1"] - after["x0"]) - (before["x1"] - before["x0"])) < 0.02,
          f"{before} -> {after}")
    check("touch drag kept y0 stable", abs(after["y0"] - before["y0"]) < 0.02,
          f"{before} -> {after}")
    check("no drag handler left dangling", pg.evaluate("!LBdrag && !LBresize"))

    # clamp at the left border: drag far left → x0 sticks at 0
    fr2 = pg.evaluate("""() => {
      const f = $('#lb-crop-frame').getBoundingClientRect();
      return {cx: (f.left + f.right) / 2, cy: (f.top + f.bottom) / 2};
    }""")
    touch_drag(fr2["cx"], fr2["cy"], fr2["cx"] - 300, fr2["cy"], steps=8)
    cl = pg.evaluate("({x0:LBC.x0,x1:LBC.x1})")
    check("drag clamps at x0=0", abs(cl["x0"]) < 1e-6, cl)
    check("clamp kept the frame on screen (x1>0.5)", cl["x1"] > 0.5, cl)

    # --- 4. TOUCH RESIZE via the 'e' handle (widens right) ------------------
    hE = pg.evaluate("""() => {
      const h = document.querySelector('#lb-croplay .lb-ch[data-ch=e]');
      const c = h.getBoundingClientRect();
      return {x: (c.left + c.right) / 2, y: (c.top + c.bottom) / 2};
    }""")
    before = pg.evaluate("({x0:LBC.x0,x1:LBC.x1,y0:LBC.y0,y1:LBC.y1})")
    touch_drag(hE["x"], hE["y"], hE["x"] + 26, hE["y"])
    after = pg.evaluate("({x0:LBC.x0,x1:LBC.x1,y0:LBC.y0,y1:LBC.y1})")
    check("touch resize 'e' widened the frame (x1 grows ~+0.07)",
          0.05 <= after["x1"] - before["x1"] <= 0.10, f"{before} -> {after}")
    check("resize kept x0 fixed", abs(after["x0"] - before["x0"]) < 0.02, f"{before} -> {after}")
    check("resize kept y fixed", abs(after["y1"] - before["y1"]) < 0.02, f"{before} -> {after}")
    check("no resize handler left dangling", pg.evaluate("!LBdrag && !LBresize"))

    # --- 5. TOUCH RESIZE via the 's' handle (extends downward) --------------
    hS = pg.evaluate("""() => {
      const h = document.querySelector('#lb-croplay .lb-ch[data-ch=s]');
      const c = h.getBoundingClientRect();
      return {x: (c.left + c.right) / 2, y: (c.top + c.bottom) / 2};
    }""")
    before = pg.evaluate("({x0:LBC.x0,x1:LBC.x1,y0:LBC.y0,y1:LBC.y1})")
    touch_drag(hS["x"], hS["y"], hS["x"], hS["y"] + 18)
    after = pg.evaluate("({x0:LBC.x0,x1:LBC.x1,y0:LBC.y0,y1:LBC.y1})")
    check("touch resize 's' extended the frame down (y1 grows ~+0.04)",
          0.025 <= after["y1"] - before["y1"] <= 0.08, f"{before} -> {after}")
    check("resize 's' kept x fixed", abs(after["x1"] - before["x1"]) < 0.02, f"{before} -> {after}")
    check("no resize handler left dangling (2)", pg.evaluate("!LBdrag && !LBresize"))

    # --- the frame still re-paints from LBC after touch gestures -----------
    fr3 = pg.evaluate("""() => {
      const r = $('#lb-img').getBoundingClientRect();
      const f = $('#lb-crop-frame').getBoundingClientRect();
      return {fx: (f.left - r.left) / r.width, fw: f.width / r.width};
    }""")
    now = pg.evaluate("({x0:LBC.x0,w:LBC.x1-LBC.x0})")
    check("frame rect matches LBC after touch gestures",
          abs(fr3["fx"] - now["x0"]) < 0.02 and abs(fr3["fw"] - now["w"]) < 0.02,
          f"rect={fr3} lbc={now}")

    check("no pageerror at end", not errs, errs[:3])
    ctx.close(); browser.close()

print("=" * 40)
print(f"=== {len(PASS)} PASS / {len(FAIL)} FAIL ===")
if FAIL:
    print("FAILED:", FAIL)
    sys.exit(1)
print("ALL PASS — test_photo_lightbox_crop_mobile (crop by touch)")
