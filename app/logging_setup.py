"""Central logging setup for the BabelGrade app.

One stable file (data/app.log, RotatingFileHandler 5 MB × 5) carries every
``elt.*`` logger.  Access log (uvicorn) keeps going to stderr / uvicorn's
own sink — this module is for *application* logs (jobs, LLM calls, OCR,
matching, …) so that a job's lifecycle is reconstructable from a single,
version-controlled, predictable file, even when the server is launched in
the background with no stdout capture (the run.sh / process-session path).

Pattern (deliberately grep-friendly, one line per event, UTC timestamp):

    2026-12-07T10:23:11Z INFO    elt.jobs | job 395 ocr submission 911 start
    2026-12-07T10:48:31Z ERROR   elt.llm | job 395 ocr LLM attempt 2/3 timed out after 600.2 s (0 tokens received; model=qwen38-27b base=http://127.0.0.1:8078/v1)
    2026-12-07T10:48:31Z WARN    elt.jobs | job 395 ocr LLM timeout — retry #1 enqueued as job 397 (parent=395)

``elt.*`` loggers attach to the ``elt`` root; no StreamHandler is added here
so the logs don't duplicate on the terminal.  The FileHandler is the single
sink.  Re-invoking ``setup()`` is a no-op (idempotent) — the module is safe
to import-and-call from multiple entry points.
"""
from __future__ import annotations

import logging
import logging.handlers
import threading
from datetime import datetime, timezone
from pathlib import Path

_DATA_DIR = Path(__file__).resolve().parent.parent / "data"
_LOG_FILE = _DATA_DIR / "app.log"

_FORMAT = "%(asctime)sZ %(levelname)-5s %(name)s | %(message)s"
_DATE_FORMAT = "%Y-%m-%dT%H:%M:%S"


def _utc_formatter() -> logging.Formatter:
    class _UTCFormatter(logging.Formatter):
        def formatTime(self, record, datefmt=None):  # noqa: N802
            dt = datetime.fromtimestamp(record.created, tz=timezone.utc)
            return dt.strftime(datefmt or _DATE_FORMAT)

    return _UTCFormatter(_FORMAT)


_lock = threading.Lock()
_setup_done = False


def setup() -> None:
    """Configure the ``elt.*`` loggers to write to data/app.log.

    Idempotent: calling ``setup()`` twice is a no-op after the first.
    The log file is rotated at 5 MB, keeping 5 generations (app.log.1 …
    app.log.5).  ``elt`` root logger is INFO; ``elt.llm`` inherits INFO.
    """
    global _setup_done
    with _lock:
        if _setup_done:
            return
        _DATA_DIR.mkdir(parents=True, exist_ok=True)
        root = logging.getLogger("elt")
        root.setLevel(logging.INFO)
        # Avoid propagating to the Python root logger (which would send the
        # same records to stderr via lastResort / uvicorn's handler).
        root.propagate = False
        handler = logging.handlers.RotatingFileHandler(
            _LOG_FILE, maxBytes=5 * 1024 * 1024, backupCount=5,
            encoding="utf-8", delay=True,
        )
        handler.setFormatter(_utc_formatter())
        root.addHandler(handler)
        _setup_done = True


def log_file() -> Path:
    """Absolute path of the rotating app log (for tests / docs)."""
    return _LOG_FILE


__all__ = ["setup", "log_file"]
