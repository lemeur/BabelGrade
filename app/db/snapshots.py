"""Snapshot safety net — VACUUM INTO before schema migrations (plan D2/D4).

A snapshot is a COHERENT copy of the database file taken IMMEDIATELY BEFORE a
migration runs (registry included, pre-migration). That invariant makes the
restore story trivial and safe: a restored file always carries a consistent
`migrations` registry, and `init_db()` forward-migrates it from there
(D4.1). Restore NEVER downgrades (D4.2): a snapshot newer than this image
is refused.

Design notes
------------
- `VACUUM INTO` must run OUTSIDE a transaction and works on a read-only
  source — so the hook opens its OWN read-only connection (no write lock,
  no interference with the WAL write queue). Output mode = `delete`
  (self-contained, no -wal/-shm sidecars to copy).
- Naming: `babelgrade.db.snap-<utc>-v<N>.db` where N = PRE-migration
  version (what the snapshot actually contains) + a `.json` sidecar with
  the metadata. `.pre-restore-<ts>` files (the displaced live DB) count in
  the retention window K.
- Retention: K = `BABELGRADE_SNAPSHOT_KEEP` (default 5), newest kept;
  global budget `BABELGRADE_SNAPSHOT_MAX_MB` (default 1024). Prune runs
  before each snapshot; if space is still short, the oldest snapshot goes
  first.
- Soft/hard split (D2): additive migrations may skip the snapshot when
  disk is short (flag exposed to /api/health + admin panel); destructive
  ones refuse to boot instead — `snapshot_before(..., hard=True)` raises.
"""
import json
import os
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from . import migrations as _mig

KEEP_DEFAULT = 5
MAX_MB_DEFAULT = 1024
_SPACE_FACTOR = 1.2  # snapshot ≈ source size, WAL slack included


def _now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")


def keep_count() -> int:
    return max(1, int(os.environ.get("BABELGRADE_SNAPSHOT_KEEP", KEEP_DEFAULT)))


def max_bytes() -> int:
    return int(os.environ.get("BABELGRADE_SNAPSHOT_MAX_MB", MAX_MB_DEFAULT)) * 1024 * 1024


# Last snapshot outcome, read by /api/health + the admin panel (plan D2).
# Values: None (boot no-op — no migration ran), "ok" (snapshot taken),
# "insufficient_space" (additive migration ran WITHOUT a snapshot).
LAST_SNAPSHOT: dict = {"status": None, "path": None, "version": None,
                      "skipped_reason": None}


def _snap_dir(db_path: Path) -> Path:
    return db_path.parent


def _all_snap_files(db_path: Path) -> list[Path]:
    """Snapshots + .pre-restore files, newest first (mtime)."""
    d = _snap_dir(db_path)
    files = [p for p in d.glob(db_path.name + ".snap-*.db")]
    files += [p for p in d.glob(db_path.name + ".pre-restore-*")]
    files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return files


def _read_version(path: Path) -> int | None:
    """Last applied version inside a snapshot file (read-only, no side
    effects). None when the file predates the registry table (pre-lot-1
    files — restore still valid, the boot stamps it)."""
    try:
        c = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        row = c.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='migrations'"
        ).fetchone()
        if row is None:
            return None
        v = c.execute("SELECT MAX(version) FROM migrations").fetchone()[0]
        c.close()
        return v
    except sqlite3.Error:
        return None


def prune(db_path: Path, keep: int | None = None) -> list[str]:
    """Keep at most `keep` snapshot/pre-restore files (newest first),
    then trim until the global budget fits. Returns removed names."""
    k = keep if keep is not None else keep_count()
    removed: list[str] = []
    files = _all_snap_files(db_path)
    for p in files[k:]:
        p.unlink(missing_ok=True)
        removed.append(p.name)
    # budget
    while True:
        files = _all_snap_files(db_path)
        total = sum(p.stat().st_size for p in files)
        if total <= max_bytes() or len(files) <= 1:
            break
        oldest = files[-1]
        oldest.unlink(missing_ok=True)
        removed.append(oldest.name)
    return removed


def snapshot_before(db_path: Path, pre_version: int, hard: bool = False) -> Path | None:
    """Take the pre-migration snapshot. Returns the file path, or None when
    skipped (soft, insufficient space). Raises RuntimeError when `hard`
    and the snapshot cannot be taken — the caller (init_db) lets that
    propagate so the app refuses to boot (D2b hard)."""
    global LAST_SNAPSHOT
    LAST_SNAPSHOT.update({"status": None, "path": None, "version": None,
                          "skipped_reason": None})
    d = _snap_dir(db_path)
    needed = int(db_path.stat().st_size * _SPACE_FACTOR) + 1
    free = shutil.disk_usage(d).free
    prune(db_path)
    if free < needed:
        # one more chance: the oldest snapshot may have been pruned by the
        # KEEP window only — dropping it explicitly frees its bytes
        files = _all_snap_files(db_path)
        if len(files) > 1:
            files[-1].unlink(missing_ok=True)
            free = shutil.disk_usage(d).free
    if free < needed:
        LAST_SNAPSHOT.update({"status": "insufficient_space",
                              "skipped_reason":
                              f"need ≈{needed // 1024} KiB, free {free // 1024} KiB"})
        if hard:
            raise RuntimeError(
                "BabelGrade: destructive migration requires a safety "
                f"snapshot but the data volume is full (need ≈{needed // 1024 // 1024} "
                f"MiB, free {free // 1024 // 1024} MiB). Free space on the volume "
                "holding the database, then restart the container. Nothing was "
                "modified.")
        return None
    ts = _now_utc()
    out = d / f"{db_path.name}.snap-{ts}-v{pre_version}.db"
    # read-only source, no open transaction → VACUUM INTO is safe here
    src = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        src.execute(f"VACUUM INTO '{out.as_posix()}'")
    finally:
        src.close()
    side = out.with_suffix(".db.json")
    side.write_text(json.dumps({"version": pre_version,
                                "taken_at": datetime.now(timezone.utc).isoformat(),
                                "source_size": db_path.stat().st_size}))
    prune(db_path)
    LAST_SNAPSHOT.update({"status": "ok", "path": str(out),
                          "version": pre_version})
    return out


def list_snapshots(db_path: Path) -> list[dict]:
    """Newest-first inventory (size + pre-migration version read in ro)."""
    out = []
    for p in _all_snap_files(db_path):
        pre_restore = p.name.endswith(".pre-restore")
        out.append({
            "name": p.name,
            "ts": datetime.fromtimestamp(p.stat().st_mtime,
                                         timezone.utc).isoformat(),
            "size_mb": round(p.stat().st_size / 1048576, 1),
            "version": None if pre_restore else _read_version(p),
            "kind": "pre-restore" if pre_restore else "snapshot",
        })
    return out


def restore(db_path: Path, snapshot: Path,
            pre_version: int | None = None,
            now: str | None = None) -> dict:
    """Restore `snapshot` over `db_path` (plan D4.3, steps 3-6).

    Caller responsibilities: connections closed, owner authenticated.
    The displaced live DB is KEPT as `<db>.pre-restore-<ts>` (counts in
    retention K) so a second restore always has a fallback. Returns a
    report; raises RuntimeError for an unusable snapshot (409 in the
    route layer).
    """
    if not snapshot.is_file():
        raise RuntimeError(f"snapshot not found: {snapshot.name}")
    # 1 — integrity + version of the candidate (read-only)
    c = sqlite3.connect(f"file:{snapshot}?mode=ro", uri=True)
    try:
        ic = c.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        c.close()
    if ic != "ok":
        raise RuntimeError(f"snapshot integrity_check failed: {ic!r}")
    ver = _read_version(snapshot)
    # 2 — no downgrade (D4.2): a snapshot ahead of this image is refused
    if ver is not None and ver > _mig.SCHEMA_VERSION:
        raise RuntimeError(
            "BabelGrade: this snapshot (v%d) is NEWER than this "
            "application image (v%d) — upgrade the container before "
            "restoring it." % (ver, _mig.SCHEMA_VERSION))
    ts = now or _now_utc()
    displaced = db_path.with_name(f"{db_path.name}.pre-restore-{ts}")
    # 3 — the app closed every connection before calling us; move the
    # displaced file aside (same volume → rename, not copy)
    os.replace(db_path, displaced)
    for suffix in ("-wal", "-shm"):
        stale = db_path.with_name(db_path.name + suffix)
        if stale.exists():
            stale.unlink()
    # 4 — the snapshot becomes the live DB
    os.replace(snapshot, db_path)
    # 5 — forward-migrate from the snapshot's version + verify
    c2 = sqlite3.connect(str(db_path))
    try:
        _mig.ensure_registry(c2)
        applied = _mig.apply_migrations(c2)
        from .verify import verify as _verify_db
        rep = _verify_db(c2)
    finally:
        c2.close()
    return {
        "restored_from": snapshot.name,
        "pre_version": pre_version,
        "migrations_reapplied": applied,
        "now_version": _mig.SCHEMA_VERSION,
        "displaced": displaced.name,
        "verify_ok": rep["ok"],
        "verify_blocking": rep["blocking"],
        "verify_warnings": rep["warnings"],
    }
