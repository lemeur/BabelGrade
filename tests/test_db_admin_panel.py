#!/usr/bin/env python3
"""DB integrity admin panel — live Playwright suite (plan-migrations lot 2).

Covers the new Data-menu "Database integrity" panel against the REAL
server on 127.0.0.1:8090 (live DB, read-only checks):
- menu item present (FR/EN labels)
- panel opens with schema version + migration state from /api/admin/db/status
- "Verify" button runs the 6-check report live and renders the result
  (healthy DB → the "ok" message, no blocking lines)
- snapshots list renders (count matches the status endpoint; a real install
  has 0 or more entries)
- Escape closes the panel
- i18n: the panel title + menu item render in FR, EN, ES, DE

No API writes, no DB mutation → no teardown needed.
Conventions: login tibo/<tests/.credentials>, lang forced via
add_init_script BEFORE goto, own checks + sys.exit(1) on failure.
"""
import sys
sys.path.insert(0, "/tmp/elt_dm/venv/lib/python3.11/site-packages")
import _testpw as TESTPW
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8090"
PASS, FAIL = [], []


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (" | " + str(extra) if extra else ""))


def login(pg, lang="fr"):
    pg.add_init_script(f"localStorage.setItem('babelgrade-lang','{lang}')")
    pg.goto(BASE, wait_until="networkidle")
    pg.wait_for_selector("#auth-username", state="visible")
    pg.fill("#auth-username", "tibo"); pg.fill("#auth-password", TESTPW.pw())
    pg.click("#auth-login-btn")
    pg.wait_for_selector("#user-chip-wrap:not(.hide)", timeout=20000)
    # boot lands on the Home (simplified) view, where the header Data menu
    # is HIDDEN (body.home-active #menu-data-wrap{display:none} — P8 home
    # design). Navigate to a standard view first so the ⚙ Data menu is
    # reachable.
    pg.evaluate("document.querySelector('#nav button[data-view=\"assignments\"]').click()")
    pg.wait_for_selector("#view-assignments:not(.hide)", timeout=10000)
    pg.wait_for_timeout(200)


PANEL = """() => {
  const ov = document.querySelector('#db-overlay');
  const status = ov && !ov.classList.contains('hide');
  return {
    status,
    backend: status ? document.querySelector('#db-backend').textContent : null,
    schema: status ? document.querySelector('#db-schema-ver').textContent : null,
    migApplied: status ? document.querySelector('#db-mig-applied').textContent : null,
    migExpected: status ? document.querySelector('#db-mig-expected').textContent : null,
    snapCount: status ? document.querySelector('#db-snap-count').textContent : null,
    title: status ? document.querySelector('#db-overlay h3').textContent : null,
    rows: status ? document.querySelectorAll('#db-snap-list > div').length : 0,
    emptyMsg: status ? (document.querySelector('#db-snap-list .muted')||{}).textContent||null : null,
  };
}"""


def panel(pg):
    return pg.evaluate(PANEL)


with sync_playwright() as p:
    pg = p.chromium.launch(headless=True).new_page(viewport={"width": 1280, "height": 900})

    # ------------------------------------------------------- FR baseline
    login(pg, "fr")
    # API reference values (same session)
    api = pg.request.get(BASE + "/api/admin/db/status").json()
    check("api: status reachable", api.get("schema_version") is not None, str(api)[:120])

    pg.click("#menu-data-btn")
    pg.wait_for_selector("#menu-data:not(.hide)")
    item = pg.locator("#menu-data button[data-act='db']")
    check("fr: menu item present", item.count() == 1)
    check("fr: menu item label", item.inner_text().strip() == "Intégrité de la base",
          item.inner_text() if item.count() else "missing")

    item.click()
    pg.wait_for_selector("#db-overlay:not(.hide)", timeout=5000)
    # 2026-12-06: the panel values are filled by the async dbLoadStatus()
    # (/api/admin/db/status fetch). Under the load of the full e2e run the
    # fetch can still be in flight when the checks read the panel -> "…"
    # placeholder -> spurious failures. Wait for the schema-version cell to
    # hold a real number (not the "…" placeholder) before asserting.
    pg.wait_for_function(
        "() => { const el=document.querySelector('#db-schema-ver');"
        " return el && /^\\d+$/.test(el.textContent.trim()); }",
        timeout=10000)
    st = panel(pg)
    check("fr: panel open", st["status"] is True)
    check("fr: title", st["title"] == "Intégrité de la base", str(st["title"]))
    # db-portability lot 4: the Backend cell mirrors the API's `backend`
    # label via dbBackendLabel() ('sqlite' -> 'SQLite',
    # 'postgresql 16.3' -> 'PostgreSQL 16').
    import re as _re
    _b = api.get("backend") or "sqlite"
    _m = _re.match(r"^(\w+)\s*(\d+)?", _b)
    _raw = (_m.group(1).lower() if _m else _b)
    _name = {"sqlite": "SQLite", "postgresql": "PostgreSQL"}.get(
        _raw, (_m.group(1).capitalize() if _m else _b))
    exp_backend = _name + ((" " + _m.group(2)) if _m and _m.group(2) else "")
    check("fr: backend label matches API", st["backend"] == exp_backend,
          f"panel={st['backend']} api={_b}")
    check("fr: schema version matches API", st["schema"] == str(api["schema_version"]),
          f"panel={st['schema']} api={api['schema_version']}")
    mig_ok = st["migApplied"] == str(len(api["migrations"]["applied"])) and \
        st["migExpected"] == str(api["schema_version"])
    check("fr: migration counters match API", mig_ok,
          f"applied={st['migApplied']}/{st['migExpected']} api={api['migrations']}")
    check("fr: snapshot count matches API",
          st["snapCount"] == str(api["snapshots"]["count"]),
          f"panel={st['snapCount']} api={api['snapshots']['count']}")

    # verify button → live 6-check report
    pg.click("#db-verify-btn")
    pg.wait_for_selector("#db-verify-result:not(.hide)", timeout=20000)
    rep = pg.request.get(BASE + "/api/admin/db/verify").json()
    res_html = pg.inner_html("#db-verify-result")
    if rep.get("ok"):
        check("verify: healthy report shows ok message", "Base saine" in res_html, res_html[:160])
    else:
        check("verify: report rendered (blocking visible)", ("#b91c1c" in res_html), res_html[:160])

    # escape closes
    pg.keyboard.press("Escape")
    pg.wait_for_selector("#db-overlay", state="hidden", timeout=5000)
    check("esc: panel closed", panel(pg)["status"] is False)

    # ------------------------------------------------------- i18n loop
    # live language switch (repo convention, cf. test_eval_cards_i18n): the
    # [data-lang] buttons are rendered by ui-i18n.js into #menu-lang and stay
    # in the DOM; applyI18n() re-renders every data-i18n label on the fly,
    # which is exactly what we're verifying.
    for lang, expected_title, expected_item in [
        ("en", "Database integrity", "Database integrity"),
        ("es", "Integridad de la base", "Integridad de la base"),
        ("de", "Datenbank-Integrität", "Datenbank-Integrität"),
    ]:
        pg.evaluate(f"""()=>{{const btn=[...document.querySelectorAll('[data-lang]')].find(x=>x.dataset.lang==='{lang}');
          if(btn){{btn.click();return 'clicked';}}return 'NO LANG BTN';}}""")
        pg.wait_for_timeout(700)
        pg.click("#menu-data-btn")
        pg.wait_for_selector("#menu-data:not(.hide)")
        it = pg.locator("#menu-data button[data-act='db']")
        check(f"{lang}: menu item label",
              it.inner_text().strip() == expected_item,
              it.inner_text() if it.count() else "missing")
        it.click()
        pg.wait_for_selector("#db-overlay:not(.hide)", timeout=5000)
        st = panel(pg)
        check(f"{lang}: title", st["title"] == expected_title, str(st["title"]))
        pg.keyboard.press("Escape")
        pg.wait_for_selector("#db-overlay", state="hidden", timeout=5000)

    pg.close()

print()
if FAIL:
    print(f"FAILED: {len(FAIL)} check(s): {FAIL}")
    sys.exit(1)
print(f"ALL PASS — test_db_admin_panel ({len(PASS)} checks)")
sys.exit(0)
