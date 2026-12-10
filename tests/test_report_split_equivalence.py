#!/usr/bin/env python3
"""P2.8 monstre 1 — byte-equivalence proof: OLD renderReport (git HEAD) vs
NEW split renderers. Both run in the LIVE app page; for each fixture we
render into a fresh target + #print-root and require IDENTICAL innerHTML.
Old function text is extracted verbatim from the HEAD blob and eval'd as
oldRenderReport — all its free vars ($, t, esc, levelPill, gName, PTS,
attRecompute, copyTextCardHtml, fmtTs, copyTextPoll, toast, reportPrintCtx,
attPaintReport, paintAiBanner, paintAiCell, printSheet) are the unchanged
app globals.

SELF-CONTAINED: the old monolith is extracted at runtime from the pinned
pre-split git commit (0e95565^:static/app.js) via tests/_pre_split.py — no
/tmp snapshot, reproducible on every reboot.
Run:  /home/tibo/.cache/pwvenv/bin/python tests/test_report_split_equivalence.py
(Playwright live suite — server up on :8090, tests/.credentials present.)
"""
import sys, json
sys.path.insert(0, "/home/tibo/babelgrade/tests")
import _testpw as TESTPW
import _pre_split
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8090"
PASS, FAIL = [], []

def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + ((" | " + str(extra)) if extra else ""))

CRITS = ['Qualit\u00e9 du contenu', 'Coh\u00e9rence dans la construction du discours',
         'Correction de la langue \u00e9crite', 'Richesse de la langue']

def att_fixture(validated=False, with_ai=True, note20=True, modalite="expression"):
    d = {
        "id": "482", "submission_id": "492", "rubric_id": "att-exp-ecrite",
        "validated": validated, "elapsed_s": 73.4, "parsed": True,
        "data": {
            "executive_summary": "R\u00e9sum\u00e9 ex\u00e9cutif test \u2014 production solide pour le niveau vis\u00e9.",
            "overall_level": "B2", "versus_target": "meets", "confidence": "high",
            "strong_points": [
                {"type": "structure", "level": "B2", "note": "organisation claire", "quote": "D\u2019abord, ensuite enfin"},
                {"type": "vocabulaire", "level": "B1", "note": "lexique vari\u00e9", "quote": "en revanche"},
            ],
            "areas_for_improvement": [
                {"domain": "morphologie", "pattern": "accords sujet/verbe",
                 "evidence": ["[00:12] il ont parl\u00e9", "elle ont dit"]},
                {"domain": "punctuation", "pattern": "ponctuation absente",
                 "evidence": ["sans point final"]},
            ],
            "rubric_mapping": [
                {"criterion": c, "suggested_level": lv, "justification": f"justif {i}",
                 "evidence": [f"[01:{i:02d}] preuve verbatim {i}"]}
                for i, (c, lv) in enumerate(zip(CRITS, ["B1", "B2", "B1", ""]))
            ],
            "student_feedback": {
                "key_success": "la structuration de l\u2019argumentation",
                "target_area": "les accords du groupe nominal",
                "comment": "Bonne r\u00e9flexion, veille aux accords.",
            },
        },
        "attestation": {
            "modalite": modalite, "score_max": 120,
            "breakdown": [
                {"criterion": CRITS[0], "level": "B1", "level_norm": "B1"},
                {"criterion": CRITS[1], "level": "B2", "level_norm": "B2"},
                {"criterion": CRITS[2], "level": "B1", "level_norm": "B1"},
                {"criterion": CRITS[3], "level": "", "level_norm": ""},
            ],
        },
        "note20": ({"note": 14.5, "classe": "premiere", "track": "LVA"} if note20 else None),
        "ai_data": ({"rubric_mapping": [
            {"criterion": c, "suggested_level": lv, "justification": f"avis IA {i}",
             "evidence": [f"[02:{i:02d}] preuve IA {i}"]}
            for i, (c, lv) in enumerate(zip(CRITS, ["B1", "B2", "B2", "B1"]))
        ]} if with_ai else None),
        "ai_mode": "blind" if with_ai else None,
        "fluency": None, "transcript": None,
        "copy_text": {"mode": "ocr", "text": "ligne 1\nligne 2"},
        "warnings": [],
    }
    return d

def fluency_fixture():
    d = att_fixture()
    d["fluency"] = {"wpm": 128, "word_count": 210, "notable_pause_count": 4,
                    "pause_count_total": 9, "longest_pause_s": 1.8,
                    "hesitation_count": 6, "hesitation_examples": ["euh", "ben"],
                    "note": "fluent globalement"}
    d["transcript"] = {"language": "fr", "duration_s": 65,
                       "segments": [{"start": 0.0, "end": 3.2, "text": "Bonjour,"},
                                    {"start": 3.2, "end": 7.0, "text": "voici mon expos\u00e9."}]}
    return d

def matrix_fixture():
    d = {"id": "501", "submission_id": "495", "rubric_id": "att-exp-ecrite",
         "validated": False, "elapsed_s": 61.0, "parsed": True,
         "data": {"executive_summary": "", "overall_level": "B1", "versus_target": "below",
                  "confidence": "n/a", "strong_points": [],
                  "areas_for_improvement": [],
                  "rubric_mapping": [
                      {"criterion": CRITS[0], "suggested_level": "B1",
                       "justification": "j", "evidence": ["[00:01] p1"]},
                      {"criterion": CRITS[1], "suggested_level": "",
                       "justification": "", "evidence": []}],
                  "student_feedback": {"comment": "continue !"}},
         "attestation": None, "note20": None, "ai_data": None, "ai_mode": None,
         "fluency": None, "transcript": None, "copy_text": None, "warnings": []}
    return d

def unstructured_fixture():
    return {"id": "502", "submission_id": "496", "parsed": False,
            "raw": "Le mod\u00e8le a r\u00e9pondu sans structure.\nLigne 2.",
            "data": None, "warnings": ["Matrix parse warning test"],
            "copy_text": {"mode": "ocr", "text": "photo transcrite"},
            "ai_data": None, "ai_mode": None, "note20": None,
            "fluency": None, "transcript": None, "elapsed_s": 20.0}

def minimal_fixture():
    return {"id": "503", "submission_id": "497", "parsed": True,
            "data": {}, "attestation": None, "note20": None, "ai_data": None,
            "ai_mode": None, "fluency": None, "transcript": None,
            "copy_text": None, "warnings": [], "elapsed_s": None}

def noai_fixture():
    d = att_fixture(with_ai=False, note20=False)
    d["id"] = "504"
    return d

FIXTURES = {
    "att-full (B1/B2/B1/unmapped, IA, note20, non valid\u00e9e)": att_fixture,
    "att validated + note20 + IA": lambda: (lambda d: (d.update(validated=True), d)[1])(att_fixture()),
    "att sans IA sans note20": noai_fixture,
    "fluency + transcript oral": fluency_fixture,
    "matrix sans attestation": matrix_fixture,
    "unstructured (raw + warnings + OCR)": unstructured_fixture,
    "minimal (data vide)": minimal_fixture,
}

JS_STABILIZE = """
async (sel) => {
  // let the async attPaintReport (loadNoteBands fetch) settle: poll until
  // target + #print-root innerHTML stop changing for 2 consecutive reads.
  for (let i = 0; i < 40; i++) {
    const a = document.querySelector(sel).innerHTML
      + '\\x00PRINT\\x00' + (document.querySelector('#print-root')||{innerHTML:''}).innerHTML;
    await new Promise(r => setTimeout(r, 250));
    const b = document.querySelector(sel).innerHTML
      + '\\x00PRINT\\x00' + (document.querySelector('#print-root')||{innerHTML:''}).innerHTML;
    if (a === b) return a;
  }
  return document.querySelector(sel).innerHTML
    + '\\x00PRINT\\x00' + (document.querySelector('#print-root')||{innerHTML:''}).innerHTML;
}
"""

with sync_playwright() as pw:
    b = pw.chromium.launch(headless=True)
    pg = b.new_page(viewport={"width": 1280, "height": 900})
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.add_init_script("localStorage.setItem('babelgrade-lang','fr')")
    pg.goto(BASE, wait_until="networkidle")
    pg.wait_for_selector("#auth-username", state="visible")
    pg.fill("#auth-username", "tibo"); pg.fill("#auth-password", TESTPW.pw())
    pg.click("#auth-login-btn")
    pg.wait_for_selector("#user-chip-wrap:not(.hide)", timeout=20000)
    check("boot: pas d'erreurs JS", not errs, errs[:3])

    # inject the OLD renderReport (verbatim from the pinned pre-split commit)
    # as oldRenderReport. Pass the source as an evaluate ARG (no
    # JSON-into-source acrobatics).
    old_src = _pre_split.git_blob("0e95565^", "static/app.js")
    i = old_src.index("function renderReport(d, targetSel='#report'){")
    j = old_src.index("\n}", i) + 2   # closing '}' line of the function
    old_fn = old_src[i:j]
    assert old_fn.count("fmtQuote") >= 3 and old_fn.endswith("}")
    inj = pg.evaluate("""(fn) => {
      const anon = fn.replace(/^function renderReport\\s*\\(/, 'function (');
      try { window.oldRenderReport = eval('(' + anon + ')'); }
      catch (e) { return 'ERR:' + e.message; }
      return typeof window.oldRenderReport;
    }""", old_fn)
    check("old renderReport injecté (oldRenderReport existe)", inj == "function", inj)

    # fresh target element outside the real report views
    pg.evaluate("""() => {
      const d = document.createElement('div');
      d.id = 'rrcmp'; d.className = 'card-root';
      document.body.appendChild(d);
    }""")

    for name, mk in FIXTURES.items():
        d = mk()
        d_json = json.dumps(d, ensure_ascii=False)
        # wipe BEFORE the OLD render too: window.__last + #print-root from the
        # previous fixture would otherwise pollute this fixture's print sheet
        # (attPaintReport / printSheet read the prior report's context).
        pg.evaluate("document.querySelector('#rrcmp').innerHTML = ''; document.querySelector('#print-root') && (document.querySelector('#print-root').innerHTML = ''); window.__last = null;")
        old_html = pg.evaluate(f"async () => {{ const clone = {d_json}; window.oldRenderReport(clone, '#rrcmp'); return await ({JS_STABILIZE})('#rrcmp'); }}")
        # wipe + re-render with the NEW (split) function
        pg.evaluate("document.querySelector('#rrcmp').innerHTML = ''; document.querySelector('#print-root') && (document.querySelector('#print-root').innerHTML = ''); window.__last = null;")
        new_html = pg.evaluate(f"async () => {{ const clone = {d_json}; renderReport(clone, '#rrcmp'); return await ({JS_STABILIZE})('#rrcmp'); }}")
        same = old_html == new_html
        check(f"byte-identique :: {name}", same,
              "" if same else f"old {len(old_html)}B vs new {len(new_html)}B — first diff: " +
              (next((f"@{k}: {old_html[max(0,k-40):k+40]!r} != {new_html[max(0,k-40):k+40]!r}"
                     for k in range(min(len(old_html), len(new_html))) if old_html[k] != new_html[k]), "length-only diff")))

    check("pas d'erreurs JS après le lot", not errs, errs[:5])
    b.close()

print(f"\n== {len(PASS)} pass / {len(FAIL)} fail ==")
sys.exit(1 if FAIL else 0)
