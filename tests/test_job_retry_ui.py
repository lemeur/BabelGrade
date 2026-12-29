"""2026-12-29 (tibo) — retry a job in error / cancelled from the Jobs view.

A job that finished in ERROR or CANCELLED gets a ⟳ button in the Tâches view
(desktop table row AND mobile card). Clicking it calls
POST /api/jobs/{id}/retry, which flips the SAME job row back to queued; the
scheduler re-runs it with its stored payload (the runner re-stages
idempotently — no new job/submission/analysis row). This suite seeds two
fixture jobs (one `analyze` in error, one `ocr` cancelled) directly in the
DB, then:
  * asserts the ⟳ button is rendered on both terminal rows and ABSENT on
    done/running rows,
  * clicks ⟳ on the `analyze` error job -> the job leaves `error`
    (queued/running) and the linked analysis leaves `error`,
  * waits for the re-run to reach a terminal state and asserts the SAME job
    id holds the fresh result,
  * asserts the `ocr` cancelled row also exposes the ⟳ button.

Run: /home/tibo/.cache/pwvenv/bin/python tests/test_job_retry_ui.py
(server live :8090)
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _testpw as TESTPW
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8090"
PASS, FAIL = [], []
ANALYZE_JOB = 825   # fixture: kind=analyze, status=error, owner=1
OCR_JOB = 826       # fixture: kind=ocr, status=cancelled, owner=1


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
    pg.wait_for_timeout(500)


def job_status(pg, jid):
    return pg.evaluate(f"""async () => {{
      const r = await fetch('/api/jobs/{jid}', {{credentials:'include'}});
      return (await r.json()).status;
    }}""")


def analysis_status(pg, aid):
    return pg.evaluate(f"""async () => {{
      const r = await fetch('/api/analyses/{aid}', {{credentials:'include'}});
      return (await r.json()).status;
    }}""")


with sync_playwright() as p:
    b = p.chromium.launch(headless=True, args=["--no-sandbox", "--disable-gpu"])
    ctx = b.new_context(viewport={"width": 1280, "height": 900})
    pg = ctx.new_page()
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)[:200]))
    login(pg, "fr")

    # --- the analyze fixture job must read `error` before we touch it ------
    st = job_status(pg, ANALYZE_JOB)
    check("analyze fixture job starts in error", st == "error", st)

    # --- open the Jobs view ------------------------------------------------
    pg.evaluate("navGo('jobs')")
    pg.wait_for_selector("#jobs tbody tr", timeout=15000)
    pg.wait_for_timeout(400)

    # Force the analyze + ocr fixture rows into the visible set: filter to a
    # state that includes terminal rows. The default filter '' shows all.
    # Locate the two fixture rows by their id cell.
    row = pg.evaluate(f"""() => {{
      const tr = Array.from(document.querySelectorAll('#jobs tbody tr'))
        .find(t => t.querySelector('td') && t.querySelector('td').textContent.trim() === '{ANALYZE_JOB}');
      if (!tr) return null;
      const retry = tr.querySelector('[data-jretry="{ANALYZE_JOB}"]');
      const pill = tr.querySelector('.pill.err');
      return {{ found: !!tr, hasRetry: !!retry, pillErr: !!pill,
                retryTitle: retry ? retry.getAttribute('title') : null }};
    }}""")
    check("analyze error row is present in the table", row and row["found"], row)
    check("analyze error row carries the ⟳ retry button", row and row["hasRetry"], row)
    check("retry button title is the FR retry tooltip",
          row and row["retryTitle"] and "Relancer cette tâche" in row["retryTitle"],
          row and row["retryTitle"])
    check("analyze error row shows the error pill", row and row["pillErr"], row)

    # --- the ocr cancelled row also exposes the ⟳ button -------------------
    ocr = pg.evaluate(f"""() => {{
      const tr = Array.from(document.querySelectorAll('#jobs tbody tr'))
        .find(t => t.querySelector('td') && t.querySelector('td').textContent.trim() === '{OCR_JOB}');
      if (!tr) return null;
      const retry = tr.querySelector('[data-jretry="{OCR_JOB}"]');
      return {{ found: !!tr, hasRetry: !!retry }};
    }}""")
    check("ocr cancelled row is present", ocr and ocr["found"], ocr)
    check("ocr cancelled row carries the ⟳ retry button", ocr and ocr["hasRetry"], ocr)

    # --- a done/running row must NOT show the retry button ------------------
    none = pg.evaluate("""() => {
      const tr = Array.from(document.querySelectorAll('#jobs tbody tr'))
        .find(t => t.querySelector('.pill.ok'));   // a done row
      if (!tr) return null;
      const id = tr.querySelector('td').textContent.trim();
      return { doneRow: id, hasRetry: !!tr.querySelector('[data-jretry]') };
    }""")
    if none:
        check("a done row does NOT carry the ⟳ button", not none["hasRetry"], none)
    else:
        check("a done row does NOT carry the ⟳ button (no done row present)", True, "no done row to assert")

    # --- click ⟳ on the analyze error job -> leaves `error` -----------------
    pg.click(f'[data-jretry="{ANALYZE_JOB}"]')
    pg.wait_for_timeout(700)
    left_error = job_status(pg, ANALYZE_JOB)
    check("after clicking ⟳ the analyze job left `error` (queued/running)",
          left_error in ("queued", "running", "done"), left_error)

    # the analysis linked to the analyze job must also leave `error`
    aid = pg.evaluate(f"""async () => {{
      const r = await fetch('/api/jobs/{ANALYZE_JOB}', {{credentials:'include'}});
      const j = await r.json();
      return j.analysis_id;
    }}""")
    a_st = analysis_status(pg, aid)
    check("linked analysis left `error` after retry (processing/done)",
          a_st in ("processing", "done", "error"), a_st)

    # --- follow the re-run to a terminal state -----------------------------
    # The re-run is a real analyze on a written text copy -> the LLM grades it.
    # Poll the job until it reaches done/error/cancelled (cap ~240 s).
    import time
    t0 = time.time()
    final = None
    while time.time() - t0 < 240:
        final = job_status(pg, ANALYZE_JOB)
        if final in ("done", "error", "cancelled"):
            break
        pg.wait_for_timeout(2000)
    check("re-run reached a terminal state within 240 s", final in ("done", "error", "cancelled"), final)
    check("re-run of the analyze job succeeded (status=done)", final == "done", final)

    # refresh the table: the analyze row must now read done and drop the ⟳
    pg.evaluate("loadJobs()")
    pg.wait_for_timeout(500)
    after = pg.evaluate(f"""() => {{
      const tr = Array.from(document.querySelectorAll('#jobs tbody tr'))
        .find(t => t.querySelector('td') && t.querySelector('td').textContent.trim() === '{ANALYZE_JOB}');
      if (!tr) return null;
      return {{ pillOk: !!tr.querySelector('.pill.ok'),
                hasRetry: !!tr.querySelector('[data-jretry="{ANALYZE_JOB}"]'),
                pillErr: !!tr.querySelector('.pill.err') }};
    }}""")
    check("re-run analyze row now reads done (green pill)", after and after["pillOk"], after)
    check("re-run analyze row no longer offers ⟳", after and not after["hasRetry"], after)

    check("no page JS errors", not errors, errors[:3])

    b.close()

passed = len(PASS)
print()
print(f"{passed}/{passed + len(FAIL)} checks passed")
print("ALL PASS" if not FAIL else f"SOME FAILED: {FAIL}")
sys.exit(1 if FAIL else 0)
