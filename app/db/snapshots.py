"""Snapshot safety net — a coherent pre-migration copy (plan D2/D4), both backends.

A snapshot is a COHERENT copy of the database taken IMMEDIATELY BEFORE a
migration runs (registry included, pre-migration). That invariant makes the
restore story trivial and safe: a restored database always carries a
consistent `migrations` registry, and `init_db()` forward-migrates it from
there (D4.1). Restore NEVER downgrades (D4.2): a snapshot newer than this
image is refused.

Backends
--------
- **SQLite** (default, a file in data/): `VACUUM INTO` — a self-contained
  byte copy of the DB file (no -wal/-shm sidecars). Naming
  `babelgrade.db.snap-<utc>-v<N>.db` + a `.json` sidecar. This is the proven
  lot-1/2 mechanism, unchanged.
- **PostgreSQL** (opt-in, no file): a LOGICAL dump — `COPY … TO CSV` per
  table in FK-safe order (parents first), written to a directory
  `babelgrade.db.snap-<utc>-v<N>.pg/` carrying a `manifest.json` (version +
  per-table column lists + table order). No binary dependency: the app itself
  writes/reads the text CSV via `COPY`, so a fresh restore needs only
  PostgreSQL + this code (no `pg_dump` on the critical path).

Both backends share the retention / prune / list / restore machinery: keep at
most K = `BABELGRADE_SNAPSHOT_KEEP` (default 5) newest, global budget
`BABELGRADE_SNAPSHOT_MAX_MB` (default 1024). The `.pre-restore-<ts>` artifact
(the displaced live database, kept as a fallback) counts in the same window.

Soft/hard split (D2): additive migrations may skip the snapshot when the
volume is short (flag exposed to /api/health + the admin panel); destructive
ones refuse to boot instead — `snapshot_before(..., hard=True)` raises.
"""
import json
import os
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from . import migrations as _mig
from . import engine as _engine

KEEP_DEFAULT = 5
MAX_MB_DEFAULT = 1024
_SPACE_FACTOR = 1.2  # snapshot ≈ source size, WAL/slack included

# The stable base name every snapshot is prefixed with. On PG there is no
# database *file*, but keeping the same stem means list/restore/prune can
# treat both backends uniformly (`babelgrade.db.snap-…`).
_STEM = "babelgrade.db"

# FK-safe table order for the logical dump: every table's parents precede it,
# so a `COPY … FROM` re-import never hits a dangling reference. `migrations`
# (the registry) is included so a restore round-trips the version state. Any
# table present live but not listed here is appended at the end, keeping the
# dump total as the schema evolves.
_PG_TABLE_ORDER = (
    "migrations", "users", "rubrics", "students", "assignments", "settings",
    "sessions", "submissions", "analyses", "annotations", "passage_links",
    "jobs", "data_imports",
)


def _now_utc(usec: bool = False) -> str:
    """UTC timestamp for snapshot artifact names.

    Second resolution is enough for the (rare) SQLite pre-migration and
    pre-restore stamps — but the PG restore + migration-hook paths can take
    MORE THAN ONE artifact within a second (restore → immediate pre-migration
    snapshot, or two consecutive pre-migration snapshots), so the PG callers
    pass `usec=True` for microsecond resolution: two artifacts taken within
    the same second must land in DISTINCT directories or the second one
    silently overwrites the first (same `snap-<ts>-v<N>.pg` name).
    """
    fmt = "%Y%m%d-%H%M%S.%f" if usec else "%Y%m%d-%H%M%S"
    return datetime.now(timezone.utc).strftime(fmt)


def keep_count() -> int:
    return max(1, int(os.environ.get("BABELGRADE_SNAPSHOT_KEEP", KEEP_DEFAULT)))


def max_bytes() -> int:
    return int(os.environ.get("BABELGRADE_SNAPSHOT_MAX_MB", MAX_MB_DEFAULT)) * 1024 * 1024


# Last snapshot outcome, read by /api/health + the admin panel (plan D2).
# Values: None (boot no-op — no migration ran), "ok" (snapshot taken),
# "insufficient_space" (additive migration ran WITHOUT a snapshot).
LAST_SNAPSHOT: dict = {"status": None, "path": None, "version": None,
                       "skipped_reason": None}


# --------------------------------------------------------------------------- context
def pg_snap_base_dir() -> Path:
    """Where PG snapshots live (there is no database file to sit next to).

    Honours `BABELGRADE_SNAPSHOT_DIR`; otherwise the same volume the SQLite
    DB would live on (`<repo>/data/`), so "free space on the volume holding
    the database" is a single, coherent story on both backends.
    """
    env = (os.environ.get("BABELGRADE_SNAPSHOT_DIR") or "").strip()
    if env:
        return Path(env)
    return Path(_engine._default_db_path()).parent


def _snap_context(db_path):
    """(directory to scan, base name prefix) for a backend.

    `db_path` is the SQLite file (or a Path to it); `None` selects the
    PostgreSQL context (no file — the base dir + the shared stem).
    """
    if db_path is not None:
        db_path = Path(db_path)
        return db_path.parent, db_path.name
    return pg_snap_base_dir(), _STEM


def _path_size(p: Path) -> int:
    """Size in bytes; sums the tree for a directory (PG snapshots)."""
    if p.is_dir():
        return sum(f.stat().st_size for f in p.rglob("*") if f.is_file())
    return p.stat().st_size


# --------------------------------------------------------------------------- inventory
def _all_snap_files(db_path) -> list[Path]:
    """Snapshots + .pre-restore artifacts, newest first (mtime), both backends."""
    base, stem = _snap_context(db_path)
    if not base.is_dir():
        return []
    files = [p for p in base.glob(f"{stem}.snap-*.db")]
    files += [p for p in base.glob(f"{stem}.pre-restore-*")]
    files += [p for p in base.glob(f"{stem}.snap-*.pg") if p.is_dir()]
    files += [p for p in base.glob(f"{stem}.pre-restore-*.pg") if p.is_dir()]
    files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return files


def _read_version(path) -> int | None:
    """Last applied version inside a snapshot. None when it predates the
    registry table (pre-lot-1 files) or when it is a pre-restore artifact.
    No side effects (read-only)."""
    path = Path(path)
    # PostgreSQL logical-dump directory
    if path.is_dir():
        manifest = path / "manifest.json"
        if not manifest.is_file():
            return None
        try:
            m = json.loads(manifest.read_text())
            return m.get("version")
        except (json.JSONDecodeError, OSError):
            return None
    # SQLite file
    try:
        c = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        row = c.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='migrations'"
        ).fetchone()
        if row is None:
            c.close()
            return None
        v = c.execute("SELECT MAX(version) FROM migrations").fetchone()[0]
        c.close()
        return v
    except sqlite3.Error:
        return None


def prune(db_path, keep: int | None = None) -> list[str]:
    """Keep at most `keep` snapshot/pre-restore artifacts (newest first), then
    trim until the global byte budget fits. Returns removed names."""
    k = keep if keep is not None else keep_count()
    removed: list[str] = []
    files = _all_snap_files(db_path)
    for p in files[k:]:
        p.unlink(missing_ok=True) if not p.is_dir() else _rm_dir(p)
        removed.append(p.name)
    # budget
    while True:
        files = _all_snap_files(db_path)
        total = sum(_path_size(p) for p in files)
        if total <= max_bytes() or len(files) <= 1:
            break
        oldest = files[-1]
        (oldest.unlink(missing_ok=True) if not oldest.is_dir() else _rm_dir(oldest))
        removed.append(oldest.name)
    return removed


def _rm_dir(p: Path) -> None:
    shutil.rmtree(p, ignore_errors=True)


# --------------------------------------------------------------------------- snapshot
def snapshot_before(db_path: Path, pre_version: int, hard: bool = False) -> Path | None:
    """Take the pre-migration snapshot (SQLite path). Returns the file path, or
    None when skipped (soft, insufficient space). Raises RuntimeError when
    `hard` and the snapshot cannot be taken — the caller (init_db) lets that
    propagate so the app refuses to boot (D2b hard)."""
    global LAST_SNAPSHOT
    LAST_SNAPSHOT.update({"status": None, "path": None, "version": None,
                          "skipped_reason": None})
    d = Path(db_path).parent
    needed = int(db_path.stat().st_size * _SPACE_FACTOR) + 1
    free = shutil.disk_usage(d).free
    prune(db_path)
    if free < needed:
        # one more chance: the oldest snapshot may have been pruned by the
        # KEEP window only — dropping it explicitly frees its bytes
        files = _all_snap_files(db_path)
        if len(files) > 1:
            _drop(files[-1])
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


def _drop(p: Path) -> None:
    if p.is_dir():
        _rm_dir(p)
    else:
        p.unlink(missing_ok=True)


# --- PostgreSQL logical-dump snapshot (lot 2) ---------------------------------
# The PG dump/restore runs on a dedicated psycopg3 connection (the app's pool
# is never touched: a `COPY` stream blocks its connection until fully
# drained, and restore must not fight the live pool). `psycopg.connect` takes
# the plain `postgresql://` URI — `render_as_string` keeps the credential
# visible and strips the SQLAlchemy `+psycopg` driver prefix (the same
# pattern as `engine.ensure_database`). The driver itself is imported
# LAZILY inside the PG-only functions (a pure-SQLite install — and its
# boot chain `snapshots → db_status/routes_db` — never loads psycopg).


def _pg_connect(autocommit: bool = False):
    import psycopg
    from sqlalchemy.engine import make_url
    url = make_url(_engine.DB_URL)
    conninfo = url.render_as_string(hide_password=False).replace(
        "postgresql+psycopg://", "postgresql://", 1)
    return psycopg.connect(conninfo, autocommit=autocommit)


def _pg_table_order(cur) -> list[str]:
    """FK-safe dump order restricted to the tables actually present: the
    canonical order filtered to live tables + any live table not in the
    canonical list appended at the end (keeps a dump total across evolution).
    FK parentage in `_PG_TABLE_ORDER` was checked against the live `PRAGMA
    foreign_key_list` + the MetaData DDL (the v4 spec's `FOREIGN_KEYS`)."""
    live = {r[0] for r in cur.execute(
        "SELECT table_name FROM information_schema.tables "
        "WHERE table_schema='public' AND table_type='BASE TABLE'").fetchall()}
    order = [t for t in _PG_TABLE_ORDER if t in live]
    order += sorted(t for t in live if t not in _PG_TABLE_ORDER)
    return order


def _pg_columns(cur, table: str) -> list[str]:
    return [r[0] for r in cur.execute(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema='public' AND table_name=%s "
        "ORDER BY ordinal_position", [table]).fetchall()]


def _pg_dump_one_table(cur, table: str, cols: list[str], dst_dir: Path) -> None:
    """COPY one table to `<dst_dir>/<table>.csv` (text CSV, all values).

    The COPY TO stream must be fully DRAINED before the next command on the
    connection: psycopg3's `Copy.read()` returns one chunk (empty bytes at
    end-of-data) and the copy protocol only completes once the stream has
    been consumed — a half-read COPY leaves the connection blocked
    ("another command is already in progress" on the next statement).
    """
    colcsv = ", ".join(f'"{c}"' for c in cols)
    with cur.copy(f'COPY "{table}" ({colcsv}) TO STDOUT WITH (FORMAT csv)') as cp:
        chunks = []
        while True:
            buf = cp.read()
            if not buf:
                break
            chunks.append(bytes(buf))
    (dst_dir / f"{table}.csv").write_bytes(b"".join(chunks))


def _pg_dump_live(cur, dst_dir: Path, tables: list[str]) -> dict:
    """Dump the live DB's app tables to `dst_dir` (manifest + per-table CSV).
    Returns the manifest dict (also written to disk)."""
    dst_dir.mkdir(parents=True, exist_ok=True)
    cols_map, table_order = {}, []
    for t in tables:
        cols = _pg_columns(cur, t)
        if not cols:
            continue
        _pg_dump_one_table(cur, t, cols, dst_dir)
        cols_map[t] = cols
        table_order.append(t)
    manifest = {
        "backend": "postgresql",
        "version": None,
        "taken_at": datetime.now(timezone.utc).isoformat(),
        "table_order": table_order,
        "tables": cols_map,
    }
    (dst_dir / "manifest.json").write_text(json.dumps(manifest, indent=2))
    return manifest


def snapshot_before_pg(pre_version: int, hard: bool = False) -> Path | None:
    """Take the pre-migration snapshot on PostgreSQL (logical COPY dump).

    Mirrors `snapshot_before`'s soft/hard contract: soft skips + flags on a
    full volume (returns None), hard raises. Writes to a `.pg/` directory on
    the snapshot volume and returns its path on success. The dump runs on a
    dedicated connection (a COPY stream would block a pooled one).
    """
    global LAST_SNAPSHOT
    LAST_SNAPSHOT.update({"status": None, "path": None, "version": None,
                          "skipped_reason": None})
    base = pg_snap_base_dir()
    base.mkdir(parents=True, exist_ok=True)

    conn = _pg_connect(autocommit=True)
    try:
        cur = conn.cursor()
        db_size = int(cur.execute(
            "SELECT pg_database_size(current_database())").fetchone()[0])
        cur.close()
    finally:
        conn.close()

    needed = int(db_size * _SPACE_FACTOR) + 1
    free = shutil.disk_usage(base).free
    _prune_pg()
    if free < needed:
        files = _all_snap_files(None)
        if len(files) > 1:
            _drop(files[-1])
            free = shutil.disk_usage(base).free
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

    ts = _now_utc(usec=True)
    out = base / f"{_STEM}.snap-{ts}-v{pre_version}.pg"
    try:
        conn = _pg_connect()
        cur = conn.cursor()
        tables = _pg_table_order(cur)
        manifest = _pg_dump_live(cur, out, tables)
        manifest["version"] = pre_version
        (out / "manifest.json").write_text(json.dumps(manifest, indent=2))
        conn.commit()
        cur.close()
    except Exception as e:  # noqa: BLE001 - flag soft, surface hard
        try:
            conn.close()
        except Exception:
            pass
        if out.exists():
            _rm_dir(out)
        LAST_SNAPSHOT.update({"status": "insufficient_space",
                              "skipped_reason":
                              f"snapshot read failed: {e.__class__.__name__}"})
        if hard:
            raise RuntimeError(
                "BabelGrade: destructive migration requires a safety snapshot "
                f"but the PostgreSQL logical dump failed ({e}). Nothing was "
                "modified. Take a manual dump (pg_dump) and retry, or upgrade "
                "the image.")
        return None
    conn.close()
    _prune_pg()
    LAST_SNAPSHOT.update({"status": "ok", "path": str(out),
                          "version": pre_version})
    return out


def _prune_pg() -> None:
    prune(None)


# --------------------------------------------------------------------------- list
def list_snapshots(db_path) -> list[dict]:
    """Newest-first inventory (size + pre-migration version read read-only)."""
    out = []
    for p in _all_snap_files(db_path):
        name = p.name
        pre_restore = (".pre-restore-" in name)
        out.append({
            "name": name,
            "ts": datetime.fromtimestamp(p.stat().st_mtime,
                                         timezone.utc).isoformat(),
            "size_mb": round(_path_size(p) / 1048576, 1),
            "version": None if pre_restore else _read_version(p),
            "kind": "pre-restore" if pre_restore else "snapshot",
        })
    return out


# --------------------------------------------------------------------------- restore
def restore(db_path: Path, snapshot: Path,
            pre_version: int | None = None,
            now: str | None = None) -> dict:
    """Restore `snapshot` over `db_path` (SQLite path; plan D4.3, steps 3-6).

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


def restore_pg(snapshot_dir, pre_version: int | None = None,
               now: str | None = None) -> dict:
    """Restore a PostgreSQL logical-dump snapshot over the LIVE database in
    place (plan D4.3, PG twin of `restore`). There is no file to swap: the
    live PG data is (1) dumped to a `.pre-restore-<ts>.pg/` fallback, then
    (2) cleared + re-imported from the snapshot, then (3) forward-migrated
    from the snapshot's registry and verified. The same report shape as
    `restore` is returned; a snapshot NEWER than this image raises the
    "NEWER than this" error the route maps to 409.

    The dump + re-import run on a dedicated psycopg3 connection (one
    transaction — a COPY stream would block a pooled one, and the whole
    swap must be atomic). After it commits, the engine pool is disposed so
    the app's next request opens a FRESH connection (a fresh MVCC snapshot
    of the restored data; pooled pre-restore connections could otherwise
    keep serving the pre-restore state inside their open transactions).
    The caller route must NOT hold a `db_tx()` around this call — the pool
    is torn down under it.
    """
    snapshot_dir = Path(snapshot_dir)
    manifest_path = snapshot_dir / "manifest.json"
    if not manifest_path.is_file():
        raise RuntimeError(f"snapshot not found: {snapshot_dir.name}")
    from psycopg import sql as _psql  # lazy: driver needed for setval literal
    manifest = json.loads(manifest_path.read_text())
    ver = manifest.get("version")
    if ver is not None and ver > _mig.SCHEMA_VERSION:
        raise RuntimeError(
            "BabelGrade: this snapshot (v%d) is NEWER than this "
            "application image (v%d) — upgrade the container before "
            "restoring it." % (ver, _mig.SCHEMA_VERSION))
    table_order = [t for t in (manifest.get("table_order") or [])]
    cols_map = manifest.get("tables") or {}
    ts = now or _now_utc(usec=True)
    base = pg_snap_base_dir()
    base.mkdir(parents=True, exist_ok=True)
    displaced = base / f"{_STEM}.pre-restore-{ts}.pg"

    conn = _pg_connect()
    try:
        cur = conn.cursor()
        # 1 — displace the live DB (logical dump of the current app state).
        live_order = _pg_table_order(cur)
        _pg_dump_live(cur, displaced, live_order)
        conn.commit()
        # 2 — schema convergence: re-create anything the live schema lost
        # (a dropped table / a dropped trigger). A restore must leave the db
        # fully healthy, not just row-restored — `create_all(checkfirst)`
        # only creates MISSING objects, and the trigger twin is re-created if
        # absent (the dump is rows-only; it does not carry DDL).
        from . import schema as _schema
        from . import dialect as _dialect
        eng2 = _engine._engine()
        _schema.metadata.create_all(eng2)  # checkfirst=True by default
        if not _dialect.pg_trigger_exists(
                eng2.connect(), "trg_analyses_raw_default"):
            _schema.create_trigger(eng2)
        # 3 — clear + re-import in place. TRUNCATE is ONE statement (a
        # per-table TRUNCATE on a FK-referenced table fails; CASCADE clears
        # the referencing rows together — the app DB is dedicated, so the
        # cascade can only reach BabelGrade's own tables). Tables the live
        # schema does not carry are skipped; the dump's FK-safe order is
        # then honoured by the COPY re-import.
        live_now = {r[0] for r in cur.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema='public' AND table_type='BASE TABLE'").fetchall()}
        to_clear = [f'"{t}"' for t in table_order if t in live_now]
        if to_clear:
            cur.execute("TRUNCATE TABLE " + ", ".join(to_clear) + " CASCADE")
        for t in table_order:
            cols = cols_map.get(t)
            if not cols or t not in live_now:
                continue
            colcsv = ", ".join(f'"{c}"' for c in cols)
            with cur.copy(f'COPY "{t}" ({colcsv}) FROM STDIN WITH (FORMAT csv)') as cp:
                cp.write((snapshot_dir / f"{t}.csv").read_bytes())
        # 4 — resync sequences past the imported ids (a restore re-imports
        # explicit ids; the next auto-assign must not collide). `pg_get_
        # serial_sequence` returns the OWNED sequence of a column (None
        # where there is none — TEXT PKs, composite keys), so only real
        # identity/serial columns are setval'd. An EMPTY table is skipped:
        # its sequence stays at the creation default, and `setval(seq, 0)`
        # is refused by PostgreSQL anyway (out of bounds — identity
        # sequences start at 1).
        for t in table_order:
            cols = cols_map.get(t)
            if not cols or t not in live_now:
                continue
            for col in cols:
                seq = cur.execute(
                    "SELECT pg_get_serial_sequence(%s, %s)",
                    [t, col]).fetchone()[0]
                if seq:
                    mx = cur.execute(
                        f'SELECT MAX("{col}") FROM "{t}"').fetchone()[0]
                    if mx is None:
                        continue
                    # Literal-quoted sequence name (a catalog value, but
                    # never interpolated raw into DDL): `psycopg.sql.Literal`
                    # renders a properly quoted string literal; the max id
                    # itself is passed as a bound parameter.
                    seq_lit = _psql.Literal(seq).as_string(conn)
                    cur.execute(
                        f"SELECT setval({seq_lit}, %s, true)", [mx])
        # 5 — FK convergence: re-add the constraints the live schema lost
        # (create_all does not ALTER existing tables — it only creates
        # missing ones). The re-imported data is snapshot-consistent, so
        # every re-added constraint validates; the conventional PG name
        # (`<table>_<col>_fkey`) matches what the MetaData DDL created.
        from . import schema_spec as _spec
        for t in table_order:
            if t not in live_now:
                continue
            have_fk = {
                (r[0], r[1], r[2]) for r in cur.execute(
                    "SELECT kcu.column_name AS fcol, rcu.table_name AS rtbl, "
                    "rcu.column_name AS rcol FROM "
                    "information_schema.referential_constraints rc "
                    "JOIN information_schema.key_column_usage kcu "
                    "ON rc.constraint_name = kcu.constraint_name "
                    "AND rc.constraint_schema = kcu.constraint_schema "
                    "JOIN information_schema.constraint_column_usage rcu "
                    "ON rc.constraint_name = rcu.constraint_name "
                    "AND rc.constraint_schema = rcu.constraint_schema "
                    "WHERE rc.constraint_schema='public' AND kcu.table_name=%s",
                    [t]).fetchall()}
            for fk in _spec.FOREIGN_KEYS.get(t, []):
                fcol, rtbl, rcol = fk[0], fk[1], fk[2]
                if (fcol, rtbl, rcol) in have_fk:
                    continue
                on_delete = fk[3] if len(fk) > 3 else "NO ACTION"
                cur.execute(
                    f'ALTER TABLE "{t}" ADD CONSTRAINT "{t}_{fcol}_fkey" '
                    f'FOREIGN KEY ("{fcol}") REFERENCES "{rtbl}" ("{rcol}") '
                    f'ON DELETE {on_delete}')
        conn.commit()
        cur.close()
    finally:
        conn.close()

    # 6 — the app's pool still points at pre-restore state: dispose it so the
    # forward-migration + verify below (and every later request) open a
    # FRESH connection (a fresh MVCC snapshot of the restored data; pooled
    # pre-restore connections could otherwise keep serving the pre-restore
    # state inside their open transactions).
    _engine.reset_engine()

    # 7 — forward-migrate from the snapshot's registry + verify (through the
    # app's pooled handle, which speaks `?` + BEGIN/COMMIT on the PG backend).
    from . import db_tx
    with db_tx() as c:
        _mig.ensure_registry(c)
        applied = _mig.apply_migrations(c)
    with db_tx() as c2:
        from .verify import verify as _verify_db
        rep = _verify_db(c2)

    return {
        "restored_from": snapshot_dir.name,
        "pre_version": pre_version,
        "migrations_reapplied": applied,
        "now_version": _mig.SCHEMA_VERSION,
        "displaced": displaced.name,
        "verify_ok": rep["ok"],
        "verify_blocking": rep["blocking"],
        "verify_warnings": rep["warnings"],
    }
