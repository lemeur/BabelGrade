#!/usr/bin/env python3
"""P0.6 state-check: i18n 4x4 balance + node --check on the frontend JS.

2026-12-03 P2.8 gen 2: the inline <style>/<script> were extracted to
static/style.css + static/app.js. The i18n packs and all app JS now live in
static/app.js, so both checks target that file (grid-i18n.js is the other
frontend script).
"""
import re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
static = ROOT / 'static'
app_js = (static / 'app.js').read_text(encoding='utf-8')

# --- i18n balance: keys in the I18N{...} slice must be defined exactly 4x
#     (one per language pack EN/FR/ES/DE). Count WITHIN the slice only — the
#     whole-file count would over-count legitimate CONSUMER usages (e.g. the
#     V3 RES_ICON map reuses td.* keys as object keys), which is not a
#     language definition. (Invariant tightened 2026-11-24 after V3 shipped
#     the resource-icon map.)
i18n_start = app_js.index('I18N={')
i18n_end = app_js.index('let LANG', i18n_start)
i18n_slice = app_js[i18n_start:i18n_end]
keys = re.findall(r"'((?:[a-zA-Z0-9_]+\.)?(?:[a-zA-Z0-9_]+))':", i18n_slice)
from collections import Counter
c = Counter(keys)
bad = {k: n for k, n in c.items() if n != 4}
print(f"i18n keys scanned: {len(set(keys))} distinct / {len(keys)} total")
if bad:
    print("MISMATCH (defined != 4x in the 4 language packs):", bad)
    sys.exit(1)
print("i18n 4x4 balanced, 0 mismatch")

# --- node --check on each frontend script (the two external .js files)
scripts = ['app.js', 'grid-i18n.js']
for i, name in enumerate(scripts):
    p = static / name
    assert p.exists(), f"missing {p}"
    r = subprocess.run(['node', '--check', str(p)], capture_output=True, text=True)
    if r.returncode != 0:
        print(f"SYNTAX FAIL {name}: {r.stderr[:500]}")
        sys.exit(1)
    print(f"node --check: {name} OK")
print(f"node --check: {len(scripts)} frontend scripts OK")
