#!/usr/bin/env python3
"""Batch-eval lot E (UI attente) — live Playwright suite (server on :8090).

Covers the awaiting-matching UI on the Evaluations list (plan §6.3,
2026-12-06, branch batch-eval; backend lots A–C + lot D already live).

2026-12-10 (tibo): the pick-the-student modal became a SEARCHABLE input
(datalist autocomplete over the class roster) and the pool now distinguishes
THREE AI states:
  * status "suggested" (roster student proposed) -> proposal line + ✓ Confirm;
    the modal pre-fills the suggested name but the teacher can type another;
  * status "unknown" (AI read a name NOT in the class) -> "{n} identified
    but not in the class" + ↪ Change -> modal pre-filled with that name +
    an "Add this student to the class" button (creates the student, then
    binds the work to them in one action);
  * status "unmatched" -> "student not identified" + ↪ Change -> empty input.

Fixtures are created through the real API (subject + 2 students + 3 batch
works), and the `student_match` audit is SEEDED DIRECTLY in the live SQLite
DB for each fixture work: the "suggested"/"unknown" audit shapes are only ever
written by the chained `match` job (heuristic -> auto-link, or LLM ->
suggested/unknown) and the live server points at the real LLM, so a
deterministic UI test seeds the audit states it wants to render. The
submission rows are created + deleted by the test; the seeded audit rides on
the same row, so teardown removes both. No residue in the live DB.

Covers:
  1. awaiting-matching badges on the desktop rows (suggested / unknown /
     unmatched lines + the right button for each state)
  2. the "No student" filter (checkbox, AND-combined) + its active-filter chip
     + the 🔍 active-count badge + Reset
  3. suggested state -> ✓ Confirm applies the AI suggestion via PUT /match
     (teacher audit) -> badge gone, student linked
  4. ↪ Change opens the pick-the-student modal: FILTERED DROPDOWN input
    (typing narrows the class-roster list, a row is picked by click/Enter) —
    confirm disabled for free text, enabled on a known name -> re-binds to
    the picked student
  5. unknown state -> banner "{n} identified…" + pre-filled input +
     "Add this student" button -> creates the student in the class + binds
  6. unmatched state -> banner "student not identified" + empty input
  7. teardown: cancel in-flight jobs, delete submissions + students

Run:  /home/tibo/.cache/pwvenv/bin/python tests/test_batch_eval_ui_match.py
"""
import os
import sqlite3
import sys
import _testpw as TESTPW
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8090"
DB = os.path.abspath("data/babelgrade.db")
PASS, FAIL = [], []
CLS = "26/27-LOTE"          # synthetic classroom, never a real one
S1, S2 = "Un Alpha Lote", "Deux Beta Lote"
SUNK = "Trois Inconnu Lote"  # the name the AI read, NOT in the class roster


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name
          + (f" | {extra}" if extra and not cond else ""))


def seed_audit(sub_id, audit):
    """Write the student_match audit directly (the shape app/matching.py uses)."""
    import json
    with sqlite3.connect(DB) as c:
        c.execute("UPDATE submissions SET student_match_json=? WHERE id=?",
                  (json.dumps(audit), sub_id))


with sync_playwright() as pw:
    browser = pw.chromium.launch(headless=True, args=["--no-sandbox", "--disable-gpu"])
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, locale="fr-FR")
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)[:200]))

    # ---- login ------------------------------------------------------------
    pg.add_init_script("localStorage.setItem('babelgrade-lang','fr')")
    pg.goto(BASE, wait_until="networkidle")
    pg.wait_for_selector("#auth-username", state="visible")
    pg.fill("#auth-username", "tibo"); pg.fill("#auth-password", TESTPW.pw())
    pg.click("#auth-login-btn")
    pg.wait_for_selector("#user-chip-wrap:not(.hide)", timeout=20000)
    pg.wait_for_timeout(900)

    def j(expr, arg=None):
        return pg.evaluate(expr, arg) if arg is not None else pg.evaluate(expr)

    # ---- fixtures: subject + 2 students -----------------------------------
    asg = j("""async () => {
      const a = await (await fetch('/api/assignments')).json();
      if (a.length) return {id: a[a.length-1].id, name: a[a.length-1].name};
      const x = await (await fetch('/api/assignments', {method:'POST',
        body: new URLSearchParams({name: 'Lot E — sujet de test'})})).json();
      return {id: x.id, name: x.name}; }""")
    check("fixture subject available", bool(asg and asg["id"]), asg)

    def make_student(name):
        return j("""async (p) => (await fetch('/api/students', {method:'POST',
          headers:{'Content-Type':'application/json'},
          body: JSON.stringify({name:p.n, classroom:p.cls})})).json()""",
            {"n": name, "cls": CLS})
    stu1 = make_student(S1)
    stu2 = make_student(S2)
    check("fixture students created", bool(stu1.get("id")) and bool(stu2.get("id")),
          (stu1.get("id"), stu2.get("id")))

    def file_batch(text):
        return j("""async (p) => {
          const fd = new FormData();
          fd.append('kind','written'); fd.append('rubric_id','att-comp');
          fd.append('classroom', p.cls); fd.append('assignment_id', String(p.asg));
          fd.append('language','en'); fd.append('ui_language','fr');
          fd.append('written_text', p.text);
          const r = await fetch('/api/analyze/batch', {method:'POST', body: fd});
          return (await r.json()).submission_id; }""",
            {"cls": CLS, "asg": asg["id"], "text": text})

    subA = file_batch("Copie lot E A — travail sans élève (test suggéré).")
    subB = file_batch("Copie lot E B — travail sans élève (test changer).")
    subC = file_batch("Copie lot E C — travail sans élève (nom inconnu).")
    check("3 batch submissions created",
          bool(subA) and bool(subB) and bool(subC), (subA, subB, subC))

    # seed the three audit states we want the UI to render
    seed_audit(subA, {"status": "suggested", "method": "llm", "confidence": 0.9,
                      "suggested_student_id": stu1["id"],
                      "alternatives": [S2], "evidence": "nom lu sur la copie",
                      "candidate_name": S1, "matched_by": "ai",
                      "matched_at": "2026-12-06T00:00:00+00:00"})
    seed_audit(subB, {"status": "unmatched", "method": "none", "confidence": 0.0,
                      "suggested_student_id": None, "alternatives": [],
                      "evidence": "aucun nom exploitable détecté sur le travail",
                      "matched_by": "ai", "matched_at": "2026-12-06T00:00:00+00:00"})
    seed_audit(subC, {"status": "unknown", "method": "llm", "confidence": 0.8,
                      "suggested_student_id": None,
                      "alternatives": [S1], "evidence": "nom lu sur la copie",
                      "candidate_name": SUNK, "matched_by": "ai",
                      "matched_at": "2026-12-06T00:00:00+00:00"})

    # ---- 1. badges on rows -------------------------------------------------
    pg.evaluate("navGo('history',null)"); pg.wait_for_timeout(900)
    check("row A: awaiting-matching badge present",
          j("""async (sub) => {
            const tr=document.querySelector(`#hist tr[data-sub="${sub}"]`);
            return !!(tr && tr.querySelector('.match-await')); }""", subA))
    check("row A: suggestion line shows the AI proposal",
          j("""async (p) => {
            const tr=document.querySelector(`#hist tr[data-sub="${p.sub}"]`);
            const s=tr && tr.querySelector('.match-suggest');
            return !!(s && /propose/i.test(s.textContent)
                      && s.textContent.includes(p.name)); }""",
            {"sub": subA, "name": S1}))
    check("row A: ✓ Confirm button (suggested)",
          j("""async (sub) => {
            const tr=document.querySelector(`#hist tr[data-sub="${sub}"]`);
            return !!(tr && tr.querySelector('[data-match-confirm]')); }""", subA))
    check("row B: 'student not identified' line + ↪ Change button",
          j("""async (sub) => {
            const tr=document.querySelector(`#hist tr[data-sub="${sub}"]`);
            const u=tr && tr.querySelector('.match-unknown');
            return !!(u && /non identifié/i.test(u.textContent)
                      && tr.querySelector('[data-match-change]')); }""", subB))
    check("row C: '{n} identified but not in the class' line + ↪ Change",
          j("""async (p) => {
            const tr=document.querySelector(`#hist tr[data-sub="${p.sub}"]`);
            const u=tr && tr.querySelector('.match-unknown');
            return !!(u && u.textContent.includes(p.name)
                      && /absent/i.test(u.textContent)
                      && tr.querySelector('[data-match-change]')); }""",
            {"sub": subC, "name": SUNK}))

    # ---- 2. filter + chip -------------------------------------------------
    j("document.querySelector('#hist-unmatched').click()"); pg.wait_for_timeout(700)
    n_rows = j("""async (p) => [...document.querySelectorAll('#hist tbody tr')]
      .filter(tr => p.subs.includes(tr.dataset.sub)).length""",
      {"subs": [str(subA), str(subB)]})
    check("filter: both awaiting rows remain", n_rows == 2, n_rows)
    check("filter: active-filter chip 'Sans élève'",
          j("""() => {
            const c=document.querySelector('#hist-chips .fchip[data-fchip="#hist-unmatched"]');
            return !!(c && /sans élève/i.test(c.textContent)); }"""))
    check("filter: 🔍 active-count = 1",
          j("""() => document.querySelector('#hist-ftl-n').textContent === '1'
            && !document.querySelector('#hist-ftl-n').classList.contains('hide')"""))
    j("document.querySelector('#hist-clear').click()"); pg.wait_for_timeout(600)
    check("filter: Reset clears the toggle + count",
          j("""() => !document.querySelector('#hist-unmatched').checked
            && document.querySelector('#hist-ftl-n').classList.contains('hide')"""))

    # ---- 3. ✓ Confirm applies the suggestion ------------------------------
    j("document.querySelector('#hist-unmatched').click()"); pg.wait_for_timeout(500)
    j("""async (sub) => {
      document.querySelector(`#hist tr[data-sub="${sub}"] [data-match-confirm]`).click();
      return true; }""", subA)
    pg.wait_for_timeout(900)
    linked = j("async (sub) => (await fetch('/api/submissions/'+sub)).json().then(r=>r.student_id)", subA)
    check("confirm: bound to the AI-suggested student", linked == stu1["id"], linked)
    auditA = j("async (sub) => (await fetch('/api/submissions/'+sub)).json().then(r=>r.student_match)", subA)
    check("confirm: audit is teacher + matched",
          bool(auditA) and auditA.get("matched_by") == "teacher"
          and auditA.get("status") == "matched", auditA)
    check("row A: badge gone after binding",
          not j("""async (sub) => {
            const tr=document.querySelector(`#hist tr[data-sub="${sub}"]`);
            return !!(tr && tr.querySelector('.match-await')); }""", subA))

    # ---- 4. ↪ Change -> searchable modal (FILTERED DROPDOWN) --------------
    j("document.querySelector('#hist-unmatched').click()"); pg.wait_for_timeout(500)
    j("""async (sub) => {
      document.querySelector(`#hist tr[data-sub="${sub}"] [data-match-change]`).click();
      return true; }""", subB)
    pg.wait_for_timeout(600)
    check("modal: opens on ↪ Change",
          not j("document.querySelector('#match-overlay').classList.contains('hide')"))
    check("modal: 'student not identified' banner",
          j("""() => {
            const b=document.querySelector('#match-ai-banner');
            return !!(b && !b.classList.contains('hide')
                      && /non identifié/i.test(b.textContent)); }"""))
    check("modal: input + dropdown list, empty for an unmatched work",
          j("""() => {
            const i=document.querySelector('#match-stu-input'),
                  d=document.querySelector('#match-stu-list');
            return !!(i && d && d.tagName === 'UL' && i.value === ''); }"""))
    rows = j("""() => [...document.querySelectorAll('#match-stu-list li')]
      .map(li => li.dataset.name)""")
    check("dropdown lists the class roster (both students, empty query)",
          S1 in rows and S2 in rows, rows)
    check("dropdown is VISIBLE (a list, not a silent datalist)",
          not j("document.querySelector('#match-stu-list').classList.contains('hide')"))
    check("modal: no add-student row for an unmatched work",
          j("document.querySelector('#match-add-row').classList.contains('hide')"))
    # free text that matches no student -> list empty + Confirm disabled
    pg.fill("#match-stu-input", "Quelqu'un d'autre")
    pg.wait_for_timeout(200)
    check("modal: free text keeps Confirm disabled",
          j("document.querySelector('#match-confirm').disabled"))
    check("modal: free text narrows the list to zero rows",
          j("document.querySelectorAll('#match-stu-list li').length") == 0)
    check("modal: 'not in the class list' hint",
          j("""() => {
            const e=document.querySelector('#match-modal-empty');
            return !!(e && !e.classList.contains('hide')
                      && /liste de la classe/i.test(e.textContent)); }"""))
    # typing a partial known name -> the list NARROWS to the matching rows
    pg.fill("#match-stu-input", "Alpha")
    pg.wait_for_timeout(200)
    rows2 = j("""() => [...document.querySelectorAll('#match-stu-list li')]
      .map(li => li.dataset.name)""")
    check("modal: typing 'Alpha' narrows the list to the matching student",
          rows2 == [S1], rows2)
    # picking the row (click) -> the name commits into the input + Confirm enables
    j("""() => { document.querySelector('#match-stu-list li').click();
      return true; }""")
    pg.wait_for_timeout(200)
    check("modal: clicking a row commits its name into the input",
          j("document.querySelector('#match-stu-input').value") == S1)
    check("modal: Confirm enabled after picking a known student",
          not j("document.querySelector('#match-confirm').disabled"))
    # re-bind to S1 (the picked student)
    j("document.querySelector('#match-confirm').click()")
    pg.wait_for_timeout(900)
    linkedB = j("async (sub) => (await fetch('/api/submissions/'+sub)).json().then(r=>r.student_id)", subB)
    check("modal: confirm re-binds to the picked student", linkedB == stu1["id"], linkedB)
    check("row B: modal closed + badge gone",
          j("document.querySelector('#match-overlay').classList.contains('hide')")
          and not j("""async (sub) => {
            const tr=document.querySelector(`#hist tr[data-sub="${sub}"]`);
            return !!(tr && tr.querySelector('.match-await')); }""", subB))

    # ---- 5. unknown state: pre-fill + Add this student --------------------
    j("document.querySelector('#hist-unmatched').click()"); pg.wait_for_timeout(500)
    j("""async (sub) => {
      document.querySelector(`#hist tr[data-sub="${sub}"] [data-match-change]`).click();
      return true; }""", subC)
    pg.wait_for_timeout(600)
    check("unknown: banner '{n} identified but not in the class'",
          j("""async (p) => {
            const b=document.querySelector('#match-ai-banner');
            return !!(b && !b.classList.contains('hide')
                      && b.textContent.includes(p.name)
                      && /absent/i.test(b.textContent)); }""", {"name": SUNK}))
    check("unknown: input pre-filled with the AI-read name",
          j("document.querySelector('#match-stu-input').value") == SUNK)
    check("unknown: 'Add this student' row visible",
          not j("document.querySelector('#match-add-row').classList.contains('hide')"))
    check("unknown: Confirm disabled while the name is not in the class",
          j("document.querySelector('#match-confirm').disabled"))
    j("document.querySelector('#match-add-stu').click()")
    pg.wait_for_timeout(1200)
    linkedC = j("async (sub) => (await fetch('/api/submissions/'+sub)).json().then(r=>r.student_id)", subC)
    check("unknown: add-student created the student in the class",
          j("""async (p) => (await fetch('/api/students')).json()
            .then(l => l.some(s => s.name === p.n && s.classroom === p.cls))""",
            {"n": SUNK, "cls": CLS})
          and linkedC and linkedC > 0, linkedC)
    check("unknown: work bound to the NEW student",
          j("""async (p) => (await fetch('/api/submissions/'+p.sub)).json()
            .then(r => r.student_id === p.sid && r.student_name === p.name)""",
            {"sub": subC, "sid": linkedC, "name": SUNK}))
    auditC = j("async (sub) => (await fetch('/api/submissions/'+sub)).json().then(r=>r.student_match)", subC)
    check("unknown: audit teacher + matched after add-student",
          bool(auditC) and auditC.get("matched_by") == "teacher"
          and auditC.get("status") == "matched", auditC)
    check("row C: modal closed + badge gone",
          j("document.querySelector('#match-overlay').classList.contains('hide')")
          and not j("""async (sub) => {
            const tr=document.querySelector(`#hist tr[data-sub="${sub}"]`);
            return !!(tr && tr.querySelector('.match-await')); }""", subC))

    # ---- teardown ----------------------------------------------------------
    j("""(p) => (async () => {
      const jobs=(await (await fetch('/api/jobs')).json()).jobs;
      for (const x of jobs.filter(x=>p.subs.includes(x.submission_id)
        && (x.status==='queued'||x.status==='running')))
        await fetch('/api/jobs/'+x.id+'/cancel',{method:'POST'});
      return true; })()""", {"subs": [subA, subB, subC]})
    j("async (sub) => fetch('/api/submissions/'+sub,{method:'DELETE'})", subA)
    j("async (sub) => fetch('/api/submissions/'+sub,{method:'DELETE'})", subB)
    j("async (sub) => fetch('/api/submissions/'+sub,{method:'DELETE'})", subC)
    j("async (id) => fetch('/api/students/'+id,{method:'DELETE'})", stu1["id"])
    j("async (id) => fetch('/api/students/'+id,{method:'DELETE'})", stu2["id"])
    j("""async (n) => (await fetch('/api/students')).json()
      .then(l => { const s=l.find(x=>x.name===n);
        return s ? fetch('/api/students/'+s.id,{method:'DELETE'}).then(r=>r.status) : 0; })""", SUNK)
    check("teardown: no residue",
          j("""(cls) => (async () => (await fetch('/api/analyses?unmatched=1')).json()
            .then(a => !a.some(x => x.classroom === cls)))()""", CLS))
    check("no JS errors", not errs, errs[:3])
    ctx.close(); browser.close()

print("=" * 40)
print(f"=== {len(PASS)} PASS / {len(FAIL)} FAIL ===")
if FAIL:
    print("FAILED:", FAIL)
    sys.exit(1)
print("ALL PASS — test_batch_eval_ui_match (batch-eval lot E, 3 états)")
