"""Analyses (rapports IA + attestation) — persistence."""
import json

from . import db_tx, now_iso, _owner, _scoped
from .rubrics import get_rubric
# ---------------------------------------------------------------- analyses
def create_analysis(submission_id: int, rubric_id: str | None, status: str = "processing",
                    owner: int | None = None) -> int:
    with db_tx() as c:
        cur = c.execute(
            "INSERT INTO analyses (submission_id, rubric_id, status, created_at, owner_id) "
            "VALUES (?,?,?,?,?)",
            (submission_id, rubric_id, status, now_iso(),
             owner if owner is not None else _owner()),
        )
        c.commit()
        return cur.lastrowid


# Sentinel passed to update_analysis() to force a column to NULL
_CLEAR = object()


def update_analysis(analysis_id: int, *, raw_markdown: str | None = None,
                    overall_level: str | None = None, matrix_json: str | None = None,
                    feedback: str | None = None, fluency_json: str | None = None,
                    transcript_json: str | None = None,
                    transcript_correction_json: str | None = None,
                    transcript_mode: str | None = None,
                    status: str | None = None,
                    error: str | None = None,
                    note20_json: str | None = None,
                    validated_at: str | None = None,
                    ai_matrix_json: str | None = None,
                    ai_mode: str | None = None,
                    ai_at: str | None = None,
                    report_lang: str | None = None,
                    feedback_report_json: str | None = None) -> None:
    sets, args = [], []
    for col, val in [("raw_markdown", raw_markdown), ("overall_level", overall_level),
                     ("matrix_json", matrix_json), ("feedback", feedback),
                     ("fluency_json", fluency_json), ("transcript_json", transcript_json),
                     ("transcript_correction_json", transcript_correction_json),
                     ("transcript_mode", transcript_mode),
                     ("status", status), ("error", error),
                     ("note20_json", note20_json), ("validated_at", validated_at),
                     ("ai_matrix_json", ai_matrix_json),
                     ("ai_mode", ai_mode), ("ai_at", ai_at),
                     ("report_lang", report_lang),
                     ("feedback_report_json", feedback_report_json)]:
        if val is _CLEAR:
            sets.append(f"{col}= NULL")
        elif val is not None:
            sets.append(f"{col}= ?")
            args.append(val)
    if not sets:
        return
    where, wargs = _scoped("analyses")
    q = f"UPDATE analyses SET {', '.join(sets)} WHERE id=?"
    a2: list = list(args)
    a2.append(analysis_id)
    if where:
        q += f" AND {where}"
        a2 += wargs
    with db_tx() as c:
        c.execute(q, a2)
        c.commit()


def get_analysis(analysis_id: int) -> dict | None:
    where, wargs = _scoped("analyses", "a")
    q = ("SELECT a.*, sub.kind, sub.source_type, r.name AS rubric_name, "
         "st.name AS student_name, sub.id AS submission_id, sub.title "
         "FROM analyses a "
         "JOIN submissions sub ON sub.id=a.submission_id "
         "LEFT JOIN rubrics r ON r.id=a.rubric_id "
         "LEFT JOIN students st ON st.id=sub.student_id "
         "WHERE a.id=?")
    a: list = [analysis_id]
    if where:
        q += f" AND {where}"
        a += wargs
    with db_tx() as c:
        row = c.execute(q, a).fetchone()
    return dict(row) if row else None


def enrich_analysis(a: dict) -> dict:
    """Hydrate JSON columns + recompute attestation from the stored matrix.

    Applied to every analysis row before it leaves the API (both the list
    and the detail endpoints, plus the job handles).
    """
    try:
        a["matrix"] = json.loads(a["matrix_json"]) if a.get("matrix_json") else None
    except Exception:
        a["matrix"] = None
    try:
        a["fluency"] = json.loads(a["fluency_json"]) if a.get("fluency_json") else None
    except Exception:
        a["fluency"] = None
    try:
        a["transcript"] = json.loads(a["transcript_json"]) if a.get("transcript_json") else None
    except Exception:
        a["transcript"] = None
    try:
        a["transcript_correction"] = (json.loads(a["transcript_correction_json"])
                                      if a.get("transcript_correction_json") else None)
    except Exception:
        a["transcript_correction"] = None
    a["transcript_mode"] = a.get("transcript_mode") or ("original" if a.get("transcript") else None)
    try:
        a["note20"] = json.loads(a["note20_json"]) if a.get("note20_json") else None
    except Exception:
        a["note20"] = None
    a["validated"] = bool(a.get("validated_at"))
    # Student feedback report (2026-12-30): the teacher's SAVED editable
    # text. The UI merges it over the AI pre-fill + the live grid; the
    # raw column stays in a["feedback_report_json"] (JSON string).
    try:
        a["feedback_report"] = (json.loads(a["feedback_report_json"])
                                if a.get("feedback_report_json") else None)
    except Exception:
        a["feedback_report"] = None
    # ai_has is a lightweight "ai_matrix_json IS NOT NULL" flag exposed by the
    # LIST query (which does not load the full blob); detail rows load the
    # blob itself. Use whichever is present so both paths backfill.
    a["has_ai_snapshot"] = bool(a.get("ai_matrix_json") or a.get("ai_has"))
    # Original AI recommendation, snapshotted on first validation. The UI's
    # Mode Évaluation shows the AI badge from THIS (not the current matrix,
    # which carries the teacher's levels once a counter-proposal is saved).
    try:
        a["ai_matrix"] = json.loads(a["ai_matrix_json"]) if a.get("ai_matrix_json") else None
    except Exception:
        a["ai_matrix"] = None
    # AI opinion metadata (dual-mode): which mode the last run used, and
    # when. Null until an AI run has happened (or it was stored directly
    # by the legacy analyze endpoints, mode "blind").
    a["ai_mode"] = a.get("ai_mode") or ("blind" if a["has_ai_snapshot"] else None)
    a["ai_at"] = a.get("ai_at") or None
    a["attestation"] = None
    if a.get("matrix") and a.get("rubric_name"):
        from ..rubrics import compute_attestation
        r = get_rubric(a.get("rubric_id") or "")
        if r and r.get("attestation"):
            a["attestation"] = compute_attestation(
                r, a["matrix"].get("rubric_mapping", []))
    return a


def latest_analysis_for_submission(submission_id: int) -> dict | None:
    where, wargs = _scoped("analyses", "a")
    q = ("SELECT a.* FROM analyses a WHERE a.submission_id=?"
         + (f" AND {where}" if where else "")
         + " ORDER BY a.id DESC LIMIT 1")
    with db_tx() as c:
        row = c.execute(q, [submission_id] + wargs).fetchone()
    return dict(row) if row else None


