"""BabelGrade - FastAPI application.

Run:  uvicorn app.main:app --host 0.0.0.0 --port 8090

The route handlers live in app/routes_*.py modules (2026-10-16 split from a
single 1700-line create_app). This module only wires the app together:
lifespan, auth gate, CORS, DB init + seed, router inclusion, static mounts.
Shared helpers: app/media.py (uploads/staging), app/config.py (paths+limits).
"""
import os
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from . import auth, db, jobs
from . import (routes_admin, routes_analyses, routes_analyze,
               routes_annotate, routes_assignments, routes_auth, routes_data,
               routes_db, routes_docs, routes_files, routes_health,
               routes_jobs, routes_rubrics, routes_roster, routes_students,
               routes_users)
from .config import STATIC_DIR
from .logging_setup import setup as _setup_logging
from .media import _migrate_default_titles, seed_rubrics


def create_app() -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # First-boot: create the initial account when no user exists yet
        # (login from BABELGRADE_INITIAL_LOGIN env, password from
        # BABELGRADE_INITIAL_PASSWORD; without a password the account has none and
        # login stays 401 — the operator sets it via the in-app flow or by
        # re-running with the env var). The owner backfill in
        # db._migrate_multiuser already ran in init_db; it attaches legacy
        # rows to user #1, which is exactly this account.
        import logging
        if auth.bootstrap_admin():
            logging.getLogger("elt.auth").info(
                "first boot: created initial account (%s)",
                os.environ.get("BABELGRADE_INITIAL_LOGIN", "tibo"))
            # The owner backfill already ran once at init_db time — but on a
            # true first boot there was no account yet, so it was a no-op.
            # Re-run it now that the initial account exists: attach every
            # legacy row (students, assignments, submissions, analyses,
            # annotations, jobs, non-preset rubrics) to it. Idempotent.
            db._migrate_multiuser()
        # V5 (2026-12-12): force a WAL checkpoint+truncate at boot. After an
        # unclean shutdown (or the auth dependency's per-request session
        # refresh writing on every request) the -wal file can sit at the
        # default 1000-page ceiling and pin a read lock, making the first
        # writes after boot fail with "database is locked". Truncating it on
        # a freshly-started, idle app is cheap and clears that poisoned state
        # before any request touches the DB.
        import logging as _lg
        try:
            if db._engine.IS_SQLITE:
                with db._LOCK:
                    _c = db._conn()
                    _c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                    _c.commit()
                _lg.getLogger("elt.db").info("boot: wal_checkpoint(TRUNCATE) done")
        except Exception as e:  # never block boot on a checkpoint failure
            _lg.getLogger("elt.db").warning("boot: wal_checkpoint failed: %s", e)
        jobs.start_workers()
        yield
        jobs.stop_workers()

    _setup_logging()   # A (2026-12-07): stable data/app.log sink for elt.*
    app = FastAPI(title="BabelGrade", version="1.0",
                 lifespan=lifespan,
                 # Global auth gate: every /api/* route (except PUBLIC_PATHS
                 # + static) requires the session cookie. Runs in the
                 # endpoint's task, so owner_var propagates to run_in_
                 # threadpool / to_thread db calls inside the handler.
                 dependencies=[Depends(auth.auth_dependency)])
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"],
                       allow_headers=["*"])
    db.init_db()
    seed_rubrics()
    _migrate_default_titles()   # point 8: smart titles for legacy rows

    app.include_router(routes_health.router)
    app.include_router(routes_auth.router)
    app.include_router(routes_rubrics.router)
    app.include_router(routes_roster.router)
    app.include_router(routes_students.router)
    app.include_router(routes_users.router)
    app.include_router(routes_data.router)
    app.include_router(routes_assignments.router)
    app.include_router(routes_admin.router)
    app.include_router(routes_db.router)
    app.include_router(routes_analyze.router)
    # NOTE (2026-10-17): routes_annotate MUST be mounted before
    # routes_analyses — FastAPI matches in registration order, so
    # GET /api/submissions/{sub_id}.ocr has to be tried BEFORE
    # GET /api/submissions/{sub_id} can swallow the ".ocr" suffix and
    # 422 on the int parse (the Annoter view loads its OCR through that
    # dotted route).
    app.include_router(routes_annotate.router)
    app.include_router(routes_jobs.router)
    app.include_router(routes_analyses.router)
    app.include_router(routes_files.router)
    app.include_router(routes_docs.router)

    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    # Cache-busting (2026-11-23): the single-file UI + grid-i18n.js ship new
    # code on every deploy; a phone that kept a STALE index.html (no
    # Cache-Control before) showed pre-fix behaviour until a manual hard
    # refresh. Revalidate every document/static response — the files are tiny
    # and served locally, so an ETag round-trip is the price of "always fresh".
    @app.middleware("http")
    async def no_cache_static(request: Request, call_next):
        resp = await call_next(request)
        if request.url.path in ("/",) or request.url.path.startswith("/static/"):
            resp.headers["Cache-Control"] = "no-cache, must-revalidate"
        return resp

    return app


app = create_app()
