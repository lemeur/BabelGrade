"""DB status aggregation for /api/health (plan D3) — lot 2.

One compact, cheap read: registry state (check 1 only, ~ms) + snapshot
inventory. The FULL verify() is on-demand (GET /api/admin/db/verify) so
the health poll never runs the 6-check suite on every 4-second tick.

Backends (plan-db-portability): SQLite reads a read-only FILE connection
(`db_path` given); PostgreSQL (db_path is None) runs the same registry read
on a pooled engine connection. The snapshot inventory on PG is the `.pg/`
logical-dump directories + `.pre-restore-*.pg` fallbacks on the snapshot
volume (`list_snapshots(None)` scans them).
"""
import sqlite3

from . import migrations as _mig
from . import snapshots as _snap


def _pg_registry_state() -> dict:
    """Registry state on the live PostgreSQL engine (read-only).

    Runs through the package's `db_tx()` handle (C2): one pooled connection,
    `?`-style SQL translated to named bindings by the PG execution facade,
    connection back to the pool on exit.
    """
    from . import db_tx
    with db_tx() as c:
        return _mig.registry_state(c)


def _snap_inventory_pg() -> dict:
    """Snapshot inventory on the PostgreSQL backend (db_path is None).

    Same shape as the SQLite branch (count + newest entry). The PG
    inventory is the `.pg/` logical-dump directories + `.pre-restore-*.pg`
    fallbacks on the snapshot volume — `list_snapshots(None)` scans it.
    """
    inv = _snap.list_snapshots(None)
    last = inv[0] if inv else None
    return {
        "count": len(inv),
        "last": (None if last is None
                 else {"ts": last["ts"], "version": last["version"],
                       "size_mb": last["size_mb"], "name": last["name"]}),
    }


def db_status(db_path) -> dict:
    """Shape:
    {"schema_version": 1,
     "migrations": {"applied": [1], "complete": true},
     "snapshots": {"count": 0, "last": null | {ts, version, size_mb, name}},
     "snapshot_skipped": null | "insufficient_space" | "snapshot read failed",
     "last_migration_snapshot": {"status": ..., "version": ...} | null}

    Read-only; a broken DB must not break /api/health — callers catch.
    `db_path is None` selects the PostgreSQL branch.
    """
    if db_path is None:
        reg = _pg_registry_state()
        return {
            "schema_version": _mig.SCHEMA_VERSION,
            "migrations": {
                "applied": reg["applied"],
                "complete": reg["complete"],
            },
            "snapshots": _snap_inventory_pg(),
            "snapshot_skipped": _snap.LAST_SNAPSHOT.get("skipped_reason"),
        }
    c = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        reg = _mig.registry_state(c)
        inv = _snap.list_snapshots(db_path)
    finally:
        c.close()
    last = inv[0] if inv else None
    snap_flag = _snap.LAST_SNAPSHOT.get("skipped_reason")
    return {
        "schema_version": _mig.SCHEMA_VERSION,
        "migrations": {
            "applied": reg["applied"],
            "complete": reg["complete"],
        },
        "snapshots": {
            "count": len(inv),
            "last": (None if last is None
                     else {"ts": last["ts"], "version": last["version"],
                           "size_mb": last["size_mb"], "name": last["name"]}),
        },
        "snapshot_skipped": snap_flag,
    }
