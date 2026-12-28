"""Live UI check — official /20 note indication + comparison (2026-12-28 model).

Boots the app on :8090 and drives the `n20PaintSug()` / `attPaintReport()`
JS helpers with a SYNTHETIC .note20-card DOM (and a full .att-card for the
comparison) + `window.__NB` populated by the app's own loadNoteBands() from
the reference /api/note-bands endpoint (which now carries each band's
official /20 range `n20`). No live analysis ids are used, so the suite is
stable across DB resets.

Model (teacher rule 2026-12-28, B.O. tables): each /120 band carries its
official /20 range (fixed 8-column grid 0 · 1-4 · 5-7 · 8-10 · 11-13 ·
14-16 · 17-19 · 20). The suggestion panel shows that range + a single note
interpolated from the score's position within the band; the typed /20 note
is compared against the /20 ranges (NOT the /120 bounds).

Covers:
  1. indication renders from the SCORE (note field empty) — official /20
     range + interpolated note + table level;
  2. Tibo's case: 15/120 comp première LVA -> plage 17-19/20, note 17, B1;
  3. same score, LVA vs LVB -> different /20 range (grid-dependent);
  4. open-ended band (> 20 points) -> 20/20;
  5. score 0 -> panel empty;
  6. the Apply button is the only write path: it fills .n20-in and re-paints;
  7. comparison: a typed /20 note is matched against the band's /20 range
     (15/20 comp première LVA -> A2, MISMATCH vs the B1 /120 attestation —
     the old code matched it against /120 band 15-20 and said B1).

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
    '<div class="att-card" data-att-modal="' + modalite + '"><div class="card note20-card">',
    '<select class="n20-classe">',
    '<option value="seconde">Seconde</option>',
    '<option value="premiere">Première</option>',
    '<option value="terminale">Terminale</option>',
    '</select>',
    '<select class="n20-track">',
    '<option value="LVA">LVA</option>',
    '<option value="LVB">LVB</option>',
    '</select>',
    '<input class="n20-in" type="number" value="">',
    '<div class="n20-sug"></div>',
    '<div class="n20-res"></div>',
    '<div class="n20-meta"></div>',
    '<div class="n20-bands"></div>',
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

# Full report card (attestation table + /20 card) driven through the app's
# own attPaintReport() — the real comparison path (chips + .n20-res).
JS_FULL = """(args) => {
  const [scoreLevels, modalite, classe, track, typed] = args;
  const rows = scoreLevels.map((lv, i) =>
    `<tr class="att-main-row" data-crit="crit${i}"><td>C${i}</td>` +
    `<td><select class="att-lvl">${['A1','A2','B1','B2'].map(l =>
      `<option value="${l}"${lv===l?' selected':''}>${l}</option>`).join('')}</select></td>` +
    `<td><input class="att-pts-in" data-auto-pts="1" value=""></td></tr>`
  ).join('');
  const wrap = document.createElement('div');
  wrap.innerHTML = [
    '<div class="att-card" data-att-modal="' + modalite + '">',
    '<table class="att-table"><tbody>' + rows + '</tbody></table>',
    '<div class="att-score"></div><div class="att-level"></div>',
    '<details class="note20-fold"><summary>x</summary><div class="card note20-card">',
    '<select class="n20-classe">',
    '<option value="seconde">Seconde</option><option value="premiere">Première</option><option value="terminale">Terminale</option>',
    '</select>',
    '<select class="n20-track"><option value="LVA">LVA</option><option value="LVB">LVB</option></select>',
    '<input class="n20-in" type="number" value="' + typed + '">',
    '<div class="n20-sug"></div><div class="n20-res"></div><div class="n20-meta"></div><div class="n20-bands"></div>',
    '</div></details>',
    '</div>'
  ].join('');
  document.body.appendChild(wrap);
  const card = wrap.querySelector('.att-card');
  card.querySelector('.n20-classe').value = classe;
  card.querySelector('.n20-track').value = track;
  return card;
}"""

JS_FULL_READ = """() => {
  const w = document.querySelector('.att-card');
  const score = (w.querySelector('.att-score')||{}).textContent||'';
  const lvl = (w.querySelector('.att-level')||{}).textContent||'';
  const res = (w.querySelector('.n20-res')||{}).textContent||'';
  const on = [...w.querySelectorAll('.n20-chip.on')].map(c => c.title);
  return {score, lvl, res, on};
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
        check("NB bands carry n20 (official /20 range)",
              pg.evaluate("window.__NB['comprehension|premiere|LVA'].bands[6].n20") == [17, 19])

        def paint(score, mod, cl, tr):
            pg.evaluate(JS_PAINT, [score, mod, cl, tr])
            r = pg.evaluate(JS_READ)
            pg.evaluate("document.querySelector('.att-card').remove()")
            return r

        # 1. indication from the SCORE with the note field EMPTY.
        # comp 15 première LVA -> band 15-20 (B1), official /20 [17,18,19].
        r = paint(15, "comprehension", "premiere", "LVA")
        check("comp 15 LVA: plage 17–19/20", "17" in r["range"] and "19" in r["range"], r)
        check("comp 15 LVA: level B1", "B1" in r["range"], r)
        check("comp 15 LVA: apply button present", r["apply"])
        check("comp 15 LVA: input NOT auto-filled", r["inp"] == "", r)

        # 2. Tibo's exact case (2026-12-28): 15/120 comp première LVA -> 17/20
        #    (was 15/20 under min(score, 20)).
        check("comp 15 LVA (Tibo): note 17/20", r["note"].strip() == "17/20", r)
        r = paint(19, "comprehension", "premiere", "LVA")
        check("comp 19 LVA: note 19/20 (band top of 17-19)", r["note"].strip() == "19/20", r)
        r = paint(16, "comprehension", "premiere", "LVA")
        check("comp 16 LVA: note 17/20 (interpolated in 17-19)", r["note"].strip() == "17/20", r)

        # 3. same score, LVA vs LVB -> different official /20 range.
        # expression 13: LVA band 12-14 -> /20 [8,10] (note 9) vs LVB band
        # 12-15 -> /20 [14,16] (note 15).
        r_lva = paint(13, "expression", "premiere", "LVA")
        r_lvb = paint(13, "expression", "premiere", "LVB")
        check("expr 13 LVA: plage 8–10/20, note 9/20",
              "8" in r_lva["range"] and "10" in r_lva["range"] and r_lva["note"].strip() == "9/20", r_lva)
        check("expr 13 LVB: plage 14–16/20, note 15/20",
              "14" in r_lvb["range"] and "16" in r_lvb["range"] and r_lvb["note"].strip() == "15/20", r_lvb)
        check("expr 13: LVA != LVB ranges", r_lva["range"] != r_lvb["range"])

        # Tibo's confirmation 1: comp 1re LVA > 20 points (colonne «20+») -> 20/20
        r = paint(21, "comprehension", "premiere", "LVA")
        check("comp 21 LVA: note 20/20, B2", r["note"].strip() == "20/20" and "B2" in r["range"], r)
        # Tibo's confirmation 2: comp LVB visée A2/B1 > 11 points -> 20/20
        r = paint(11, "comprehension", "premiere", "LVB")
        check("comp 11 LVB: note 20/20, B1", r["note"].strip() == "20/20" and "B1" in r["range"], r)

        # 4. open-ended band far out -> 20/20
        r = paint(45, "expression", "terminale", "LVA")
        check("expr term 45: note 20/20", r["note"].strip() == "20/20", r)

        # 5. score 0 -> panel empty
        r = paint(0, "expression", "premiere", "LVA")
        check("score 0: panel empty", r["html"].strip() == "", r["html"][:60])

        # 6. Apply = the only write path: fills .n20-in with the suggested
        #    note (13 expr LVA -> 9). The panel never auto-fills.
        pg.evaluate(JS_PAINT, [13, "expression", "premiere", "LVA"])
        pg.evaluate("document.querySelector('.n20-sug-apply').click()")
        pg.wait_for_timeout(300)
        inp = pg.evaluate("document.querySelector('.n20-in').value")
        check("apply fills input with 9 (interpolated)", inp == "9", inp)
        pg.evaluate("document.querySelector('.att-card').remove()")

        # 7. Comparison through the real attPaintReport path: the TYPED /20
        #    note is matched against the band's official /20 range. comp
        #    15/120 (B1 attestation) + typed 15/20 -> /20 [14,16] -> A2 ->
        #    MISMATCH (the old code matched 15 against /120 band 15-20 -> B1).
        pg.evaluate(JS_FULL, [
            ["B2", "A2", "A1", "A1"],  # comp score = 10+3+1+1 = 15
            "comprehension", "premiere", "LVA", "15"])
        pg.evaluate("attPaintReport(document)")
        r = pg.evaluate(JS_FULL_READ)
        check("full: score recomputed = 15", r["score"].strip() == "15", r)
        check("full: attestation B1", "B1" in r["lvl"], r)
        check("full: typed 15/20 -> level A2 (plage 14-16)", "A2" in r["res"], r)
        check("full: mismatch badge vs B1 attestation", "divergence" in r["res"].lower(), r)
        check("full: highlighted chip = /120 band 13-14 (plage 14-16)",
              any("13" in t and "14" in t for t in r["on"]), str(r["on"]))
        check("full: chip 15-20 (B1) NOT highlighted",
              not any("15" in t and "20" in t for t in r["on"]), str(r["on"]))
        pg.evaluate("document.querySelector('.att-card').remove()")

        check("no page errors", not errs, "; ".join(errs[:3]))
        b.close()

    print(f"\n{TOTAL - len(FAILS)}/{TOTAL} checks passed")
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
