#!/usr/bin/env python3
"""Canonical live-Playwright E2E regression runner (P3.12, 2026-12-04).

The complete live UI regression used to live only in the `devops/babelgrade`
skill + ad-hoc sessions: "run the p0/p1/p2/... suites against the live server".
This script is the ONE canonical command that encodes that ordering, so the
regression is reproducible without the skill and without re-deriving the suite
list every time.

What it does
------------
1. Preconditions (fail fast, non-zero exit):
   - the Playwright venv python exists and can import `playwright`,
   - the live server answers on BABELGRADE_E2E_BASE (default 127.0.0.1:8090),
   - test credentials are present (tests/.credentials or env vars).
2. Self-check against on-disk discovery (the "anti-rust" guard): the hard-coded
   canonical suite list must EXACTLY equal the set of live Playwright suites
   found under tests/. If a new live suite was added but not added to the list
   (or a listed suite was deleted), the runner aborts (exit 3) instead of
   silently running a stale set. This is what keeps "one command" honest.
3. Runs every suite, in the canonical order, with the Playwright venv, streaming
   each suite's output live and teeing it to logs/e2e/<suite>.log. A suite is
   PASSED iff its process exits 0 (every live suite now sys.exit(1) on FAIL —
   see the P3.12 exit-contract note).
4. Prints a summary table and exits non-zero if ANY suite failed, so the
   command is CI-friendly.

Usage
-----
    python3 scripts/run_e2e.py            # full regression (all live suites)
    python3 scripts/run_e2e.py --only p8 home a11y   # substring filter
    python3 scripts/run_e2e.py --list      # print the canonical order, run nothing
    BABELGRADE_E2E_BASE=http://127.0.0.1:9999 python3 scripts/run_e2e.py

Run it via `make e2e` or scripts/run_playwright.sh (thin wrappers that forward
args to this script).
"""
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TESTS = ROOT / "tests"
LOGS = ROOT / "logs" / "e2e"

# Playwright venv for this project (chromium installed). Overridable.
PW_PY = os.environ.get(
    "BABELGRADE_PW_PYTHON", "/home/tibo/.cache/pwvenv/bin/python"
)
BASE = os.environ.get("BABELGRADE_E2E_BASE", "http://127.0.0.1:8090")

# --- CANONICAL ORDER -------------------------------------------------------
# The full live Playwright suite list, in the order the regression should run.
# Grouped for readability; the RUNNER order is the flat, top-to-bottom list.
# Keep this in lock-step with discovery (checked at step 2).
CANONICAL = [
    # smoke / core flows
    "test_smoke_assignments.py",
    # P0 — foundations: nav, deep links, i18n labels, required fields, a11y
    "test_p0_bottom_nav.py",
    "test_p0_carousel_affordance.py",
    "test_p0_deep_link.py",
    "test_p0_fr_labels.py",
    "test_p0_nav_indicator.py",
    "test_p0_required_fields.py",
    "test_a11y_foundations.py",
    "test_a11y_structure.py",
    # P1 — dedup, dev docs links, tooltips, wizard
    "test_p1_dedup.py",
    "test_p1_devdocs.py",
    "test_p1_tooltips.py",
    "test_p1_wizard.py",
    # P2 — mobile level sheet (UI-only; the mock-LLM E2E is in-process/CI)
    "test_p2_mobile_level.py",
    # P3 — ergonomics
    "test_p3_ergo.py",
    # P4 / P5 — filters
    "test_p4_filters.py",
    "test_p5_filters.py",
    # 2026-12-20 (tibo) — students filter toggle + tasks (jobs) mobile cards
    "test_list_filters_jobs_cards.py",
    # P6 — per-student stats
    "test_p6_ststats.py",
    # P7 — eval exit-with-dirty
    "test_p7_eval_exit.py",
    # P8 — home / radial
    "test_p8_home.py",
    "test_radial_linear_cursor.py",
    # eval-mode UI (desktop scale, header, i18n, diff, exit)
    "test_eval_cards_i18n.py",
    "test_eval_mode_header.py",
    "test_eval_mode_diff.py",
    "test_eval_mode_i18n.py",
    "test_evaluator_accordion_mobile.py",
    "test_evaluator_accordion_no_autoclose.py",
    "test_wiz_reentry_roundtrip.py",
    "test_wiz_student_green.py",
    "test_evaluator_report_open.py",
    # grid / report / i18n split equivalence (byte-identical DOM checks)
    "test_grid_i18n.py",
    "test_report_split_equivalence.py",
    "test_i18n_split_equivalence.py",
    "test_eval_split_equivalence.py",
    # 2026-12-21 — official /20 note indication panel (B.O. conversion table)
    "test_note_suggest_ui.py",
    # 2026-12-21 — subject editor note-grid pills (LVA/LVB × Seconde/Prem/Term)
    "test_note_grid_editor_ui.py",
    # written-copy photo / OCR / pdf / text flows
    "test_copy_photos_reorder.py",
    "test_copy_pdf_work.py",
    "test_copy_text_card.py",
    "test_copy_header_ui.py",
    "test_annot_text_copy.py",
    "test_photo_lightbox_crop.py",
    # 2026-12-08 (tibo mobile) — crop frame by touch: pointer events + 44px
    # hit targets; mobile-only regression, 390×844 touch context
    "test_photo_lightbox_crop_mobile.py",
    "test_word_selection.py",
    # students toolbar / mobile cards / student-switch
    "test_students_toolbar_rework.py",
    "test_students_mobile_cards.py",
    "test_student_switch_clears_work.py",
    # ui_language send-side + ux waves
    "test_ui_language_frontend.py",
    # feat-eval-language — report-language selector + "Translate the report"
    # modal (all LLM traffic intercepted; no real model, no profile change)
    "test_translate_report_ui.py",
    "test_ux_desktop_ergonomics.py",
    "test_ux_mobile_portrait.py",
    # v5 queue-position UI
    "test_v5_queue_position_ui.py",
    # 2026-12-09 — LLM server + model selectors in Jobs view (UI-only, no LLM job)
    "test_llm_model_selector_ui.py",
    # 2027-01-02 — ASR engine switch in the AI settings modal (Whisper local
    # vs remote TinyASR service + URL + probe)
    "test_asr_engine_switch_ui.py",
    # plan-migrations lot 2 — DB integrity admin panel
    "test_db_admin_panel.py",
    # batch-eval lot D — UI lot (batch session: radial entry, band, remise)
    "test_batch_eval_ui.py",
    # batch-eval lot E — awaiting-matching UI (pool filter + confirm/change)
    "test_batch_eval_ui_match.py",
    # 2026-12-06 (tibo mobile) — CTA stays tappable after filing (toast
    # pointer-events fix); mobile-only regression, 390px touch context
    "test_batch_eval_ui_mobile.py",
    # 2026-12-11 (tibo mobile) — live run view: CTA band static while #work
    # live + run-chip lands on the stream; 390px touch context, no LLM run
    "test_live_follow_mobile.py",
    # 2026-12-11 (tibo) — accordion collapses on run start, reopens on
    # terminal (session override, persisted step preference untouched)
    "test_wiz_collapse_on_run.py",
    # 2026-12-12 — admin account surface (Comptes menu: list/create/role
    # toggle/reset-password/delete wipe-orphan, non-admin hidden + 403)
    "test_users_accounts_ui.py",
    # 2026-12-12 — personal backup (Data menu item → export/import modal +
    # buttons, all accounts): the item must be present, the modal must open,
    # and the import CTA must be disabled until a zip is picked
    "test_data_export_import_ui.py",
    # 2026-12-21 — P21: subject detail modal attachment rendering (PDFs as
    # 📄 links, not <img> thumbnails; eval-notes photos/pages in the list)
    # — added to CANONICAL 2026-12-22 (was missing: `make e2e` exit-3 drift)
    "test_p21_subject_detail_attachments.py",
    # 2026-12-23 — Phase 2.5 lot B: the lots editor (ONE material zone,
    # lot tags + ordered photos + typed text, keep-append saves, stored
    # thumbnails, doc_extract eye + form-1/2 cache assembly); synthetic
    # media only, no LLM run
    "test_assignment_lots_ui.py",
    # 2026-12-24 — feat-doc-segments: the AI's per-role split of a
    # source-document piece, tinted in the subject detail + the job eye
    # (intercepted doc-extract status; no live LLM, no live-DB write)
    "test_doc_segments_ui.py",
    # 2026-12-29 — tibo: retry a job in error/cancelled from the Jobs view
    # (the ⟳ button re-runs the SAME job row through the real scheduler; the
    # live re-run of the seeded error job goes to the real LLM)
    "test_job_retry_ui.py",
    # 2026-12-30 — feat/feedback-report-pdf: student feedback-report editor.
    # Path A mocks the analyze pipeline (pg.route) + the fake-id
    # /feedback-report GET/PUT/DELETE; path B runs against a REAL graded
    # att-exp-ecrite analysis in the live DB (owner-scoped GET prefill, real
    # PUT/DELETE round-trip that restores the fixture, real .pdf export).
    # No live-LLM call needed; the .pdf is generated server-side.
    "test_feedback_report_ui.py",
]


def discover_live_suites():
    """On-disk detection: every test_*.py that drives a real browser.

    Same criterion the skill has always used (imports playwright's
    sync_api / chromium). Used to self-check the canonical list.
    """
    found = set()
    for p in sorted(TESTS.glob("test_*.py")):
        try:
            txt = p.read_text(encoding="utf-8")
        except Exception:
            continue
        if "sync_playwright" in txt or "chromium" in txt:
            found.add(p.name)
    return found


def preconditions():
    problems = []
    py = Path(PW_PY)
    if not py.exists():
        problems.append(f"Playwright venv python not found: {PW_PY}")
    else:
        r = subprocess.run(
            [str(py), "-c", "import playwright; print('ok')"],
            capture_output=True, text=True,
        )
        if r.returncode != 0:
            problems.append(f"`import playwright` failed under {PW_PY}: {r.stderr.strip()[:200]}")
    try:
        with urllib.request.urlopen(BASE + "/api/health", timeout=5) as resp:
            if resp.status != 200:
                problems.append(f"{BASE}/api/health -> HTTP {resp.status}")
    except Exception as e:
        problems.append(f"live server not reachable at {BASE}: {e}")
    cred = TESTS / ".credentials"
    has_env = os.environ.get("BABELGRADE_TEST_PASSWORD")
    if not cred.exists() and not has_env:
        problems.append("no test credentials (tests/.credentials or BABELGRADE_TEST_PASSWORD)")
    return problems


def main(argv):
    only = []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("--list",):
            print("Canonical live-E2E order (P3.12):")
            for s in CANONICAL:
                print("  ", s)
            print(f"(base={BASE}, venv={PW_PY})")
            return 0
        if a == "--only":
            while i + 1 < len(argv) and not argv[i + 1].startswith("--"):
                i += 1
                only.append(argv[i])
        i += 1

    if only:
        pat = [o for o in only]
        sel = [s for s in CANONICAL if any(p in s for p in pat)]
        if not sel:
            print(f"no canonical suite matches {pat}")
            return 2
    else:
        sel = list(CANONICAL)

    # --- preconditions ---------------------------------------------------
    probs = preconditions()
    if probs:
        print("PRECONDITIONS FAILED:")
        for p in probs:
            print("  -", p)
        return 4

    # --- self-check: canonical list vs on-disk discovery -----------------
    detected = discover_live_suites()
    canon = set(CANONICAL)
    missing = canon - detected      # listed but not on disk
    extra = detected - canon        # on disk but not listed
    if missing:
        print("CANONICAL LIST DRIFT — listed but missing on disk:")
        for m in sorted(missing):
            print("  -", m)
        return 3
    if extra:
        print("CANONICAL LIST DRIFT — live suite on disk but NOT in the canonical list:")
        for m in sorted(extra):
            print("  -", m)
        print("Add it to scripts/run_e2e.py CANONICAL and re-run (P3.12: keep the list in lock-step).")
        return 3
    print(f"self-check OK: canonical list == on-disk live suites ({len(canon)} suites)")

    LOGS.mkdir(parents=True, exist_ok=True)
    results = []  # (name, ok, seconds)
    t_all = time.time()
    for name in sel:
        path = TESTS / name
        log = LOGS / (name + ".log")
        print("\n" + "#" * 64)
        print(f"# E2E: {name}  (base={BASE})")
        print("#" * 64, flush=True)
        t0 = time.time()
        with open(log, "w", encoding="utf-8") as lf:
            proc = subprocess.run(
                [PW_PY, str(path)],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                cwd=str(ROOT),
            )
            lf.write(proc.stdout or "")
            sys.stdout.write(proc.stdout or "")
            sys.stdout.flush()
        secs = round(time.time() - t0, 1)
        ok = proc.returncode == 0
        tag = "PASS" if ok else "FAIL"
        print(f"[{tag}] {name}  rc={proc.returncode}  {secs}s  (log: logs/e2e/{name}.log)")
        results.append((name, ok, secs))

    total = time.time() - t_all
    passed = sum(1 for _, ok, _ in results if ok)
    failed = [n for n, ok, _ in results if not ok]
    print("\n" + "=" * 64)
    print(f"E2E SUMMARY: {passed}/{len(results)} suites passed  ({round(total)}s total)")
    if failed:
        print("FAILED:")
        for n in failed:
            print("  -", n, "-> logs/e2e/" + n + ".log")
        return 1
    print("ALL GREEN ★")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
