"""Health probe route.

Extracted from main.py (2026-10-16 split).
"""
from fastapi import APIRouter

from . import asr, llm_client, whisper
from .db import DB_PATH
from .db.db_status import db_status

router = APIRouter()


@router.get("/api/health")
def health():
    db = {"ok": False}
    try:
        db = db_status(DB_PATH)
        db["ok"] = True
    except Exception:
        # a broken DB file must not mask the LLM/Whisper status — the
        # admin panel (db_status/verify) gives the detail.
        db = {"ok": False, "error": "unavailable"}
    active = asr.resolve()
    return {
        "ok": True,
        "llm": llm_client.health(),
        "whisper": {"available": "lazy", "model": whisper.MODEL_NAME,
                    "engine": active["id"]},
        "db": db,
    }
