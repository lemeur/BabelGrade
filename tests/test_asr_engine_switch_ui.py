"""Live E2E: AI settings modal — ASR engine switch (2027-01-02).

The oral-transcription worker (Whisper local vs a remote TinyASR service)
is selected in the ⚙ Paramètres → "Paramètres IA" modal, next to the LLM
server/model selectors. This suite drives that block:

  1. The modal exposes the ASR section (title + engine select + TinyASR
     URL field + probe button).
  2. The engine select lists BOTH engines (whisper + tinyasr); the active
     one is flagged.
  3. Picking TinyASR POSTs /api/jobs/asr and the API reflects it; the
     TinyASR URL field round-trips a new base URL through
     /api/jobs/asr/url.
  4. "Check connection" shows the probe result box.
  5. The original engine + URL are restored at the end (the suite must not
     leave the live deployment pointed at a different worker).

The probe outcome (✓ reachable / ✕ unreachable) is asserted on VISIBILITY
only, so the suite passes whether or not the TinyASR service at the
configured URL is actually up.

Run:  /home/tibo/.cache/pwvenv/bin/python tests/test_asr_engine_switch_ui.py
"""
import _testpw as TESTPW
import sys
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8090"
PASS, FAIL = [], []


def check(n, c, x=""):
    (PASS if c else FAIL).append(n)
    print(("PASS " if c else "FAIL ") + n + (f" | {x}" if x and not c else ""))


def login(pg, lang="fr"):
    pg.add_init_script(f"localStorage.setItem('babelgrade-lang','{lang}')")
    pg.goto(BASE, wait_until="networkidle")
    pg.wait_for_selector("#auth-username", state="visible")
    pg.fill("#auth-username", TESTPW.USERNAME)
    pg.fill("#auth-password", TESTPW.pw())
    pg.click("#auth-login-btn")
    pg.wait_for_selector("#user-chip-wrap:not(.hide)", timeout=20000)


with sync_playwright() as pw:
    ctx = pw.chromium.launch(headless=True).new_context(
        viewport={"width": 1280, "height": 800}, locale="fr-FR")
    pg = ctx.new_page()
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)[:200]))
    login(pg)

    # API calls through the BROWSER context (shares the session cookie).
    def get_json(path):
        return pg.request.get(BASE + path, timeout=30_000).json()

    def post_json(path, body):
        return pg.request.post(BASE + path, data=body,
                               headers={"Content-Type": "application/json"},
                               timeout=30_000).json()

    # --- capture the initial state (restore it at the end) ---------------
    initial = get_json("/api/jobs/asr")
    init_engine = initial["default"]["id"]
    init_url = initial["default"]["tinyasr_url"]

    # 1. open the modal: ⚙ Paramètres menu → « Paramètres IA »
    # (the Data menu is hidden on Home — navigate to a list view first)
    pg.evaluate("navGo('jobs')")
    pg.wait_for_selector("#jobs", state="visible", timeout=8000)
    pg.click("#menu-data-btn")
    pg.wait_for_selector("#menu-data:not(.hide)", timeout=5000)
    check("menu shows the Paramètres IA entry",
          pg.locator("#menu-data [data-act=ai]").count() == 1)
    pg.click("#menu-data [data-act=ai]")
    pg.wait_for_selector("#ai-overlay:not(.hide)", timeout=5000)

    # 2. the ASR section is present with all its controls
    check("ASR section title renders",
          pg.locator('#ai-overlay [data-i18n="ai.asr.title"]')
          .count() == 1)
    check("engine select present",
          pg.locator("#asr-engine").count() == 1)
    check("TinyASR URL field present",
          pg.locator("#asr-tinyasr-url").count() == 1)
    check("probe button present",
          pg.locator("#asr-probe-btn").count() == 1)

    # the engine select is populated from /api/jobs/asr (2 engines); the
    # active one carries the ✓ marker.
    pg.wait_for_function(
        "() => document.querySelector('#asr-engine') && "
        "document.querySelector('#asr-engine').options.length >= 2",
        timeout=15000)
    n_opts = pg.evaluate(
        "() => document.querySelector('#asr-engine').options.length")
    check("engine select lists both engines", n_opts >= 2, str(n_opts))
    opt_vals = pg.evaluate(
        "Array.from(document.querySelector('#asr-engine').options)"
        ".map(o=>o.value)")
    check("engine options are whisper + tinyasr",
          set(opt_vals) == {"whisper", "tinyasr"}, str(opt_vals))

    # the service-only controls (URL field + probe) are HIDDEN while the
    # active worker is whisper local (in-process: nothing to point at).
    def svc_visible():
        return pg.evaluate(
            "() => document.querySelector('#asr-service-controls')"
            ".offsetParent !== null")
    if init_engine == "whisper":
        check("whisper default hides the service URL + probe",
              pg.locator("#asr-service-controls").count() == 1
              and not svc_visible())
    else:
        check("service default shows the service URL + probe",
              svc_visible())

    # 3. pick the API service → API reflects it, service controls appear
    pg.select_option("#asr-engine", "tinyasr")
    pg.wait_for_function(
        "() => fetch('/api/jobs/asr').then(r=>r.json())"
        ".then(d=>d.default.id==='tinyasr')", timeout=15000)
    state = get_json("/api/jobs/asr")
    check("picking the service persists (API)",
          state["default"]["id"] == "tinyasr", str(state["default"]["id"]))
    check("service now flagged active in the select",
          pg.evaluate(
              "() => [...document.querySelector('#asr-engine')"
              ".options].find(o=>o.value==='tinyasr').textContent")
          .startswith("✓"))
    pg.wait_for_function(
        "() => document.querySelector('#asr-service-controls')"
        ".offsetParent !== null", timeout=10000)
    check("service URL + probe now shown", svc_visible())

    # change the service URL → API reflects it (round-trip)
    new_url = "http://127.0.0.1:9999"
    pg.fill("#asr-tinyasr-url", new_url)
    pg.dispatch_event("#asr-tinyasr-url", "change")
    pg.wait_for_function(
        "() => fetch('/api/jobs/asr').then(r=>r.json())"
        ".then(d=>d.default.tinyasr_url==='%s')" % new_url, timeout=15000)
    state = get_json("/api/jobs/asr")
    check("URL change persists (API)",
          state["default"]["tinyasr_url"] == new_url,
          state["default"]["tinyasr_url"])

    # 4. probe shows the result box (visible regardless of reachability).
    #    The button paints the "…" in-progress sentinel synchronously then
    #    fills the result asynchronously, so wait until it settles past "…".
    pg.click("#asr-probe-btn")
    pg.wait_for_function(
        "() => {const b=document.querySelector('#asr-probe-result');"
        "return b && !b.classList.contains('hide') && b.innerText.trim()!=='…';}",
        timeout=15000)
    probe_txt = pg.locator("#asr-probe-result").inner_text().strip()
    check("probe result box is populated", len(probe_txt) > 0,
          probe_txt[:60])
    check("probe result reports the configured URL",
          new_url in probe_txt or "http" in probe_txt, probe_txt[:60])

    # --- restore the original engine + URL ------------------------------
    post_json("/api/jobs/asr/url", {"url": init_url})
    if init_engine in ("whisper", "tinyasr"):
        post_json("/api/jobs/asr", {"engine": init_engine})
    else:
        post_json("/api/jobs/asr", {"engine": None})
    pg.evaluate("asrLoad()")
    final = get_json("/api/jobs/asr")
    check("original engine restored",
          final["default"]["id"] == init_engine,
          "%s -> %s" % (init_engine, final["default"]["id"]))
    check("original URL restored",
          final["default"]["tinyasr_url"] == init_url,
          "%s -> %s" % (init_url, final["default"]["tinyasr_url"]))

    # close the modal (Esc)
    pg.keyboard.press("Escape")
    pg.wait_for_selector("#ai-overlay.hide", state="hidden", timeout=5000)

    # page errors: none that mention our module
    fatal = [e for e in errors if "asr" in e.lower()
             or "asrLoad" in e or "asr-engine" in e]
    check("no page errors referencing the ASR switch", not fatal,
          "; ".join(fatal[:3]))

    ctx.close()

print("\n%d passed, %d failed" % (len(PASS), len(FAIL)))
if FAIL:
    print("FAILED:", FAIL)
    sys.exit(1)
print("OK")
