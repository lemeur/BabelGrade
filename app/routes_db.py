"""Admin routes: database integrity & snapshots (plan-migrations lot 2).

- GET  /api/admin/db/status  — schema version, migrations, snapshot list
- GET  /api/admin/db/verify  — full read-only 6-check report
- POST /api/admin/db/restore — restore a snapshot (type-RESTORE-confirmed)

These are single-tenant app-admin routes (the app gates every /api/*
behind the session; there is no multi-tenant admin layer to scope).

Backends (plan-db-portability): SQLite is the file-swap restore (os.replace
the live file, re-point via inode). PostgreSQL is an in-place logical
re-import (snapshots.restore_pg) that DISPOSES the engine pool — so the PG
restore path must NOT run inside a `db_tx()` (that would hold a pooled
connection across the pool teardown).
"""
import logging

from fastapi import APIRouter, HTTPException

from . import db
from .db import snapshots as db_snap
from .db.db_status import db_status
from .db.verify import verify

log = logging.getLogger(__name__)
router = APIRouter()

_SAFE_NAMES = ("snap-", "pre-restore-")  # never restore a foreign file


@router.get("/api/admin/db/status")
def db_status_route():
    try:
        status = db_status(db.DB_PATH)
    except Exception:
        log.exception("db status failed")
        raise HTTPException(500, "database status unavailable")
    status["backend"] = db._engine.backend_label()
    # Both backends keep the same key: SQLite = files next to the DB, PG =
    # the `.pg/` logical-dump directories + `.pre-restore-*.pg` fallbacks on
    # the snapshot volume. `restore_available` flags the capability for the
    # panel (it is True on both — the restore route is backend-aware).
    status["snapshots"]["list"] = db_snap.list_snapshots(db.DB_PATH)
    status["restore_available"] = True
    return status


@router.get("/api/admin/db/verify")
def db_verify_route():
    """Full 6-check report (blocking / warnings). Read-only."""
    with db.db_tx() as c:
        rep = verify(c)
    return rep


@router.post("/api/admin/db/restore")
def db_restore_route(payload: dict):
    """Restore a snapshot over the live DB (plan D4.3).

    `{"name": "<db>.snap-…-v0.db", "confirm": "RESTORE"}`. The displaced
    live DB is kept as a `.pre-restore-<ts>` fallback (retention K includes
    it), so a second restore always has one. No downgrade: a snapshot NEWER
    than this image is refused with 409.
    """
    if (payload.get("confirm") or "").strip() != "RESTORE":
        raise HTTPException(422, 'confirmation required: send {"confirm": "RESTORE"}')

    if db.DB_PATH is None:
        # PostgreSQL: in-place logical re-import (snapshots.restore_pg).
        # NOT wrapped in db_tx() — that path disposes the engine pool, so a
        # pooled connection held across it would be torn out from under us.
        return _restore_pg(payload)

    name = str(payload.get("name") or "")
    db_name = db.DB_PATH.name
    if not name.startswith(db_name + ".") or not any(
            name[len(db_name) + 1:].startswith(s) for s in _SAFE_NAMES):
        raise HTTPException(422, f"not a BabelGrade snapshot file: {name!r}")
    target = db.DB_PATH.parent / name
    if not target.is_file():
        raise HTTPException(404, f"snapshot not found: {name}")

    # D4.3: connections are NOT closed explicitly — _conn() re-points each
    # thread on inode change (the os.replace below swaps the file under us),
    # so post-restore reads automatically land on the restored DB.
    with db.db_tx():
        try:
            rep = db_snap.restore(db.DB_PATH, target,
                                  pre_version=db_snap._read_version(target))
        except RuntimeError as e:
            msg = str(e)
            # D4.2: no downgrade — 409 Conflict, the data is untouched
            if "NEWER than this" in msg:
                raise HTTPException(409, msg)
            # anything else: the displaced file is safe, report 500
            raise HTTPException(500, f"restore failed: {msg}")
        # forward-migrate the restored DB from its registry state
        try:
            db.init_db()
        except Exception:
            log.exception("post-restore init_db failed")
            raise HTTPException(500, "restore applied but re-migration "
                                     "failed — see server logs; the "
                                     "pre-restore file is kept.")
    rep["note"] = ("forward-migration from the snapshot registry completed; "
                   "verify report attached")
    return rep


def _restore_pg(payload: dict) -> dict:
    """PostgreSQL restore (logical-dump snapshot dir). Same user contract:
    confirmation + the 409 no-downgrade + 404/422 shape of the SQLite path.
    """
    name = str(payload.get("name") or "")
    stem = db_snap._STEM
    if not name.startswith(stem + ".") or not any(
            name[len(stem) + 1:].startswith(s) for s in _SAFE_NAMES):
        raise HTTPException(422, f"not a BabelGrade snapshot: {name!r}")
    target = db_snap.pg_snap_base_dir() / name
    if not target.is_dir():
        raise HTTPException(404, f"snapshot not found: {name}")
    try:
        rep = db_snap.restore_pg(
            target, pre_version=db_snap._read_version(target))
    except RuntimeError as e:
        msg = str(e)
        if "NEWER than this" in msg:
            raise HTTPException(409, msg)
        raise HTTPException(500, f"restore failed: {msg}")
    rep["note"] = ("in-place re-import from the snapshot registry completed; "
                   "verify report attached")
    return rep
