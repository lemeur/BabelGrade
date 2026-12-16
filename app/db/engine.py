"""SQLAlchemy Core DB connector — the intermédiation layer (plan-db-portability D2).

This module is the single source of DB access for BabelGrade's two backends:

  * **SQLite** (default, `data/babelgrade.db`) — zero behaviour change. The
    legacy thread-local `_conn()` (sqlite3, RLock, inode restore-detection)
    is kept byte-identical so the app's existing call sites run unchanged on
    the proven path (see `__init__.py`). The engine here additionally serves
    the new D2 handles (`db_conn`/`db_tx`), the MetaData DDL (C3) and the
    portable introspection (C4).
  * **PostgreSQL** (opt-in, via `BABELGRADE_DB_URL`) — the engine *is* the
    backend. Every call site runs inside `db_tx()` / `db_conn()`; the
    `PGConn` facade is the PG execution surface under those handles
    (`?` → named bindings, transaction-control absorption, `lastval()`
    lastrowid, row materialisation). C2 retired the per-call bridge use:
    the facade's lifetime is now the operation, not the call.

The SQLAlchemy engine does the real DB work on both backends (dialect,
pooling, `pool_pre_ping`, parameter binding, MetaData DDL). Nothing in this
module re-implements a database driver — the `PGConn` bridge only adapts the
*calling style* (sqlite3 surface) to the engine for the sites not yet
converted. That is the "couche d'intermédiation" D2 asks for, with
SQLAlchemy Core underneath, not a home-grown DBAPI layer.

Configuration (D6):
  * `BABELGRADE_DB_URL` absent  -> `sqlite:///<repo>/data/babelgrade.db`
  * `BABELGRADE_DB_URL=postgresql+psycopg://user:pw@host:5432/db` -> PG
"""
from __future__ import annotations

import contextvars
import os
import re
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Connection as _SAConnection

# ---------------------------------------------------------------------------
# URL / path resolution (D2 / D6)
# ---------------------------------------------------------------------------
def _default_db_path() -> Path:
    """Same default as the legacy connector: <repo>/data/babelgrade.db,
    overridable via BABELGRADE_DB_PATH (test env override)."""
    return Path(os.environ.get("BABELGRADE_DB_PATH",
                               Path(__file__).resolve().parent.parent.parent
                               / "data" / "babelgrade.db"))


def _resolve_url() -> str:
    url = (os.environ.get("BABELGRADE_DB_URL") or "").strip()
    if url:
        return url
    return f"sqlite:///{_default_db_path()}"


def set_postgres_url(url: str) -> None:
    """Re-point the backend at a PostgreSQL URL (CI/test re-point).

    The mirror of the SQLite path where tests re-point `db.DB_PATH` at a
    throwaway file. Updates `DB_URL` (and `IS_SQLITE`/`IS_POSTGRES`/`DB_PATH`)
    and forces the next `_engine()` call to rebuild against the new URL.
    """
    global DB_URL, IS_SQLITE, IS_POSTGRES, DB_PATH
    u = url.strip()
    if not u:
        raise ValueError("set_postgres_url: empty URL")
    if u.lower().startswith("sqlite"):
        raise ValueError(
            "set_postgres_url: SQLite is the default — leave BABELGRADE_DB_URL "
            "unset and point BABELGRADE_DB_PATH / db.DB_PATH at the file instead")
    DB_URL = u
    IS_SQLITE = False
    IS_POSTGRES = True
    DB_PATH = None
    reset_engine()


def _sqlite_path_from_url(url: str) -> Path | None:
    if not url.lower().startswith("sqlite"):
        return None
    p = url[len("sqlite:///"):]
    return Path(p) if p else Path(os.getcwd())


DB_URL: str = _resolve_url()
IS_SQLITE: bool = DB_URL.lower().startswith("sqlite")
IS_POSTGRES: bool = not IS_SQLITE
# The SQLite file (None on PG). Kept for snapshots / restore / routes / tests,
# which are file-based (VACUUM INTO, os.replace, PRAGMA integrity_check).
DB_PATH: Path | None = _sqlite_path_from_url(DB_URL)


def backend_label() -> str:
    """Short human label for /api/health + the admin panel (lot 4 preview)."""
    if IS_SQLITE:
        return "sqlite"
    try:
        with _engine().connect() as c:
            v = c.execute(text("SHOW server_version")).scalar()
        if v:
            return f"postgresql {v.split('.')[0]}.{v.split('.')[1]}"
    except Exception:
        pass
    return "postgresql"


# ---------------------------------------------------------------------------
# Engine (lazy + resettable so tests can repoint BABELGRADE_DB_PATH / restore)
# ---------------------------------------------------------------------------
_ENGINE = None
_ENGINE_LOCK = threading.Lock()
_ENGINE_KEY = None  # the URL the live engine was built for


def _make_engine(url: str):
    kw = {"pool_pre_ping": True}
    if not url.lower().startswith("sqlite"):
        # PostgreSQL: the app is LLM-bound (DB idle), so a modest bounded pool
        # is plenty — but it must outgrow the concurrent request/job threads
        # that can hold a connection at once.
        kw["pool_size"] = 10
        kw["max_overflow"] = 20
    if url.lower().startswith("sqlite"):
        # check_same_thread=False: a pooled connection may be used from more
        # than one thread (FastAPI threadpool). SQLite serialises writes via
        # the WAL write lock; busy_timeout (below) waits instead of failing.
        kw["connect_args"] = {"check_same_thread": False}
    eng = create_engine(url, **kw)
    if url.lower().startswith("sqlite"):
        @event.listens_for(eng, "connect")
        def _bootstrap_sqlite(dbapi_conn, record):
            cur = dbapi_conn.cursor()
            try:
                cur.execute("PRAGMA foreign_keys=ON")
                cur.execute("PRAGMA busy_timeout=5000")
                cur.execute("PRAGMA journal_mode=WAL")
            except Exception:
                pass
            cur.close()
    return eng


def _engine():
    """The live engine (created lazily, rebuilt when the URL changes — used by
    the in-process test repoint and by post-restore re-point)."""
    global _ENGINE, _ENGINE_KEY
    with _ENGINE_LOCK:
        if _ENGINE is None or _ENGINE_KEY != DB_URL:
            if _ENGINE is not None:
                try:
                    _ENGINE.dispose()
                except Exception:
                    pass
            _ENGINE = _make_engine(DB_URL)
            _ENGINE_KEY = DB_URL
            global _ENGINE_GEN
            _ENGINE_GEN += 1
    return _ENGINE


_ENGINE_GEN = 0  # bumped on every engine rebuild (thread-local cache invalidation)


def engine_generation() -> int:
    """The build number of the live engine (cache-invalidation token)."""
    return _ENGINE_GEN


def set_sqlite_path(path) -> None:
    """Re-point the SQLite backend at a file (test repoint / BABELGRADE_DB_PATH).

    Mirror of `set_postgres_url` for the default backend: updates `DB_URL`
    (+ `IS_SQLITE`/`IS_POSTGRES`/`DB_PATH`) and forces the next `_engine()`
    call to rebuild against the new path.
    """
    global DB_URL, IS_SQLITE, IS_POSTGRES, DB_PATH
    p = Path(path)
    DB_URL = f"sqlite:///{p}"
    IS_SQLITE = True
    IS_POSTGRES = False
    DB_PATH = p
    reset_engine()


def reset_engine() -> None:
    """Dispose the live engine so the next access rebuilds it (test repoint /
    post-restore). Safe to call when no engine exists yet."""
    global _ENGINE, _ENGINE_KEY, _ENGINE_GEN
    with _ENGINE_LOCK:
        if _ENGINE is not None:
            try:
                _ENGINE.dispose()
            except Exception:
                pass
            _ENGINE = None
            _ENGINE_KEY = None
        _ENGINE_GEN += 1


def ensure_database() -> None:
    """Create the target database if missing (PostgreSQL only, no-op on
    SQLite). Connects to the default `postgres` maintenance database so a
    fresh host + URL just works; requires the URL user to have createdb or
    to be a superuser (documented in docs/, lot 4)."""
    if IS_SQLITE:
        return
    from sqlalchemy.engine import make_url
    import psycopg
    import logging
    url = make_url(DB_URL)
    admin_url = url.set(database="postgres")
    # Maintenance connection: raw psycopg with autocommit, NOT the
    # SQLAlchemy engine — `CREATE DATABASE` cannot run inside a
    # transaction block (SQLAlchemy's autobegin would wrap it) and
    # `str(URL)` masks the password. `render_as_string(hide_password=False)`
    # keeps the credential visible; the SQLAlchemy driver prefix
    # (`postgresql+psycopg://`) must go: psycopg only understands the
    # plain `postgresql://` URI form.
    conninfo = admin_url.render_as_string(
        hide_password=False).replace("postgresql+psycopg://",
                                     "postgresql://", 1)
    with psycopg.connect(conninfo, autocommit=True) as c:
        exists = c.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s",
            (url.database,)).fetchone()
        if exists is None:
            c.execute(f'CREATE DATABASE "{url.database}"')
            logging.getLogger("elt.db").info(
                "boot: created PostgreSQL database %r", url.database)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# D2 handles: per-request / per-step pooled connection (both backends)
# ---------------------------------------------------------------------------
_db_conn_var: contextvars.ContextVar = contextvars.ContextVar(
    "babelgrade_db_conn", default=None)


@contextmanager
def db_conn(commit: bool = True):
    """Acquire a pooled DBAPI connection for the current request/job step.

    Uniform across backends. On clean exit the transaction is committed
    (`commit=True`); on exception it is rolled back. The connection is
    published to a contextvar so deep read helpers can grab it via `current()`.

    Usage (the D2 target shape C2 moves call sites to)::

        with db.db_tx() as c:
            c.execute(text("INSERT ... VALUES (:a)"), {"a": ...})
    """
    conn = _engine().connect()
    token = _db_conn_var.set(conn)
    try:
        yield conn
        if commit:
            conn.commit()
    except BaseException:
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    finally:
        _db_conn_var.reset(token)
        conn.close()


def db_tx():
    """A write transaction: commit on success, rollback on error (alias of
    `db_conn(commit=True)`, the common case)."""
    return db_conn(commit=True)


def current() -> _SAConnection:
    """The active connection from the contextvar. Raises if none is active —
    call sites must run inside `db_conn()`/`db_tx()` (or use a legacy
    `_conn()` handle)."""
    c = _db_conn_var.get()
    if c is None:
        raise RuntimeError(
            "no active BabelGrade DB connection: wrap the call in "
            "`with db.db_tx() as c:` (legacy `db._conn()` sites still work "
            "until C2 converts them)")
    return c


# ---------------------------------------------------------------------------
# Portable SQL helpers
# ---------------------------------------------------------------------------
def named(sql: str, args):
    """Rewrite positional `?` placeholders to `:pN` named parameters.

    BabelGrade's raw SQL historically uses `?`. SQLAlchemy's `text()` accepts
    only named parameters, so this translates `(sql, (a, b, c))` into
    (`sql` with `:p0,:p1,:p2`, `{"p0": a, "p1": b, "p2": c}`). Single- and
    double-quoted string literals and `--` line comments are respected (a `?`
    inside them is NOT a placeholder).

    Named bindings already present in the SQL (`:n` from the dialect helpers)
    are left alone; when `args` is a mapping it is passed through verbatim.

    Returns `(new_sql, params_dict)`. With `args in (None, (), [])` the SQL is
    returned unchanged with an empty dict.
    """
    if args is None:
        return sql, {}
    if isinstance(args, dict):
        return sql, args
    seq = list(args)
    if not seq:
        return sql, {}
    out = []
    i = 0
    n = 0
    in_str = None
    in_line_comment = False
    L = len(sql)
    while i < L:
        ch = sql[i]
        if in_line_comment:
            out.append(ch)
            if ch == "\n":
                in_line_comment = False
            i += 1
            continue
        if in_str:
            out.append(ch)
            if ch == in_str:
                in_str = None
            i += 1
            continue
        if ch in ("'", '"'):
            in_str = ch
            out.append(ch)
            i += 1
            continue
        if ch == "-" and i + 1 < L and sql[i + 1] == "-":
            in_line_comment = True
            out.append(ch)
            i += 1
            continue
        if ch == "?":
            out.append(f":p{n}")
            n += 1
            i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out), {f"p{k}": seq[k] for k in range(n)}


def _split_statements(script: str):
    """Split an `executescript`-style SQL script into executable statements.

    Used only on PostgreSQL for the legacy DDL scripts (migrations / one-shots
    that are SQLite convergence paths; a fresh PG install builds its schema via
    MetaData instead, so this is rarely exercised). Naive `;` split that
    respects quotes; empty statements dropped.
    """
    stmts, buf = [], []
    in_str = None
    for ch in script:
        if in_str:
            buf.append(ch)
            if ch == in_str:
                in_str = None
            continue
        if ch in ("'", '"'):
            in_str = ch
            buf.append(ch)
            continue
        if ch == ";":
            s = "".join(buf).strip()
            if s:
                stmts.append(s)
            buf = []
            continue
        buf.append(ch)
    tail = "".join(buf).strip()
    if tail:
        stmts.append(tail)
    return stmts


# ---------------------------------------------------------------------------
# Row mapping (SQLAlchemy Row -> dict / positional / named all work)
# ---------------------------------------------------------------------------
class Row(tuple):
    """sqlite3.Row-compatible view over a SQLAlchemy row.

    Supports every access pattern the app + tests use:
      `dict(row)`, `row["col"]`, `row[0]`, `tuple(row)`, `list(row)`,
      `row.keys()`, `row._mapping`, iteration as values.
    """
    def __new__(cls, keys, values):
        return super().__new__(cls, tuple(values))

    def __init__(self, keys, values):
        self._keys = list(keys)
        super().__init__()

    def _idx(self, key):
        try:
            return self._keys.index(key)
        except ValueError:
            raise KeyError(key) from None

    def __getitem__(self, i):
        if isinstance(i, str):
            return tuple.__getitem__(self, self._idx(i))
        return super().__getitem__(i)

    def keys(self):
        return self._keys

    def index(self, key):
        # sqlite3.Row.index(key) -> position of `key` in the row.
        return self._idx(key)

    def items(self):
        return [(k, tuple.__getitem__(self, self._idx(k))) for k in self._keys]

    @property
    def _mapping(self):
        return {k: tuple.__getitem__(self, self._idx(k)) for k in self._keys}


def map_row(row):
    """Wrap a SQLAlchemy `Row` (or `None`) in a `Row` with named access.

    Built from the row's `_mapping` (a dict, last-wins on duplicate column
    names — the same semantics SQLite's `dict(sqlite3.Row)` gives) instead of
    `row.keys()`, which on this SQLAlchemy build resolves through
    `Row.__getattr__` and breaks on a column literally named `keys`.
    """
    if row is None:
        return None
    d = dict(row._mapping)
    return Row(list(d.keys()), list(d.values()))


# ---------------------------------------------------------------------------
# PostgreSQL calling-style bridge (used by `_conn()` on the PG backend)
# ---------------------------------------------------------------------------
# Transaction-control statements (sqlite3-style, used by the call sites and the
# migration runner) routed to engine-level ops so psycopg's raw-TXN edge cases
# ("COMMIT when no txn open", "BEGIN while autobegin already started one") are
# absorbed here instead of surfacing in the app.
_TXN_CONTROL = re.compile(r"^\s*(BEGIN(?:\s+\w+)?|COMMIT|ROLLBACK|END)\s*;?\s*$",
                          re.IGNORECASE)


class PGCursor:
    """sqlite3.Cursor-compatible result of `PGConn.execute`."""
    __slots__ = ("_result", "_rows", "_i", "lastrowid", "rowcount")

    def __init__(self, result, lastrowid=None, rowcount=0):
        self._result = result
        # DDL / DML results do not return rows — `fetchall()` on them raises
        # ResourceClosedError; only SELECT-style results materialise rows.
        # Materialise EAGERLY (the pool connection goes back on `close()`, and
        # the app reads `.fetchall()/.rowcount/.lastrowid` after the
        # `db_tx()` block has closed the connection). `dict(mapping)` is
        # last-wins on duplicate column names (`SELECT a.*, sub.id AS
        # submission_id`) — exactly the semantics of SQLite's
        # `dict(sqlite3.Row)`, so a `Row` wrapper built from it is
        # value-consistent (no key without a value).
        self._rows = ([Row(list(d.keys()), list(d.values()))
                       for d in (dict(r) for r in result.mappings().fetchall())]
                      if result is not None and result.returns_rows else [])
        self._i = 0
        self.lastrowid = lastrowid
        self.rowcount = rowcount

    def fetchone(self):
        if self._i >= len(self._rows):
            return None
        r = self._rows[self._i]
        self._i += 1
        return r

    def fetchall(self):
        out = self._rows[self._i:]
        self._i = len(self._rows)
        return out

    def __iter__(self):
        # sqlite3 cursors are iterable (consumes the same buffer as fetchone).
        while True:
            r = self.fetchone()
            if r is None:
                return
            yield r

    def fetchmany(self, size=1):
        out = self._rows[self._i:self._i + size]
        self._i += len(out)
        return out

    @property
    def total_changes(self):
        # sqlite3's total_changes = rows modified since connect. PG has no
        # equivalent; the one consumer (job_cleanup) only needs the count of
        # the last DELETE, which is the last rowcount.
        return self.rowcount


# Leading-keyword test so `lastval()` is consulted ONLY after an INSERT —
# `lastval()` returns the session's most-recent nextval() (an ERROR if none
# in the session — a failed server-side query would abort the PG
# transaction and poison every later statement on the connection).
_INSERT_RE = re.compile(r"^\s*INSERT\b", re.IGNORECASE)
# Target table of an INSERT (`INSERT [ONLY] INTO ["]name["] ...`).
_INSERT_TABLE_RE = re.compile(r"INSERT\s+INTO\s+(?:ONLY\s+)?(\"?)(\w+)\1",
                              re.IGNORECASE)
# Which tables carry an identity/serial PK (lastval() is safe only after an
# INSERT into one of them). Cached per backend for the life of the process —
# the schema is stable within one app run (migrations run at boot, before
# any entity INSERT).
_IDENTITY_CACHE: dict[str, bool] = {}


def _table_has_identity(conn, table: str) -> bool:
    """True when `table.id` is a GENERATED … AS IDENTITY column.

    PostgreSQL >= 10 records this in `pg_attribute.attidentity` ('' = not
    identity, 'a' = ALWAYS, 'd' = BY DEFAULT). There is no `pg_get_identity`
    function on PG 16, so the catalog column is the portable signal.
    Cached per table for the life of the process — the schema is stable
    within one app run (migrations run at boot, before any entity INSERT).
    """
    if table not in _IDENTITY_CACHE:
        try:
            row = conn.execute(
                text(
                    "SELECT attidentity FROM pg_attribute "
                    "WHERE attrelid = CAST(:t AS regclass) AND attname = 'id'"),
                {"t": table},
            ).fetchone()
            _IDENTITY_CACHE[table] = bool(row and row[0])
        except Exception:
            _IDENTITY_CACHE[table] = False
    return _IDENTITY_CACHE[table]


def _last_insert_id(conn, result, is_insert: bool, target_table: str | None):
    """Best-effort lastrowid for a SQLAlchemy result (PG identity).

    `text()` DML does NOT populate `result.inserted_primary_key` (Core/ORM
    constructs only), so fall back to `lastval()` — the PostgreSQL
    per-session "last nextval()" value, which is exactly the PK of the most
    recent identity/serial INSERT on THIS connection. Consulted ONLY when
    the INSERT targeted an identity table: `lastval()` errors on a session
    that never advanced a sequence, and that server-side error would abort
    the open transaction. Non-identity INSERTs (registry, settings, …)
    get lastrowid=None — no app call site reads it after those.
    """
    if not is_insert:
        return None
    try:
        ipk = result.inserted_primary_key
        if ipk:
            return ipk[0]
    except Exception:
        pass
    if target_table is None or not _table_has_identity(conn, target_table):
        return None
    try:
        return conn.execute(text("SELECT lastval()")).scalar()
    except Exception:
        return None


class PGConn:
    """sqlite3.Connection-compatible facade over the SQLAlchemy engine for the
    PostgreSQL backend.

    The execution surface every call site uses on PG (via the package's
    `db_tx()` / `db_exec()`): `?` placeholders are rewritten to named
    bindings, transaction-control statements map to engine-level ops,
    `lastrowid` comes from `lastval()` (gated on identity columns), and rows
    are materialised into `Row` wrappers. The engine does all the real DB
    work (dialect, pooling, parameter binding, transactions); this facade
    only adapts the *calling style*.
    """
    __slots__ = ("_c", "_tx_open", "total_changes")

    def __init__(self, sa_conn: _SAConnection):
        self._c = sa_conn
        self.total_changes = 0

    # -- sqlite3-compatible surface ----------------------------------------
    def execute(self, sql, args=None):
        # A `text()` clause (TextClause) carries its SQL in `.text` with
        # named bindings — normalise to a plain string (the `?`-rewriter
        # leaves `:named` bindings untouched when args is a mapping).
        if not isinstance(sql, str):
            sql = str(sql)
        # Transaction control (sqlite3 style) → engine-level ops: psycopg's
        # autobegin already opens a transaction on the first DML, and the
        # app + runner speak the sqlite3 vocabulary (BEGIN/COMMIT/ROLLBACK).
        m = _TXN_CONTROL.match(sql)
        if m:
            kw = m.group(1).upper()
            if kw.startswith("BEGIN"):
                if not self._c.in_transaction:
                    self._c.begin()
            elif kw in ("COMMIT", "END"):
                if self._c.in_transaction:
                    self._c.commit()
            else:  # ROLLBACK
                if self._c.in_transaction:
                    self._c.rollback()
            return PGCursor(_empty_result())
        s, p = named(sql, args)
        # PRAGMA / journal_mode / wal_checkpoint are SQLite-only: no-op on PG.
        if re.match(r"\s*PRAGMA\b", s, re.IGNORECASE):
            return PGCursor(_empty_result())
        is_insert = bool(_INSERT_RE.match(s))
        target_table = None
        if is_insert:
            m = _INSERT_TABLE_RE.match(s)
            target_table = m.group(2) if m else None
        res = self._c.execute(text(s), p)
        rc = res.rowcount
        lastrowid = _last_insert_id(self._c, res, is_insert, target_table)
        if rc and rc > 0:
            self.total_changes += rc
        return PGCursor(res, lastrowid=lastrowid, rowcount=rc)

    def executescript(self, script):
        for stmt in _split_statements(script):
            self.execute(stmt)

    def commit(self):
        self._c.commit()

    def rollback(self):
        self._c.rollback()

    @property
    def in_transaction(self):
        return self._c.in_transaction()

    def close(self):
        try:
            self._c.close()
        except Exception:
            pass


def _empty_result():
    """A result object with an empty row set (PRAGMA no-op on PG + the
    transaction-control statements routed to engine-level ops)."""
    class _E:
        returns_rows = False
        rowcount = 0
        inserted_primary_key = None
    return _E()


__all__ = [
    "DB_URL", "IS_SQLITE", "IS_POSTGRES", "DB_PATH", "backend_label",
    "reset_engine", "now_iso", "db_conn", "db_tx", "current", "named",
    "Row", "map_row", "PGConn", "PGCursor",
]
