#!/usr/bin/env python3
"""Photo lightbox CROP around the useful text (2026-11-30, tibo).

In every photo-upload lightbox, in addition to rotating, the teacher can now
CROP the photo down to the text region, so the backend OCRs a lighter file and
Annoter / reports display more cleanly.

The ✂ button in the lightbox opens a draggable/resizable frame over the photo.
"Auto" jumps it onto the ink bounding box (the useful text); ✓ re-encodes the
File to that region. The crop composes with rotation: a cropped file becomes
the new `_raw` base (like a rotation bakes pixels).

This test drives the REAL path: a PIL fixture page (800x1000, white, with a
known black text block) is uploaded through the real photo input (#img-file),
the lightbox opens on it, Auto-detect lands the frame on the ink, and Apply
shrinks the stored File. Runs against the live server.
Login tibo / test-pw-9876.
"""
import os
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = os.environ.get("BABELGRADE_URL", "http://127.0.0.1:8090")
res = []


def chk(name, cond, extra=""):
    res.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + ((" | " + str(extra)) if (extra and not cond) else ""))


def make_fixtures(tmp: Path):
    """page.jpg: 800x1000 white, black text block x[160,640] y[300,700]."""
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (800, 1000), "white")
    d = ImageDraw.Draw(im)
    for y in range(300, 701, 40):
        d.rectangle([160, y, 640, y + 10], fill="black")
    im.save(tmp / "page.jpg", quality=90)


with sync_playwright() as pw:
    tmpdir = Path(tempfile.mkdtemp(prefix="bg_crop_"))
    make_fixtures(tmpdir)
    PAGE = str(tmpdir / "page.jpg")

    pg = pw.chromium.launch(headless=True)
    ctx = pg.new_context(viewport={"width": 1280, "height": 900})
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(BASE + "/", wait_until="networkidle")
    page.fill("#auth-username", "tibo")
    page.fill("#auth-password", "test-pw-9876")
    page.click("#auth-login-btn")
    page.wait_for_load_state("networkidle")
    page.evaluate("localStorage.setItem('babelgrade-lang','fr')")
    page.goto(BASE + "/", wait_until="networkidle")
    chk("boot no pageerror", not errors, "; ".join(errors[:3]))

    # open the evaluator (card-3 copy photo field lives there)
    page.evaluate("navGo('evaluator')")
    page.wait_for_timeout(300)

    # upload the fixture through the REAL photo input (mAddPhotos path)
    page.set_input_files("#img-file", [PAGE])
    page.wait_for_timeout(250)
    n = page.evaluate("currenasgnFiles.length")
    chk("photo loaded into store", n == 1, f"n={n}")

    # open the lightbox on the thumbnail
    page.evaluate("document.querySelector('#mfield-copy .mthumb img').click()")
    page.wait_for_timeout(150)
    chk("lightbox opens", page.evaluate("$('#lightbox').classList.contains('show')"))

    # --- crop mode wiring ---------------------------------------------------
    chk("crop button present", page.evaluate("!!$('#lb-cropbtn')"))
    page.evaluate("lbCropStart()")
    page.wait_for_timeout(80)
    chk("crop mode on", page.evaluate("LBC.on"))
    chk("crop layer visible", page.evaluate("$('#lb-croplay').classList.contains('show')"))
    chk("auto/apply/cancel visible",
        page.evaluate("!$('#lb-crop-auto').classList.contains('hide')"
                      "&&!$('#lb-crop-apply').classList.contains('hide')"
                      "&&!$('#lb-crop-cancel').classList.contains('hide')"))

    # --- Auto-detect: ink block x[160,640] y[300,700] on 800x1000 ----------
    # fractions (with 2% pad ≈20px): x0≈.175 x1≈.826 y0≈.28 y1≈.731
    page.evaluate("lbCropAuto()")
    page.wait_for_timeout(300)
    b = page.evaluate("({x0:LBC.x0,y0:LBC.y0,x1:LBC.x1,y1:LBC.y1})")
    chk("auto x0 in [0.10,0.30]", 0.10 <= b["x0"] <= 0.30, str(b))
    chk("auto x1 in [0.70,0.90]", 0.70 <= b["x1"] <= 0.90, str(b))
    chk("auto y0 in [0.20,0.40]", 0.20 <= b["y0"] <= 0.40, str(b))
    chk("auto y1 in [0.60,0.80]", 0.60 <= b["y1"] <= 0.80, str(b))

    # --- frame is rendered at the selected rect ----------------------------
    fr = page.evaluate("""() => {
      const r = $('#lb-img').getBoundingClientRect();
      const f = $('#lb-crop-frame').getBoundingClientRect();
      return {fx:(f.left-r.left)/r.width, fw:(f.width)/r.width};
    }""")
    chk("frame left ≈ auto x0", abs(fr["fx"] - b["x0"]) < 0.02, str(fr))
    chk("frame width ≈ auto (x1-x0)", abs(fr["fw"] - (b["x1"] - b["x0"])) < 0.02, str(fr))

    # --- Apply: the stored file is re-encoded to the crop ------------------
    page.evaluate("lbCropApply()")
    page.wait_for_timeout(700)
    dims = page.evaluate("""async () => {
      const f = currenasgnFiles[0];
      const url = URL.createObjectURL(f);
      const img = new Image();
      await new Promise((res,rej)=>{img.onload=()=>res();img.onerror=rej;img.src=url;});
      URL.revokeObjectURL(url);
      return {w:img.width, h:img.height, crop:!!f._crop, rot:f._rot||0};
    }""")
    chk("apply shrinks width (<700)", dims["w"] < 700, str(dims))
    chk("apply shrinks height (<600)", dims["h"] < 600, str(dims))
    chk("apply sets _crop flag", dims["crop"] is True, str(dims))
    chk("apply resets _rot to 0", dims["rot"] == 0, str(dims))

    # crop badge appears on the thumbnail after the store re-renders
    chk("crop badge on thumb",
        page.evaluate("!!document.querySelector('#mfield-copy .mthumb .crop-badge')"))

    # crop mode closed after apply
    chk("crop mode off after apply", page.evaluate("!LBC.on"))

    # REGRESSION (bug tibo 2026-11-30): after ✓ the lightbox must re-load the
    # CROPPED file into #lb-img — NOT keep showing the stale full-size blob.
    lbimg = page.evaluate("""async () => {
      const img = $('#lb-img');
      return {w: img.naturalWidth, h: img.naturalHeight};
    }""")
    chk("lightbox img shows CROPPED file (w<700)", lbimg["w"] < 700, str(lbimg))
    chk("lightbox img shows CROPPED file (h<600)", lbimg["h"] < 600, str(lbimg))
    chk("lightbox img matches stored file dims",
        lbimg["w"] == dims["w"] and lbimg["h"] == dims["h"], f"{lbimg} vs {dims}")

    # Escape in view mode closes the lightbox (regression)
    page.keyboard.press("Escape")
    page.wait_for_timeout(100)
    chk("escape closes lightbox (view mode)",
        not page.evaluate("$('#lightbox').classList.contains('show')"))

    chk("no pageerror at end", not errors, "; ".join(errors[:3]))
    pg.close()

print("\n%d/%d checks passed" % (sum(1 for _, c in res if c), len(res)))
fails = [n for n, c in res if not c]
if fails:
    print("FAILURES:", ", ".join(fails))
    raise SystemExit(1)
