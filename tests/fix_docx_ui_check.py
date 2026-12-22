"""fix-doc-extract-questions (2026-12-22) — live UI check against :8090.

Subject 320 (McCartney) carries a doc_extract cache whose `instruction`
field holds the printed questions. After the fix:
  * the subject detail modal shows the docx block with a collapsed
    extracted-text preview (#asgd-docx-toggle) — the source photos are
    back on the first screen;
  * clicking the toggle expands the preview again;
  * on mobile 390 the photo thumbnails are visible without scrolling.

Read-only (no seed, no teardown needed).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _testpw as TESTPW
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8090"
ASG_ID = 320
FAIL = []


def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
    if not cond:
        FAIL.append(name)


with sync_playwright() as pw:
    browser = pw.chromium.launch()
    for viewport, label in [({"width": 1440, "height": 900}, "desktop"),
                            ({"width": 390, "height": 844}, "mobile")]:
        ctx = browser.new_context(viewport=viewport, is_mobile=(label == "mobile"),
                                  has_touch=(label == "mobile"))
        pg = ctx.new_page()
        pg.add_init_script("localStorage.setItem('babelgrade-lang','fr')")
        pg.goto(BASE, wait_until="networkidle")
        pg.wait_for_selector("#auth-username", state="visible")
        pg.fill("#auth-username", "tibo")
        pg.fill("#auth-password", TESTPW.pw())
        pg.click("#auth-login-btn")
        pg.wait_for_selector("#user-chip-wrap:not(.hide)", timeout=20000)
        pg.wait_for_timeout(500)

        pg.evaluate(f"openAssignmentDetail({ASG_ID})")
        pg.wait_for_selector("#assignment-detail-overlay:not(.hide)", timeout=50000)
        # let the docx status poll paint
        pg.wait_for_selector("#asgd-docx-state:not(:empty)", timeout=30000)
        pg.wait_for_timeout(400)

        state = pg.evaluate("""() => {
            const body = document.querySelector('#asgd-body');
            const txt = document.querySelector('#asgd-docx-text');
            const tog = document.querySelector('#asgd-docx-toggle');
            const photos = [...body.querySelectorAll('img')]
                .filter(i => i.naturalWidth > 0);
            const first = photos[0];
            return {
                textCollapsed: !!(txt && txt.classList.contains('hide')),
                textLen: txt ? txt.textContent.length : -1,
                toggleLabel: tog ? tog.textContent.trim() : null,
                stateText: document.querySelector('#asgd-docx-state').textContent.trim(),
                nPhotos: photos.length,
                firstPhotoY: first ? first.getBoundingClientRect().top : null,
                docxTop: document.querySelector('#asgd-docx')
                    ? document.querySelector('#asgd-docx').getBoundingClientRect().top : null,
                filesTop: (() => {
                    const rows = [...body.querySelectorAll('.m-row')];
                    const f = rows.find(r => /Files/.test(r.firstChild ? r.firstChild.textContent : ''));
                    return f ? f.getBoundingClientRect().top : null;
                })(),
                innerH: window.innerHeight,
            };
        }""")

        check(f"{label}: toggle rendered", bool(state["toggleLabel"]), str(state["toggleLabel"]))
        check(f"{label}: preview collapsed by default", state["textCollapsed"],
              f"len={state['textLen']}")
        check(f"{label}: preview still carries the extracted text",
              state["textLen"] > 200, str(state["textLen"]))
        check(f"{label}: source photo loaded", state["nPhotos"] >= 1, str(state["nPhotos"]))
        if state["firstPhotoY"] is not None:
            check(f"{label}: photo inside the first screen",
                  0 <= state["firstPhotoY"] <= state["innerH"],
                  f"top={state['firstPhotoY']} innerH={state['innerH']}")
        # expand -> the preview must show again
        pg.click("#asgd-docx-toggle")
        pg.wait_for_timeout(200)
        st2 = pg.evaluate("""() => ({
            open: !document.querySelector('#asgd-docx-text').classList.contains('hide'),
            label: document.querySelector('#asgd-docx-toggle').textContent.trim(),
        })""")
        check(f"{label}: toggle expands the preview", st2["open"], str(st2))
        # collapse back
        pg.click("#asgd-docx-toggle")
        pg.wait_for_timeout(200)
        st3 = pg.evaluate("document.querySelector('#asgd-docx-text').classList.contains('hide')")
        check(f"{label}: toggle collapses again", st3)
        pg.screenshot(path=f"tests/fix_docx_{label}.png", full_page=False)
        ctx.close()
    browser.close()

print(f"\n{'ALL OK' if not FAIL else 'FAILURES: ' + str(FAIL)}")
sys.exit(1 if FAIL else 0)
