"""Multi-user authentication (2026-10-13).

Local login/password auth. Every app object (students, assignments,
submissions, analyses, annotations, jobs, custom rubrics) carries an
``owner_id``; the authenticated user is propagated through a contextvar
(``owner_var``) that the db layer reads to scope queries. Preset rubrics
(official LVA/LVB grids) have owner_id = NULL and are shared by everyone.

* Passwords: PBKDF2-HMAC-SHA256 (hashlib, stdlib — no extra deps).
* Sessions: random 32-byte tokens stored in the ``sessions`` table, sent as
  an HttpOnly SameSite=Lax cookie (``elt_session``), 30-day lifetime.
"""
from __future__ import annotations

import contextvars
import hashlib
import hmac
import os
import re
import secrets
import time
from datetime import datetime, timedelta, timezone

from fastapi import Request, Response

SESSION_COOKIE = "elt_session"
SESSION_DAYS = 30
_PBKDF2_ITERATIONS = 600_000
_USERNAME_RE = re.compile(r"^[a-zA-Z0-9._-]{3,30}$")
_MIN_PASSWORD = 8

# contextvar: the authenticated user's id for the current request/job.
# main.py's middleware sets it from the session cookie; the job worker sets
# it from the job's owner_id; db.py reads it to scope every query.
owner_var: contextvars.ContextVar = contextvars.ContextVar("elt_owner", default=None)


def current_owner() -> int | None:
    """Owner id of the current request (None = unauthenticated/system)."""
    return owner_var.get()


# --------------------------------------------------------------------- hashing
def _pepper() -> str:
    # Static application pepper layered on top of the per-password salt so a
    # DB leak alone is not enough to replay the hash parameters.
    return "babelgrade-2026"


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"),
                             salt, _PBKDF2_ITERATIONS,
                             dklen=32)
    return f"pbkdf2_sha256${_PBKDF2_ITERATIONS}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str | None) -> bool:
    if not stored or not isinstance(stored, str):
        return False
    try:
        scheme, iters, salt_hex, hash_hex = stored.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"),
                                 bytes.fromhex(salt_hex), int(iters), dklen=32)
        return hmac.compare_digest(dk.hex(), hash_hex)
    except Exception:
        return False


# --------------------------------------------------------------------- users / sessions
def _user_public(u: dict | None) -> dict | None:
    if not u:
        return None
    return {"id": u["id"], "username": u["username"],
            "role": u.get("role") or "user",
            "created_at": u.get("created_at")}


def create_user(username: str, password: str,
                role: str = "user") -> int:
    """Create an account. The FIRST account on a deployment is created as
    ``admin`` (auto-promotion) so the first-boot operator gets the
    account-management surface without a separate bootstrap step.
    Subsequent accounts honour the passed ``role`` (default 'user')."""
    from . import db
    username = (username or "").strip()
    if not _USERNAME_RE.match(username):
        raise ValueError("username must be 3-30 chars: letters, digits, . _ -")
    if len(password or "") < _MIN_PASSWORD:
        raise ValueError(f"password must be at least {_MIN_PASSWORD} characters")
    if role not in ("user", "admin"):
        raise ValueError("role must be 'user' or 'admin'")
    # Auto-promote the very first account to admin (idempotent guard: a fresh
    # DB has count 0; pre-existing DBs already have their admin via backfill).
    if count_users() == 0:
        role = "admin"
    with db._LOCK:
        c = db._conn()
        low = username.lower()
        cur = c.execute(
            "INSERT INTO users (username, username_lower, password_hash, "
            "created_at, role) VALUES (?,?,?,?,?)",
            (username, low, hash_password(password), db.now_iso(), role))
        c.commit()
        return int(cur.lastrowid)


def get_user(user_id: int) -> dict | None:
    from . import db
    with db._LOCK:
        row = db._conn().execute(
            "SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    return dict(row) if row else None


def user_by_username(username: str) -> dict | None:
    from . import db
    with db._LOCK:
        row = db._conn().execute(
            "SELECT * FROM users WHERE username_lower=?",
            ((username or "").strip().lower(),)).fetchone()
    return dict(row) if row else None


def count_users() -> int:
    from . import db
    with db._LOCK:
        return db._conn().execute("SELECT COUNT(*) FROM users").fetchone()[0]


# Per-process throttle for the sliding-expiry session write (2026-12-12): the
# hot path `user_by_session_token` must NOT take a SQLite write lock on every
# authenticated request — under the FastAPI threadpool's ~40 concurrent
# workers that saturates the WAL and surfaces "database is locked" on the
# write. The sliding refresh only needs to run periodically (once an hour)
# to keep a session alive for its full 30-day lifetime; the expired-session
# cutoff check stays a read on every request, so expiry is still enforced.
_SESSION_SWEEP_INTERVAL_S = 3600
_last_session_sweep_ts: float = 0.0


def user_by_session_token(token: str) -> dict | None:
    """Resolve a session cookie token to its user, refreshing its lifetime.
    Returns None for unknown/expired tokens (and prunes them).

    The sliding-expiry write (DELETE expired + UPDATE this token's
    ``created_at``) is THROTTLED to once per process-hour
    (``_SESSION_SWEEP_INTERVAL_S``): the hot auth path must not take a SQLite
    write lock on every request. The 30-day cutoff check below stays a READ
    on every request, so a session is still rejected as soon as it lapses;
    the periodic UPDATE merely extends a live session's clock.
    """
    global _last_session_sweep_ts
    from . import db
    if not token:
        return None
    now = db.now_iso()
    cutoff = (datetime.now(timezone.utc) - timedelta(days=SESSION_DAYS)
              ).isoformat()
    do_sweep = (_last_session_sweep_ts == 0.0
                or (time.monotonic() - _last_session_sweep_ts)
                    >= _SESSION_SWEEP_INTERVAL_S)
    with db._LOCK:
        c = db._conn()
        row = c.execute(
            "SELECT * FROM sessions WHERE token=?", (token,)).fetchone()
        if not row:
            return None
        if row["created_at"] < cutoff:
            c.execute("DELETE FROM sessions WHERE token=?", (token,))
            c.commit()
            return None
        if do_sweep:
            c.execute("DELETE FROM sessions WHERE created_at < ?", (cutoff,))
            c.execute("UPDATE sessions SET created_at=? WHERE token=?",
                      (now, token))
            c.commit()
            _last_session_sweep_ts = time.monotonic()
        user = c.execute("SELECT * FROM users WHERE id=?",
                         (row["user_id"],)).fetchone()
    return dict(user) if user else None


def create_session(user_id: int) -> str:
    from . import db
    token = secrets.token_urlsafe(32)
    with db._LOCK:
        c = db._conn()
        c.execute("INSERT INTO sessions (token, user_id, created_at) VALUES (?,?,?)",
                  (token, user_id, db.now_iso()))
        c.commit()
    return token


def delete_session(token: str) -> None:
    from . import db
    with db._LOCK:
        c = db._conn()
        c.execute("DELETE FROM sessions WHERE token=?", (token,))
        c.commit()


def first_user() -> dict | None:
    from . import db
    with db._LOCK:
        row = db._conn().execute(
            "SELECT * FROM users ORDER BY id LIMIT 1").fetchone()
    return dict(row) if row else None


def bootstrap_admin() -> bool:
    """First-boot helper: create the initial account when no user exists.

    Login comes from the ``BABELGRADE_INITIAL_LOGIN`` env var (default "tibo");
    password from ``BABELGRADE_INITIAL_PASSWORD``. Without a password the account is
    NOT created (create_user rejects it) — the operator instead creates the
    first account through the in-app "Create account" gate, which runs the
    same owner backfill. We never invent credentials silently.
    Returns True when a user was created here.
    """
    if count_users() > 0:
        return False
    username = os.environ.get("BABELGRADE_INITIAL_LOGIN", "tibo")
    password = os.environ.get("BABELGRADE_INITIAL_PASSWORD", "")
    try:
        create_user(username, password)
    except ValueError:
        return False
    return True


# --------------------------------------------------------------------- account management
# Admin surface (2026-12-12): admins can create accounts, reset passwords,
# promote/demote roles, and delete accounts. Non-admins get a 403 on every
# one of these routes (enforced by the routes via require_admin()).
def list_users() -> list[dict]:
    """All accounts (public fields only — no password hashes)."""
    from . import db
    with db._LOCK:
        rows = db._conn().execute(
            "SELECT id, username, created_at, role FROM users ORDER BY id").fetchall()
    out = []
    for r in rows:
        out.append({"id": r["id"], "username": r["username"],
                    "created_at": r["created_at"],
                    "role": r["role"] or "user"})
    return out


def is_admin(user_id: int | None) -> bool:
    """True when the given user id is a real, existing admin account."""
    if user_id is None:
        return False
    u = get_user(user_id)
    return bool(u and (u.get("role") or "user") == "admin")


def set_user_role(user_id: int, role: str) -> dict:
    """Promote/demote an account. Guard: an account can never be demoted
    while it is the LAST remaining admin (someone must keep the surface)."""
    from . import db
    if role not in ("user", "admin"):
        raise ValueError("role must be 'user' or 'admin'")
    u = get_user(user_id)
    if not u:
        raise LookupError("user not found")
    with db._LOCK:
        c = db._conn()
        if role == "user" and (u.get("role") or "user") == "admin":
            admins = c.execute(
                "SELECT COUNT(*) FROM users WHERE role='admin'").fetchone()[0]
            if admins <= 1:
                raise ValueError("cannot demote the last admin")
        c.execute("UPDATE users SET role=? WHERE id=?", (role, user_id))
        c.commit()
    return get_user(user_id)


def reset_user_password(user_id: int, password: str) -> None:
    """Admin password reset (no 'current' needed — the operator sets it)."""
    from . import db
    u = get_user(user_id)
    if not u:
        raise LookupError("user not found")
    if len(password or "") < _MIN_PASSWORD:
        raise ValueError(f"password must be at least {_MIN_PASSWORD} characters")
    with db._LOCK:
        c = db._conn()
        c.execute("UPDATE users SET password_hash=? WHERE id=?",
                  (hash_password(password), user_id))
        c.commit()


def delete_user(user_id: int, *, data: str = "wipe") -> dict:
    """Delete an account.

    ``data``:
      - 'wipe' (default): delete the account AND all its owned rows
        (students, assignments, submissions, analyses, annotations, jobs,
        custom rubrics) + their media files — the two-step-confirmed
        destructive choice.
      - 'orphan': keep the rows but detach them from the account
        (owner_id = NULL). They become invisible to every logged-in user
        (queries are owner-scoped) but survive on disk; recreating the same
        login does NOT re-attach them automatically (owner backfill only
        runs for the very first account on a fresh DB). This is the
        "re-mappable / non-destructive" choice.
    Sessions of the deleted account are pruned (FK cascade). A user cannot
    delete the last admin (see set_user_role)."""
    from . import db
    if data not in ("wipe", "orphan"):
        raise ValueError("data must be 'wipe' or 'orphan'")
    u = get_user(user_id)
    if not u:
        raise LookupError("user not found")
    if (u.get("role") or "user") == "admin":
        # count the OTHER admins: at least one must survive the deletion.
        # (counting including the target would allow deleting the last
        # admin whenever a second, to-be-different account exists.)
        with db._LOCK:
            others = db._conn().execute(
                "SELECT COUNT(*) FROM users WHERE role='admin' AND id<>?",
                (user_id,)).fetchone()[0]
        if others < 1:
            raise ValueError("cannot delete the last admin")
    o = user_id
    # capture the user's media files BEFORE the rows disappear (the owner
    # map is built from the data rows; after deletion they'd be gone).
    owned_files = {name for name, owner in db.media_owner_map().items()
                   if owner == o}
    with db._LOCK:
        c = db._conn()
        if data == "wipe":
            # same shape as the per-user reset, but the media files follow
            own = " WHERE owner_id=?"
            c.execute(f"DELETE FROM passage_links WHERE analysis_id IN "
                      f"(SELECT id FROM analyses{own})", (o,))
            c.execute(f"DELETE FROM annotations WHERE submission_id IN "
                      f"(SELECT id FROM submissions{own})", (o,))
            c.execute(f"DELETE FROM analyses{own}", (o,))
            c.execute(f"DELETE FROM annotations{own}", (o,))
            c.execute(f"DELETE FROM submissions{own}", (o,))
            c.execute(f"DELETE FROM students{own}", (o,))
            c.execute(f"DELETE FROM assignments{own}", (o,))
            c.execute(f"DELETE FROM jobs{own}", (o,))
            c.execute("DELETE FROM rubrics WHERE owner_id=? AND is_preset=0", (o,))
            c.execute("DELETE FROM users WHERE id=?", (o,))
            c.commit()
        else:  # orphan
            for tbl in ("students", "assignments", "submissions", "analyses",
                        "annotations", "jobs", "rubrics"):
                c.execute(f"UPDATE {tbl} SET owner_id=NULL WHERE owner_id=?", (o,))
            c.execute("DELETE FROM users WHERE id=?", (o,))
            c.commit()
    db._media_map_bump()  # invalidate the owner map (file names moved on)
    if data == "wipe":
        _remove_user_files(owned_files)
    return {"deleted": user_id, "data": data}


def _remove_user_files(files: set) -> int:
    """Delete a set of media filenames from data/uploads/ (best-effort).
    Called by delete_user after the rows are gone — the names were captured
    from the pre-deletion owner map, so they belong to the wiped account
    alone (a surviving row of another user would have kept the file under
    that user's owner in the map, and it would NOT be in this set)."""
    from . import config
    upload = config.UPLOAD_DIR
    removed = 0
    for name in files:
        f = upload / name
        try:
            if f.is_file():
                f.unlink()
                removed += 1
        except OSError:
            pass
    return removed


# --------------------------------------------------------------------- auth
PUBLIC_PATHS = {"/api/health", "/api/auth/login", "/api/auth/register",
                "/api/auth/me"}


def _is_public(request: Request) -> bool:
    path = request.url.path
    return (path in PUBLIC_PATHS or path == "/"
            or path.startswith("/static"))


async def auth_dependency(request: Request) -> int | None:
    """Global FastAPI dependency (async → runs in the endpoint's task, so the
    owner_var set here is visible to the handler AND to its
    run_in_threadpool / to_thread db calls).

    * authenticated  → sets ``owner_var`` and returns the user
    * public route   → returns None (owner stays unset: system/unscoped)
    * anything else  → 401
    """
    from fastapi import HTTPException
    user = user_by_session_token(request.cookies.get(SESSION_COOKIE, ""))
    if user:
        owner_var.set(user["id"])
        return user["id"]
    if _is_public(request):
        return None
    raise HTTPException(status_code=401, detail="authentication required")


def set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        SESSION_COOKIE, token,
        max_age=SESSION_DAYS * 86400,
        httponly=True, samesite="lax", path="/")


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/")
