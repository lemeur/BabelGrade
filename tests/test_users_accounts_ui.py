#!/usr/bin/env python3
"""Accounts panel (admin account management) — live Playwright suite (:8090).

Covers the admin account surface (2026-12-12, migration v3 users.role):
 1. menu item "Comptes" VISIBLE for the admin (tibo), label i18n-fr.
 2. opening it -> #users-overlay lists tibo as admin with (vous), NO action
    buttons on the self row (self cannot demote/delete).
 3. "Nouveau compte" -> create a 'user' role account -> success toast, row
    appears with the Utilisateur pill + action buttons; duplicate login -> 409.
 4. role toggle on the created account -> now admin (toast), toggle back.
 5. a NON-ADMIN (second browser context) sees the menu item HIDDEN and the
    /api/users routes 403.
 6. delete the created accounts (wipe) -> gone from the API; tibo's data
    intact. The suite writes through the real API and tears its test
    accounts down at the end (unique timestamped logins).

Run:  /home/tibo/.cache/pwvenv/bin/python tests/test_users_accounts_ui.py
"""
import sys
import time

import _testpw as TESTPW
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8090"
PASS, FAIL = [], []
TS = str(int(time.time()))
U1 = "acct-t-" + TS   # created 'user' account (full timestamp: unique per run,
U2 = "acct-u2-" + TS  # second account (for the non-admin perspective)


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (" | " + str(extra) if extra and not cond else ""))


def login(page, user="tibo", pw=None, lang="fr"):
    page.add_init_script(f"localStorage.setItem('babelgrade-lang','{lang}')")
    page.goto(BASE, wait_until="networkidle")
    page.wait_for_selector("#auth-username", state="visible")
    page.fill("#auth-username", user)
    page.fill("#auth-password", pw or TESTPW.pw())
    page.click("#auth-login-btn")
    page.wait_for_selector("#user-chip-wrap:not(.hide)", timeout=20000)
    # boot lands on Home where the ⚙ Data menu is hidden (P8 home design) —
    # navigate to a standard view so the menu is reachable.
    page.evaluate('document.querySelector(\'#nav button[data-view="assignments"]\').click()')
    page.wait_for_selector("#view-assignments:not(.hide)", timeout=10000)
    page.wait_for_timeout(150)


def menu_item_visible(page):
    return page.evaluate("""() => {
      const it = document.querySelector('#menu-users-item');
      return it ? getComputedStyle(it).display !== 'none' : null;
    }""")


def users_rows(page):
    return page.evaluate("""() => [
      ...document.querySelectorAll('#users-list > div')
    ].map(d => ({
      text: d.textContent,
      hasRole: !!d.querySelector('[data-usr-role]'),
      hasPw:  !!d.querySelector('[data-usr-pw]'),
      hasDel: !!d.querySelector('[data-usr-del]'),
    }))""")


def toast_text(page):
    return page.evaluate("() => (document.querySelector('#toast')||{}).textContent || ''")


def open_menu(page):
    page.click("#menu-data-btn")
    page.wait_for_selector("#menu-data:not(.hide)")


def _is_transient(status):
    """A 5xx/429 from the live server is a transient WAL-lock contention, not a
    real API failure — the auth dependency runs a write (session refresh) on
    every request, so under the parallel load of 2 Playwright contexts + page
    actions a write can occasionally time out. Retry those; a 4xx is final."""
    return status in (408, 429) or status >= 500


def wait_role(ctx, username, role, tries=8):
    """Poll GET /api/users until `username` has `role` (transient-retry on 5xx)."""
    import time as _t
    for _ in range(tries):
        s, u = api_users(ctx)
        if s == 200 and u and any(x["username"] == username and x["role"] == role
                                  for x in u["users"]):
            return True
        _t.sleep(0.5)
    return False


def api_users(ctx, tries=6):
    """GET /api/users on a logged-in Playwright context; (status, users|None).
    Retries transient 5xx/429 (WAL-lock contention) with backoff."""
    import time as _t
    status = None
    for i in range(tries):
        r = ctx.request.get(BASE + "/api/users")
        status = r.status
        if not _is_transient(status):
            return status, (r.json() if status == 200 else None)
        _t.sleep(0.4 * (i + 1))
    return status, None


def api_post(ctx, path, body, tries=6):
    """POST with transient-retry; (status, json|None)."""
    import time as _t
    status = None
    for i in range(tries):
        r = ctx.request.post(BASE + path, data=body)
        status = r.status
        if not _is_transient(status):
            try:
                return status, r.json()
            except Exception:
                return status, None
        _t.sleep(0.4 * (i + 1))
    return status, None


with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    admin = browser.new_context(viewport={"width": 1280, "height": 900})
    apage = admin.new_page()

    s, _ = api_users.__call__ if False else (0, 0)  # noop keep linter calm
    # ---- login tibo (admin) ----
    login(apage)
    s, u0 = api_users(admin)
    check("api: tibo /api/users 200", s == 200, str(s))
    n0 = len(u0["users"])

    # ---------- 1+2. admin sees the item, opens the panel, self row has no actions
    check("admin: menu item visible", menu_item_visible(apage) is True)
    open_menu(apage)
    check("admin: menu item label FR",
          apage.locator("#menu-data button[data-act='users']").inner_text().strip() == "Comptes")
    apage.locator("#menu-data button[data-act='users']").click()
    apage.wait_for_selector("#users-overlay:not(.hide)", timeout=5000)
    apage.wait_for_timeout(300)
    rows = users_rows(apage)
    me = [r for r in rows if r["text"].startswith("tibo")]
    check("panel: tibo row present", len(me) == 1, str(rows))
    check("panel: tibo row shows (vous)",
          any("(vous)" in r["text"] for r in rows if "tibo" in r["text"]))
    check("panel: self row has NO action buttons",
          all((not r["hasRole"]) and (not r["hasPw"]) and (not r["hasDel"]) for r in me),
          str(me))

    # ---------- 3. create a 'user' account from the panel
    apage.click("#users-new-btn")
    apage.wait_for_selector("#user-new-overlay:not(.hide)", timeout=5000)
    apage.fill("#user-new-login", U1)
    apage.fill("#user-new-password", "pw-" + TS)
    apage.select_option("#user-new-role", "user")
    apage.click("#user-new-go")
    apage.wait_for_function("""() => document.querySelector('#user-new-overlay')
                        .classList.contains('hide')""", timeout=8000)
    check("create: success toast", "créé" in toast_text(apage).lower(), toast_text(apage))
    apage.wait_for_timeout(400)
    s, u1 = api_users(admin)
    check("create: in API as user",
          any(x["username"] == U1 and x["role"] == "user" for x in u1["users"]), str(u1))
    rows = users_rows(apage)
    u1row = [r for r in rows if U1 in r["text"]]
    check("create: row has action buttons",
          len(u1row) == 1 and u1row[0]["hasRole"] and u1row[0]["hasPw"] and u1row[0]["hasDel"],
          str(u1row))

    # duplicate login -> 409 toast
    apage.click("#users-new-btn")
    apage.wait_for_selector("#user-new-overlay:not(.hide)", timeout=5000)
    apage.fill("#user-new-login", U1)
    apage.fill("#user-new-password", "pw-" + TS)
    apage.click("#user-new-go")
    apage.wait_for_timeout(900)
    check("create: duplicate 409 toast", "déjà pris" in toast_text(apage).lower(), toast_text(apage))
    apage.click("#user-new-cancel")

    # ---------- 4. role toggle
    s, u1b = api_users(admin)
    check("api: pre-toggle GET /api/users 200", s == 200, f"status={s}")
    uid1 = [x["id"] for x in u1b["users"] if x["username"] == U1][0] if u1b else -1
    apage.locator(f"#users-list [data-usr-role='{uid1}']").click()
    check("role: toggle -> now admin (poll)", wait_role(admin, U1, "admin"))
    # deterministic UI proof: the row's role pill now reads Admin (not the
    # transient 3.5s toast, which flakes under the 50-suite load). Poll the
    # re-rendered row (usersLoad() re-fetches after the POST).
    import time as _t
    ok = False
    for _ in range(8):
        rowu1 = [r for r in users_rows(apage) if U1 in r["text"]]
        if rowu1 and "Administrateur" in rowu1[0]["text"]:
            ok = True
            break
        _t.sleep(0.3)
    check("role: row pill shows Admin", ok, str(rowu1))
    apage.locator(f"#users-list [data-usr-role='{uid1}']").click()
    check("role: back to user (poll)", wait_role(admin, U1, "user"))
    apage.click("#users-cancel")
    apage.wait_for_function("""() => document.querySelector('#users-overlay')
                       .classList.contains('hide')""", timeout=5000)

    # ---------- 5. non-admin perspective (fresh context, log in as a plain user)
    s2, _ = api_post(admin, "/api/users",
                     {"username": U2, "password": "pw-" + TS, "role": "user"})
    check("api: create U2", s2 == 200, str(s2))
    nctx = browser.new_context(viewport={"width": 1280, "height": 900})
    npage = nctx.new_page()
    login(npage, user=U2, pw="pw-" + TS)
    check("non-admin: menu item HIDDEN", menu_item_visible(npage) is False)
    s, _ = api_users(nctx)
    check("non-admin: GET /api/users -> 403", s == 403, str(s))
    rp, _ = api_post(nctx, "/api/users",
                     {"username": "x" + TS, "password": "pw-" + TS, "role": "user"})
    check("non-admin: POST /api/users -> 403", rp == 403, str(rp))
    nctx.close()

    # ---------- 6. delete the test accounts (wipe) + teardown
    open_menu(apage)
    apage.locator("#menu-data button[data-act='users']").click()
    apage.wait_for_selector("#users-overlay:not(.hide)", timeout=5000)
    for u in (U1, U2):
        s, ul = api_users(admin)
        ids = [x["id"] for x in ul["users"] if x["username"] == u]
        if not ids:
            check(f"del: {u} present before delete", False, "missing from API"); continue
        apage.locator(f"#users-list [data-usr-del='{ids[0]}']").click()
        apage.wait_for_selector("#user-del-overlay:not(.hide)", timeout=5000)
        apage.click("#user-del-go")
        apage.wait_for_function("""() => document.querySelector('#user-del-overlay')
                           .classList.contains('hide')""", timeout=8000)
        s, ul = api_users(admin)
        check(f"del: {u} gone from API", not any(x["username"] == u for x in ul["users"]), str(ul))
    s, ufin = api_users(admin)
    check("teardown: back to initial user count",
          len(ufin["users"]) == n0, f"{len(ufin['users'])} vs {n0}")
    s, st = admin.request.get(BASE + "/api/students").status, None
    check("teardown: tibo students reachable", s == 200, str(s))

    browser.close()

print()
print(f"{len(PASS)} passed, {len(FAIL)} failed")
if FAIL:
    print("FAILURES:"); [print("  -", f) for f in FAIL]
sys.exit(1 if FAIL else 0)
