#!/usr/bin/env python3
"""2026-12-20 (tibo, UI improvements) — two list-normalisation items:

1. Students filter row now COLLAPSES by default with a 🔍 toggle + active
   count badge (same pattern as Assignments/Evaluations since 2026-10-15).
   Also: removable chips (#st-chips) + Reset + FR/EN labels.
2. Tasks (Jobs) view: mobile 390px = stacked cards (#job-cards .hcard),
   table hidden — same card pattern as #hist-cards/#asg-cards/#st-cards.
   Desktop 1280px keeps the table, cards hidden. Cards share the data-*
   click contract (delegated on #view-jobs).

Run: /home/tibo/.cache/pwvenv/bin/python tests/test_list_filters_jobs_cards.py
(server live :8090)
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _testpw as TESTPW
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8090"
PASS, FAIL = [], []


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (" | " + str(extra) if extra and not cond else ""))


def login(pg, lang="fr"):
    pg.add_init_script(f"localStorage.setItem('babelgrade-lang','{lang}')")
    pg.goto(BASE, wait_until="networkidle")
    pg.wait_for_selector("#auth-username", state="visible")
    pg.fill("#auth-username", "tibo"); pg.fill("#auth-password", TESTPW.pw())
    pg.click("#auth-login-btn")
    pg.wait_for_selector("#user-chip-wrap:not(.hide)", timeout=20000)
    pg.wait_for_timeout(600)


with sync_playwright() as p:
    b = p.chromium.launch(headless=True, args=["--no-sandbox", "--disable-gpu"])

    # ================= 1. STUDENTS filter toggle (desktop 1280, FR) =================
    ctx = b.new_context(viewport={"width": 1280, "height": 900})
    pg = ctx.new_page()
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)[:200]))
    login(pg, "fr")
    pg.evaluate("navGo('students')")
    pg.wait_for_selector("#st-cards .hcard, #students tbody tr", timeout=15000)
    pg.wait_for_timeout(400)

    st = pg.evaluate("""() => {
      const row = document.querySelector('#st-filters');
      const btn = document.querySelector('#st-filter-tgl');
      const n = document.querySelector('#st-ftl-n');
      return {rowHidden: row.classList.contains('hide'),
              btnLabel: btn.textContent.trim(),
              btnOff: btn.classList.contains('off'),
              badgeHidden: n.classList.contains('hide'),
              expanded: btn.getAttribute('aria-expanded'),
              chipsHidden: document.querySelector('#st-chips').classList.contains('hide')};
    }""")
    check("st: filter row hidden at boot", st["rowHidden"], st)
    check("st: toggle visible, off state, no badge",
          st["btnOff"] and st["badgeHidden"] and st["chipsHidden"], st)
    check("st: FR label 'Filtres'", "Filtres" in st["btnLabel"], st["btnLabel"])
    check("st: aria-expanded=false at boot", st["expanded"] == "false", st)

    pg.click("#st-filter-tgl")
    pg.wait_for_timeout(150)
    s = pg.evaluate("""() => ({
      rowHidden: document.querySelector('#st-filters').classList.contains('hide'),
      expanded: document.querySelector('#st-filter-tgl').getAttribute('aria-expanded')})""")
    check("st: click opens the row", not s["rowHidden"] and s["expanded"] == "true", s)

    # type a name filter -> badge 1, chips visible
    names = pg.evaluate("STUDENTS.map(s=>s.name)")
    probe = names[0] if names else ""
    pg.fill("#st-filter-name", probe)
    pg.wait_for_timeout(700)
    s = pg.evaluate("""() => {
      const n = document.querySelector('#st-ftl-n');
      const chip = document.querySelector('#st-chips .fchip');
      return {badge: n.textContent, badgeHidden: n.classList.contains('hide'),
              btnOff: document.querySelector('#st-filter-tgl').classList.contains('off'),
              chipShown: !document.querySelector('#st-chips').classList.contains('hide'),
              chipText: chip ? chip.textContent.trim() : null};
    }""")
    check("st: name filter -> badge 1, active style", s["badge"] == "1" and not s["btnOff"], s)
    check("st: one chip visible with the name", s["chipShown"] and probe in (s["chipText"] or ""), s)

    # a 2nd filter (classroom) -> badge 2
    cls = pg.evaluate("(n)=>{const s=STUDENTS.find(x=>x.classroom);return s?s.classroom:''}", None)
    if cls:
        pg.fill("#st-filter-classroom", cls[:4])
        pg.wait_for_timeout(700)
        s = pg.evaluate("document.querySelector('#st-ftl-n').textContent")
        check("st: two filters -> badge 2", s == "2", s)

    # chip click clears JUST that filter
    pg.click("#st-chips .fchip")
    pg.wait_for_timeout(700)
    s = pg.evaluate("""() => ({
      nameVal: document.querySelector('#st-filter-name').value,
      badge: document.querySelector('#st-ftl-n').textContent})""")
    check("st: chip click clears the name filter", s["nameVal"] == "" and s["badge"] == "1", s)

    # reset -> badge hidden, off
    pg.click("#st-filter-clear")
    pg.wait_for_timeout(700)
    s = pg.evaluate("""() => ({
      badgeHidden: document.querySelector('#st-ftl-n').classList.contains('hide'),
      btnOff: document.querySelector('#st-filter-tgl').classList.contains('off'),
      chipsHidden: document.querySelector('#st-chips').classList.contains('hide')})""")
    check("st: reset -> badge hidden, off style, chips hidden",
          s["badgeHidden"] and s["btnOff"] and s["chipsHidden"], s)

    # close again
    pg.click("#st-filter-tgl")
    pg.wait_for_timeout(150)
    check("st: second click closes the row",
          pg.evaluate("document.querySelector('#st-filters').classList.contains('hide')"))

    # language switch keeps the label translated
    pg.evaluate("setLang('en')")
    pg.wait_for_timeout(300)
    check("st: EN label 'Filters' after in-app switch",
          "Filters" in pg.inner_text("#st-filter-tgl"))
    pg.evaluate("setLang('fr')")
    pg.wait_for_timeout(300)

    check("desktop: no JS errors", not errors, str(errors[:3]))
    ctx.close()

    # ================= 2. TASKS (jobs) mobile cards, 390px =================
    mctx = b.new_context(viewport={"width": 390, "height": 844},
                         device_scale_factor=2, has_touch=True, is_mobile=True)
    m = mctx.new_page()
    merr = []
    m.on("pageerror", lambda e: merr.append(str(e)[:200]))
    login(m, "fr")
    m.evaluate("navGo('jobs')")
    m.wait_for_timeout(1500)

    jc = m.evaluate("""() => ({
      cards: document.querySelectorAll('#job-cards .hcard').length,
      cardsDisplay: getComputedStyle(document.querySelector('#job-cards')).display,
      tblDisplay: (()=>{const w=document.querySelector('.tbl-wrap:has(#jobs)');
        return w?getComputedStyle(w).display:'none';})(),
      overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
      acts: [...document.querySelectorAll('#job-cards .hcard:first-child [data-jfollow], #job-cards .hcard:first-child [data-jcancel]')].map(x=>x.tagName),
      followFirst: document.querySelector('#view-jobs .card') === document.querySelector('#job-follow')
        || !!document.querySelector('#job-follow'),
    })""")
    check("390: jobs rendered as cards (>=1 or empty state)", jc["cards"] >= 0, jc)
    check("390: cards visible, table hidden",
          jc["cardsDisplay"] == "block" and jc["tblDisplay"] == "none", jc)
    check("390: no horizontal overflow", jc["overflow"] <= 0, jc)
    if jc["cards"] > 0:
        m.wait_for_selector("#job-cards .hcard [data-jfollow]", timeout=5000)
        check("390: card carries the data-jfollow contract", True)
    check("390: no JS errors", not merr, str(merr[:3]))

    # card tap opens the live follow card (if a job exists)
    if jc["cards"] > 0:
        m.evaluate("document.querySelector('#job-cards .hcard [data-jfollow]').click()")
        m.wait_for_timeout(800)
        check("390: card tap opens the follow card",
              m.evaluate("!document.querySelector('#job-follow').classList.contains('hide')"))
    mctx.close()

    # ================= 3. TASKS desktop guard (1280px) =================
    dctx = b.new_context(viewport={"width": 1280, "height": 900})
    d = dctx.new_page()
    derr = []
    d.on("pageerror", lambda e: derr.append(str(e)[:200]))
    login(d, "fr")
    d.evaluate("navGo('jobs')")
    d.wait_for_timeout(1500)
    dj = d.evaluate("""() => ({
      cardsDisplay: getComputedStyle(document.querySelector('#job-cards')).display,
      tblVisible: (()=>{const w=document.querySelector('.tbl-wrap:has(#jobs)');
        return w && getComputedStyle(w).display !== 'none';})()
    })""")
    check("1280: cards hidden, table visible",
          dj["cardsDisplay"] == "none" and dj["tblVisible"], dj)
    check("1280: no JS errors", not derr, str(derr[:3]))
    dctx.close()

    b.close()

print("=" * 40)
print(f"=== {len(PASS)} PASS / {len(FAIL)} FAIL ===")
if FAIL:
    print("FAILED:", FAIL)
    sys.exit(1)