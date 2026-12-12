"""Account management routes (2026-12-12): the admin surface.

Admins manage accounts from the Data menu:
* GET    /api/users                — list accounts (role, created_at)
* POST   /api/users                — create {username, password, role}
* POST   /api/users/{id}/password  — admin reset {password} (no 'current')
* POST   /api/users/{id}/role      — promote/demote {role}
* DELETE /api/users/{id}?data=…    — wipe|orphan (last admin protected,
                                     self-delete refused)

Every route is admin-gated via require_admin() (403 for a 'user' role).
"""
import sqlite3

from fastapi import APIRouter, HTTPException, Query

from . import auth

router = APIRouter()


def require_admin() -> int:
    """The authenticated caller, or a 403 when the role is not 'admin'."""
    o = auth.current_owner()
    if o is None:
        raise HTTPException(401, "authentication required")
    if not auth.is_admin(o):
        raise HTTPException(403, "admin role required")
    return o


@router.get("/api/users")
def list_users():
    require_admin()
    me = auth.current_owner()
    return {"users": auth.list_users(), "me": me}


@router.post("/api/users")
def create_user(payload: dict):
    require_admin()
    try:
        uid = auth.create_user(
            payload.get("username", ""),
            payload.get("password", ""),
            role=(payload.get("role") or "user"))
    except ValueError as e:
        raise HTTPException(422, str(e))
    except sqlite3.IntegrityError:
        raise HTTPException(409, "username already taken")
    u = auth.get_user(uid) or {}
    return {"id": uid, "username": u.get("username"),
            "role": u.get("role")}


@router.post("/api/users/{user_id}/password")
def reset_password(user_id: int, payload: dict):
    require_admin()
    try:
        auth.reset_user_password(user_id, (payload or {}).get("password", ""))
    except LookupError:
        raise HTTPException(404, "user not found")
    except ValueError as e:
        raise HTTPException(422, str(e))
    return {"password_reset": user_id}


@router.post("/api/users/{user_id}/role")
def set_role(user_id: int, payload: dict):
    me = require_admin()
    role = (payload or {}).get("role")
    if role not in ("user", "admin"):
        raise HTTPException(422, "role must be 'user' or 'admin'")
    # demoting your own account is allowed only when another admin keeps
    # the surface (the guard below raises otherwise) — but refuse it
    # outright so an admin never locks themselves out of management.
    if user_id == me and role == "user":
        raise HTTPException(409, "ask another admin to demote your account")
    try:
        auth.set_user_role(user_id, role)
    except LookupError:
        raise HTTPException(404, "user not found")
    except ValueError as e:
        raise HTTPException(409, str(e))
    u = auth.get_user(user_id) or {}
    return {"id": user_id, "username": u.get("username"), "role": role}


@router.delete("/api/users/{user_id}")
def delete_user(user_id: int,
                data: str = Query("wipe",
                                  description="wipe | orphan")):
    me = require_admin()
    if user_id == me:
        raise HTTPException(409, "log in as another admin to delete this "
                                 "account (or have it demoted first)")
    if data not in ("wipe", "orphan"):
        raise HTTPException(422, "data must be 'wipe' or 'orphan'")
    try:
        res = auth.delete_user(user_id, data=data)
    except LookupError:
        raise HTTPException(404, "user not found")
    except ValueError as e:
        raise HTTPException(409, str(e))
    return res
