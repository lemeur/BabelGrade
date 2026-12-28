"""Rubric CRUD + official /20 conversion-table routes.

Extracted from main.py (2026-10-16 split).
"""
from fastapi import APIRouter, HTTPException

from . import db
from .rubrics import note_bands, suggest_note20
from .rubrics import NOTE_THRESHOLDS, note_vise
import uuid

router = APIRouter()


@router.get("/api/rubrics")
def list_rubrics(mode: str = ""):
    return db.list_rubrics(mode or None)

@router.get("/api/rubrics/{rubric_id}")
def get_rubric(rubric_id: str):
    r = db.get_rubric(rubric_id)
    if not r:
        raise HTTPException(404, "Rubric not found")
    return r

@router.post("/api/rubrics")
def create_rubric(payload: dict):
    pid = payload.get("id") or f"custom-{uuid.uuid4().hex[:8]}"
    payload["id"] = pid
    payload["name"] = payload.get("name") or "Untitled rubric"
    payload["mode"] = payload.get("mode") or "written"
    if payload["mode"] not in ("written", "oral"):
        raise HTTPException(422, "mode must be 'written' or 'oral'")
    payload["criteria"] = payload.get("criteria") or []
    if not payload["criteria"]:
        raise HTTPException(422, "at least one criterion required")
    db.upsert_rubric(payload)
    return db.get_rubric(pid)

@router.delete("/api/rubrics/{rubric_id}")
def delete_rubric(rubric_id: str):
    r = db.get_rubric(rubric_id)
    if not r:
        raise HTTPException(404, "Rubric not found")
    if r.get("is_preset"):
        raise HTTPException(400, "Preset rubrics cannot be deleted")
    db.delete_rubric(rubric_id)
    return {"deleted": rubric_id}

@router.get("/api/note-bands")
def get_note_bands(modalite: str = "", classe: str = "", track: str = ""):
    """Official conversion-table reference (note sur 20 -> attestation).

    Bands are in "points score" units (comprehension /90, expression /120),
    each mapping to a CEFR level AND to its official "Note sur 20" range
    (`n20`, tibo's B.O. transcription 2026-12-28: the /20 row is a per-band
    range, NOT a linear scale). The app does NOT grade off these — they are a
    teacher reference to cross-check against the official document. `verified`
    marks bands whose level label is explicitly printed in the document.
    """
    if not (modalite and classe and track):
        raise HTTPException(422, "modalite, classe and track are required")
    bands = note_bands(modalite, classe, track)
    return {"modalite": modalite, "classe": classe, "track": track,
            "bands": bands,
            "vise": note_vise(modalite, classe, track),
            "thresholds": NOTE_THRESHOLDS.get(modalite, ""),
            "verified": all(b.get("verified", False) for b in bands) if bands else False,
            "note": "Référence issue des tableaux de conversion officiels "
                    "(note sur 20 / points score). L'attestation de l'app est "
                    "calculée sur le score /120, pas sur ces bandes."}


@router.get("/api/note-suggest")
def get_note_suggest(score: float = -1, modalite: str = "", classe: str = "",
                     track: str = ""):
    """Official /20 note suggestion for a given attestation score.

    Rule (teacher, 2026-12-28): each /120 band carries its official "Note sur
    20" range (`n20`, positionally aligned on the fixed 8-column grid
    0 · 1-4 · 5-7 · 8-10 · 11-13 · 14-16 · 17-19 · 20). The suggestion carries
    that official range AND a single indicative note, the score's position
    within its /120 band interpolated onto the band's /20 range (clamped,
    rounded). E.g. comprehension première LVA, 15/120 -> band 15-20 (B1) ->
    /20 [17, 18, 19] -> note 17/20. The typed /20 note is compared against
    these ranges on the client, not against the /120 bounds.

    The app NEVER auto-fills the note field — this is a suggestion the
    teacher may apply or ignore.
    """
    if not (modalite and classe and track):
        raise HTTPException(422, "modalite, classe and track are required")
    if score is None or score < 0:
        raise HTTPException(422, "score must be a non-negative number")
    sug = suggest_note20(score, modalite, classe, track)
    if sug is None:
        return {"modalite": modalite, "classe": classe, "track": track,
                "score": int(round(score)), "suggestion": None}
    return {"modalite": modalite, "classe": classe, "track": track,
            "vise": note_vise(modalite, classe, track),
            **sug}

