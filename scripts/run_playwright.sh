#!/usr/bin/env bash
# BabelGrade — canonical live-Playwright E2E regression, one command (P3.12).
#
# Thin wrapper around scripts/run_e2e.py (the engine: canonical suite order,
# preconditions, self-check against on-disk discovery, per-suite logs, summary).
# See docs/testing.md for the full runbook.
#
#   ./scripts/run_playwright.sh                     # full regression (all live suites)
#   ./scripts/run_playwright.sh --list              # print the canonical order
#   ./scripts/run_playwright.sh --only p8 home a11y # run a filtered subset
#
# The engine picks the Playwright venv + server base from the environment
# (BABELGRADE_PW_PYTHON / BABELGRADE_E2E_BASE); defaults match this project.
# The runner engine itself needs only the stdlib, so it uses the first python3
# available and drives the SUITES with the dedicated Playwright venv.
set -euo pipefail
cd "$(dirname "$0")/.."
PY="${BABELGRADE_E2E_PY:-python3}"
command -v "$PY" >/dev/null 2>&1 || PY="$BABELGRADE_PW_PYTHON"
exec "$PY" scripts/run_e2e.py "$@"
