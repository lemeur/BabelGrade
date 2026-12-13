#!/usr/bin/env python3
"""P2.8 monstre 3 — byte-equivalence proof: OLD applyI18n (pre-split,
captured from /tmp/i18n_before.js) vs NEW split (i18nGeneric /
i18nSelectsAndChrome / i18nListRepoint / i18nReRenderDynamic + thin
applyI18n composer).

applyI18n mutates the live DOM (attribute sweeps + in-place re-points +
re-renders of open views), so we compare the resulting DOM, not a return
string. For each UI language we load a FRESH page (identical starting DOM
from the live DB), run OLD applyI18n (by swapping the global `applyI18n`
binding to the captured old function) then NEW applyI18n on a second fresh
load, and require documentElement.lang + body.innerHTML to be identical.

All free vars of the old applyI18n (LANG, $$, $, t, LANG_FLAG, kindLabel,
gGrid, the re-render helpers, evRender, ...) resolve to the UNCHANGED app
globals, so this isolates the reorganization of applyI18n itself.

SELF-CONTAINED: the old monolith is extracted at runtime from the pinned
pre-split git commit (88666ff^:static/ui-i18n.js) via tests/_pre_split.py —
no /tmp snapshot, reproducible on every reboot.
Run: /home/tibo/.cache/pwvenv/bin/python tests/test_i18n_split_equivalence.py
(server up on :8090, tests/.credentials present)."""
import sys
sys.path.insert(0, "/home/tibo/babelgrade/tests")
import _testpw as TESTPW
import _pre_split
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8090"
PASS, FAIL = [], []

def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + ((" | " + str(extra)) if extra else ""))

# capture the OLD applyI18n verbatim from the pinned pre-split commit
old_src = _pre_split.git_blob("88666ff^", "static/ui-i18n.js")
oi = old_src.index("function applyI18n(){")
oj = old_src.index("\n/* re-render all dynamic upload", oi)
old_fn = old_src[oi:oj].rstrip()
assert old_fn.startswith("function applyI18n(){") and old_fn.endswith("}")
# sanity: it contains the 5 attribute sweeps + the inherited line + re-renders
for token in ("[data-i18n]", "[data-i18n-suffix]", "[data-i18n-ph]",
              "[data-i18n-aria]", "[data-i18n-title]", "lvl-inherit-title",
              "renderLangMenu()", "renderAssignmentsTable()", "evRender()"):
    assert token in old_fn, f"old applyI18n missing {token!r}"

SNAP = """() => ({
  lang: document.documentElement.lang,
  body: document.body.innerHTML
})"""

def boot(pg, lang):
  # force boot lang so the starting DOM is deterministic
  pg.add_init_script(f"localStorage.setItem('babelgrade-lang','{lang}')")
  pg.goto(BASE, wait_until="networkidle")
  pg.wait_for_selector("#auth-username", state="visible")
  pg.fill("#auth-username", "tibo"); pg.fill("#auth-password", TESTPW.pw())
  pg.click("#auth-login-btn")
  pg.wait_for_selector("#user-chip-wrap:not(.hide)", timeout=20000)
  pg.wait_for_timeout(500)

def stabilize(pg):
    # settle any async re-render / job-chip repaint until body stops changing
    return pg.evaluate("""async () => {
      let a = document.body.innerHTML;
      for (let k=0;k<30;k++){
        await new Promise(r=>setTimeout(r,150));
        const b = document.body.innerHTML;
        if (b===a) break; a=b;
      }
      // The async LLM/STT probe badges repaint AFTER this window ("LLM…" →
      // model name, "STT…" → whisper/base) — normalize them to 'LLM'/'STT'
      // before the snapshot: they are environment state, not i18n output.
      for (const id of ['badge-llm','badge-stt']){
        const el=document.getElementById(id);
        if (el) el.textContent='PROBE';
      }
      return { lang: document.documentElement.lang, body: document.body.innerHTML };
    }""")

with sync_playwright() as pw:
    b = pw.chromium.launch(headless=True)
    for lang in ("fr", "en", "de"):
        errs = []
        # ---- OLD ----
        pg = b.new_page(viewport={"width": 1280, "height": 900})
        pg.on("pageerror", lambda e: errs.append(str(e)))
        boot(pg, lang)
        # install old applyI18n as the global binding, then setLang(lang) to run it
        pg.evaluate("""(fn) => {
          const anon = fn.replace(/^function applyI18n\\s*\\(/, 'function (');
          const oldFn = eval('(' + anon + ')');
          window.applyI18n = oldFn;   // swap the global binding
          setLang('en');              // reset to a clean base lang first
          setLang('%LANG%');          // now the OLD applyI18n runs for the target lang
        }""".replace("%LANG%", lang), old_fn)
        old_snap = stabilize(pg)
        pg.close()

        # ---- NEW ----
        pg = b.new_page(viewport={"width": 1280, "height": 900})
        pg.on("pageerror", lambda e: errs.append(str(e)))
        boot(pg, lang)
        pg.evaluate(f"setLang('en'); setLang('{lang}');")  # NEW applyI18n (already global)
        new_snap = stabilize(pg)
        pg.close()

        same = old_snap == new_snap
        check(f"DOM byte-identique :: lang={lang} (lang attr + body)", same,
              "" if same else (
                  f"lang old={old_snap['lang']} new={new_snap['lang']}; "
                  f"body old {len(old_snap['body'])}B vs new {len(new_snap['body'])}B — first diff: "
                  + (next((f"@{k}:{old_snap['body'][max(0,k-40):k+40]!r}!={new_snap['body'][max(0,k-40):k+40]!r}"
                           for k in range(min(len(old_snap['body']), len(new_snap['body'])))
                           if old_snap['body'][k] != new_snap['body'][k]), "length-only"))))
        check(f"pas d'erreurs JS :: lang={lang}", not errs, errs[:5])
    b.close()

print(f"\n== {len(PASS)} pass / {len(FAIL)} fail ==")
sys.exit(1 if FAIL else 0)
