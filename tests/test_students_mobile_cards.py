#!/usr/bin/env python3
"""Mobile portrait: Students (Classe/élèves) = stacked cards, table hidden.

2026-11-30 (tibo): the students table `#students` was too wide in mobile
portrait. Same pattern as the history `#hist-cards` and assignments
`#asg-cards`: at <=760px the table is hidden and a stacked `#st-cards`
list of `.hcard` is shown. The card buttons share the same data-* contract
as the table rows, so the delegated click handler on `#view-students` works
on both.

Covers (390px portrait, FR):
- students rendered as stacked cards (#st-cards .hcard >= 1)
- table wrapper hidden, #st-cards visible
- no page-level horizontal overflow
- card action buttons carry the data-* contract (viewsub/ststats/dels/editname)
- the name filter re-renders both the table rows and the cards
- desktop (1280): table visible, #st-cards hidden (regression guard)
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
    pg.wait_for_timeout(600)


with sync_playwright() as p:
    b = p.chromium.launch(headless=True, args=["--no-sandbox", "--disable-gpu"])

    # ---- mobile 390 portrait: cards shown, table hidden ----
    mctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2)
    m = mctx.new_page()
    merr = []
    m.on("pageerror", lambda e: merr.append(str(e)))
    login(m)
    m.evaluate("navGo('students')")
    m.wait_for_timeout(500)

    m_cards = m.evaluate("document.querySelectorAll('#st-cards .hcard').length")
    m_tbl = m.evaluate("""() => {
      const w = document.querySelector('.tbl-wrap:has(#students)')
        || document.querySelector('#view-students .tbl-wrap');
      return w ? getComputedStyle(w).display : 'none';
    }""")
    check("390: students rendered as cards", m_cards >= 1, f"cards={m_cards}")
    check("390: table hidden, cards visible",
          m.evaluate("getComputedStyle(document.querySelector('#st-cards')).display") == "block"
          and m_tbl == "none",
          f"cards={m_cards} tableDisplay={m_tbl}")
    check("390: no horizontal page overflow",
          m.evaluate("document.documentElement.scrollWidth") <= 391,
          m.evaluate("document.documentElement.scrollWidth"))

    # card action buttons carry the shared data-* contract
    m_acts = m.evaluate("""() => {
      const c = document.querySelector('#st-cards .hcard');
      if (!c) return {viewsub:false,ststats:false,dels:false,editname:false,editclass:false};
      return {
        viewsub: !!c.querySelector('[data-viewsub]'),
        ststats: !!c.querySelector('[data-ststats]'),
        dels:    !!c.querySelector('[data-dels]'),
        editname:!!c.querySelector('[data-editname]'),
        editclass:!!c.querySelector('[data-editclass]'),
      };
    }""")
    check("390: card has history/stats/delete buttons",
          m_acts["viewsub"] and m_acts["ststats"] and m_acts["dels"], str(m_acts))
    check("390: card has name-edit + classroom-edit affordances",
          m_acts["editname"] and m_acts["editclass"], str(m_acts))

    # the name filter re-renders both the table and the cards
    # 2026-12-20: the filter row is collapsed by default (🔍 toggle, like
    # asg/hist) — open it before driving the field
    m.click("#st-filter-tgl")
    m.wait_for_timeout(150)
    m.evaluate("document.querySelector('#st-filter-name').value='zzz-no-match-zzz'")
    m.evaluate("document.querySelector('#st-filter-name').dispatchEvent(new Event('input'))")
    m.wait_for_timeout(500)
    m_empty = m.evaluate("""() => ({
      cards: document.querySelectorAll('#st-cards .hcard').length,
      rows: [...document.querySelectorAll('#students tbody tr')].filter(t=>!t.querySelector('td[colspan]')).length,
    })""")
    check("390: name filter empties both cards and rows",
          m_empty["cards"] == 0 and m_empty["rows"] <= 1, str(m_empty))
    m.evaluate("document.querySelector('#st-filter-name').value=''")
    m.evaluate("document.querySelector('#st-filter-name').dispatchEvent(new Event('input'))")
    m.wait_for_timeout(500)

    check("390: no JS errors", not merr, merr[:3])
    mctx.close()

    # ---- desktop 1280: table visible, cards hidden (regression guard) ----
    dctx = b.new_context(viewport={"width": 1280, "height": 900})
    d = dctx.new_page()
    derr = []
    d.on("pageerror", lambda e: derr.append(str(e)))
    login(d)
    d.evaluate("navGo('students')")
    d.wait_for_timeout(500)
    d_tbl = d.evaluate("""() => {
      const w = document.querySelector('.tbl-wrap:has(#students)')
        || document.querySelector('#view-students .tbl-wrap');
      return w ? getComputedStyle(w).display : 'none';
    }""")
    d_cards = d.evaluate("getComputedStyle(document.querySelector('#st-cards')).display")
    d_rows = d.evaluate("[...document.querySelectorAll('#students tbody tr')].filter(t=>!t.querySelector('td[colspan]')).length")
    check("1280: table visible, cards hidden",
          d_tbl != "none" and d_cards == "none" and d_rows >= 1,
          f"table={d_tbl} cards={d_cards} rows={d_rows}")
    check("1280: no JS errors", not derr, derr[:3])
    dctx.close()

    b.close()

    print("=" * 40)
    print(f"=== {len(PASS)} PASS / {len(FAIL)} FAIL ===")
    if FAIL:
        sys.exit(1)
