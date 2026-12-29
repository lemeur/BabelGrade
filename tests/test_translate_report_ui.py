"""feat-eval-language (2026-12-29) — LIVE Playwright check of the report-
language selector + the "Translate the report" flow, against a running server
on :8090. The LLM is NOT called: every request the app would send to the model
is intercepted via pg.route and answered with a deterministic mock, so the
test proves the UI wiring + the user-facing behaviour without a real model and
without touching the LLM profile / DB (no repoint of the live server needed).

Covered (user-facing contract):
  * Feature 1 — the "Report language" selector (#report-lang) in the CTA band
    defaults to the ACTIVE INTERFACE LANGUAGE on boot, and its value (not LANG)
    is sent as ui_language on the analyze/stream POST.
  * Feature 2 — the report actions card exposes the 🌐 "Traduire le rapport"
    button; clicking it opens the #translate-overlay modal listing every target
    language with the interface language tagged ("Langue"); picking a target
    fires POST /api/analyses/{id}/translate-report {ui_language} and follows the
    job; when the (mocked) translation lands with a report_lang different from
    the interface language, the report re-renders and the "Rapport en …" pill
    appears in the exec card.

Run:  /home/tibo/.cache/pwvenv/bin/python tests/test_translate_report_ui.py
Live server on :8090 required; login tibo/<tests/.credentials>; lang forced FR.
"""
import json
import re
import sys

import _testpw as TESTPW
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8090"
FAILED = []


def check(cond, label):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        FAILED.append(label)


def main():
    import urllib.request
    from http.cookiejar import CookieJar

    # A real rubric so the mocked report's breakdown matches its criteria and
    # the attestation card renders without throwing.
    cj = CookieJar()
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    op.open(urllib.request.Request(
        BASE + "/api/auth/login",
        data=json.dumps({"username": "tibo", "password": TESTPW.pw()}).encode(),
        headers={"Content-Type": "application/json"}))
    rub = json.load(op.open(BASE + "/api/rubrics/att-exp-ecrite"))
    crit_names = [c["name"] for c in rub.get("criteria", [])] or ["Criterion"]
    mapping = [{"criterion": n, "suggested_level": "B1",
                "justification": "x", "evidence": ["y"]} for n in crit_names]

    def report_payload(aid, report_lang, tr_marker=""):
        """A UI-ready report dict (the shape renderReport() reads, keyed data).

        report_lang: the stored analyses.report_lang the exec-card pill keys on.
        tr_marker:   stamped into the prose to prove a translation re-wrote it.
        """
        data = {
            "executive_summary": ("Mock executive summary: consistent B1."
                                  + (f" {tr_marker}" if tr_marker else "")),
            "overall_level": "B1", "versus_target": "meets", "confidence": "high",
            "strong_points": [], "areas_for_improvement": [],
            "rubric_mapping": mapping,
            "student_feedback": {"key_success": "a", "target_area": "b",
                                 "comment": "Mock comment." +
                                            (f" {tr_marker}" if tr_marker else "")},
        }
        return {
            "id": aid, "submission_id": 1, "data": data,
            "ai_data": None, "aiMode": None, "aiAt": None,
            "parsed": True, "raw": "", "warnings": [], "fluency": None,
            "transcript": None, "transcript_correction": None,
            "transcript_mode": None, "annotations": [],
            "attestation": {"score": 30, "score_max": 120,
                            "modalite": "expression", "attestation": "B1",
                            "breakdown": [
                                {"criterion": n, "level": "B1", "points": 5}
                                for n in crit_names],
                            "unmapped": []},
            "validated": False, "note20": None,
            "report_lang": report_lang,
            "rubric_id": "att-exp-ecrite", "rubric_name": rub.get("name"),
        }

    def sse(payloads):
        """Build an SSE body from an ordered list of (event, data_dict)."""
        out = []
        for ev, d in payloads:
            out.append("event: " + ev + "\ndata: " +
                       json.dumps(d, ensure_ascii=False) + "\n\n")
        return "".join(out)

    AID = 4242
    TRANSLATE_JOB = 777

    # analyze/stream -> mock a structured report (Feature 1 result delivery).
    analyze_body = []

    def r_analyze(route):
        if route.request.method != "POST":
            return route.continue_()
        analyze_body.append(route.request.post_data)
        return route.fulfill(status=200, content_type="text/event-stream",
                             body=sse([("meta", {}),
                                      ("result", report_payload(AID, None)),
                                      ("done", {"status": "done"})]))

    translate_body = []

    def r_translate(route):
        if route.request.method != "POST":
            return route.continue_()
        translate_body.append(route.request.post_data)
        return route.fulfill(status=200, content_type="application/json",
                             body=json.dumps({
                                 "job_id": TRANSLATE_JOB, "job_status": "queued",
                                 "job_kind": "translate", "analysis_id": AID,
                                 "submission_id": 1, "created_at": "",
                                 "enqueued": True,
                                 "follow_url": f"/api/jobs/{TRANSLATE_JOB}/events",
                                 "analysis": None}))

    def r_events(route):
        # The translated report lands in a DIFFERENT language than the UI, so
        # the "Rapport en …" pill must appear on re-render.
        return route.fulfill(status=200, content_type="text/event-stream",
                             body=sse([("meta", {"kind": "translate",
                                                  "analysis_id": AID}),
                                      ("result",
                                       report_payload(AID, "en", tr_marker="TR-")),
                                      ("done", {"status": "done"})]))

    def mpart_fields(body):
        out = {}
        for m in re.finditer(r'name="([^"]*)"\r?\n\r?\n([^\r\n]*)', body or ""):
            out[m.group(1)] = m.group(2).strip()
        return out

    with sync_playwright() as p:
        b = p.chromium.launch(args=["--no-sandbox"])
        ctx = b.new_context(viewport={"width": 1280, "height": 900})
        ctx.add_init_script("localStorage.setItem('babelgrade-lang','fr')")
        pg = ctx.new_page()
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))

        pg.route("**/api/analyze/stream", r_analyze)
        pg.route("**/api/analyses/**/translate-report", r_translate)
        pg.route(f"**/api/jobs/{TRANSLATE_JOB}/events", r_events)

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

        check(pg.evaluate("localStorage.getItem('babelgrade-lang')") == "fr",
              "boot in FR")

        # ---- Feature 1: selector defaults to the active interface language
        check(pg.evaluate("document.getElementById('report-lang').value") == "fr",
              "#report-lang defaults to the interface language (fr) on boot")

        # ---- enter the evaluator, fill a minimal written copy
        pg.evaluate("goEvaluate()")
        pg.evaluate("""() => { const s=document.getElementById('assignment');
            const o=[...s.options].find(o=>o.value!==''); s.value=o.value;
            s.dispatchEvent(new Event('change',{bubbles:true})); }""")
        pg.wait_for_timeout(400)
        pg.evaluate("setMMode('copy','text')")
        pg.fill("#written-text", "It was a nice day and we went to the park.")
        pg.select_option("#rubric", "att-exp-ecrite")

        # Feature 1: the selector OVERRIDES LANG — set it to 'de' and prove the
        # analyze/stream POST carries ui_language=de (not the interface 'fr').
        # The #report-lang select sits in the CTA card, which is display:none
        # under cta-waiting until all 4 steps are filled — set the value via JS
        # (the #run handler reads .value at click time) and un-hide the band.
        pg.evaluate("document.getElementById('report-lang').value='de'")
        pg.evaluate("""() => { const c=document.querySelector('.card.an-actions');
            c.classList.remove('cta-waiting'); c.style.display='flex'; }""")
        pg.click("#run")
        pg.wait_for_selector("#report [data-translate]", timeout=20000)
        check(len(analyze_body) >= 1, "POST /api/analyze/stream fired")
        if analyze_body:
            sf = mpart_fields(analyze_body[-1])
            check(sf.get("ui_language") == "de",
                  "analyze/stream form carries ui_language from the selector "
                  f"(got {sf.get('ui_language')!r})")
            check(sf.get("language") == "en",
                  "student-language field unchanged (language=en)")

        # ---- Feature 2: the report exposes the translate button
        trans_text = pg.evaluate(
            "document.querySelector('#report [data-translate]').textContent")
        check("4242" in pg.evaluate(
            "document.querySelector('#report [data-translate]').getAttribute('data-translate')"),
            "translate button carries the analysis id (data-translate=4242)")
        check("Traduire" in trans_text,
              "translate button reads in the interface language (fr)")

        # ---- open the modal
        pg.click("#report [data-translate]")
        pg.wait_for_selector("#translate-overlay:not(.hide)", timeout=10000)
        langs = pg.evaluate('''
            Array.from(document.querySelectorAll("#tr-langs input[name='tr-lang']"))
                  .map(function(r){return r.value})
        ''')
        # A fresh analyze does not track its source language (report_lang is
        # None), so NO target is excluded here — all four are offered. (The
        # source-exclusion branch only fires once a report HAS a stored
        # report_lang, e.g. after a first translation.)
        check(set(langs) == {"en", "fr", "es", "de"},
              f"modal offers every target language (got {langs})")
        iface_tagged = pg.evaluate('''
            Array.from(document.querySelectorAll("#tr-langs label")).some(function(l){
                return l.querySelector("input[value='fr']")
                    && l.textContent.indexOf("Langue")>=0
            })
        ''')
        check(iface_tagged, "the interface language option is tagged ('Langue')")
        prechecked = pg.evaluate('''
            (function(){var c=document.querySelector("#tr-langs input:checked");
                return c?c.value:null})()
        ''')
        check(prechecked == "fr",
              f"the interface language is pre-checked (got {prechecked!r})")

        # ---- pick a different target and translate. pg.check() clicks the
        # radio (firing the real `change` event that updates TR.lang) — a raw
        # .checked=true JS assignment would NOT fire it, so #tr-go would still
        # carry the pre-checked language.
        pg.check("#tr-langs input[name='tr-lang'][value='en']")
        pg.click("#tr-go")
        pg.wait_for_timeout(1500)
        check(len(translate_body) == 1, "POST /api/analyses/{id}/translate-report fired")
        if translate_body:
            tb = json.loads(translate_body[0])
            check(tb.get("ui_language") == "en",
                  "translate body carries the picked target ui_language=en "
                  f"(got {tb.get('ui_language')!r})")

        # the translation lands (report_lang=en) and the report re-renders with
        # the "Rapport en …" pill now visible (report language != interface lang)
        pill = pg.evaluate("""() => {
            const m=document.querySelector('#report').innerHTML.match(
                /Rapport en[^<]*/);
            return m?m[0]:""; }""")
        check("English" in pill or "🇬🇧" in pill,
              f"the 'Rapport en …' pill appears after translation (got {pill!r})")
        check(pg.evaluate(
            "document.getElementById('translate-overlay').classList.contains('hide')"),
            "the translate modal is closed after the run")

        # ---- the SAME button must exist on the HISTORY detail (regression
        # 2026-12-29: the history detail re-builds its action row by hand, so
        # a button added to renderActionsCard silently disappears there — the
        # live-report path above cannot catch it). The LIST does not load the
        # matrix blob (matrix=None there) but carries overall_level — use it
        # to pick a real GRADED analysis whose detail renders block-2 actions.
        first_aid = None
        for row in (pg.request.get(BASE + "/api/analyses").json() or []):
            if row.get("overall_level"):
                first_aid = row.get("analysis_id")
                break
        check(first_aid, "live DB has a graded analysis for the history check")
        if first_aid:
            pg.goto(BASE + f"/#history/{first_aid}", wait_until="networkidle")
            pg.wait_for_timeout(2000)
            hb = pg.evaluate("""() => { const b=document.querySelector('#hist-report [data-translate]');
                return b?{text:b.textContent.trim(),aid:b.getAttribute('data-translate')}:null; }""")
            check(hb and str(hb.get("aid")) == str(first_aid),
                  f"history detail exposes the translate button (got {hb})")
            check(hb and "Traduire" in hb["text"],
                  "history translate button reads in the interface language (fr)")
            if hb:
                pg.click("#hist-report [data-translate]")
                pg.wait_for_timeout(700)
                m2 = pg.evaluate("""() => { const ov=document.querySelector('#translate-overlay');
                    return ov && !ov.classList.contains('hide')
                       ? [...document.querySelectorAll('#tr-langs input[name="tr-lang"]')].map(r=>r.value)
                       : null; }""")
                check(isinstance(m2, list) and "en" in m2,
                      f"the translate modal opens from the history detail (got {m2})")

        print("\nJS errors:", errs or "none")
        b.close()

    print(f"\n{'ALL PASS' if not FAILED else str(len(FAILED)) + ' FAILED'}"
          f" ({len(FAILED)} failures)")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()
