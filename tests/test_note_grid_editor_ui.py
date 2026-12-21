"""Live UI check — the subject editor's /20 note-grid pills (feat-note-suggest).

Boots the app on :8090 and drives the "Nouveau sujet" editor modal: verifies
the two new pill rows (LVA/LVB + Seconde/Première/Terminale) render with their
i18n labels, a pill click toggles selection (ASG_TYPEVAL), and the assignments
table gained its "Grid" column. No DB mutation (the editor is not saved).

Run: /home/tibo/.cache/pwvenv/bin/python tests/test_note_grid_editor_ui.py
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
        ctx = b.new_context(viewport={"width": 1280, "height": 900}, locale="fr-FR")
        pg = ctx.new_page()
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.add_init_script("localStorage.setItem('babelgrade-lang','fr')")
        pg.goto(BASE + "/#/assignments", wait_until="networkidle")
        pg.fill("#auth-username", T.USERNAME); pg.fill("#auth-password", T.pw())
        pg.click("#auth-login-btn")
        pg.wait_for_selector("#user-chip-wrap:not(.hide)", timeout=20000)
        check("boot: logged in", True)

        # open the "Nouveau sujet" editor modal (helper — #asg-new is inside a
        # collapsed radial menu; the editor is the shared create path).
        pg.evaluate("() => { openAssignmentEditor(null); }")
        pg.wait_for_selector("#assignment-edit-overlay:not(.hide)", timeout=10000)

        track = pg.locator("#asg-note-track-pills button")
        classe = pg.locator("#asg-note-classe-pills button")
        check("track pills = 3 (— / LVA / LVB)", track.count() == 3,
              str([track.nth(i).text_content() for i in range(track.count())]))
        check("classe pills = 4 (— / Seconde / Première / Terminale)", classe.count() == 4,
              str([classe.nth(i).text_content() for i in range(classe.count())]))
        labels = [classe.nth(i).text_content() for i in range(classe.count())]
        check("classe labels i18n = [—, Seconde, Première, Terminale]",
              labels == ["—", "Seconde", "Première", "Terminale"], str(labels))

        # a pill click toggles selection (LVB + Seconde)
        track.nth(2).click(); classe.nth(1).click()
        check("ASG_TYPEVAL.note_track = LVB", pg.evaluate("ASG_TYPEVAL.note_track") == "LVB")
        check("ASG_TYPEVAL.note_classe = seconde", pg.evaluate("ASG_TYPEVAL.note_classe") == "seconde")
        check("paint reflects LVB",
              pg.evaluate("document.querySelector('#asg-note-track-pills button.on')?.textContent") == "LVB")
        check("paint reflects Seconde",
              pg.evaluate("document.querySelector('#asg-note-classe-pills button.on')?.textContent") == "Seconde")

        # the assignments table gained the "Grid" column
        check("table has Grid column",
              pg.locator("table#assignments thead th[data-i18n='asgn.grid']").count() == 1)
        check("Grid column label = 'Grille' (FR)",
              pg.locator("table#assignments thead th[data-i18n='asgn.grid']").text_content().strip() == "Grille")

        # close WITHOUT saving (no DB mutation)
        pg.click("#asg-cancel")
        check("no page errors", not errs, "; ".join(errs[:3]))
        b.close()

    print(f"\n{TOTAL - len(FAILS)}/{TOTAL} checks passed")
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
