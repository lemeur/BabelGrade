"""Submissions (copies written/orales) + media ownership — persistence."""
import json

from . import db_tx, now_iso, _owner, _scoped
from . import assignments as _asgn
# ---------------------------------------------------------------- submissions
def create_submission(*, kind: str, source_type: str, payload_path: str,
                      title: str = "", student_id: int | None = None,
                      assignment_id: int | None = None,
                      language: str = "", duration_s: float | None = None,
                      target_level: str | None = None,
                      payload_meta: dict | None = None,
                      context: dict | None = None,
                      eval_notes: dict | None = None,
                      accommodations: str | None = None,
                      classroom: str | None = None,
                      student_match: dict | None = None) -> int:
    with db_tx() as c:
        cur = c.execute(
            "INSERT INTO submissions (student_id, assignment_id, kind, source_type, payload_path, title, "
            "language, duration_s, target_level, payload_meta_json, context_json, "
            "eval_notes_json, accommodations, classroom, student_match_json, created_at, owner_id) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (student_id, assignment_id, kind, source_type, payload_path, title, language,
             duration_s, target_level,
             json.dumps(payload_meta, ensure_ascii=False) if payload_meta else None,
             json.dumps(context, ensure_ascii=False) if context else None,
             json.dumps(eval_notes, ensure_ascii=False) if eval_notes else None,
             accommodations or None,
             classroom or None,
             json.dumps(student_match, ensure_ascii=False) if student_match else None,
             now_iso(), _owner()),
        )
        c.commit()
        _media_map_bump()
        return cur.lastrowid


def get_submission(sub_id: int) -> dict | None:
    where, wargs = _scoped("submissions", "sub")
    q = ("SELECT sub.*, st.name AS student_name, t.name AS assignment_name, "
         "t.note_track AS asg_note_track, t.note_classe AS asg_note_classe "
         "FROM submissions sub "
         "LEFT JOIN students st ON st.id=sub.student_id "
         "LEFT JOIN assignments t ON t.id=sub.assignment_id WHERE sub.id=?")
    a: list = [sub_id]
    if where:
        q += f" AND {where}"
        a += wargs
    with db_tx() as c:
        row = c.execute(q, a).fetchone()
    if not row:
        return None
    d = dict(row)
    if d.get("payload_meta_json"):
        try:
            d["payload_meta"] = json.loads(d["payload_meta_json"])
        except Exception:
            d["payload_meta"] = None
    d.pop("payload_meta_json", None)
    if d.get("context_json"):
        try:
            d["context"] = json.loads(d["context_json"])
        except Exception:
            d["context"] = None
    d.pop("context_json", None)
    if d.get("eval_notes_json"):
        try:
            d["eval_notes"] = json.loads(d["eval_notes_json"])
        except Exception:
            d["eval_notes"] = None
    d.pop("eval_notes_json", None)
    if d.get("ocr_json"):
        try:
            d["ocr"] = json.loads(d["ocr_json"])
        except Exception:
            d["ocr"] = None
    d.pop("ocr_json", None)
    if d.get("student_match_json"):
        try:
            d["student_match"] = json.loads(d["student_match_json"])
        except Exception:
            d["student_match"] = None
    d.pop("student_match_json", None)
    return d


def list_submissions(student_id: int | None = None, limit: int = 200,
                     classroom_prefix: str = "", title: str = "",
                     assignment_id: int | None = None,
                     unmatched: bool = False) -> list[dict]:
    q = ("SELECT sub.id, sub.kind, sub.source_type, sub.title, sub.language, sub.duration_s, "
         "sub.created_at, sub.target_level, st.name AS student_name, "
         "COALESCE(sub.classroom, st.classroom) AS classroom, "
         "t.name AS assignment_name, "
         "sub.student_id, sub.student_match_json, "
         "a.id AS analysis_id, a.overall_level, a.status, r.name AS rubric_name, "
         "a.validated_at, a.note20_json, a.ai_mode, "
         "a.report_lang, sub.report_lang AS sub_report_lang, "
         "a.ai_matrix_json IS NOT NULL AS ai_has "
         "FROM submissions sub "
         "LEFT JOIN students st ON st.id=sub.student_id "
         "LEFT JOIN assignments t ON t.id=sub.assignment_id "
         "LEFT JOIN analyses a ON a.submission_id=sub.id "
         "LEFT JOIN rubrics r ON r.id=a.rubric_id ")
    where = []
    args: list = []
    ow, owargs = _scoped("submissions", "sub")
    if ow:
        where.append(ow)
        args += owargs
    if student_id is not None:
        where.append("sub.student_id=?")
        args.append(student_id)
    if assignment_id:
        where.append("sub.assignment_id=?")
        args.append(assignment_id)
    pfx = (classroom_prefix or "").strip()
    if pfx:
        where.append("COALESCE(sub.classroom, st.classroom) LIKE ? ESCAPE '!'")
        args.append(pfx.replace("!", "!!").replace("%", "!%").replace("_", "!_") + "%")
    tl = (title or "").strip()
    if tl:
        where.append("sub.title LIKE ? ESCAPE '!'")
        args.append("%" + tl.replace("!", "!!").replace("%", "!%").replace("_", "!_") + "%")
    if unmatched:
        where.append("sub.student_id IS NULL")
    if where:
        q += "WHERE " + " AND ".join(where) + " "
    q += "ORDER BY sub.id DESC LIMIT ?"
    args.append(limit)
    with db_tx() as c:
        rows = c.execute(q, args).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        # expose the parsed match audit + an "unmatched" flag on every list row
        smj = d.get("student_match_json")
        try:
            d["student_match"] = json.loads(smj) if smj else None
        except Exception:
            d["student_match"] = None
        d.pop("student_match_json", None)
        d["unmatched"] = d.get("student_id") is None
        out.append(d)
    return out


def delete_submission(sub_id: int) -> None:
    """Delete one submission of the caller, its analyses, and — when no other
    surviving submission or assignment still references them — the stored
    media files."""
    o = _owner()
    own = " AND owner_id=?" if o is not None else ""
    args = (sub_id,) + ((o,) if o is not None else ())
    # capture the files BEFORE deleting (the rows go away below)
    own_files = _referenced_file_names("WHERE id=?" + own, args)
    with db_tx() as c:
        c.execute(f"DELETE FROM passage_links WHERE analysis_id IN "
                  f"(SELECT id FROM analyses WHERE submission_id=?{own})", args)
        c.execute(f"DELETE FROM analyses WHERE submission_id=?{own}", args)
        c.execute(f"DELETE FROM annotations WHERE submission_id=?{own}", args)
        c.execute(f"DELETE FROM submissions WHERE id=?{own}", args)
        c.commit()
        _media_map_bump()
    _remove_orphaned_files(own_files, also_assignments=True)


def set_submission_ocr(sub_id: int, ocr: dict) -> None:
    """Persist the OCR result (per-page LLM-transcribed lines + text) of a
    written submission's copy photos. ocr_json = {generated_at, engine,
    language, pages: [{name, w, h, lines: [{i, text, box:[x0,y0,x1,y1] in
    0..1000 normalized}], notes}]}."""
    where, wargs = _scoped("submissions")
    q = "UPDATE submissions SET ocr_json=? WHERE id=?"
    a2: list = [json.dumps(ocr, ensure_ascii=False), sub_id]
    if where:
        q += f" AND {where}"
        a2 += wargs
    with db_tx() as c:
        c.execute(q, a2)
        c.commit()


# ---------------------------------------------------------------- media ownership
# (2026-10-14) /api/files serves student copies + assignment material from
# data/uploads/. Filenames are random uuid4s (unguessable), but ownership must
# still be ENFORCED, not just hidden: a leaked URL (browser cache, logs, a
# shared link) must not let another teacher fetch a student's work or another
# teacher's assignment. media_owner_map() maps filename -> owner_id for every
# file referenced by a submission or an assignment; /api/files 404s any file
# whose owner != the caller. The map is cached 30 s and invalidated on
# submission/assignment create/delete.
_MEDIA_MAP_TTL = 30.0
_media_map = None  # (built_at, {filename: owner_id})


def _media_map_bump() -> None:
    global _media_map
    _media_map = None


def media_owner_map() -> dict:
    """{filename: owner_id} for every media referenced by a submission
    (payload_meta/context json) or an assignment (list + name columns).
    owner_id is None for system/unscoped builds (jobs worker context)."""
    global _media_map
    import time as _time
    now = _time.monotonic()
    if _media_map and now - _media_map[0] < _MEDIA_MAP_TTL:
        return _media_map[1]
    import json as _json
    out: dict = {}
    with db_tx() as c:
        for row in c.execute(
                "SELECT payload_meta_json, context_json, eval_notes_json, owner_id "
                "FROM submissions"):
            owner = row[3]
            for col in (row[0] or "", row[1] or "", row[2] or ""):
                col = (col or "").strip()
                if not col:
                    continue
                try:
                    d = _json.loads(col)
                except _json.JSONDecodeError:
                    continue
                if not isinstance(d, dict):
                    continue
                for v in d.values():
                    if isinstance(v, str) and v:
                        out.setdefault(v, owner)
                    elif isinstance(v, (list, tuple)):
                        for x in v:
                            if isinstance(x, str) and x:
                                out.setdefault(x, owner)
            # eval_notes may nest {pdf_name, photo_names} explicitly
            en = row[2] or ""
            try:
                en = _json.loads(en.strip()) if en.strip() else {}
            except _json.JSONDecodeError:
                en = {}
            if isinstance(en, dict):
                if isinstance(en.get("pdf_name"), str):
                    out.setdefault(en["pdf_name"], owner)
                for x in (en.get("photo_names") or []):
                    if isinstance(x, str) and x:
                        out.setdefault(x, owner)
    for row in _asgn.assignments_rows_all():
        d = _asgn._assignment_dict(row)
        owner = d.get("owner_id")
        for name in _asgn._assignment_file_names(d):
            out.setdefault(name, owner)
    _media_map = (now, out)
    return out


def _referenced_file_names(where_sql: str, args: tuple = ()) -> set:
    """Collect every string value (filename) found in the
    payload_meta_json / context_json of the matching submissions."""
    import json as _json
    out: set = set()
    with db_tx() as c:
        for row in c.execute(
                "SELECT payload_meta_json, context_json FROM submissions " + where_sql, args):
            for col in (row[0] or "", row[1] or ""):
                col = (col or "").strip()
                if not col:
                    continue
                try:
                    d = _json.loads(col)
                except _json.JSONDecodeError:
                    continue
                if not isinstance(d, dict):
                    continue
                for v in d.values():
                    if isinstance(v, str):
                        out.add(v)
                    elif isinstance(v, (list, tuple)):
                        out.update(x for x in v if isinstance(x, str))
    return out


def _remove_orphaned_files(own: set, also_assignments: bool = False) -> int:
    """Remove media files referenced by a deleted submission from
    data/uploads/ unless a surviving submission OR surviving assignment still
    references the same filename (shared context files survive). Audio
    files (aud-*) are not named in the JSON (their path is not persisted),
    so they are never touched by this cleanup — safe behaviour.
    """
    from .. import config
    upload_dir = config.UPLOAD_DIR
    if not upload_dir.is_dir() or not own:
        return 0
    used_by_others = _referenced_file_names("WHERE 1=1", ())  # every surviving submission
    removed = 0
    for name in own:
        if name in used_by_others:
            continue
        if also_assignments and _asgn.assignments_referencing_file(name):
            continue
        f = upload_dir / name
        if f.is_file():
            try:
                f.unlink()
                removed += 1
            except OSError:
                pass
    return removed




def update_submission(sub_id: int, *, payload_path: str | None = None,
                      source_type: str | None = None,
                      language: str | None = None,
                      duration_s: float | None = None,
                      target_level: str | None = None,
                      payload_meta: dict | None = None,
                      context: dict | None = None,
                      eval_notes: dict | None = None,
                      accommodations: str | None = None,
                      classroom: str | None = None,
                      student_match: dict | None = None,
                      report_lang: str | None = None) -> None:
    """Fill in a placeholder submission created at request time (the job
    worker completes it once the long processing has run)."""
    sets, args = [], []
    for col, val in (("payload_path", payload_path), ("source_type", source_type),
                     ("language", language), ("duration_s", duration_s),
                     ("target_level", target_level),
                     ("payload_meta_json", json.dumps(payload_meta, ensure_ascii=False)
                      if payload_meta else None),
                     ("context_json", json.dumps(context, ensure_ascii=False)
                      if context else None),
                     ("eval_notes_json", json.dumps(eval_notes, ensure_ascii=False)
                      if eval_notes else None),
                     ("accommodations", accommodations),
                     ("classroom", classroom),
                     ("student_match_json", json.dumps(student_match, ensure_ascii=False)
                      if student_match else None),
                     ("report_lang", report_lang)):
        if val is not None:
            sets.append(f"{col}= ?")
            args.append(val)
    if not sets:
        return
    args.append(sub_id)
    with db_tx() as c:
        c.execute(f"UPDATE submissions SET {', '.join(sets)} WHERE id=?", args)
        c.commit()
    _media_map_bump()


def apply_student_match(sub_id: int, student_id: int | None,
                        match: dict | None, classroom: str | None = None) -> None:
    """Batch-eval: bind a submission to a student + record the matching audit.

    The authoritative link is `student_id`; `match` is the audit trail
    (suggestion, confidence, evidence, matched_by) written to
    `student_match_json`. A `student_id` of None unlinks (the submission
    goes back to the "awaiting matching" pool). The filed `classroom` is
    written too when supplied (keeps the "bien ranger" key consistent).
    Scoped to the caller — a foreign submission is a no-op."""
    where, wargs = _scoped("submissions")
    sets = ["student_id=?", "student_match_json=?"]
    args: list = [student_id,
                  json.dumps(match, ensure_ascii=False) if match else None]
    if classroom is not None:
        sets.append("classroom=?")
        args.append(classroom)
    args.append(sub_id)
    q = f"UPDATE submissions SET {', '.join(sets)} WHERE id=?"
    if where:
        q += f" AND {where}"
        args += wargs
    with db_tx() as c:
        c.execute(q, args)
        c.commit()
    _media_map_bump()


