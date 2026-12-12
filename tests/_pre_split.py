"""Shared helper: extract a pre-split JS monolith from a pinned git commit.

The three P2.8 "byte-equivalence" suites (test_report_split_equivalence,
test_i18n_split_equivalence, test_eval_split_equivalence) prove that the new
split renderers / applyI18n produce byte-identical output to the ORIGINAL
pre-split monolith. That monolith no longer exists in the live tree, so the
proof extracts it verbatim from the pinned git commit that performed the split
(commit^ = the last tree that still contained the monolith). The commit is
immutable, so this is reproducible on every reboot — no /tmp snapshot file and
no manual PRE-REQUIREMENT (the original /tmp/*.js snapshots were lost on the
first reboot, which is what made these suites red on `make e2e`).

NOTE: this helper lives at tests/_pre_split.py (underscore prefix, NOT
test_*.py) so run_e2e.py's on-disk discovery does not treat it as a live
Playwright suite.
"""
import subprocess

ROOT = "/home/tibo/babelgrade"


def git_blob(commit, path):
    """Return the text of <path> as of <commit> (e.g. '0e95565^').

    commit may carry any git revision syntax (^, ~, tags). Raises SystemExit
    with the git stderr if the blob is not present (i.e. the pinned commit
    drifted / was amended away).
    """
    r = subprocess.run(
        ["git", "-C", ROOT, "show", f"{commit}:{path}"],
        capture_output=True, text=True,
    )
    if r.returncode != 0:
        raise SystemExit(f"git show {commit}:{path} failed: {r.stderr.strip()}")
    return r.stdout
