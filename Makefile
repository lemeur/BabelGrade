# BabelGrade — developer convenience targets.
#
# The canonical live-Playwright E2E regression lives in scripts/run_e2e.py
# (wrappers: scripts/run_playwright.sh). The hermetic/CI suites are driven by
# .github/workflows/ci.yml; this Makefile only shortcuts the local commands.
#
#   make e2e          # full live regression (all Playwright suites, server on :8090)
#   make e2e-list     # print the canonical suite order (run nothing)
#   make e2e-ONLY=p8 home a11y   # filtered subset

E2E ?=
.PHONY: e2e e2e-list e2e-only

e2e:
	./scripts/run_playwright.sh $(E2E)

e2e-list:
	./scripts/run_playwright.sh --list

e2e-only:
	@test -n "$(E2E)" || (echo "usage: make e2e-ONLY='p8 home a11y'"; exit 2)
	./scripts/run_playwright.sh --only $(E2E)
