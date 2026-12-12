#!/usr/bin/env python3
"""P2.8 monstre 2 — byte-equivalence proof: OLD evRender (pre-split) vs NEW
split (evCenterCard/evSideCard/evEmptyCol/evPortrait/evPaintAiPanel +
composer). Both run in the LIVE app page at 3 viewports (wide/cols/port)
with a deterministic matchMedia stub; the full #eval DOM is compared.
EVAL is constructed by hand (mirroring openEval's construction) so the
render is deterministic and we call window.__oldEvRender() vs the new
evRender() directly — no openEval scope-resolution subtlety.
Old evRender text is extracted verbatim at runtime from the pinned pre-split
git commit (4066dfb^:static/ui-evaluator.js) via tests/_pre_split.py — no
/tmp snapshot, reproducible on every reboot. All its free vars (EVAL, $,
gName, t, esc, evTotal, evLevelDesc, evSynth, evDiffPhrases, gGap, evWide,
evPort, evMode, CEFR_ORDER, PTS, evSyncAiBtn, evSetAiPanel, _evWasMode)
resolve to the unchanged app globals."""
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
LV = ['A1', 'A2', 'B1', 'B2', 'C1', 'C2']

def crits_map():
    m = {}
    for c in CRITS:
        levels = {lv: "descripteur %s de %s" % (lv, c) for lv in LV}
        gaps = {lv: {"up": "gap up " + lv, "down": "gap down " + lv} for lv in LV}
        m[c] = {"levels": levels, "gaps": gaps}
    return m

def ai_map():
    ai_lv = {CRITS[0]: "B1", CRITS[1]: "B2", CRITS[2]: "B2", CRITS[3]: "B1"}
    return {c: {"ai": ai_lv[c], "justification": f"justif IA {c}",
                "evidence": [f"[02:0{i}] preuve IA {i}"]}
            for i, c in enumerate(CRITS)}

def eval_obj(mode_unused, cur=0, chosen=None):
    chosen = chosen or ['B1', 'B2', 'B1', '']
    return {
        "open": True, "id": "482", "rubricId": "att-exp-ecrite",
        "scope": None, "card": None,
        "crits": crits_map(), "ai": ai_map(),
        "rows": [{"name": c, "sel": None} for c in CRITS],
        "chosen": chosen, "cur": cur, "aiOpen": False,
        "hasAi": True, "rubricCache": None, "startSel": ["", "", "", ""],
        "exitPending": False,
    }

def mm_stub(mode):
    wide = mode in ("wide",)
    coarse = mode == "port"
    fine = not coarse
    return ("""(q) => {
      const w = q.includes('(min-width:900px)');
      const c = q.includes('(pointer:coarse)');
      const f = q.includes('pointer:fine');
      let m;
      if (w) m = __WIDE__;
      else if (c) m = __COARSE__;
      else if (f) m = __FINE__;
      else m = false;
      return { matches: m, media: q,
        addEventListener(){}, removeEventListener(){},
        addListener(){}, removeListener(){}, onchange: null,
        dispatchEvent(){ return true; } };
    }""".replace("__WIDE__", json.dumps(wide))
        .replace("__COARSE__", json.dumps(coarse))
        .replace("__FINE__", json.dumps(fine)))

SNAP = """() => {
  const r = sel => { const n = document.querySelector(sel); return n ? n.outerHTML : ''; };
  return r('#ev-cols') + '\\x00C\\x00' + r('#ev-crit-name') + '\\x00C\\x00'
       + r('#ev-score-hdr') + '\\x00C\\x00' + r('#ev-chips') + '\\x00C\\x00'
       + r('#ev-hint-inline') + '\\x00C\\x00' + r('#ev-ai-title') + '\\x00C\\x00'
       + r('#ev-ai-just') + '\\x00C\\x00' + r('#ev-ai-ev');
}"""

old_src = _pre_split.git_blob("4066dfb^", "static/ui-evaluator.js")
oi = old_src.index("function evRender(){")
oj = old_src.index("\nfunction evPick", oi)
old_evrender = old_src[oi:oj].rstrip()
assert old_evrender.count("const mk=") == 1 and old_evrender.startswith("function evRender(){")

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

    pg.evaluate("""(fn) => {
      const anon = fn.replace(/^function evRender\\s*\\(/, 'function (');
      window.__oldEvRender = eval('(' + anon + ')');
      window.__newEvRender = window.evRender;  // the NEW split, captured at boot
    }""", old_evrender)
    check("old + new evRender injectés",
          pg.evaluate("typeof window.__oldEvRender==='function' && typeof window.__newEvRender==='function'"))

    scenarios = [
        ("wide, cur=0 (centre B1)", "wide", 0, ['B1', 'B2', 'B1', '']),
        ("wide, cur=1 (centre B2)", "wide", 1, ['B1', 'B2', 'B1', '']),
        ("wide, cur=3 (centre vide → fallback IA B1)", "wide", 3, ['B1', 'B2', 'B1', '']),
        ("cols, cur=0 (3-col)", "cols", 0, ['B1', 'B2', 'B1', '']),
        ("port, cur=0 (grille 3x2)", "port", 0, ['B1', 'B2', 'B1', '']),
        ("wide, tous niveaux vides", "wide", 0, ['', '', '', '']),
    ]
    for label, mode, cur, chosen in scenarios:
        ev = eval_obj(mode, cur, chosen)
        ev_json = json.dumps(ev, ensure_ascii=False)
        stub = mm_stub(mode)
        # OLD: build EVAL, show #eval, run old evRender, snap
        pg.evaluate(f"(ev) => {{ EVAL = ev; window.matchMedia = ({stub});"
                    f" document.querySelector('#eval').hidden = false; window.__oldEvRender(); }}", ev)
        old_snap = pg.evaluate(SNAP)
        pg.evaluate("() => { EVAL = null; document.querySelector('#eval').hidden = true; }")
        # NEW: rebuild identical EVAL, run new evRender, snap
        pg.evaluate(f"(ev) => {{ EVAL = ev; window.matchMedia = ({stub});"
                    f" document.querySelector('#eval').hidden = false; window.__newEvRender(); }}", ev)
        new_snap = pg.evaluate(SNAP)
        pg.evaluate("() => { EVAL = null; document.querySelector('#eval').hidden = true; }")
        same = old_snap == new_snap
        check(f"byte-identique :: {label}", same,
              "" if same else f"old {len(old_snap)}B vs new {len(new_snap)}B — first diff: " +
              (next((f"@{k}:{old_snap[max(0,k-50):k+50]!r}!={new_snap[max(0,k-50):k+50]!r}"
                     for k in range(min(len(old_snap), len(new_snap))) if old_snap[k] != new_snap[k]),
                   "length-only")))
    check("pas d'erreurs JS après le lot", not errs, errs[:6])
    b.close()

print(f"\n== {len(PASS)} pass / {len(FAIL)} fail ==")
sys.exit(1 if FAIL else 0)
