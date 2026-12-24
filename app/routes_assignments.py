"""Assignment CRUD + stats routes (the "work to be assessed" entities).

Extracted from main.py (2026-10-16 split).
"""
import json

from fastapi import APIRouter, Form, HTTPException, UploadFile

from . import assess, auth, db, jobs, stats
from .media import _extract_pdf, _read_image_uploads, _transcribe_doc_audio
from typing import List

router = APIRouter()


def _validate_assignment_type(skill: str, kind: str) -> tuple[str | None, str | None]:
    """Normalize the exercise type: skill (comprehension|expression) +
    channel kind (written|oral). Empty values stay None (legacy subjects
    without a type keep working)."""
    skill = (skill or "").strip().lower()
    kind = (kind or "").strip().lower()
    if skill and skill not in ("comprehension", "expression"):
        raise HTTPException(422, "skill must be 'comprehension' or 'expression'")
    if kind and kind not in ("written", "oral"):
        raise HTTPException(422, "kind must be 'written' or 'oral'")
    return skill or None, kind or None


def _validate_note_grid(note_track: str, note_classe: str) -> tuple[str | None, str | None]:
    """Normalize the /20 note-suggestion grid (feat-note-suggest, 2026-12-21):
    note_track LVA|LVB + note_classe premiere|terminale. Empty values stay
    None — a subject without a grid leaves the report panel on its
    per-submission selection (legacy behaviour)."""
    track = (note_track or "").strip().upper()
    classe = (note_classe or "").strip().lower()
    if track and track not in ("LVA", "LVB"):
        raise HTTPException(422, "note_track must be 'LVA' or 'LVB'")
    if classe and classe not in ("seconde", "premiere", "terminale"):
        raise HTTPException(422, "note_classe must be 'seconde', 'premiere' or 'terminale'")
    return track or None, classe or None


def _parse_pieces_annotation(raw: str) -> list | None:
    """The `pieces` multipart field -> the validated role/re-read ANNOTATION
    list (a list of ``{id, roles, re_read, auto_classified}`` keyed by the
    deterministic legacy-column ids ``dph0``/``iph0``/``dpdf``/…).

    Phase 2 (2026-12-22): the client cannot know the server-generated
    ``pg-…`` filenames, so a save carries only the ROLE/RE-READ annotation
    per piece. The caller materialises it against the assignment's file
    columns (``pieces.materialize_pieces``) to recover the real names +
    kinds. An empty value returns None (the pieces stay DERIVED from the
    legacy columns at read time, no annotation written). 422 on broken JSON
    so a save can never store a half-corrupt list."""
    raw = (raw or "").strip()
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except Exception:
        raise HTTPException(422, "pieces must be a JSON array")
    if not isinstance(data, list):
        raise HTTPException(422, "pieces must be a JSON array")
    return data


def _merge_text_fields(base: str, extra: str) -> str:
    """Join a typed-text base (the legacy form field / pdf text-layer) with
    the lot-typed text for the same block. Empty base -> just the lot text;
    empty lot text -> just the base; both -> joined once with a blank line
    (a base already containing the lot text is not duplicated). Never loses
    typed material on the lots transition."""
    base = (base or "").strip()
    extra = (extra or "").strip()
    if not base:
        return extra
    if not extra:
        return base
    if extra in base:
        return base
    return (base + "\n\n" + extra).strip()


def _parse_lots_annotation(raw: str) -> list | None:
    """The `lots` multipart field -> the validated lot ANNOTATION list
    (a list of ``{id, roles, re_read, auto_classified, text,
    files:[{ref}]}`` where each file ``ref`` is the deterministic
    legacy-column id ``dph0``/``iph0``/``dpdf``/…). Phase 2.5 (2026-12-23):
    the editor groups its files into LOTS and ships only this annotation
    (the files themselves go under the same fixed multipart parts, grouped
    by the lot's primary role). An empty value returns None (the lots stay
    derived at read time, no annotation written). 422 on broken JSON."""
    raw = (raw or "").strip()
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except Exception:
        raise HTTPException(422, "lots must be a JSON array")
    if not isinstance(data, list):
        raise HTTPException(422, "lots must be a JSON array")
    return data


def _materialize_lots_fields(eff: dict, lots_raw: str) -> tuple[str | None, str | None]:
    """The `lots` field -> (lots_json, pieces_json) materialised against the
    effective file columns. Both stay in sync: lots_json is the editor's
    source of truth, pieces_json is its flat per-file projection so the
    legacy piece read paths (dataio export, eval-notes) see the same
    material. Returns (None, None) when the field is empty/absent."""
    from . import lots as _lots
    if not (lots_raw or "").strip():
        return None, None
    ann = _parse_lots_annotation(lots_raw)
    if ann is None:
        return None, None
    materialised = _lots.materialize_lots(eff, ann)
    lots_json = json.dumps(materialised, ensure_ascii=False)
    pieces_json = json.dumps(_lots.lots_to_pieces(materialised), ensure_ascii=False)
    return lots_json, pieces_json

@router.get("/api/assignments")
def list_assignments_endpoint():
    from . import pieces as _pieces
    from . import lots as _lots
    out = db.list_assignments()
    for row in out:
        row["pieces"] = _pieces.pieces_from_assignment(row)
        row["lots"] = _lots.lots_from_assignment(row)
    return out

@router.get("/api/assignments/{assignment_id}")
def get_assignment_endpoint(assignment_id: int):
    t = db.get_assignment(assignment_id)
    if not t:
        raise HTTPException(404, "Assignment not found")
    from . import pieces as _pieces
    from . import lots as _lots
    t["pieces"] = _pieces.pieces_from_assignment(t)
    t["lots"] = _lots.lots_from_assignment(t)
    return t

@router.get("/api/assignments/{assignment_id}/stats")
def assignment_stats_endpoint(assignment_id: int):
    """Aggregate statistics of every evaluation made on this assignment:
    per-class tables with per-criterion and global level distributions
    (gaussians) + mean / median / sigma on the /120 point scale. Only
    analyses with at least one filled level (overall or criterion)
    count as an evaluation."""
    data = stats.stats_for_assignment(assignment_id)
    if data is None:
        raise HTTPException(404, "Assignment not found")
    return data

@router.post("/api/assignments/{assignment_id}/stats-ai")
async def assignment_stats_ai(assignment_id: int, body: dict | None = None):
    """AI class insight for the Stats view: reads the assignment
    (instruction + document + repères), every evaluation (levels + AI
    summary) and the per-class statistics, and produces a JSON class
    analysis (class level, heterogeneity, what worked well, what caused
    problems, recommendations). ASYNC: returns a job handle; progress at
    /api/jobs/{id}/events, terminal payload in jobs.result_json."""
    assignment = db.get_assignment(assignment_id)
    if not assignment:
        raise HTTPException(404, "Assignment not found")
    agg = stats.stats_for_assignment(assignment_id)
    if not (agg.get("evaluations") or 0):
        raise HTTPException(422, "No evaluation with a filled level yet on "
                                 "this assignment")
    job_id = db.create_job(
        "stats_ai",
        {"assignment_id": assignment_id,
         "ui_language": assess._ui_language(
             str((body or {}).get("ui_language") or "")),
         "stats": {"evaluations": agg["evaluations"],
                   "by_class": agg["by_class"],
                   "evaluations_detail": agg["evaluations_detail"]}})
    return {"job_id": job_id, "job_status": "queued",
            "job_kind": "stats_ai", "assignment_id": assignment_id,
            "enqueued": True, "follow_url": f"/api/jobs/{job_id}/events"}

@router.get("/api/assignments/{assignment_id}/stats-ai")
def assignment_stats_ai_result(assignment_id: int):
    """Latest saved AI class insight of this assignment (jobs kind
    stats_ai), or 404 when never run / none finished yet.

    (2026-10-14) owner-scoped: only the assignment's owner sees the
    saved insight."""
    o = auth.current_owner()
    owhere = " AND owner_id=?" if o is not None else ""
    oargs = (o,) if o is not None else ()
    jsql, jval = db._dialect.json_text_eq("payload_json", "assignment_id",
                                         assignment_id, db._engine.IS_SQLITE)
    with db.db_tx() as c:
        rows = c.execute(
            "SELECT id, result_json, created_at, finished_at, elapsed_s, error "
            "FROM jobs WHERE kind='stats_ai' AND status='done' "
            + owhere +
            f" AND {jsql} "
            "ORDER BY id DESC LIMIT 1", oargs + (jval,)).fetchall()
    if not rows:
        raise HTTPException(404, "No saved AI insight yet")
    r = dict(rows[0])
    try:
        r["result"] = json.loads(r.pop("result_json")) if r.get("result_json") else None
    except Exception:
        r["result"] = None
        r.pop("result_json", None)
    return r

@router.delete("/api/assignments/{assignment_id}/stats-ai")
def assignment_stats_ai_delete(assignment_id: int):
    """Forget the saved AI insights of this assignment (jobs kind
    stats_ai) — the button goes back to 'run' state.

    (2026-10-14) owner-scoped: a teacher can only erase the AI insights of
    their OWN assignment."""
    o = auth.current_owner()
    owhere = " AND owner_id=?" if o is not None else ""
    oargs = (o,) if o is not None else ()
    jsql, jval = db._dialect.json_text_eq("payload_json", "assignment_id",
                                         assignment_id, db._engine.IS_SQLITE)
    with db.db_tx() as c:
        cur = c.execute(
            "DELETE FROM jobs WHERE kind='stats_ai' AND status='done' "
            + owhere +
            f" AND {jsql}",
            oargs + (jval,))
        c.commit()
        deleted = cur.rowcount
    return {"deleted": deleted}

def _kept_photo_names(stored: list | None, keep_raw: str) -> list | None:
    """Phase 2.5 lots editor (2026-12-23): the `keep_*_photos` fields carry
    the JSON list of STORED photo names the editor wants to keep (in the
    desired order) when new photos are uploaded to that role — the lots UI
    shows the stored thumbnails and appends new ones. Only names actually in
    the stored column are honoured (a name that no longer exists, e.g. after
    a previous replace-save, is dropped so the extraction never reads a
    missing file). Returns None when the field is absent/empty (the classic
    replace/keep semantics apply)."""
    if not (keep_raw or "").strip():
        return None
    try:
        data = json.loads(keep_raw)
    except Exception:
        return None
    if not isinstance(data, list):
        return None
    stored = stored or []
    allowed = set(stored)
    out = [str(n).strip() for n in data if isinstance(n, (str, int))
           and str(n).strip() in allowed]
    seen: set = set()
    dedup = []
    for n in out:
        if n not in seen:
            seen.add(n)
            dedup.append(n)
    return dedup


@router.post("/api/assignments")
async def create_assignment(name: str = Form(...),
                      description: str = Form(""),
                      target_level: str = Form(""),
                      skill: str = Form(""),
                      kind: str = Form(""),
                      note_track: str = Form(""),
                      note_classe: str = Form(""),
                      instruction: str = Form(""),
                      doc_text: str = Form(""),
                      doc_audio: UploadFile | None = None,
                      doc_pdf: UploadFile | None = None,
                      doc_photos: List[UploadFile] = Form([]),
                      instruction_pdf: UploadFile | None = None,
                      instruction_photos: List[UploadFile] = Form([]),
                      eval_notes: str = Form(""),
                      eval_notes_pdf: UploadFile | None = None,
                      eval_notes_photos: List[UploadFile] = Form([]),
                      pieces: str = Form(""),
                      lots: str = Form("")):
    """Create an assignment: instruction + source document (text/audio/PDF/photos)
    + target level + optional evaluation instructions.

    note_track (LVA|LVB) + note_classe (premiere|terminale) = the official
    attestation grid used to seed the /20 note suggestion in the report.
    """
    target = (target_level or "").strip().upper()
    if target and target not in ("A1", "A2", "B1", "B2", "C1", "C2"):
        raise HTTPException(422, "target_level must be A1-A2-B1-B2-C1-C2")
    skill_v, kind_v = _validate_assignment_type(skill, kind)
    note_track_v, note_classe_v = _validate_note_grid(note_track, note_classe)
    instruction = (instruction or "").strip()
    instr_pdf_name = ""
    if instruction_pdf and instruction_pdf.filename:
        instr_pdf, instr_pdf_name, _u, _n = await _extract_pdf(
            instruction_pdf, "instruction")
        if instr_pdf:
            instruction = (instruction + "\n\n" + instr_pdf).strip()
    instr_photo_urls, instr_photo_names = await _read_image_uploads(
        list(instruction_photos))
    doc_text = (doc_text or "").strip()
    doc_audio_name = ""
    doc_pdf_name = ""
    doc_pdf_pages: list = []
    doc_pdf_page_names: list = []
    doc_photo_urls: list = []
    doc_photo_names: list = []
    if doc_audio and doc_audio.filename:
        doc_audio_text, doc_audio_name = await _transcribe_doc_audio(doc_audio)
        doc_text = doc_audio_text
    elif doc_pdf and doc_pdf.filename:
        doc_pdf_text, doc_pdf_name, doc_pdf_pages, doc_pdf_page_names = \
            await _extract_pdf(doc_pdf, "source document")
        doc_text = doc_pdf_text
    elif doc_photos:
        doc_photo_urls, doc_photo_names = await _read_image_uploads(
            list(doc_photos))
    en_text = (eval_notes or "").strip()
    en_pdf_name = ""
    if eval_notes_pdf and eval_notes_pdf.filename:
        en_pdf_text, en_pdf_name, _u, _n = await _extract_pdf(
            eval_notes_pdf, "evaluation instructions")
        if en_pdf_text:
            en_text = (en_text + "\n\n" + en_pdf_text).strip()
    _en_photo_urls, en_photo_names = await _read_image_uploads(
        list(eval_notes_photos))
    # Phase 2 pieces: the client's role/re-read annotation is materialised
    # against THIS save's file columns (which carry the server-generated
    # names) to produce the stored pieces_json. Empty = no annotation
    # (the pieces stay DERIVED from the legacy columns at read time).
    ann = _parse_pieces_annotation(pieces)
    pieces_json = None
    if ann is not None:
        from . import pieces as _pieces
        pieces_json = _pieces.materialize_pieces_json(
            {"doc_view_mode": "text",
             "instruction_pdf_name": instr_pdf_name,
             "instruction_photo_names": instr_photo_names,
             "document_pdf_name": doc_pdf_name,
             "document_pdf_page_names": doc_pdf_page_names,
             "document_photo_names": doc_photo_names,
             "document_audio_name": doc_audio_name,
             "eval_notes_pdf_name": en_pdf_name,
             "eval_notes_photo_names": en_photo_names},
            json.dumps(ann, ensure_ascii=False))
    # Phase 2.5 lots: the editor groups its files into LOTS (one drop-zone,
    # an "add lot" button, a list of tagged lots). The files ship under the
    # same fixed parts (grouped by the lot's primary role); the `lots`
    # field carries the grouping + roles + re_read + auto_classified and is
    # materialised into lots_json (source of truth) + pieces_json (flat
    # projection, kept in sync for the legacy read paths). A lot's typed
    # text feeds its primary role's text column (merged with any base form
    # text / pdf text-layer — the doc_extract job reads the columns).
    lots_json = None
    if (lots or "").strip():
        lots_json, pj = _materialize_lots_fields(
            {"doc_view_mode": "text",
             "instruction_pdf_name": instr_pdf_name,
             "instruction_photo_names": instr_photo_names,
             "document_pdf_name": doc_pdf_name,
             "document_pdf_page_names": doc_pdf_page_names,
             "document_photo_names": doc_photo_names,
             "document_audio_name": doc_audio_name,
             "eval_notes_pdf_name": en_pdf_name,
             "eval_notes_photo_names": en_photo_names},
            lots)
        if pj:
            pieces_json = pj  # the lots win: sync the flat projection
        from . import lots as _lots
        lt = _lots.lots_to_text_columns(
            json.loads(lots_json)) if lots_json else {}
        if lt:
            instruction = _merge_text_fields(instruction, lt.get("instruction", ""))
            doc_text = _merge_text_fields(doc_text, lt.get("document_text", ""))
            en_text = _merge_text_fields(en_text, lt.get("eval_notes", ""))
    assignment_id = db.create_assignment(
        name=(name or "").strip() or "Untitled assignment",
        description=description,
        target_level=target or None,
        skill=skill_v,
        kind=kind_v,
        note_track=note_track_v,
        note_classe=note_classe_v,
        instruction=instruction,
        instruction_pdf_name=instr_pdf_name or None,
        instruction_photo_names=instr_photo_names or None,
        document_text=doc_text,
        document_pdf_name=doc_pdf_name or None,
        document_pdf_page_names=doc_pdf_page_names or None,
        document_photo_names=doc_photo_names or None,
        document_audio_name=doc_audio_name or None,
        eval_notes=en_text,
        eval_notes_pdf_name=en_pdf_name or None,
        eval_notes_photo_names=en_photo_names or None,
        pieces_json=pieces_json,
        lots_json=lots_json,
    )
    # doc-extract-cache (2026-12-21): when the source document is photos /
    # a scanned PDF, cache its text ONCE so the evaluations read text
    # instead of re-reading the images per student. No-op for text/audio
    # documents. Never raises (the assignment save must not fail on it).
    jobs.chain_doc_extract(assignment_id)
    from . import pieces as _pieces
    from . import lots as _lots
    created = db.get_assignment(assignment_id)
    if not created:
        raise HTTPException(404, "Assignment not found")
    created["pieces"] = _pieces.pieces_from_assignment(created)
    created["lots"] = _lots.lots_from_assignment(created)
    return created

@router.put("/api/assignments/{assignment_id}")
async def update_assignment_endpoint(assignment_id: int,
                               name: str = Form(""),
                               target_level: str = Form(""),
                               skill: str = Form(""),
                               kind: str = Form(""),
                               note_track: str = Form(""),
                               note_classe: str = Form(""),
                               instruction: str = Form(""),
                               doc_text: str = Form(""),
                               eval_notes: str = Form(""),
                               instruction_pdf: UploadFile | None = None,
                               instruction_photos: List[UploadFile] = Form([]),
                               doc_pdf: UploadFile | None = None,
                               doc_audio: UploadFile | None = None,
                               doc_photos: List[UploadFile] = Form([]),
                               eval_notes_pdf: UploadFile | None = None,
                               eval_notes_photos: List[UploadFile] = Form([]),
                               rm_instr_pdf: bool = Form(False),
                               rm_instr_photos: bool = Form(False),
                               rm_doc_pdf: bool = Form(False),
                               rm_doc_audio: bool = Form(False),
                               rm_doc_photos: bool = Form(False),
                               rm_eval_pdf: bool = Form(False),
                               rm_eval_photos: bool = Form(False),
                               pieces: str = Form(""),
                               lots: str = Form(""),
                               keep_doc_photos: str = Form(""),
                               keep_instr_photos: str = Form(""),
                               keep_eval_photos: str = Form("")):
    """Update an assignment's text fields and/or its attached files (multipart).

    Semantics per file slot: upload a file = REPLACE the current one
    (the old file is removed afterwards if no submission or assignment still
    references it); send the matching rm_* flag = REMOVE the current
    file; send neither = keep the current file as-is. Text-only edits
    work the same way (no file parts at all).

    Phase 2.5 (2026-12-23, lots editor): the lots UI keeps the stored
    photos while ADDING new ones to a lot — the client ships `keep_*_photos`
    (JSON list of the stored names to keep, in the desired order) together
    with the new uploads; the effective column becomes kept + new (append
    instead of replace). A keep list alone (no new uploads) reorders /
    trims the stored photos. Only names actually stored are honoured.
    """
    assignment = db.get_assignment(assignment_id)
    if not assignment:
        raise HTTPException(404, "Assignment not found")
    target = (target_level or "").strip().upper()
    if target and target not in ("A1", "A2", "B1", "B2", "C1", "C2"):
        raise HTTPException(422, "target_level must be A1-A2-B1-B2-C1-C2")
    skill_v, kind_v = _validate_assignment_type(skill, kind)
    note_track_v, note_classe_v = _validate_note_grid(note_track, note_classe)
    fields: dict = {
        "name": (name or "").strip() or assignment["name"],
        "target_level": target or None,
        "skill": skill_v,
        "kind": kind_v,
        "note_track": note_track_v,
        "note_classe": note_classe_v,
        "instruction": (instruction or "").strip(),
        "document_text": (doc_text or "").strip(),
        "eval_notes": (eval_notes or "").strip(),
    }
    # -- instruction files
    if instruction_pdf and instruction_pdf.filename:
        instr_pdf, instr_pdf_name, _u, _pn = await _extract_pdf(
            instruction_pdf, "instruction")
        if instr_pdf:
            fields["instruction"] = (
                fields["instruction"] + "\n\n" + instr_pdf).strip()
        fields["instruction_pdf_name"] = instr_pdf_name or None
    elif rm_instr_pdf:
        fields["instruction_pdf_name"] = None
    if instruction_photos:
        _urls, instr_photo_names = await _read_image_uploads(
            list(instruction_photos))
        kept = _kept_photo_names(
            assignment.get("instruction_photo_names"),
            keep_instr_photos)
        fields["instruction_photo_names"] = \
            (kept + instr_photo_names) if kept else instr_photo_names
    elif keep_instr_photos:
        kept = _kept_photo_names(
            assignment.get("instruction_photo_names"),
            keep_instr_photos)
        if kept is not None:
            fields["instruction_photo_names"] = kept or None
    elif rm_instr_photos:
        fields["instruction_photo_names"] = None
    # -- source-document files (audio > pdf > photos, mirrors create)
    if doc_audio and doc_audio.filename:
        doc_audio_text, doc_audio_name = await _transcribe_doc_audio(doc_audio)
        fields["document_text"] = doc_audio_text
        fields["document_audio_name"] = doc_audio_name
    elif doc_pdf and doc_pdf.filename:
        doc_pdf_text, doc_pdf_name, _pn_urls, doc_pdf_page_names = \
            await _extract_pdf(doc_pdf, "source document")
        fields["document_text"] = doc_pdf_text
        fields["document_pdf_name"] = doc_pdf_name or None
        fields["document_pdf_page_names"] = doc_pdf_page_names or None
    elif doc_photos:
        _urls, doc_photo_names = await _read_image_uploads(list(doc_photos))
        kept = _kept_photo_names(
            assignment.get("document_photo_names"), keep_doc_photos)
        fields["document_photo_names"] = \
            (kept + doc_photo_names) if kept else doc_photo_names
    if rm_doc_pdf:
        fields["document_pdf_name"] = None
        fields["document_pdf_page_names"] = None
    if rm_doc_audio:
        fields["document_audio_name"] = None
    if rm_doc_photos:
        fields["document_photo_names"] = None
    elif keep_doc_photos and not doc_photos:
        # no new photos this save: the keep list alone reorders / trims the
        # stored doc photos (the lots editor's thumbnail × / drag-drop).
        # Guarded on `not doc_photos` because when a new photo IS uploaded the
        # `elif doc_photos:` branch above already built `kept + new` — this
        # trailing branch must NOT clobber it back to `kept` (which would
        # silently drop the new upload from the column + the lots refs).
        kept = _kept_photo_names(
            assignment.get("document_photo_names"), keep_doc_photos)
        if kept is not None:
            fields["document_photo_names"] = kept or None
    # -- evaluation-instructions PDF
    if eval_notes_pdf and eval_notes_pdf.filename:
        en_pdf_text, en_pdf_name, _u, _pn = await _extract_pdf(
            eval_notes_pdf, "evaluation instructions")
        if en_pdf_text:
            fields["eval_notes"] = (
                fields["eval_notes"] + "\n\n" + en_pdf_text).strip()
        fields["eval_notes_pdf_name"] = en_pdf_name or None
    elif rm_eval_pdf:
        fields["eval_notes_pdf_name"] = None
    # -- evaluation-instructions photos (independent slot: upload replaces,
    #    rm removes, neither keeps; Phase 2.5: keep_*_photos appends instead)
    if eval_notes_photos:
        _urls, en_photo_names = await _read_image_uploads(
            list(eval_notes_photos))
        kept = _kept_photo_names(
            assignment.get("eval_notes_photo_names"),
            keep_eval_photos)
        fields["eval_notes_photo_names"] = \
            (kept + en_photo_names) if kept else en_photo_names
    elif keep_eval_photos:
        kept = _kept_photo_names(
            assignment.get("eval_notes_photo_names"),
            keep_eval_photos)
        if kept is not None:
            fields["eval_notes_photo_names"] = kept or None
    elif rm_eval_photos:
        fields["eval_notes_photo_names"] = None
    # Phase 2 pieces: the client's role/re-read annotation is materialised
    # against the EFFECTIVE file columns (current row + this save's changes)
    # so the stored pieces_json carries the real server-generated names.
    # Empty annotation = keep the column as-is.
    eff = {k: assignment.get(k) for k in (
        "doc_view_mode", "instruction_pdf_name",
        "instruction_photo_names", "document_pdf_name",
        "document_pdf_page_names", "document_photo_names",
        "document_audio_name", "eval_notes_pdf_name",
        "eval_notes_photo_names", "pieces_json")}
    eff.update({k: v for k, v in fields.items() if k in eff})
    ann = _parse_pieces_annotation(pieces)
    if (lots or "").strip():
        # Phase 2.5 lots (the editor's source of truth): materialise
        # lots_json + the synced pieces_json against the effective file
        # columns. The lot typed texts feed their primary role's physical
        # text column (the editor round-trips the existing column text
        # through the lot fields, so the merge is deduped — a base already
        # containing the lot text is not duplicated).
        lots_json, pj = _materialize_lots_fields(eff, lots)
        if lots_json:
            fields["lots_json"] = lots_json
            if pj:
                fields["pieces_json"] = pj
            from . import lots as _lots
            lt = _lots.lots_to_text_columns(json.loads(lots_json))
            for col, key in (("instruction", "instruction"),
                             ("document_text", "document_text"),
                             ("eval_notes", "eval_notes")):
                if lt.get(key):
                    fields[col] = _merge_text_fields(
                        fields.get(col, ""), lt[key])
    elif ann is not None:
        from . import pieces as _pieces
        fields["pieces_json"] = _pieces.materialize_pieces_json(
            eff, json.dumps(ann, ensure_ascii=False))
    db.update_assignment(assignment_id, **fields)
    # doc-extract-cache (2026-12-21): re-extract the source document when the
    # image material changed (chain_doc_extract no-ops when the cached
    # fingerprint still matches, or when there is no image material).
    jobs.chain_doc_extract(assignment_id)
    from . import pieces as _pieces
    from . import lots as _lots
    updated = db.get_assignment(assignment_id)
    if not updated:
        raise HTTPException(404, "Assignment not found")
    updated["pieces"] = _pieces.pieces_from_assignment(updated)
    updated["lots"] = _lots.lots_from_assignment(updated)
    return updated

@router.delete("/api/assignments/{assignment_id}")
def delete_assignment_endpoint(assignment_id: int):
    if not db.get_assignment(assignment_id):
        raise HTTPException(404, "Assignment not found")
    return db.delete_assignment(assignment_id)

# ------------------------------------------------------------------
# doc-extract-cache (2026-12-21): the one-pass source-document text
# cache. A subject whose source document is photos / a scanned PDF used
# to ship the raw images to the LLM on EVERY evaluation; now a single
# `doc_extract` job transcribes the material ONCE and every evaluation
# reads the cached text.
#
# Phase 2 lot B (2026-12-22): the old text|photos view-mode radio
# (PUT /doc-view-mode) is REMOVED — the per-piece "re-read the
# original" toggle in the subject editor replaces it (a re_read piece
# feeds its raw images to the evaluations). The legacy doc_view_mode
# column is kept (legacy subjects derive re_read from it) but has no
# API surface left.
@router.post("/api/assignments/{assignment_id}/doc-extract")
def doc_extract_reextract(assignment_id: int):
    """Re-run the source-document extraction (force cache refresh).

    Wipes the current cache and enqueues a fresh `doc_extract` job. Used
    by the subject detail modal's "Re-extraire" button (e.g. when the
    teacher wants a second reading, or after a model change)."""
    a = db.get_assignment(assignment_id)
    if not a:
        raise HTTPException(404, "Assignment not found")
    names: list = []
    for col in ("instruction_photo_names", "document_photo_names",
                "document_pdf_page_names"):
        v = a.get(col)
        if isinstance(v, list):
            names.extend(v)
    if not names:
        raise HTTPException(422, "no document images to extract on this subject")
    db.update_assignment(assignment_id, doc_extract_json=None)
    job_id = jobs.chain_doc_extract(assignment_id)
    if not job_id:
        # the only reachable branch (the cache was just wiped): an
        # extraction for the same material is already queued/running —
        # it will refresh the cache on completion.
        raise HTTPException(409, "an extraction is already in progress")
    return {"job_id": job_id, "follow_url": f"/api/jobs/{job_id}/events"}

@router.get("/api/assignments/{assignment_id}/doc-extract")
def doc_extract_status(assignment_id: int):
    """Read-only state of the source-document cache for the detail modal:
    the cached extraction (text / warnings / extracted_at), whether a
    `doc_extract` job is queued/running for this subject's material, and
    the extractor's SUGGESTED roles for the pieces the teacher left
    unclassified (Phase 2 lot B — the editor's auto-classification badge;
    advisory only, the routing follows the declared roles)."""
    a = db.get_assignment(assignment_id)
    if not a:
        raise HTTPException(404, "Assignment not found")
    cache = None
    if a.get("doc_extract_json"):
        try:
            cache = json.loads(a["doc_extract_json"])
        except Exception:
            cache = None
    fp = jobs.doc_material_fingerprint(a)
    from .db import dialect as _d
    fp_expr = _d.json_text("payload_json", "material_fp", jobs._is_sqlite())
    with db.db_tx() as c:
        row = c.execute(
            "SELECT id, status FROM jobs WHERE kind='doc_extract' "
            "AND status IN ('queued','running') "
            f"AND {fp_expr}=? ORDER BY id DESC LIMIT 1", (fp,)).fetchone()
    # the last DONE doc_extract job for this exact material carries the
    # extractor's suggested roles in its result (advisory pre-fill).
    suggested_roles: dict = {}
    done = db.job_list(status="done", limit=50)
    for j in done:
        if j.get("kind") != "doc_extract":
            continue
        p = j.get("payload") or {}
        if p.get("assignment_id") != assignment_id:
            continue
        pj = p.get("material_fp")
        if pj is not None and pj != fp:
            continue
        res = j.get("result")
        if res is None and j.get("result_json"):
            try:
                res = json.loads(j["result_json"])
            except Exception:
                res = None
        sr = (res or {}).get("suggested_roles") if isinstance(res, dict) else None
        if isinstance(sr, dict) and sr:
            suggested_roles = {str(k): [str(r) for r in (v or [])]
                               for k, v in sr.items()}
            break
    return {
        "cache": cache,
        "running_job": ({"id": row[0], "status": row[1]} if row else None),
        "suggested_roles": suggested_roles,
        "has_images": bool(
            (a.get("document_photo_names") or [])
            or (a.get("instruction_photo_names") or [])
            or (a.get("document_pdf_page_names") or [])),
    }

