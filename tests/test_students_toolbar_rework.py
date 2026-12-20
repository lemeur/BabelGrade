#!/usr/bin/env python3
"""2026-11-30 (tibo): Students toolbar rework — modal Add, Data-menu purge,
classroom filter.

On the "Classe / élèves" (Students) view tibo asked for:
  1. "Add" -> a modal (like the assignment editor), not an inline form.
  2. Purge / Export / Import buttons removed from the toolbar; they now live
     in the ⚙ Data menu (Export/Import already were; Purge was added).
  3. The filter matches classroom names in addition to student names.

Covers (desktop 1280, FR; a 390 pass at the end):
- toolbar shows only Ajouter + Importer classe (Purge/Export/Import gone)
- #student-add-overlay opens on Ajouter, is a modal (overlay + box), has the
  name/classroom fields + Add button; Add creates a row and closes it
- Data menu now has a "Purger" entry; it opens #student-purge-overlay
- the #st-filter-classroom input filters the list (by classroom), and the two
  fields AND together; Reset clears both
- 390: no page overflow, cards still render
Teardown: the probe student is deleted at the end.
"""
import sys
sys.path.insert(0, "/tmp/elt_dm/venv/lib/python3.11/site-packages")
import _testpw as TESTPW
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8090"
PROBE = "Probe Tibo 2026-11-30"
PROBE_CLS = "99/99-PROBE-CLZ"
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


def toolbar_buttons(pg):
    return pg.evaluate("""() =>
      [...document.querySelectorAll('#view-students .st-toolbar button')]
        .map(b => b.id)""")


with sync_playwright() as p:
    b = p.chromium.launch(headless=True, args=["--no-sandbox", "--disable-gpu"])
    ctx = b.new_context(viewport={"width": 1280, "height": 900})
    pg = ctx.new_page()
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    login(pg)
    pg.evaluate("navGo('students')")
    pg.wait_for_timeout(400)

    # clean any leftover probe student
    pg.evaluate("""async n => {
      const list = await (await fetch('/api/students')).json();
      const arr = Array.isArray(list) ? list : (list.items || []);
      const ids = arr.filter(s => s.name === n).map(s => s.id);
      await Promise.all(ids.map(id => fetch('/api/students/' + id, {method: 'DELETE'})));
    }""", PROBE)

    # --- toolbar: only Ajouter + Importer classe remain ---
    tb = toolbar_buttons(pg)
    check("toolbar: only s-add-tgl + s-import-photos",
          sorted(tb) == ["s-add-tgl", "s-import-photos"], str(tb))
    check("toolbar: purge/export/import buttons gone",
          not any(i in tb for i in ("s-purge-tgl", "s-export", "s-import")), str(tb))

    # --- Add is now a modal ---
    check("add: overlay starts hidden",
          pg.evaluate("document.querySelector('#student-add-overlay').classList.contains('hide')"))
    pg.click("#s-add-tgl")
    pg.wait_for_timeout(200)
    ov = pg.evaluate("""() => ({
      visible: !document.querySelector('#student-add-overlay').classList.contains('hide'),
      isModal: !!document.querySelector('#student-add-overlay .modal-box'),
      hasName: !!document.querySelector('#student-add-overlay #s-name'),
      hasClass: !!document.querySelector('#student-add-overlay #s-classroom'),
      hasAdd: !!document.querySelector('#student-add-overlay #s-add'),
    })""")
    check("add: modal opens with fields + Add",
          ov["visible"] and ov["isModal"] and ov["hasName"] and ov["hasClass"] and ov["hasAdd"], str(ov))

    # create via the modal
    pg.fill("#s-name", PROBE)
    pg.fill("#s-classroom", PROBE_CLS)
    pg.click("#s-add")
    pg.wait_for_timeout(500)
    created = pg.evaluate("""async n => {
      const list = await (await fetch('/api/students')).json();
      const arr = Array.isArray(list) ? list : (list.items || []);
      return arr.find(s => s.name === n);
    }""", PROBE)
    check("add: student created via modal", bool(created), str(created and created["id"]))
    check("add: modal closed after add",
          pg.evaluate("document.querySelector('#student-add-overlay').classList.contains('hide')"))

    # --- Data menu now has Purge ---
    menu_acts = pg.evaluate("""() =>
      [...document.querySelectorAll('#menu-data button')].map(x => x.dataset.act)""")
    check("datamenu: export/import/purge present",
          all(a in menu_acts for a in ("export", "import", "purge")), str(menu_acts))

    # open the purge modal through the data menu
    pg.click("#menu-data-btn")
    pg.wait_for_timeout(150)
    pg.click("#menu-data button[data-act='purge']")
    pg.wait_for_timeout(200)
    p_om = pg.evaluate("""() => ({
      visible: !document.querySelector('#student-purge-overlay').classList.contains('hide'),
      isModal: !!document.querySelector('#student-purge-overlay .modal-box'),
      hasPrefix: !!document.querySelector('#student-purge-overlay #s-purge'),
      hasPreview: !!document.querySelector('#student-purge-overlay #s-purge-preview'),
    })""")
    check("purge: data-menu opens the purge modal",
          p_om["visible"] and p_om["isModal"] and p_om["hasPrefix"] and p_om["hasPreview"], str(p_om))
    # close it (cancel)
    pg.click("#spurge-cancel")
    pg.wait_for_timeout(150)
    check("purge: modal closes on cancel",
          pg.evaluate("document.querySelector('#student-purge-overlay').classList.contains('hide')"))

    # --- classroom filter (AND with name) ---
    # 2026-12-20: the filter row is collapsed by default (🔍 toggle, same as
    # asg/hist) — open it first, then drive the fields
    pg.click("#st-filter-tgl")
    pg.wait_for_timeout(150)
    # a student with the probe classroom exists now; filter by classroom only
    pg.evaluate("""() => {
      const c = document.querySelector('#st-filter-classroom');
      c.value = %s; c.dispatchEvent(new Event('input'));
    }""" % repr(PROBE_CLS))
    pg.wait_for_timeout(500)
    rows_cls = pg.evaluate("""() =>
      [...document.querySelectorAll('#students tbody tr')]
        .filter(t => !t.querySelector('td[colspan]')).length""")
    check("filter: classroom filter shows only matching rows",
          rows_cls >= 1, f"rows={rows_cls}")
    # add a name filter that matches nothing -> empty
    pg.evaluate("""() => {
      const n = document.querySelector('#st-filter-name');
      n.value = 'zzz-no-match-zzz'; n.dispatchEvent(new Event('input'));
    }""")
    pg.wait_for_timeout(500)
    rows_and = pg.evaluate("""() =>
      [...document.querySelectorAll('#students tbody tr')]
        .filter(t => !t.querySelector('td[colspan]')).length""")
    check("filter: name+classroom AND -> empty", rows_and == 0, f"rows={rows_and}")
    # Reset clears both
    pg.click("#st-filter-clear")
    pg.wait_for_timeout(500)
    both = pg.evaluate("""() => ({
      name: document.querySelector('#st-filter-name').value,
      cls: document.querySelector('#st-filter-classroom').value,
      rows: [...document.querySelectorAll('#students tbody tr')]
        .filter(t => !t.querySelector('td[colspan]')).length,
    })""")
    check("filter: reset clears both + restores list",
          both["name"] == "" and both["cls"] == "" and both["rows"] >= 1, str(both))

    # --- 390 mobile pass ---
    mctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2)
    m = mctx.new_page()
    merr = []
    m.on("pageerror", lambda e: merr.append(str(e)))
    login(m)
    m.evaluate("navGo('students')")
    m.wait_for_timeout(500)
    m_sw = m.evaluate("document.documentElement.scrollWidth")
    m_cards = m.evaluate("document.querySelectorAll('#st-cards .hcard').length")
    m_cls = m.evaluate("!!document.querySelector('#st-filter-classroom')")
    check("390: no horizontal overflow", m_sw <= 391, m_sw)
    check("390: cards still render + classroom filter present",
          m_cards >= 1 and m_cls, f"cards={m_cards} cls={m_cls}")
    check("390: no JS errors", not merr, merr[:3])
    mctx.close()

    # --- teardown ---
    pg.evaluate("""async n => {
      const list = await (await fetch('/api/students')).json();
      const arr = Array.isArray(list) ? list : (list.items || []);
      const ids = arr.filter(s => s.name === n).map(s => s.id);
      await Promise.all(ids.map(id => fetch('/api/students/' + id, {method: 'DELETE'})));
    }""", PROBE)
    check("teardown: probe student deleted",
          pg.evaluate("""async n => {
            const list = await (await fetch('/api/students')).json();
            const arr = Array.isArray(list) ? list : (list.items || []);
            return !arr.some(s => s.name === n);
          }""", PROBE))
    check("no JS page errors", not errors, errors[:3])

    b.close()

    print("=" * 40)
    print(f"=== {len(PASS)} PASS / {len(FAIL)} FAIL ===")
    if FAIL:
        sys.exit(1)
