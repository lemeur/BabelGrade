#!/usr/bin/env python3
"""P2.8 monstre 1 — byte-equivalence proof: OLD renderReport (pinned
pre-split monolith) vs NEW split renderers, compared on a CANONICAL DOM
(whitespace-insensitive, post-split feature drift neutralized — see the
JS_SERIALIZE contract block below). Both run in the LIVE app page; for each fixture we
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
# NORMALIZED DOM SERIALIZER (2026-12-24) — the raw innerHTML comparison
# went permanently RED after two POST-SPLIT features intentionally changed
# the attestation-table DOM (feat 40b5464 2026-12-20: interactive points
# pill + .att-pts-warn ; feat cb683b9 2026-12-21: /20 note-suggestion
# block + async note-band <select> options). The pinned pre-split
# monolith cannot contain them, so a raw byte diff can never go green
# again. The serializer canonicalizes BOTH renders and removes ONLY the
# intentional drift — every other byte still must match:
#   * insignificant whitespace (text/attribute indentation); data-* attrs;
#   * the points cell: pre-split <td><b class=att-pts>N</b></td> and
#     post-split <td class=att-pts-cell><button>…<input></td> both
#     canonicalize to td[att-pts-cell PTS:N] (the point VALUE is compared,
#     the interactivity chrome is not); .att-pts-warn dropped;
#   * .n20-sug block + async .n20-classe/.n20-select options dropped;
#   * .att-unmapped: hidden since Tibo's 2026-12-20 request (attPaintReport
#     forces display:none); the monolith inlined its text, the split
#     renderers leave the div empty -> tag-only on both sides.
# Contract: a FUTURE intentional report-DOM change must keep this in sync —
# real regressions (dropped criterion row / level / evidence) still fail.
JS_SERIALIZE = """
() => {
  const cleanAttr = (s) => s.replace(/\\s+/g, ' ');
  const ser = (n, out) => {
    if (n.nodeType === 3) {                       // text
      const t = n.nodeValue.replace(/\\s+/g, ' ');
      if (t.trim() !== '') out.push(t.trim());
      return;
    }
    if (n.nodeType !== 1) return;
    const tag = n.tagName.toLowerCase();
    if (n.classList && n.classList.contains('att-pts-warn')) return;
    if (n.classList && n.classList.contains('n20-sug')) return;
    // feat-eval-language (2026-12-29): the "Translate the report" button is a
    // POST-SPLIT feature addition — the pinned pre-split monolith has no such
    // affordance, so the canonical DOM drops it on both sides (same rule as
    // the .n20-sug panel: feature drift is neutralized, not diffed).
    if (tag === 'button' && n.hasAttribute && n.hasAttribute('data-translate')) return;
    // Tibo 2026-12-20: the unmapped-criteria warning is HIDDEN now (display:none,
    // set by attPaintReport). The pre-split monolith inlined its text; the split
    // renderers leave the div empty. Its content is not part of the visible DOM,
    // so serialize the tag ONLY (drop children) on both sides.
    if (n.classList && n.classList.contains('att-unmapped')) {
      out.push('<div class="att-unmapped"></div>');
      return;
    }
    if (n.classList && (n.classList.contains('n20-classe') || n.classList.contains('n20-select'))) {
      // options are populated ASYNC by loadNoteBands() (a fetch the harness
      // never awaits) — one render may have the options, the other not.
      out.push('<select class=' + (n.classList.contains('n20-classe') ? 'n20-classe' : 'n20-select') + '>');
      return;
    }
    // points cell, NEW side: <td class=att-pts-cell><button>.att-pts-display</button><input>.att-pts-in
    if (tag === 'td' && n.classList.contains('att-pts-cell')) {
      const d = n.querySelector('.att-pts-display');
      const i = n.querySelector('.att-pts-in');
      const v = d ? d.textContent : (i ? i.value : '');
      out.push('td[att-pts-cell PTS:' + v + ']');
      return;
    }
    // points cell, OLD (pre-split) side: <td><b class=att-pts>N</b></td> —
    // canonicalize at the <td> level (same marker as the new cell) so the
    // surrounding <td> open/close tags don't leak around the marker.
    if (tag === 'td' && n.children.length === 1 &&
        n.firstElementChild && n.firstElementChild.tagName === 'B' &&
        n.firstElementChild.classList.contains('att-pts')) {
      out.push('td[att-pts-cell PTS:' + n.firstElementChild.textContent + ']');
      return;
    }
    // validated footer (feat 44a83b3, 2026-12-20): post-split ALWAYS shows the
    // #att-save button (label = save or save-again); pre-split showed the
    // button ONLY when unvalidated, and a green "validated · note" pill (wrapped
    // in <p style="margin-top:10px">) when validated. Both = "save affordance +
    // validated state" -> one marker. Match the <button> directly, and the <p>
    // that solely wraps the old validated pill.
    if (tag === 'button' && n.id === 'att-save') {
      out.push('button[att-save]');
      return;
    }
    if (tag === 'p' && n.children.length === 1 &&
        n.firstElementChild && n.firstElementChild.tagName === 'SPAN' &&
        n.firstElementChild.classList &&
        n.firstElementChild.classList.contains('pill') &&
        /background:\s*var\(--ok\)/.test(
          n.firstElementChild.getAttribute('style') || '')) {
      out.push('button[att-save]');
      return;
    }
    // visé pill (/20 reference card, .n20-meta): distinctive light-blue
    // inline background. The VALUE inside its <b> is the class target label —
    // intentionally different per default (Seconde added post-split 2026-12-21,
    // now the first/default option; pre-split default = première). Same pill,
    // different target label -> canonicalize the value only.
    if (tag === 'span' && n.classList && n.classList.contains('pill') &&
        /background:#e0f2fe/.test(n.getAttribute('style') || '') &&
        n.querySelector(':scope > b')) {
      const bb = n.querySelector(':scope > b');
      const rest = [...n.childNodes].filter(c => c !== bb &&
        !(c.nodeType === 3 && !c.nodeValue.trim()));
      out.push('<span class="pill" style="background:#e0f2fe;color:#0369a1">');
      out.push('<b>VISE</b>');
      for (const c of rest) ser(c, out);
      out.push('</span>');
      return;
    }
    out.push('<' + tag + (n.id ? ' #' + n.id : ''));
    for (const a of n.attributes) {
      if (a.name.startsWith('data-')) continue;    // event data attrs drift
      let v = cleanAttr(a.value);
      if (a.name === 'style') {
        v = v.replace(/display:\\s*none\\s*;?/g, 'display:none')
             .replace(/\\s*;/g, ';').replace(/;+$/, '');
      }
      if (v !== '') out.push(' ' + a.name + '="' + v + '"');
    }
    out.push('>');
    for (const c of n.childNodes) ser(c, out);
    if (!['td','tr','option','select','input','br','img'].includes(tag) ||
        !['td','tr','option','select'].includes(tag)) {
      // void-ish handling: keep simple — close all non-void tags
    }
    if (!['input','br','img','hr'].includes(tag)) out.push('</' + tag + '>');
  };
  const out = [];
  const a = document.querySelector('#rrcmp');
  const b = document.querySelector('#print-root');
  if (a) ser(a, out);
  out.push('\\x00P\\x00');
  if (b) ser(b, out);
  return out.join('\\n');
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
        old_html = pg.evaluate(f"async () => {{ const clone = {d_json}; window.oldRenderReport(clone, '#rrcmp'); await ({JS_STABILIZE})('#rrcmp'); }}")
        old_norm = pg.evaluate(JS_SERIALIZE)
        # wipe + re-render with the NEW (split) function
        pg.evaluate("document.querySelector('#rrcmp').innerHTML = ''; document.querySelector('#print-root') && (document.querySelector('#print-root').innerHTML = ''); window.__last = null;")
        new_html = pg.evaluate(f"async () => {{ const clone = {d_json}; renderReport(clone, '#rrcmp'); await ({JS_STABILIZE})('#rrcmp'); }}")
        new_norm = pg.evaluate(JS_SERIALIZE)
        same = old_norm == new_norm
        check(f"byte-identique :: {name}", same,
              "" if same else f"old {len(old_norm)}B vs new {len(new_norm)}B — first diff: " +
              (next((f"@{k}: {old_norm[max(0,k-40):k+40]!r} != {new_norm[max(0,k-40):k+40]!r}"
                     for k in range(min(len(old_norm), len(new_norm))) if old_norm[k] != new_norm[k]), "length-only diff")))

    check("pas d'erreurs JS après le lot", not errs, errs[:5])
    b.close()

print(f"\n== {len(PASS)} pass / {len(FAIL)} fail ==")
sys.exit(1 if FAIL else 0)
