#!/usr/bin/env python3
"""P0.6 state-check: i18n 4x4 balance + node --check on the frontend JS.

2026-12-03 P2.8 gen 2 (Génération 2, tâche 9): the frontend was split out of
static/index.html into plain <script> modules (no build step) — the i18n packs
now live in static/ui-i18n.js (loaded before app.js). This test is therefore
module-aware: it auto-discovers every static/*.js frontend module, finds the
one that defines the I18N language packs, verifies each key is defined exactly
4× (EN/FR/ES/DE), and node --check's every frontend script. New ui-*.js
modules added by later slices are picked up automatically (node --check + the
4x4 scan stays correct as long as I18N={ appears in exactly one module).
"""
import re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
static = ROOT / 'static'

# --- discover every frontend script module (app.js + grid-i18n.js + ui-*.js)
scripts = sorted(
    [p.name for p in static.glob('ui-*.js')]
    + ['grid-i18n.js', 'app.js']
)
for name in scripts:
    assert (static / name).exists(), f"missing {static / name}"

# --- i18n 4x4 balance: find the module that defines the I18N packs.
#     Anchor on \bI18N= so window.BG_GRID_I18N={ in grid-i18n.js (a DIFFERENT
#     object, the LVA/LVB display-translation map) is not mistaken for the
#     UI language packs.
i18n_files = []
for name in scripts:
    txt = (static / name).read_text(encoding='utf-8')
    if re.search(r'\bI18N=', txt):
        i18n_files.append(name)
assert len(i18n_files) == 1, (
    f"expected exactly one module to define I18N{{, found {i18n_files}")
i18n_mod = i18n_files[0]
txt = (static / i18n_mod).read_text(encoding='utf-8')

# Count keys WITHIN the I18N{...let LANG} slice only — a whole-module count
# would over-count legitimate CONSUMER usages (e.g. the V3 RES_ICON map reuses
# td.* keys as object keys), which is not a language definition.
# (Invariant tightened 2026-11-24 after V3 shipped the resource-icon map.)
m = re.search(r'\bI18N=', txt)
assert m, f"no I18N= definition found in {i18n_mod}"
i18n_start = m.start()
i18n_end = txt.index('let LANG', i18n_start)
i18n_slice = txt[i18n_start:i18n_end]
keys = re.findall(r"'((?:[a-zA-Z0-9_]+\.)?(?:[a-zA-Z0-9_]+))':", i18n_slice)
from collections import Counter
c = Counter(keys)
bad = {k: n for k, n in c.items() if n != 4}
print(f"i18n module: {i18n_mod}")
print(f"i18n keys scanned: {len(set(keys))} distinct / {len(keys)} total")
if bad:
    print("MISMATCH (defined != 4x in the 4 language packs):", bad)
    sys.exit(1)
print("i18n 4x4 balanced, 0 mismatch")

# --- i18n liveness (2026-12-04, P3.11): a key defined in the 4 packs but
#     referenced NOWHERE else is dead (left behind when a UI element was
#     removed). Fail on it — this is what keeps P0.1 "forever".
#     "Elsewhere" = every frontend script + index.html, with the pack-module's
#     I18N{ slice stripped so the 4 definitions themselves don't count. A key
#     is LIVE if referenced literally (t('k') / data-i18n="k" / data-i18n-ph=
#     / …) OR reachable through a runtime-built key:
#       lang.<code>   via  t('lang.'+l)
#       st.code<X>    via  t('st.code'+c)
#       st.<suffix>   via  t('st.'+data-stttl) / t('st.'+data-stlbl)
html_txt = (static / 'index.html').read_text(encoding='utf-8')
outside_parts = []
for name in scripts:
    s = (static / name).read_text(encoding='utf-8')
    if name == i18n_mod:
        s = s[:i18n_start] + s[i18n_end:]
    outside_parts.append(s)
outside = '\n'.join(outside_parts) + '\n' + html_txt
# suffix values the HTML data-stttl / data-stlbl attributes feed to t('st.'+)
dyn_suffixes = set(re.findall(r'data-st(?:ttl|lbl)=["\']([^"\']+)["\']', html_txt))
def _live(key):
    if re.search(re.escape(key) + r'(?![A-Za-z0-9_])', outside):
        return True
    if key.startswith('lang.') or key.startswith('st.code'):
        return True
    if key.startswith('st.') and key[3:] in dyn_suffixes:
        return True
    return False
dead = sorted(k for k in set(keys) if not _live(k))
if dead:
    print("DEAD i18n keys (defined 4× but referenced NOWHERE — remove them):")
    for k in dead:
        print("   ", k)
    sys.exit(1)
print(f"i18n liveness: {len(set(keys))} keys all referenced (0 dead)")

# --- node --check on every frontend script
for name in scripts:
    r = subprocess.run(['node', '--check', str(static / name)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        print(f"SYNTAX FAIL {name}: {r.stderr[:500]}")
        sys.exit(1)
    print(f"node --check: {name} OK")
print(f"node --check: {len(scripts)} frontend scripts OK")
