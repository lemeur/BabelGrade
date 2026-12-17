#!/usr/bin/env bash
# L1.4 matrix driver: run each in-process suite on PostgreSQL, each re-pointed
# at its own scratch database (idempotent / parallel-safe, same pattern as
# test_db_portability_pg.py). Prints a per-suite OK/FAIL summary.
set -u
cd "$(dirname "$0")/.."
BASE="${BABELGRADE_DB_URL:-postgresql+psycopg://postgres:postgres@127.0.0.1:5433/babelgrade}"

suites=(
  test_multiuser_smoke
  test_media_ownership
  test_p2_mock_llm_e2e test_roster_import \
  test_ui_language_prompt test_p0_state_i18n_js \
  test_batch_eval_matching
  test_batch_eval_endpoints
  test_llm_retry
  test_session_sweep_throttle
  test_copy_header
  test_db_portability_pg
  test_db_restore_pg
)

# KNOWN-SKIP (not counted): `test_batch_eval_db` is structurally SQLite-only
# (its `fresh_app()` points `db.DB_PATH` at a temp FILE and reads the schema
# via `app._conn()` + `PRAGMA table_info` — the legacy path C2 retired on PG).
# Porting it to the PG scratch pattern (db_tx() + information_schema) is lot-3
# work (backend-aware test suites); tracked, not a lot-2 regression.

pass=0
fail=0
for t in "${suites[@]}"; do
  scratch="l14_${t}_${RANDOM}${RANDOM}"
  # scratch db name: l14_<suite>_<rand>
  export BABELGRADE_DB_URL="postgresql+psycopg://postgres:postgres@127.0.0.1:5433/${scratch}"
  if timeout 300 python3 tests/$t.py >/tmp/l14_$t.log 2>&1; then
    printf "%-32s OK  (pg)\n" "$t"; pass=$((pass+1))
  else
    printf "%-32s FAIL (pg)  [see /tmp/l14_%s.log]\n" "$t" "$t"; fail=$((fail+1))
  fi
done
echo "----------------------------------"
echo "L1.4 matrix: $pass pass / $fail fail (of ${#suites[@]})"
[ "$fail" -eq 0 ]
