"""DB status aggregation for /api/health (plan D3) — lot 2.

One compact, cheap read: registry state (check 1 only, ~ms) + snapshot
inventory. The FULL verify() is on-demand (GET /api/admin/db/verify) so
the health poll never runs the 6-check suite on every 4-second tick.
"""
import sqlite3

from . import migrations as _mig
from . import snapshots as _snap


def db_status(db_path) -> dict:
    """Shape:
    {"schema_version": 1,
     "migrations": {"applied": [1], "complete": true},
     "snapshots": {"count": 0, "last": null | {ts, version, size_mb, name}},
     "snapshot_skipped": null | "insufficient_space" | "snapshot read failed",
     "last_migration_snapshot": {"status": ..., "version": ...} | null}

    Read-only; a broken DB must not break /api/health — callers catch.
    """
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
