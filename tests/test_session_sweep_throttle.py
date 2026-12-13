"""Session-sweep throttle regression (2026-12-13).

Guards the 2026-12-12 write-lock fix in app.auth.user_by_session_token:
the hot auth path must NOT take a SQLite write lock on every request.
The sliding-expiry write (DELETE expired + UPDATE this token's
created_at) is throttled to once per process-hour; the 30-day cutoff
check stays a READ on every request, so expired sessions are still
rejected immediately — even while the throttle is active.

Hermetic: throwaway DB via BABELGRADE_DB_PATH, no live server.

Run:  /home/tibo/.hermes/hermes-agent/venv/bin/python tests/test_session_sweep_throttle.py
"""
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

PROJ = str(Path(__file__).resolve().parent.parent)
sys.path.insert(0, PROJ)

TMP = Path(tempfile.mkdtemp(prefix="elt_sweep_throttle_"))
import app.db as db  # noqa: E402
db.DB_PATH = TMP / "test.db"

import app.main as app_main  # noqa: E402, F401  (boots init_db on the temp DB)
from app import auth  # noqa: E402

RESULTS = []


def check(name, cond, extra=""):
    RESULTS.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name
          + (f"  [{extra}]" if extra and not cond else ""))


def session_row(token):
    with db._LOCK:
        row = db._conn().execute(
            "SELECT token, created_at FROM sessions WHERE token=?",
            (token,)).fetchone()
    return dict(row) if row else None


with db._LOCK:
    c = db._conn()
    u1 = auth.create_user("sweep-a", "pw-987654")
    u2 = auth.create_user("sweep-b", "pw-987654")
    t1 = auth.create_session(u1)
    t2 = auth.create_session(u2)

try:
    ca_orig = (datetime.now(timezone.utc)
               - timedelta(days=40)).isoformat()

    # 1 — first call on a cold process ALWAYS sweeps: created_at refreshes.
    auth._last_session_sweep_ts = 0.0
    created_before = session_row(t1)["created_at"]
    res1 = auth.user_by_session_token(t1)
    row1 = session_row(t1)
    check("cold call: resolves user", res1 is not None and res1["id"] == u1,
          str(res1))
    check("cold call: sweeps (created_at refreshed)",
          row1["created_at"] != created_before,
          f"{created_before} -> {row1['created_at']}")
    sweep_after_cold = auth._last_session_sweep_ts
    check("cold call: throttle timer armed", sweep_after_cold > 0)

    # 2 — hot path: 5 consecutive auths within the interval = ZERO writes.
    created_hot = row1["created_at"]
    res = [auth.user_by_session_token(t1) for _ in range(5)]
    row_hot = session_row(t1)
    check("hot calls: all resolve",
          all(r is not None and r["id"] == u1 for r in res), str(res)[:120])
    check("hot calls: no write (created_at untouched)",
          row_hot["created_at"] == created_hot,
          f"{created_hot} -> {row_hot['created_at']}")

    # 3 — expiry stays enforced by the READ path while the throttle is
    #    active: a lapsed session is rejected AND pruned on that call,
    #    without the hourly sweep running.
    auth._last_session_sweep_ts = time.monotonic()  # throttle ACTIVE
    with db._LOCK:
        conn = db._conn()
        conn.execute("UPDATE sessions SET created_at=? WHERE token=?",
                     (ca_orig, t2))
        conn.commit()
    res2 = auth.user_by_session_token(t2)
    check("lapsed session: rejected by read-only check", res2 is None)
    check("lapsed session: pruned from DB", session_row(t2) is None,
          "row still present")

    # 4 — an UNKNOWN token is a pure read: no sweep while throttle active.
    ts_now = auth._last_session_sweep_ts
    res3 = auth.user_by_session_token("no-such-token")
    check("unknown token: None, no sweep",
          res3 is None and auth._last_session_sweep_ts == ts_now)

    # 5 — after the interval elapses, the sweep runs again.
    created_pre = session_row(t1)["created_at"]
    auth._last_session_sweep_ts = time.monotonic() - 3601
    res4 = auth.user_by_session_token(t1)
    row5 = session_row(t1)
    check("interval elapsed: sweep re-armed (created_at refreshed)",
          res4 is not None and row5["created_at"] != created_pre,
          f"{created_pre} -> {row5['created_at']}")
finally:
    with db._LOCK:
        c = db._conn()
        c.execute("DELETE FROM sessions")
        c.execute("DELETE FROM users WHERE id IN (?,?)", (u1, u2))
        c.commit()

passed = sum(1 for _, ok in RESULTS if ok)
print()
print(f"{passed}/{len(RESULTS)} checks passed")
print("ALL PASS" if passed == len(RESULTS) else "SOME FAILED")
sys.exit(0 if passed == len(RESULTS) else 1)
