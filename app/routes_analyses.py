"""Analysis routes: list/get/delete, teacher matrix update, transcript
correction, passage links, submission get/delete, student feedback report.

Extracted from main.py (2026-10-16 split).
"""
import json

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

from . import db, feedback_report
from .rubrics import compute_attestation, normalize_cefr, LEVEL_POINTS, CEFR_ORDER
from .config import _SET_NULL

router = APIRouter()


@router.get("/api/analyses")
def list_analyses(student_id: int = 0, limit: int = 200,
                 classroom_prefix: str = "", title: str = "",
                 assignment_id: int = 0, unmatched: int = 0):
    return [db.enrich_analysis(a) for a in
            db.list_submissions(student_id=student_id or None, limit=limit,
                                 classroom_prefix=classroom_prefix,
                                 title=title,
                                 assignment_id=assignment_id or None,
                                 unmatched=bool(unmatched))]

@router.get("/api/analyses/{analysis_id}")
def get_analysis(analysis_id: int):
    a = db.get_analysis(analysis_id)
    if not a:
        raise HTTPException(404, "analysis not found")
    return db.enrich_analysis(a)

@router.delete("/api/analyses/{analysis_id}")
def delete_analysis(analysis_id: int):
    # (2026-10-14) owner-scoped: get_analysis() already 404s a foreign
    # analysis for the caller, so only delete rows the caller owns.
    a = db.get_analysis(analysis_id)
    if not a:
        raise HTTPException(404, "analysis not found")
    with db.db_tx() as c:
        c.execute("DELETE FROM analyses WHERE id=?", (analysis_id,))
        c.commit()
    return {"deleted": analysis_id}

@router.put("/api/analyses/{analysis_id}")
def update_analysis_teacher(analysis_id: int, body: dict):
    """Teacher's counter-proposal: save edited per-criterion levels, the
    hand-set /20 note, and mark the attestation as validated.

    body: {
      "levels": {criterion_name: "A1".."C2"|""} optional,
      "points": {criterion_name: int} optional (adjusted points per criterion),
      "note20": {"modalite","classe","track","note"} | null optional,
      "validate": true | "revert" optional
    }
    `validate` writes `validated_at` (and snapshots the original AI matrix
    into ai_matrix_json on the FIRST validation only, so "revert" can go
    back to the AI's proposal); "revert" restores the AI matrix and clears
    the validation. Levels are stored INTO matrix_json (rubric_mapping
    suggested_level) so every read path recomputes the attestation from
    the teacher's levels. The /120 score stays the single source of truth
    — the /20 note is reference-only (never graded from).

    Points adjustment: if "points" is provided, the per-criterion point value
    is validated to be strictly between the points of the assigned level and
    the next higher level (e.g., B1=5 pts → can adjust to 6-9 pts, not 10+).
    Adjusted points are stored in matrix_json as "adjusted_points".
    """
    a = db.get_analysis(analysis_id)
    if not a:
        raise HTTPException(404, "analysis not found")
    body = body or {}
    sets: dict = {}
    levels = body.get("levels")
    points = body.get("points")
    if isinstance(levels, dict) or isinstance(points, dict):
        m = a.get("matrix_json")
        data = json.loads(m) if m else None
        if not isinstance(data, dict) or not isinstance(data.get("rubric_mapping"), list):
            raise HTTPException(400, "analysis has no editable rubric mapping")
        allowed = set()
        r = db.get_rubric(a.get("rubric_id") or "")
        if r:
            allowed = {c["name"] for c in r.get("criteria", [])}
        # Track level and points per criterion for validation
        entry_levels = {}
        entry_points = {}
        
        # First pass: update levels if provided. Tibo's rule (2026-12-20):
        # when a criterion's level actually CHANGES, its score resets to the
        # official points of the new level — drop any stored adjusted_points.
        # (The front sends ALL levels on every save, so we must compare
        # against the stored level, not pop unconditionally.)
        if isinstance(levels, dict):
            for entry in data["rubric_mapping"]:
                name = entry.get("criterion")
                if name in levels and (not allowed or name in allowed):
                    lvl = str(levels.get(name) or "").strip().upper()
                    if lvl and lvl not in ("A1", "A2", "B1", "B2", "C1", "C2"):
                        raise HTTPException(422, f"invalid level for criterion {name!r}")
                    old_lvl = normalize_cefr(entry.get("suggested_level") or "")
                    new_lvl = normalize_cefr(lvl)
                    entry["suggested_level"] = lvl
                    entry_levels[name] = lvl
                    if old_lvl != new_lvl:
                        entry.pop("adjusted_points", None)
        
        # Second pass: validate and update points if provided.
        # A null value = explicit reset to the official level points
        # (drops any stored adjusted_points).
        if isinstance(points, dict):
            for entry in data["rubric_mapping"]:
                name = entry.get("criterion")
                if name in points and (not allowed or name in allowed):
                    raw_pts = points.get(name)
                    if raw_pts is None:
                        entry.pop("adjusted_points", None)
                        continue
                    try:
                        adj_pts = int(raw_pts)
                    except (TypeError, ValueError):
                        raise HTTPException(422, f"invalid points value for criterion {name!r}")
                    
                    # Get the level for this criterion (from current entry or from levels update)
                    lvl = entry_levels.get(name) or (entry.get("suggested_level", "").strip().upper() if entry.get("suggested_level") else "")
                    
                    # If no level, can't validate points
                    if not lvl or lvl not in CEFR_ORDER:
                        raise HTTPException(422, f"cannot set points for criterion {name!r}: no valid level assigned")
                    
                    # Get points for current level and next level
                    cur_pts = LEVEL_POINTS.get(lvl)
                    if cur_pts is None:
                        raise HTTPException(422, f"invalid level {lvl!r} for criterion {name!r}")
                    
                    # Find next level
                    next_lvl = None
                    next_pts = None
                    try:
                        idx = CEFR_ORDER.index(lvl)
                        if idx + 1 < len(CEFR_ORDER):
                            next_lvl = CEFR_ORDER[idx + 1]
                            next_pts = LEVEL_POINTS.get(next_lvl)
                    except ValueError:
                        pass
                    
                    # Validate: points must be >= current level points and < next level points
                    if adj_pts < cur_pts:
                        raise HTTPException(422, f"points for criterion {name!r} must be at least {cur_pts} (level {lvl})")
                    if next_pts is not None and adj_pts >= next_pts:
                        raise HTTPException(422, f"points for criterion {name!r} must be less than {next_pts} (level {next_lvl})")
                    
                    # Store adjusted points
                    entry["adjusted_points"] = adj_pts
                    entry_points[name] = adj_pts
        
        # If levels or points were updated, persist the matrix
        if levels or points:
            sets["matrix_json"] = json.dumps(data, ensure_ascii=False)
            # For attestation rubrics, the stored overall level is the
            # attestation level derived from the TEACHER's levels (this is
            # what the history list/detail shows). Non-attestation rubrics
            # keep the AI's overall_level.
            if r and r.get("attestation"):
                att = compute_attestation(r, data.get("rubric_mapping", []))
                if att:
                    sets["overall_level"] = att["attestation"]
    # note20: key ABSENT = no change; null = clear; dict = save.
    if "note20" in body:
        note20 = body.get("note20")
        if note20 is None:
            sets["note20_json"] = _SET_NULL
        else:
            if not isinstance(note20, dict):
                raise HTTPException(422, "note20 must be an object or null")
            try:
                note = float(note20.get("note"))
            except (TypeError, ValueError):
                raise HTTPException(422, "note20.note must be a number")
            if not (0 <= note <= 45):
                raise HTTPException(422, "note20.note out of range 0–45")
            sets["note20_json"] = json.dumps({
                "modalite": note20.get("modalite") or "",
                "classe": note20.get("classe") or "",
                "track": note20.get("track") or "",
                "note": note,
            }, ensure_ascii=False)
    val = body.get("validate")
    if val in (True, "yes", "true"):
        sets["validated_at"] = db.now_iso()
        if not a.get("ai_matrix_json"):
            # first validation: keep the AI's original matrix for "revert"
            sets["ai_matrix_json"] = a.get("matrix_json")
    elif val in ("revert", False):
        if not a.get("ai_matrix_json"):
            raise HTTPException(409, "no AI snapshot to revert to yet")
        sets["matrix_json"] = a["ai_matrix_json"]
        sets["validated_at"] = _SET_NULL  # type: ignore[assignment]
    if not sets:
        return db.enrich_analysis(a)
    with db.db_tx() as c:
        col_exprs = []
        args = []
        for k, v in sets.items():
            if v is _SET_NULL:
                col_exprs.append(f"{k}=NULL")
            else:
                col_exprs.append(f"{k}=?")
                args.append(v)
        c.execute("UPDATE analyses SET " + ", ".join(col_exprs)
                  + " WHERE id=?", args + [analysis_id])
        c.commit()
    return db.enrich_analysis(db.get_analysis(analysis_id))

@router.post("/api/analyses/{analysis_id}/transcript-correction")
def save_transcript_correction(analysis_id: int, body: dict):
    """Save the teacher's corrected transcript (the ASR misheard some words).

    body: {
      "segments": [{"start": 0.0, "end": 3.2, "text": "…"}, ...],  // REQUIRED
      "mode": "original" | "corrected"   // which version the evaluator's
                                          // AI should use next (default:
                                          // "corrected" when saving)
    }
    Both versions are kept: the original stays in transcript_json, the
    correction in transcript_correction_json. `mode` switches which one the
    run-ai prompt receives (and which one the UI shows as active). The
    original Whisper timestamps/fluency metrics are kept (they are the
    audio's ground truth); only the text is replaced in the prompt.
    """
    a = db.get_analysis(analysis_id)
    if not a:
        raise HTTPException(404, "analysis not found")
    sub = db.get_submission(a["submission_id"])
    if not sub or sub.get("kind") != "oral":
        raise HTTPException(422, "transcript correction requires an oral analysis")
    body = body or {}
    segs = body.get("segments")
    if not isinstance(segs, list) or not segs:
        raise HTTPException(422, "segments list required")
    clean = []
    for s in segs:
        try:
            clean.append({"start": round(float(s.get("start", 0)), 2),
                          "end": round(float(s.get("end", 0)), 2),
                          "text": str(s.get("text", "")).strip()})
        except (TypeError, ValueError):
            raise HTTPException(422, "bad segment")
    mode = str(body.get("mode") or "corrected").strip().lower()
    if mode not in ("original", "corrected"):
        raise HTTPException(422, "mode must be original|corrected")
    db.update_analysis(
        analysis_id,
        transcript_correction_json=json.dumps(
            {"segments": clean, "updated_at": db.now_iso()},
            ensure_ascii=False),
        transcript_mode=mode,
    )
    return {"analysis_id": analysis_id, "transcript_mode": mode,
            "segments": clean}

@router.delete("/api/analyses/{analysis_id}/transcript-correction")
def clear_transcript_correction(analysis_id: int):
    """Remove the teacher's correction (the original ASR transcript becomes
    the sole source again)."""
    a = db.get_analysis(analysis_id)
    if not a:
        raise HTTPException(404, "analysis not found")
    db.update_analysis(
        analysis_id,
        transcript_correction_json=db._CLEAR,
        transcript_mode="original",
    )
    return {"analysis_id": analysis_id, "cleared": True}

@router.get("/api/analyses/{analysis_id}/passage-links")
def list_passage_links(analysis_id: int):
    a = db.get_analysis(analysis_id)
    if not a:
        raise HTTPException(404, "analysis not found")
    return {"links": db.passage_links(analysis_id)}

@router.post("/api/analyses/{analysis_id}/passage-links")
def add_passage_link(analysis_id: int, body: dict):
    """Link an annotated passage to a criterion: body {annotation_id, criterion}."""
    a = db.get_analysis(analysis_id)
    if not a:
        raise HTTPException(404, "analysis not found")
    body = body or {}
    ann_id = body.get("annotation_id")
    criterion = str(body.get("criterion") or "").strip()
    if not isinstance(ann_id, int) or not criterion:
        raise HTTPException(422, "annotation_id and criterion required")
    ann = db.get_annotation(ann_id)
    if not ann or ann["submission_id"] != a["submission_id"]:
        raise HTTPException(422, "annotation not found for this analysis")
    # criterion must belong to the analysis's rubric
    rubric = db.get_rubric(a.get("rubric_id") or "")
    names = {c["name"] for c in rubric["criteria"]} if rubric else set()
    if names and criterion not in names:
        raise HTTPException(422, f"unknown criterion '{criterion}'")
    link_id = db.link_passage(analysis_id, ann_id, criterion)
    return {"link_id": link_id, "linked": True}

@router.delete("/api/analyses/{analysis_id}/passage-links")
def remove_passage_link(analysis_id: int, annotation_id: int,
                        criterion: str = ""):
    a = db.get_analysis(analysis_id)
    if not a:
        raise HTTPException(404, "analysis not found")
    ok = db.unlink_passage(analysis_id, annotation_id, criterion)
    return {"deleted": ok}

@router.get("/api/submissions/{sub_id}")
def get_submission(sub_id: int):
    s = db.get_submission(sub_id)
    if not s:
        raise HTTPException(404, "submission not found")
    return s

@router.put("/api/submissions/{sub_id}/match")
def update_submission_match(sub_id: int, body: dict):
    """Batch-eval (2026-12-05): bind / re-bind / unbind a submission to a
    student, recording the teacher's decision in the matching audit.

    body:
      "student_id": int | null   — the chosen student (null = unlink back to
                                    the "awaiting matching" pool)
      "classroom":  str  (optional) — refresh the filed class if it changed

    `matched_by` is always "teacher" (the human confirmed or overrode the AI
    suggestion). Owner-scoped: a foreign submission is a 404."""
    s = db.get_submission(sub_id)
    if not s:
        raise HTTPException(404, "submission not found")
    sid = body.get("student_id")
    sid = int(sid) if sid not in (None, "", 0) else None
    if sid is not None:
        st = db.get_student(sid)
        if not st:
            raise HTTPException(422, "student not found")
    prev = s.get("student_match") or {}
    audit = {
        "status": "matched" if sid else "unmatched",
        "method": "teacher",
        "confidence": 1.0,
        "suggested_student_id": sid,
        "candidate_name": (db.get_student(sid) or {}).get("name") if sid else None,
        "alternatives": prev.get("alternatives") or [],
        "evidence": "appariement confirmé par l'enseignant"
                    if sid else "appariement retiré par l'enseignant",
        "matched_by": "teacher",
        "matched_at": db.now_iso(),
        "previous_ai_method": prev.get("method"),
        "previous_ai_confidence": prev.get("confidence"),
    }
    classroom = body.get("classroom")
    db.apply_student_match(sub_id, sid, audit,
                           classroom=(classroom.strip() or None)
                           if isinstance(classroom, str) else None)
    return {"submission_id": sub_id, "student_id": sid,
            "student_match": db.get_submission(sub_id).get("student_match")}

@router.delete("/api/submissions/{sub_id}")
def delete_submission(sub_id: int):
    # owner-scoped: a foreign submission is a 404 (same gate as
    # DELETE /api/analyses/{id}) — without it the db delete is a silent
    # no-op that still answered 200.
    if not db.get_submission(sub_id):
        raise HTTPException(404, "submission not found")
    db.delete_submission(sub_id)
    return {"deleted": sub_id}


# ------------------------------------------------- student feedback report
# The DIFFUSE-TO-STUDENT feedback report (2026-12-30, feat/feedback-report-pdf).
# The text fields are the teacher's editable territory (pre-filled from the
# AI draft); the per-criterion grid is READ-ONLY and re-derived live from the
# stored (validated) attestation, so it can never drift from the grade.
def _fr_get(analysis_id: int) -> dict:
    a = db.get_analysis(analysis_id)
    if not a:
        raise HTTPException(404, "analysis not found")
    return db.enrich_analysis(a)


@router.get("/api/analyses/{analysis_id}/feedback-report")
def get_feedback_report(analysis_id: int):
    """The report as the teacher sees it in the editor: saved text over the
    AI pre-fill (per field), the live grid, lang + context header."""
    return feedback_report.build_report(_fr_get(analysis_id))


@router.put("/api/analyses/{analysis_id}/feedback-report")
def save_feedback_report(analysis_id: int, body: dict):
    """Save the teacher's edited text (all four fields are sent). The grid
    is never stored: it is recomputed from the matrix on every read."""
    a = _fr_get(analysis_id)
    if not a.get("matrix"):
        raise HTTPException(422, "this analysis has no report to save")
    try:
        clean = feedback_report.clean_saved(body)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    db.update_analysis(analysis_id,
                        feedback_report_json=json.dumps(
                            clean, ensure_ascii=False))
    a2 = db.get_analysis(analysis_id)
    return feedback_report.build_report(db.enrich_analysis(a2)) \
        if a2 else {"analysis_id": analysis_id}


@router.delete("/api/analyses/{analysis_id}/feedback-report")
def clear_feedback_report(analysis_id: int):
    """Back to the AI pre-fill: drop the saved text (the grid is unaffected
    — it is derived, not stored)."""
    a = _fr_get(analysis_id)
    if not a.get("feedback_report_json"):
        return {"analysis_id": analysis_id, "cleared": False}
    db.update_analysis(analysis_id,
                       feedback_report_json=db._CLEAR)  # type: ignore[arg-type]
    return {"analysis_id": analysis_id, "cleared": True}


@router.get("/api/analyses/{analysis_id}/feedback-report.pdf")
def feedback_report_pdf(analysis_id: int):
    """The saved/merged report as a PDF (A4, paginated, labels in the
    report's language). Owner-scoped like every other analyses route."""
    a = _fr_get(analysis_id)
    feedback_report.recompute_if_needed(a)
    data = feedback_report.build_report(a)
    try:
        pdf = feedback_report.build_pdf_bytes(data)
    except Exception:
        raise HTTPException(500, "PDF generation failed")
    name = (data.get("context", {}).get("student") or "feedback").strip()
    slug = "".join(ch for ch in name if ch.isalnum() or ch in " -").strip()
    slug = (slug or "feedback").replace(" ", "_")[:40]
    return Response(content=pdf,
                    media_type="application/pdf",
                    headers={"Content-Disposition":
                             f'attachment; filename="feedback-report-{slug}.pdf"'})

