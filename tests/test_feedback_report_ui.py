"""feat/feedback-report-pdf (2026-12-30) — LIVE Playwright check of the
student FEEDBACK REPORT editor, against a running server on :8090.

Two entry points are verified:

  * LIVE REPORT — the 📄 button in renderActionsCard (data-fr-open) after a
    run. The LLM is NOT called: /api/analyze/stream is intercepted via
    pg.route with a deterministic mock result (fake analysis id 4242, no DB
    row), and the /feedback-report GET/PUT for that id are mocked too — so
    this path proves the UI wiring (button, modal prefill, edit + save,
    bullet add/delete, PUT body shape) without a real model.
  * HISTORY DETAIL — the SAME button re-created by ui-history.js's
    3-block re-serialisation (it re-builds its own actions row via
    innerHTML, so a button living only in renderActionsCard is silently
    lost there — the exact regression class that hit the translate button
    in 2026-12-29). This path runs against a REAL attestation analysis in
    the live DB: the real owner-scoped GET prefill, a real PUT save, a real
    DELETE reset (which also restores the fixture to its prefill state),
    the window.open of the .pdf export URL, and a real .pdf fetch
    (application/pdf, %PDF magic) through the browser context cookie.

Run:  /home/tibo/.cache/pwvenv/bin/python tests/test_feedback_report_ui.py
Live server on :8090 required; login tibo/<tests/.credentials>; lang FR.
"""
import json
import sys

import _testpw as TESTPW
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8090"
FAILED = []
FAKE_AID = 4242          # live-report path (no DB row — mocked endpoints)


def check(cond, label, extra=""):
    print(("PASS " if cond else "FAIL ") + label
          + ((" | " + str(extra)) if (extra and not cond) else ""))
    if not cond:
        FAILED.append(label)


def sse(payloads):
    out = []
    for ev, d in payloads:
        out.append("event: " + ev + "\ndata: " +
                   json.dumps(d, ensure_ascii=False) + "\n\n")
    return "".join(out)


def main():
    with sync_playwright() as p:
        b = p.chromium.launch(args=["--no-sandbox"])
        ctx = b.new_context(viewport={"width": 1280, "height": 900})
        ctx.add_init_script("localStorage.setItem('babelgrade-lang','fr')")
        pg = ctx.new_page()
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)[:200]))

        pg.goto(BASE + "/", wait_until="networkidle")
        pg.wait_for_timeout(400)
        if pg.evaluate(
                "document.querySelector('#auth-login-form') && "
                "!document.querySelector('#auth-login-form').classList.contains('hide')"):
            pg.fill("#auth-username", "tibo")
            pg.fill("#auth-password", TESTPW.pw())
            pg.click("#auth-login-btn")
            pg.wait_for_selector("#user-chip-wrap:not(.hide)", timeout=20000)
        pg.wait_for_timeout(800)
        pg.evaluate("pieClose()")

        # ---- a real attestation rubric for realistic mock grids ----------
        rub = pg.request.get(BASE + "/api/rubrics/att-exp-ecrite").json()
        crit_names = [c["name"] for c in rub.get("criteria", [])]
        check(bool(crit_names), "live rubric att-exp-ecrite has criteria",
              crit_names)

        # ---- a REAL graded att-exp-ecrite analysis for the history path --
        rows = pg.request.get(BASE + "/api/analyses").json() or []
        real_aid = None
        prose_aid = None
        for row in rows:
            if not row.get("overall_level"):
                continue
            det = pg.request.get(f"{BASE}/api/analyses/{row['analysis_id']}").json()
            if det.get("rubric_id") != "att-exp-ecrite":
                continue
            if not (det.get("attestation") or {}).get("breakdown"):
                continue
            m = det.get("matrix") or {}
            if not m:
                continue
            if real_aid is None:
                real_aid = row["analysis_id"]     # first usable candidate
            exec_s = (m.get("executive_summary") or "").strip()
            fb = m.get("student_feedback")
            comment = (fb.get("comment") or "").strip() if isinstance(fb, dict) else ""
            if exec_s or comment:
                prose_aid = row["analysis_id"]    # prefer one with real prose
                break
        check(real_aid, "live DB has a graded att-exp-ecrite analysis "
                        "with a matrix + breakdown", [r.get("analysis_id")
                                                      for r in rows[:5]])
        if prose_aid:
            real_aid = prose_aid
        if not real_aid:
            b.close()
            print("\n" + str(len(FAILED)) + " FAILED")
            sys.exit(1)

        # ---- the real prefill (what the UI must display) -----------------
        prefill = pg.request.get(
            f"{BASE}/api/analyses/{real_aid}/feedback-report").json()
        check(prefill.get("executive_summary") or prefill.get("feedback"),
              "real GET feedback-report returns a usable prefill",
              json.dumps(prefill)[:200])
        pre_exec = prefill.get("executive_summary") or ""
        pre_grid = prefill.get("grid") or {}

        # ---- mock payloads for the live-report (fake) path ---------------
        def fake_report_payload():
            return {
                "id": FAKE_AID, "submission_id": 1,
                "data": {
                    "executive_summary": "MOCK EXEC SUMMARY.",
                    "overall_level": "B1", "versus_target": "meets",
                    "confidence": "high", "strong_points": [],
                    "areas_for_improvement": [],
                    "rubric_mapping": [
                        {"criterion": n, "suggested_level": "B1",
                         "justification": "x", "evidence": ["y"]}
                        for n in crit_names],
                    "student_feedback": {"key_success": "a",
                                         "target_area": "b",
                                         "comment": "Mock comment."},
                },
                "ai_data": None, "aiMode": None, "aiAt": None,
                "parsed": True, "raw": "", "warnings": [], "fluency": None,
                "transcript": None, "transcript_correction": None,
                "transcript_mode": None, "annotations": [],
                "attestation": {"score": 30, "score_max": 120,
                                "modalite": "expression", "attestation": "B1",
                                "breakdown": [
                                    {"criterion": n, "level": "B1",
                                     "points": 5} for n in crit_names],
                                "unmapped": []},
                "validated": False, "note20": None, "report_lang": "fr",
                "rubric_id": "att-exp-ecrite", "rubric_name": rub.get("name"),
            }

        fake_prefill = {
            "executive_summary": "MOCK EXEC PRE-FILL.",
            "feedback": "MOCK FEEDBACK PRE-FILL.",
            "strong_points": ["Lexique · B1: rich adjectives"],
            "areas_for_improvement": [
                "Morphosyntax: article agreement slips"],
            "lang": "fr", "updated_at": None,
            "grid": {"modalite": "expression", "level": "B1", "score": 30,
                     "score_max": 120,
                     "rows": [{"criterion": n, "level": "B1", "points": 5}
                               for n in crit_names]},
            "context": {"student": "Camille Blanc",
                        "classroom": "26/27-LMY-8", "assignment": "",
                        "title": "", "target_level": "", "date": "2026-12-30"},
        }

        analyze_bodies, fake_put, fake_del = [], [], []

        def r_analyze(route):
            if route.request.method != "POST":
                return route.continue_()
            analyze_bodies.append(route.request.post_data)
            return route.fulfill(status=200,
                                 content_type="text/event-stream",
                                 body=sse([("meta", {}),
                                           ("result", fake_report_payload()),
                                           ("done", {"status": "done"})]))

        # GET/PUT/DELETE on the fake id — all mocked (no DB row exists).
        pg.route("**/api/analyze/stream", r_analyze)

        def r_fake_route(route):
            if route.request.method == "GET":
                return route.fulfill(status=200,
                                     content_type="application/json",
                                     body=json.dumps(
                                         fake_prefill, ensure_ascii=False))
            if route.request.method == "PUT":
                fake_put.append(route.request.post_data)
                return route.fulfill(status=200,
                                     content_type="application/json",
                                     body=json.dumps(fake_prefill))
            fake_del.append(route.request.method)
            return route.fulfill(status=200,
                                 content_type="application/json",
                                 body=json.dumps({"cleared": True}))

        pg.route(f"**/api/analyses/{FAKE_AID}/feedback-report", r_fake_route)

        # ===================================================================
        # PATH A — live report (mocked analyze pipeline, fake analysis id)
        # ===================================================================
        pg.evaluate("goEvaluate()")
        pg.evaluate("""() => { const s=document.getElementById('assignment');
            const o=[...s.options].find(o=>o.value!==''); s.value=o.value;
            s.dispatchEvent(new Event('change',{bubbles:true})); }""")
        pg.wait_for_timeout(400)
        pg.evaluate("setMMode('copy','text')")
        pg.fill("#written-text",
                "It was a nice day and we went to the park together.")
        pg.select_option("#rubric", "att-exp-ecrite")
        pg.evaluate("""() => { const c=document.querySelector('.card.an-actions');
            c.classList.remove('cta-waiting'); c.style.display='flex'; }""")
        pg.click("#run")
        pg.wait_for_selector(f"#report [data-fr-open=\"{FAKE_AID}\"]",
                             timeout=20000)
        check(len(analyze_bodies) >= 1, "A: POST /api/analyze/stream fired")

        fr_live = pg.evaluate(
            """() => { const b=document.querySelector('#report [data-fr-open]');
              return b?{text:b.textContent.trim(),
                        aid:b.getAttribute('data-fr-open')}:null; }""")
        check(fr_live and fr_live["aid"] == str(FAKE_AID),
              "A: live report actions card exposes the 📄 button "
              f"(data-fr-open={FAKE_AID})", fr_live)
        check(fr_live and "Rapport de feedback" in fr_live["text"],
              "A: button reads in the interface language (fr)", fr_live)

        pg.click(f"#report [data-fr-open=\"{FAKE_AID}\"]")
        pg.wait_for_selector("#fr-overlay:not(.hide)", timeout=10000)
        modal = pg.evaluate("""() => {
          const exec=document.getElementById('fr-exec');
          const fb=document.getElementById('fr-feedback');
          return {
            exec: exec?exec.value:null,
            fb: fb?fb.value:null,
            strong: [...document.querySelectorAll(
                      '[data-fr-list="strong_points"] .fr-bullet-text')]
                      .map(e=>e.textContent),
            areas: [...document.querySelectorAll(
                     '[data-fr-list="areas_for_improvement"] .fr-bullet-text')]
                     .map(e=>e.textContent),
            gridRows: document.querySelectorAll('.fr-grid-table tbody tr').length,
            gridLevels: [...document.querySelectorAll(
                          '.fr-grid-table tbody td:nth-child(2)')]
                          .map(e=>e.textContent),
            lang: (document.getElementById('fr-lang')||{}).value||null,
            ctx: (document.querySelector('.fr-ctx')||{}).textContent||'' };
        }""")
        check(modal["exec"] == "MOCK EXEC PRE-FILL.",
              "A: exec summary pre-filled in the modal", modal["exec"])
        check(modal["fb"] == "MOCK FEEDBACK PRE-FILL.",
              "A: feedback pre-filled in the modal", modal["fb"])
        check(modal["strong"] == ["Lexique · B1: rich adjectives"],
              "A: strong points bullets pre-filled", modal["strong"])
        check(modal["areas"] == ["Morphosyntax: article agreement slips"],
              "A: areas bullets pre-filled", modal["areas"])
        check(modal["gridRows"] == len(crit_names),
              "A: read-only grid renders one row per rubric criterion "
              f"(got {modal['gridRows']}, want {len(crit_names)})")
        check(any("B1" in (lv or "") for lv in modal["gridLevels"]),
              "A: grid shows the attestation level B1", modal["gridLevels"])
        check(modal["lang"] == "fr", "A: lang selector defaults to fr",
              modal["lang"])
        check("Camille Blanc" in modal["ctx"]
              and "26/27-LMY-8" in modal["ctx"],
              "A: context header line shows student · class · date",
              modal["ctx"])

        # ---- edit + add + delete, then save -----------------------------
        pg.fill("#fr-exec", "EDITED SUMMARY BY TEACHER.")
        pg.evaluate("document.getElementById('fr-lang').value='en'")
        pg.click('[data-fr-add="strong_points"]')
        pg.locator('[data-fr-list="strong_points"] .fr-bullet-text').last.fill(
            "Added point from the teacher")
        pg.click('[data-fr-list="areas_for_improvement"] [data-fr-del="0"]')
        pg.click("#fr-save")
        pg.wait_for_selector("#fr-overlay.hide", state="hidden", timeout=15000)
        pg.wait_for_timeout(700)
        check(len(fake_put) == 1, "A: save fired exactly one PUT",
              len(fake_put))
        if fake_put:
            body = json.loads(fake_put[0])
            check(body.get("executive_summary") == "EDITED SUMMARY BY TEACHER.",
                  "A: PUT body carries the edited exec summary",
                  body.get("executive_summary"))
            check(body.get("feedback") == "MOCK FEEDBACK PRE-FILL.",
                  "A: PUT body carries the untouched feedback field",
                  body.get("feedback"))
            check(body.get("strong_points") ==
                  ["Lexique · B1: rich adjectives",
                   "Added point from the teacher"],
                  "A: PUT body carries add + keep on strong_points",
                  body.get("strong_points"))
            check(body.get("areas_for_improvement") == [],
                  "A: PUT body reflects the deleted area bullet",
                  body.get("areas_for_improvement"))
            check(body.get("lang") == "en", "A: PUT body carries lang=en",
                  body.get("lang"))
        check(pg.evaluate(
            "document.getElementById('fr-overlay').classList.contains('hide')"),
            "A: modal closed after save")
        check(pg.evaluate("""() => [...document.querySelectorAll('.toast')]
              .some(e=>e.textContent.indexOf('enregistré')>=0)"""),
            "A: save toast shown (fr 'enregistré')")

        # ---- re-open: reset to the AI prefill ---------------------------
        pg.click(f"#report [data-fr-open=\"{FAKE_AID}\"]")
        pg.wait_for_selector("#fr-overlay:not(.hide)", timeout=10000)
        pg.click("#fr-reset")
        pg.wait_for_timeout(900)
        check(len(fake_del) == 1, "A: reset fired exactly one DELETE",
              len(fake_del))
        exec_now = pg.evaluate(
            "document.getElementById('fr-exec') ? "
            "document.getElementById('fr-exec').value : null")
        check(exec_now == "MOCK EXEC PRE-FILL.",
              "A: modal re-opened on the AI prefill after reset", exec_now)

        # ---- PDF button: window.open with the .pdf URL -------------------
        pg.evaluate("""() => { window.__frOpen=null;
            const old=window.open;
            window.open=function(u,t){ window.__frOpen={u:u,t:t}; return null; };
        }""")
        pg.click("#fr-pdf")
        pg.wait_for_timeout(300)
        opened = pg.evaluate("window.__frOpen")
        check(opened and opened["u"].endswith(
              f"/api/analyses/{FAKE_AID}/feedback-report.pdf"),
              "A: PDF button opens the .pdf route in a new tab", opened)
        check(opened and opened["t"] == "_blank",
              "A: PDF opens in _blank", opened)
        pg.click("#fr-cancel")

        # ===================================================================
        # PATH B — history detail (REAL backend, real analysis)
        # ===================================================================
        pg.goto(f"{BASE}/#history/{real_aid}", wait_until="networkidle")
        pg.wait_for_selector(f'#hist-report [data-fr-open="{real_aid}"]',
                             timeout=20000)
        hist_btn = pg.evaluate(
            """() => { const b=document.querySelector(
                        '#hist-report [data-fr-open]');
              return b?{text:b.textContent.trim(),
                        aid:b.getAttribute('data-fr-open')}:null; }""")
        check(hist_btn and hist_btn["aid"] == str(real_aid),
              f"B: history detail exposes the 📄 button (data-fr-open="
              f"{real_aid}) — survives the 3-block re-serialisation",
              hist_btn)
        check(hist_btn and "Rapport de feedback" in hist_btn["text"],
              "B: history button reads in the interface language (fr)",
              hist_btn)

        pg.click(f"#hist-report [data-fr-open=\"{real_aid}\"]")
        pg.wait_for_selector("#fr-overlay:not(.hide)", timeout=10000)
        real_exec = pg.evaluate("document.getElementById('fr-exec') ? "
                                "document.getElementById('fr-exec').value : null")
        check(real_exec == pre_exec,
              "B: modal exec = the REAL prefill from the stored matrix "
              "(owner-scoped GET)", (real_exec or "")[:80])
        real_rows = pg.evaluate(
            "document.querySelectorAll('.fr-grid-table tbody tr').length")
        check(real_rows == len(pre_grid.get("rows") or []),
              "B: real grid renders the validated breakdown rows",
              f"got {real_rows}, want {len(pre_grid.get('rows') or [])}")
        real_lvl = pg.evaluate(
            "(function(){var els=document.querySelectorAll("
            "'.fr-grid-table tbody td:nth-child(2) .level');"
            "return els.length?els[0].textContent:null})()")
        check(real_lvl and pre_grid.get("level") in real_lvl,
              "B: real grid shows the validated level",
              f"got {real_lvl!r}, want {pre_grid.get('level')!r}")

        # ---- real save, then real reset (restores the fixture) ----------
        pg.fill("#fr-exec", "LIVE TEST EDIT — will be reset.")
        pg.click("#fr-save")
        pg.wait_for_timeout(900)
        check(pg.evaluate(
            "document.getElementById('fr-overlay').classList.contains('hide')"),
            "B: modal closed after the real save")
        after = pg.request.get(
            f"{BASE}/api/analyses/{real_aid}/feedback-report").json()
        check(after.get("executive_summary") == "LIVE TEST EDIT — will be reset.",
              "B: PUT persisted on the real server (GET serves it back)",
              (after.get("executive_summary") or "")[:60])
        check(bool(after.get("updated_at")), "B: saved report has updated_at")

        pg.click(f"#hist-report [data-fr-open=\"{real_aid}\"]")
        pg.wait_for_selector("#fr-overlay:not(.hide)", timeout=10000)
        pg.click("#fr-reset")
        pg.wait_for_timeout(900)
        restored = pg.request.get(
            f"{BASE}/api/analyses/{real_aid}/feedback-report").json()
        check(restored.get("executive_summary") == pre_exec,
              "B: DELETE reset the report back to the AI prefill "
              "(fixture restored)", (restored.get("executive_summary") or "")[:60])

        # ---- real PDF export through the browser cookie -----------------
        pdf = pg.request.get(
            f"{BASE}/api/analyses/{real_aid}/feedback-report.pdf")
        check(pdf.status == 200
              and pdf.headers.get("content-type") == "application/pdf",
              "B: real .pdf export -> 200 application/pdf",
              f"{pdf.status} {pdf.headers.get('content-type')}")
        check(pdf.body()[:4] == b"%PDF", "B: real .pdf starts with %PDF")
        check("attachment" in (pdf.headers.get("content-disposition") or ""),
              "B: .pdf sent as an attachment download",
              pdf.headers.get("content-disposition"))

        check(not errs, "no page JS errors", errs[:3])

        b.close()

    print(f"\n{'ALL PASS' if not FAILED else str(len(FAILED)) + ' FAILED'} "
          f"({len(FAILED)} failures)")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()
