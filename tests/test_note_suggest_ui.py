"""Live UI check — official /20 note indication panel (note-suggest, 2026-12-21).

Boots the app on :8090 and drives the `n20PaintSug()` JS helper (the panel
rendered inside the "Note sur 20" fold of every attestation report) with a
SYNTHETIC .note20-card DOM + `window.__NB` populated by the app's own
loadNoteBands() from the reference /api/note-bands endpoint. No live analysis
ids are used, so the suite is stable across DB resets.

Covers:
  1. indication renders from the SCORE (note field empty) — single note
     min(score,20) + band interval + table level;
  2. same score, LVA vs LVB -> different band (grid-dependent range);
  3. score > 20 -> capped at 20/20;
  4. score 0 -> panel empty;
  5. the Apply button is the only write path: it fills .n20-in and re-paints.

Run: /home/tibo/.cache/pwvenv/bin/python tests/test_note_suggest_ui.py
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


JS_PAINT = """(args) => {
  const [score, modalite, classe, track] = args;
  const wrap = document.createElement('div');
  wrap.innerHTML = [
    '<div class="att-card"><div class="card note20-card">',
    '<select class="n20-classe">',
    '<option value="premiere">Première</option>',
    '<option value="terminale">Terminale</option>',
    '</select>',
    '<select class="n20-track">',
    '<option value="LVA">LVA</option>',
    '<option value="LVB">LVB</option>',
    '</select>',
    '<input class="n20-in" type="number" value="">',
    '<div class="n20-sug"></div>',
    '</div></div>'
  ].join('');
  document.body.appendChild(wrap);
  const card = wrap.querySelector('.note20-card');
  card.querySelector('.n20-classe').value = classe;
  card.querySelector('.n20-track').value = track;
  n20PaintSug(card, score, modalite);
  return wrap;
}"""

JS_READ = """() => {
  const w = document.querySelector('.att-card');
  const sug = w.querySelector('.n20-sug');
  return {
    html: sug.innerHTML,
    note: (sug.querySelector('.n20-sug-note')||{}).textContent||'',
    range: (sug.querySelector('.n20-sug-range')||{}).textContent||'',
    apply: !!sug.querySelector('.n20-sug-apply'),
    inp: w.querySelector('.n20-in').value,
  };
}"""


def main():
    with sync_playwright() as pw:
        b = pw.chromium.launch(headless=True)
        ctx = b.new_context(viewport={"width": 1280, "height": 900}, locale="fr-FR")
        pg = ctx.new_page()
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.add_init_script("localStorage.setItem('babelgrade-lang','fr')")
        pg.goto(BASE, wait_until="networkidle")
        pg.fill("#auth-username", T.USERNAME); pg.fill("#auth-password", T.pw())
        pg.click("#auth-login-btn")
        pg.wait_for_selector("#user-chip-wrap:not(.hide)", timeout=20000)
        check("boot: logged in", True)

        # populate window.__NB via the app's own loader (auth'd api() helper).
        # 3 classes (seconde/premiere/terminale — seconde shares premiere's
        # bands, distinct A2/B1 visé) × 2 tracks × 2 modalities = 12 combos.
        pg.evaluate("async () => { await loadNoteBands('expression'); await loadNoteBands('comprehension'); }")
        keys = pg.evaluate("Object.keys(window.__NB||{})")
        check("NB loaded: 12 combos", len(keys) == 12, str(keys))

        def paint(score, mod, cl, tr):
            pg.evaluate(JS_PAINT, [score, mod, cl, tr])
            r = pg.evaluate(JS_READ)
            pg.evaluate("document.querySelector('.att-card').remove()")
            return r

        # 1. indication from the SCORE with the note field EMPTY (expression prem LVA)
        r = paint(16, "expression", "premiere", "LVA")
        check("expr 16 LVA: note 16/20", r["note"].strip() == "16/20", r)
        check("expr 16 LVA: band 15–17 A2", "15" in r["range"] and "17" in r["range"] and "A2" in r["range"], r)
        check("expr 16 LVA: apply button present", r["apply"])
        check("expr 16 LVA: input NOT auto-filled", r["inp"] == "", r)

        # 2. same score, LVA vs LVB -> different band (expression 13: 12-14 vs 12-15)
        r_lva = paint(13, "expression", "premiere", "LVA")
        r_lvb = paint(13, "expression", "premiere", "LVB")
        check("expr 13 LVA band 12–14", "12" in r_lva["range"] and "14" in r_lva["range"], r_lva)
        check("expr 13 LVB band 12–15", "12" in r_lvb["range"] and "15" in r_lvb["range"], r_lvb)
        check("expr 13: LVA != LVB ranges", r_lva["range"] != r_lvb["range"])

        # comprehension premiere: same score, grid difference (comp 21: LVA 21+ B2 vs LVB 15+ B1)
        r_lva = paint(21, "comprehension", "premiere", "LVA")
        r_lvb = paint(21, "comprehension", "premiere", "LVB")
        check("comp 21 LVA band B2 capped 20", "B2" in r_lva["range"] and r_lva["note"].strip() == "20/20", r_lva)
        check("comp 21 LVB band B1 capped 20", "B1" in r_lvb["range"] and r_lvb["note"].strip() == "20/20", r_lvb)

        # 3. score > 20 -> capped 20/20 (open-ended band)
        r = paint(45, "expression", "terminale", "LVA")
        check("expr term 45: note 20/20", r["note"].strip() == "20/20", r)
        check("expr term 45: band 20/20 B2", "20/20" in r["range"] and "B2" in r["range"], r)

        # 4. score 0 -> panel empty
        r = paint(0, "expression", "premiere", "LVA")
        check("score 0: panel empty", r["html"].strip() == "", r["html"][:60])

        # 5. Apply = the only write path: it fills .n20-in (the panel itself
        #   never writes the field). Track-switch re-paints are already
        #   covered by every paint() call above (each is a fresh re-paint).
        pg.evaluate(JS_PAINT, [13, "expression", "premiere", "LVA"])
        pg.evaluate("document.querySelector('.n20-sug-apply').click()")
        pg.wait_for_timeout(300)
        inp = pg.evaluate("document.querySelector('.n20-in').value")
        check("apply fills input with 13", inp == "13", inp)
        pg.evaluate("document.querySelector('.att-card').remove()")

        check("no page errors", not errs, "; ".join(errs[:3]))
        b.close()

    print(f"\n{TOTAL - len(FAILS)}/{TOTAL} checks passed")
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
