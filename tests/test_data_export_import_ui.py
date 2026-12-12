"""Live UI smoke: the new 'My data' item in the Data menu opens the
export/import modal with its two panels + buttons. In the pwvenv against the
live server on :8090."""
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8090"
ok = True
def check(name, cond, extra=""):
    global ok
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
    ok &= cond

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width":1280,"height":900})
    pg.goto(BASE + "/")
    # log in if the gate is shown (auth-gate visible = not yet authenticated)
    if not pg.locator("#auth-gate").evaluate("e=>e.classList.contains('hide')"):
        pg.fill("#auth-username", "tibo")
        pg.fill("#auth-password", "test-pw-9876")
        pg.click("#auth-login-btn")
        pg.wait_for_load_state("networkidle")
        pg.wait_for_timeout(300)
    # the Data menu is hidden on Home (body.home-active) — go to a list view
    pg.goto(BASE + "/#students")
    pg.wait_for_load_state("networkidle")
    pg.wait_for_timeout(300)
    # open the Data menu
    pg.click("#menu-data-btn")
    pg.wait_for_timeout(300)
    # the new menu item
    check("Data menu open", not pg.locator("#menu-data").evaluate("e=>e.classList.contains('hide')"))
    check("'My data' item present", pg.locator("button[data-act='data']").count() == 1)
    # open the panel
    pg.click("button[data-act='data']")
    pg.wait_for_timeout(200)
    check("modal opens", not pg.locator("#data-overlay").evaluate("e=>e.classList.contains('hide')"))
    check("export button present", pg.locator("#data-export-btn").count() == 1)
    check("import-pick present", pg.locator("#data-import-pick").count() == 1)
    check("import-go present + disabled at first",
          pg.locator("#data-import-go").count() == 1 and pg.locator("#data-import-go").is_disabled())
    # the title shows the FR/active lang translation (not a raw key)
    title = pg.locator("#data-overlay h3").text_content()
    check("title is translated (not 'data.title')", "data.title" not in title, title)
    b.close()

print("\n" + ("ALL PASS" if ok else "SOME FAILED"))
sys.exit(0 if ok else 1)
