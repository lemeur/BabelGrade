"""Live UI check for the copy-header rendering (2026-12-13).

Boots the app on :8090 and, WITHOUT touching any student data, drives the
new JS helpers (ctHeaderHtml / ctTextHtml / copyTextCardHtml) in the page
with a synthetic copy_text payload that carries a header. Verifies:
  1. the header block renders with labelled student / class / exercise rows
     and the "check it" hint;
  2. the transcription lines listed in header_lines are tinted with a
     .ct-hdr class + a small "header" tag, other lines are plain;
  3. a header-less payload renders the legacy plain box (no crash).

Run: /home/tibo/.cache/pwvenv/bin/python tests/test_copy_header_ui.py
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
import _testpw as T
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8090"
FAILS, TOTAL = [], 0


def check(name, ok, extra=""):
    global TOTAL
    TOTAL += 1
    print(("PASS " if ok else "FAIL ") + name + (f"  [{extra}]" if extra and not ok else ""))
    if not ok:
        FAILS.append(name)


def main():
    with sync_playwright() as pw:
        b = pw.chromium.launch(headless=True)
        ctx = b.new_context(viewport={"width": 1280, "height": 900}, locale="en-US")
        pg = ctx.new_page()
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.add_init_script("localStorage.setItem('babelgrade-lang','en')")
        pg.goto(BASE, wait_until="networkidle")
        pg.fill("#auth-username", T.USERNAME); pg.fill("#auth-password", T.pw())
        pg.click("#auth-login-btn"); pg.wait_for_timeout(1200)
        check("boot: logged in",
              pg.evaluate("document.getElementById('auth-gate').classList.contains('hide')"))

        ct = pg.evaluate("""() => {
          const ct = {mode:'ocr',
            text:'Sherine Ghazal\\nSeconde 8\\n20\\nIn my opinion the character is brave',
            header:{student_name:'Sherine Ghazal', class_name:'Seconde 8',
                    exercise_type:'comprehension_ecrite', date:null, title:null,
                    teacher_name:null, header_lines:[0,1,2]},
            header_lines:[0,1,2]};
          return copyTextCardHtml(ct, '99999');
        }""")
        check("1. card HTML is non-empty", isinstance(ct, str) and len(ct) > 50, repr(ct)[:80])
        check("1. header block present", 'copytext-header' in ct, "")
        check("1. student row rendered", 'Sherine Ghazal' in ct, "")
        check("1. class row rendered", 'Seconde 8' in ct, "")
        check("1. exercise row rendered (normalised label)", 'written comprehension' in ct, "")
        check("1. check-it hint present", 'rep.headerHint' not in ct and ('check it' in ct or 'verify' in ct.lower()), "")

        # mount it in a node and check the tinted header lines
        n = pg.evaluate("""(html) => {
          const d = document.createElement('div'); d.innerHTML = html;
          document.body.appendChild(d);
          const hdr = d.querySelectorAll('.copytext-header .hdr-row').length;
          const ctHdr = d.querySelectorAll('.ct-hdr').length;
          const tags = d.querySelectorAll('.ct-hdr .hdr-tag').length;
          const total = d.querySelectorAll('.ct-line').length;
          return {hdr, ctHdr, tags, total};
        }""", ct)
        check("1. header block has 3 labelled rows (student/class/exercise)",
              n["hdr"] == 3, str(n))
        check("2. exactly 3 transcription lines are tinted as header",
              n["ctHdr"] == 3, str(n))
        check("2. each header line carries the 'header' tag", n["tags"] == 3, str(n))
        check("2. the 4th line (answer) is NOT tinted", n["total"] == 4 and n["ctHdr"] == 3, str(n))

        # 3) legacy: server now always sends header:null + header_lines:[] —
        # verify that renders the plain text (no header block), no crash
        ct2 = pg.evaluate("""() => copyTextCardHtml({mode:'ocr',
            text:'just some text\\nmore', header:null, header_lines:[]}, '99998')""")
        check("3. legacy payload renders (no header block, plain text kept)",
              'copytext-header' not in ct2 and 'just some text' in ct2,
              repr(ct2)[:80])

        check("no JS page errors", not errs, str(errs[:3]))
        b.close(); pw.stop()

    print("\n%d/%d checks passed" % (TOTAL - len(FAILS), TOTAL))
    print("FAILED:", FAILS if FAILS else "none")
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
