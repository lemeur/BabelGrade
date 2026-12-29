"""The long analysis endpoints: /api/analyze, /api/analyze/stream,
/api/evaluate, /api/analyses/{id}/run-ai.

Extracted from main.py (2026-10-16 split). These are the only routes that
enqueue background jobs; the shared job plumbing lives here too, because
only these endpoints use it:

- `_stage_submission_payloads` (orchestrator) + `_stage_oral_media` /
  `_stage_written_media` (per-mode media validation & persistence);
- `_enqueue_and_handle` + `_job_handle` (job-row creation + handle);
- `_job_events` (thin SSE entry) + `_watch_for_claim` (prelude /
  race-wait), `_pump_sse` (live-token pump) and `_rebuild_from_db`
  (terminal-state fallback, no live stream).
"""
import asyncio
import json

from fastapi import APIRouter, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse

from . import assess, config, db, jobs
from .config import ALLOWED_AUDIO, MAX_AUDIO_BYTES, MAX_COPY_PDF_BYTES
from .media import _default_title, _ext, _read_image_uploads, _resolve_assignment_materials
import uuid
from typing import List

router = APIRouter()


async def _stage_oral_media(audio, analyze_kind: str):
    """Validate + persist the oral submission's audio.

    Returns (image_data_urls, image_paths, copy_pdf_name, audio_name) with
    the written-side fields all None — oral never produces page images or a
    copy PDF, but the caller still reads them, so we return an explicit
    None for each rather than leaving them unbound.
    """
    if not audio or not audio.filename:
        raise HTTPException(422, f"oral {analyze_kind} requires an audio upload")
    ext = _ext(audio.filename)
    if ext not in ALLOWED_AUDIO:
        raise HTTPException(422, f"unsupported audio type '.{ext}'")
    data = await audio.read()
    if len(data) > MAX_AUDIO_BYTES:
        raise HTTPException(422, "audio file too large")
    audio_name = f"aud-{uuid.uuid4().hex}.{ext}"
    (config.UPLOAD_DIR / audio_name).write_bytes(data)
    return [], [], None, audio_name


async def _stage_written_media(written_text: str, image, images, written_pdf):
    """Validate + persist the written submission's media.

    The student's work may be pasted text, page photo(s) and/or a single
    PDF (typed copy, scanned/printed copy exported as PDF). The PDF is
    staged here (name only) — the worker renders it: text layer -> written
    text, scanned pages -> page images (same pipeline as a task-context
    PDF).

    Returns (image_data_urls, image_paths, copy_pdf_name, audio_name) with
    audio_name always None.
    """
    uploads = list(images or [])
    if image and image.filename:
        uploads.append(image)
    image_data_urls, image_paths = await _read_image_uploads(uploads)
    copy_pdf_name = None
    if written_pdf and written_pdf.filename:
        ext = _ext(written_pdf.filename)
        if ext != "pdf":
            raise HTTPException(422, "student work file must be a .pdf")
        data = await written_pdf.read()
        if len(data) > MAX_COPY_PDF_BYTES:
            raise HTTPException(422, "student work PDF too large (max 25 MB)")
        copy_pdf_name = f"pdf-{uuid.uuid4().hex}.pdf"
        (config.UPLOAD_DIR / copy_pdf_name).write_bytes(data)
    if not written_text.strip() and not image_data_urls and not copy_pdf_name:
        raise HTTPException(422, "provide written text or page photo(s) or the PDF")
    return image_data_urls, image_paths, copy_pdf_name, None


async def _stage_submission_payloads(
        kind: str, written_text: str, rubric_id: str,
        image, images, audio, written_pdf,
        instruction, instruction_pdf, instruction_photos,
        doc_text, doc_audio, doc_pdf, doc_photos,
        eval_notes, eval_notes_pdf, eval_notes_photos,
        title: str, student_id: int, assignment_id: int,
        target_level: str, language: str, accommodations: str,
        analyze_kind: str, ui_lang: str = "",
        classroom: str = "") -> dict:
    """Validate + persist ALL uploads and the placeholder submission/analysis
    rows; return the job payload. Long work (whisper/pymupdf/LLM) is
    deferred to the job worker — only file I/O + validation happens here.

    Raises HTTPException(4xx) on bad input BEFORE anything is persisted,
    and 409 when an analysis for the same submission is already queued.
    """
    kind = kind or "written"
    if kind not in ("written", "oral"):
        raise HTTPException(422, "kind must be written|oral")
    target = (target_level or "").strip().upper()
    if target and target not in ("A1", "A2", "B1", "B2", "C1", "C2"):
        raise HTTPException(422, "target_level must be A1-A2-B1-B2-C1-C2")
    rubric = db.get_rubric(rubric_id) if rubric_id else None
    if not rubric:
        raise HTTPException(422, "valid rubric_id required")
    if not db.rubric_matches_mode(rubric, kind):
        raise HTTPException(422, f"rubric '{rubric['name']}' does not apply to a {kind} submission")

    mats = await _resolve_assignment_materials(
        assignment_id, instruction, instruction_pdf, instruction_photos,
        doc_text, doc_audio, doc_pdf, doc_photos, eval_notes,
        eval_notes_pdf, eval_notes_photos)

    # Per-mode media: validate + persist the student's work. Oral keeps the
    # audio; written collects page photos and/or the typed/scanned PDF.
    # Only file I/O + validation happens here — heavy work (whisper /
    # pymupdf) is deferred to the job worker.
    if kind == "oral":
        image_data_urls, image_paths, copy_pdf_name, audio_name = \
            await _stage_oral_media(audio, analyze_kind)
    else:
        image_data_urls, image_paths, copy_pdf_name, audio_name = \
            await _stage_written_media(written_text, image, images,
                                       written_pdf)

    student_name = db.get_student(student_id)["name"] if student_id else ""
    # (2026-10-14) media ownership: the uploaded files (audio / page
    # photos / work PDF) are recorded on the submission IMMEDIATELY — not
    # only when the job finishes — so /api/files ownership enforcement is
    # airtight even for queued/in-flight submissions. The worker re-writes
    # the same meta at completion (no change to stored values).
    initial_meta: dict = {}
    if audio_name:
        initial_meta["audio_name"] = audio_name
        if audio and audio.filename:
            initial_meta["original_audio_name"] = audio.filename
    if image_paths:
        initial_meta["page_paths"] = image_paths
        initial_meta["page_count"] = len(image_paths)
    if copy_pdf_name:
        initial_meta["copy_pdf_name"] = copy_pdf_name
    sub_id = db.create_submission(
        kind=kind, source_type="pending",
        payload_path="",
        title=title or _default_title(kind, student_name,
                                      mats["assignment"]["name"] if assignment_id else ""),
        student_id=student_id or None,
        assignment_id=assignment_id or None,
        target_level=(target or mats["inherited_target"]) or None,
        context=mats["context_persisted"],
        eval_notes=mats["eval_notes_persisted"],
        accommodations=(accommodations or "").strip() or None,
        payload_meta=initial_meta or None,
        classroom=(classroom or "").strip() or None,
    )
    analysis_id = db.create_analysis(sub_id, rubric["id"], status="processing")
    db.update_analysis(analysis_id, status="queued")
    # Ad-hoc material file names must ride in the payload: the job worker
    # rebuilds the ad-hoc context from these names (assignment-linked
    # material is re-read from the assignment row, so it needs none of this).
    # mats context/eval are the stripped dicts (no data-URLs) — the worker
    # re-attaches page images from the names. (Fix: ad-hoc photos/PDF were
    # silently dropped because these keys were never carried to the worker.)
    ctxp = mats.get("context_persisted") or {}
    enp = mats.get("eval_notes_persisted") or {}
    payload = {
        "kind": kind,
        "rubric_id": rubric["id"],
        "student_id": student_id or 0,
        "assignment_id": assignment_id or 0,
        "title": title or "",
        "language": language or "en",
        "target_level": target or "",
        "written_text": written_text or "",
        "image_names": image_paths,
        "audio_name": audio_name,
        "original_audio_name": (audio.filename if audio else None),
        "copy_pdf_name": copy_pdf_name,
        "classroom": (classroom or "").strip(),
        "accommodations": (accommodations or "").strip(),
        "ui_language": assess._ui_language(ui_lang),
        # ad-hoc material names (ignored when assignment_id is set)
        "instruction": ctxp.get("instruction"),
        "doc_text": ctxp.get("document_text"),
        "instruction_pdf_name": ctxp.get("instruction_pdf_name"),
        "instruction_photo_names": ctxp.get("instruction_photo_names") or [],
        "doc_audio_name": ctxp.get("document_audio_name"),
        "doc_pdf_name": ctxp.get("document_pdf_name"),
        "doc_pdf_page_names": ctxp.get("document_pdf_page_names") or [],
        "doc_photo_names": ctxp.get("document_photo_names") or [],
        "eval_notes": enp.get("text"),
        "eval_notes_pdf_name": enp.get("pdf_name"),
        "eval_notes_photo_names": enp.get("photo_names") or [],
    }
    return {"payload": payload, "submission_id": sub_id,
            "analysis_id": analysis_id}

def _job_handle(job_id: int, job: dict, analysis: dict) -> dict:
    out = {"job_id": job_id,
           "job_status": job.get("status"),
           "job_kind": job.get("kind"),
           "analysis_id": job.get("analysis_id"),
           "submission_id": job.get("submission_id"),
           "created_at": job.get("created_at"),
           "enqueued": True,
           "follow_url": f"/api/jobs/{job_id}/events",
           "analysis": db.enrich_analysis(analysis) if analysis else None}
    # 2026-12-11: queue position in the handle — the batch CTA shows the
    # waiting position IMMEDIATELY (the batch flow does not open the SSE
    # stream whose `meta` event is the only other carrier of queue_pos).
    out["queue_pos"] = (db.job_queue_positions().get(job_id)
                        if job.get("status") == "queued" else None)
    return out

async def _enqueue_and_handle(kind: str, payload: dict,
                              submission_id: int, analysis_id: int,
                              analysis: dict | None = None) -> dict:
    """Persist the job row, then return its handle (the worker picks it up
    within ~0.5 s)."""
    job_id = db.create_job(kind, payload,
                           submission_id=submission_id,
                           analysis_id=analysis_id)
    job = db.job_get(job_id)
    return _job_handle(job_id, job, analysis)

def _sse_event(event: str, data_obj) -> str:
    """Format one SSE frame."""
    return f"event: {event}\ndata: {json.dumps(data_obj, ensure_ascii=False)}\n\n"


def _meta_payload(job_row: dict, queue_pos) -> dict:
    """The prelude `meta` event data: the job's real timeline + queue pos.

    (1-based, oldest first) so a user watching a queued job knows it is
    "n°X, waiting". DB is authoritative — the meta event pushed by run_job
    at claim time only knows "running"; the UI's follow card uses these to
    place the clock on the job's ACTUAL start instead of the click time."""
    return {"job_id": job_row["id"], "kind": job_row["kind"],
            "status": job_row["status"], "phase": None,
            "created_at": job_row.get("created_at"),
            "started_at": job_row.get("started_at"),
            "finished_at": job_row.get("finished_at"),
            "elapsed_s": job_row.get("elapsed_s"),
            "submission_id": job_row.get("submission_id"),
            "analysis_id": job_row.get("analysis_id"),
            "queue_pos": queue_pos}


class _JobEventCtx:
    """Shared state for one SSE stream of a job's live progress.

    Holds the job_id, the (possibly not-yet-existing) in-memory stream and
    the last known job row, plus the queue-position lookup."""

    def __init__(self, job_id: int):
        self.job_id = job_id
        self.stream = jobs.get_stream(job_id)
        self.job_row = db.job_get(job_id)

    @property
    def status(self) -> str:
        return self.job_row["status"]

    def queue_pos(self):
        """The job's live queue position, or None when not queued."""
        return (db.job_queue_positions().get(self.job_id)
                if self.job_row.get("status") == "queued" else None)


async def _watch_for_claim(ctx: _JobEventCtx):
    """Wait for the scheduler to claim a not-yet-streamed job, re-emitting
    the prelude `meta` event as the queued position changes.

    RACE: the UI opens this stream immediately after the POST returns, but
    the scheduler claims the job (and creates the in-memory stream in
    run_job) up to ~0.5 s later. A fresh subscriber must not get a dead-end
    "job stream unavailable" error — wait for the claim instead. If the job
    reaches a terminal state while waiting, fall through to the DB rebuild.

    V5-C3 follow-up: a QUEUED job's stream only exists once run_job claims
    it, so this wait can last minutes. Keep the SSE stream OPEN the whole
    time and re-emit the prelude meta when the position changes — the
    follow card and the run chip stay live. Claimed jobs reach
    `stream is not None` on the first poll (unchanged behaviour); terminal
    states exit the same way as the old loop did.
    """
    last_meta_sig = None
    while True:
        ctx.job_row = db.job_get(ctx.job_id)
        if ctx.job_row is None:
            raise HTTPException(404, "job not found")
        if ctx.status in ("done", "error", "cancelled"):
            break
        ctx.stream = jobs.get_stream(ctx.job_id)
        if ctx.stream is not None:
            break
        await asyncio.sleep(0.25)
        ctx.job_row = db.job_get(ctx.job_id)
        qpos_c = ctx.queue_pos()
        sig = (ctx.status, qpos_c, ctx.job_row.get("started_at"),
               ctx.job_row.get("finished_at"), ctx.job_row.get("elapsed_s"))
        if sig != last_meta_sig:
            last_meta_sig = sig
            yield _sse_event("meta", _meta_payload(ctx.job_row, qpos_c))


async def _pump_sse(ctx: _JobEventCtx):
    """Watchers: the prelude `meta`, the claim wait (when the stream does
    not exist yet), then the live stream until it closes (terminal events
    included — they close the stream). If the claim wait ends in a terminal
    state but no live stream was created, delegate to `_rebuild_from_db`."""
    if ctx.stream is None and ctx.status not in ("done", "error", "cancelled"):
        async for frame in _watch_for_claim(ctx):
            yield frame
    if ctx.stream is not None:
        # The claim (started_at written) may have happened mid-wait —
        # re-read so the prelude meta below carries real times.
        ctx.job_row = db.job_get(ctx.job_id) or ctx.job_row
        yield _sse_event("meta", _meta_payload(ctx.job_row, ctx.queue_pos()))
        q = ctx.stream.subscribe()
        try:
            while True:
                try:
                    item = await asyncio.wait_for(q.get(), timeout=60)
                except asyncio.TimeoutError:
                    # heartbeat so the connection survives proxies
                    yield _sse_event("ping", {})
                    continue
                if item is None:
                    break
                event, data = item
                yield _sse_event(event, data)
        finally:
            ctx.stream.unsubscribe(q)
    else:
        # Terminal state reached during the claim wait (or the stream was
        # never created) — no live stream to pump. Rebuild the terminal
        # state from the DB instead.
        async for frame in _rebuild_from_db(ctx):
            yield frame


async def _rebuild_from_db(ctx: _JobEventCtx):
    """Watcher: terminal state when there is no live stream.

    job_row carries the FRESH status (may have been refreshed by the claim
    wait above). The meta event, an optional `result` for a completed
    analysis, and the terminal event (done|error|cancelled) are replayed;
    a missing stream on a live job yields a terminal `error` instead."""
    yield _sse_event("meta", _meta_payload(ctx.job_row, ctx.queue_pos()))
    if ctx.status == "done" and ctx.job_row.get("analysis_id"):
        a = db.get_analysis(ctx.job_row["analysis_id"])
        if a:
            try:
                matrix = json.loads(a["matrix_json"]) if a.get("matrix_json") else None
            except Exception:
                matrix = None
            yield _sse_event("result", jobs._report_payload(ctx.job_row["analysis_id"],
                    parsed=bool(matrix), raw=a.get("raw_markdown") or ""))
    if ctx.status in ("done", "error", "cancelled"):
        yield _sse_event(ctx.status, {"job_id": ctx.job_id,
                                      "error": ctx.job_row.get("error"),
                                      "elapsed_s": ctx.job_row.get("elapsed_s")})
    else:  # queued / running but its stream was GC'd (shouldn't happen)
        yield _sse_event("error", {"error": "job stream unavailable"})


async def _job_events(job_id: int):
    """SSE stream of a job's live progress: meta → phase* → token* →
    result → done | cancelled | error.

    Late subscribers get the full log replayed; when the in-memory log has
    been GC'd (finished > 15 min ago), the terminal state is rebuilt from
    the DB. Terminal events close the stream."""
    ctx = _JobEventCtx(job_id)
    if ctx.job_row is None:
        raise HTTPException(404, "job not found")

    async def gen():
        # NOTE: do not REASSIGN a name here that is also read from the
        # closure — Python would then treat it as a local and the first
        # read would raise UnboundLocalError, killing the stream before
        # the first byte. All state lives on the ctx object instead.
        # Two regimes:
        #   • live stream (or job still not-terminal → may claim soon):
        #     pump SSE (includes the pre-claim wait for queued jobs)
        #   • terminal + no live stream (stream GC'd > 15 min ago):
        #     rebuild the terminal state from the DB
        if ctx.stream is None and ctx.status in ("done", "error", "cancelled"):
            async for frame in _rebuild_from_db(ctx):
                yield frame
        else:
            async for frame in _pump_sse(ctx):
                yield frame

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache",
                                      "X-Accel-Buffering": "no"})

# ---------------------------------------------------------------- analyze
@router.post("/api/analyze")
async def analyze(written_text: str = Form(""),
                  kind: str = Form("written"),
                  rubric_id: str = Form(""),
                  student_id: int = Form(0),
                  assignment_id: int = Form(0),
                  title: str = Form(""),
                  language: str = Form("en"),
                  target_level: str = Form(""),
                  instruction: str = Form(""),
                  doc_text: str = Form(""),
                  image: UploadFile | None = None,
                  images: List[UploadFile] = Form([]),
                  audio: UploadFile | None = None,
                  written_pdf: UploadFile | None = None,
                  doc_audio: UploadFile | None = None,
                  instruction_pdf: UploadFile | None = None,
                  doc_pdf: UploadFile | None = None,
                  instruction_photos: List[UploadFile] = Form([]),
                  doc_photos: List[UploadFile] = Form([]),
                  eval_notes: str = Form(""),
                  eval_notes_pdf: UploadFile | None = None,
                  eval_notes_photos: List[UploadFile] = Form([]),
                  accommodations: str = Form(""),
                  ui_language: str = Form("")):
    """Enqueue the analysis as a background job and return its handle.

    Follow the job at `follow_url` (SSE: meta → phase* → token* → result →
    done|error|cancelled). Legacy blocking endpoint removed: the async
    queue is now the only analyze path."""
    staged = await _stage_submission_payloads(
        kind, written_text, rubric_id, image, images, audio, written_pdf,
        instruction, instruction_pdf, instruction_photos,
        doc_text, doc_audio, doc_pdf, doc_photos,
        eval_notes, eval_notes_pdf, eval_notes_photos,
        title, student_id, assignment_id, target_level, language,
        accommodations, "analysis", ui_language)
    sub = db.get_submission(staged["submission_id"])
    if db.job_active_for(staged["analysis_id"], ("analyze",)):
        db.delete_submission(staged["submission_id"])
        raise HTTPException(409, "an analysis for this submission is already in the queue")
    return await _enqueue_and_handle("analyze", staged["payload"],
                                     staged["submission_id"],
                                     staged["analysis_id"], sub)

# ---------------------------------------------------------------- analyze / batch
@router.post("/api/analyze/batch")
async def analyze_batch(written_text: str = Form(""),
                        kind: str = Form("written"),
                        rubric_id: str = Form(""),
                        classroom: str = Form(""),
                        assignment_id: int = Form(0),
                        title: str = Form(""),
                        language: str = Form("en"),
                        target_level: str = Form(""),
                        image: UploadFile | None = None,
                        images: List[UploadFile] = Form([]),
                        audio: UploadFile | None = None,
                        written_pdf: UploadFile | None = None,
                        accommodations: str = Form(""),
                        ui_language: str = Form("")):
    """Batch-eval (2026-12-05): file a work INTO A CLASS, without a student.

    The teacher is in the "Évaluer ▸ Par lot" session: subject + class are
    fixed, the student is deliberately unknown (the AI will try to deduce it
    afterwards — see the chained 'match' job). The submission is stored with
    `student_id = NULL` + `classroom` (the "bien ranger" key) and goes
    through the full pipeline: OCR / transcription → AI analysis → student
    matching. Returns the analyze job handle like /api/analyze.
    """
    if not (classroom or "").strip():
        raise HTTPException(422, "classroom required for a batch submission")
    if not assignment_id:
        raise HTTPException(422, "assignment required for a batch submission")
    if not db.get_assignment(assignment_id):
        raise HTTPException(422, "assignment not found")
    # student_id is ALWAYS 0 here (batch = no student yet); the teacher may
    # set it later via PUT /api/submissions/{id}/match.
    staged = await _stage_submission_payloads(
        kind, written_text, rubric_id, image, images, audio, written_pdf,
        None, None, None,      # instruction, instruction_pdf, instruction_photos
        None, None, None, None,   # doc_text, doc_audio, doc_pdf, doc_photos
        None, None, None,     # eval_notes, eval_notes_pdf, eval_notes_photos
        title, 0, assignment_id, target_level, language,
        accommodations, "analysis", ui_language, classroom)
    sub = db.get_submission(staged["submission_id"])
    if db.job_active_for(staged["analysis_id"], ("analyze",)):
        db.delete_submission(staged["submission_id"])
        raise HTTPException(409, "an analysis for this submission is already in the queue")
    return await _enqueue_and_handle("analyze", staged["payload"],
                                     staged["submission_id"],
                                     staged["analysis_id"], sub)

# ------------------------------------------------------------- stream analyze
@router.post("/api/analyze/stream")
async def analyze_stream(written_text: str = Form(""),
                         kind: str = Form("written"),
                         rubric_id: str = Form(""),
                         student_id: int = Form(0),
                         assignment_id: int = Form(0),
                         title: str = Form(""),
                         language: str = Form("en"),
                         target_level: str = Form(""),
                         instruction: str = Form(""),
                         doc_text: str = Form(""),
                         image: UploadFile | None = None,
                         images: List[UploadFile] = Form([]),
                         audio: UploadFile | None = None,
                         written_pdf: UploadFile | None = None,
                         doc_audio: UploadFile | None = None,
                         instruction_pdf: UploadFile | None = None,
                         doc_pdf: UploadFile | None = None,
                         instruction_photos: List[UploadFile] = Form([]),
                         doc_photos: List[UploadFile] = Form([]),
                         eval_notes: str = Form(""),
                         eval_notes_pdf: UploadFile | None = None,
                         eval_notes_photos: List[UploadFile] = Form([]),
                         accommodations: str = Form(""),
                         ui_language: str = Form("")):
    """SSE wrapper around the async analyze job (legacy URL kept for
    compatibility): enqueues the job, then streams its live events."""
    staged = await _stage_submission_payloads(
        kind, written_text, rubric_id, image, images, audio, written_pdf,
        instruction, instruction_pdf, instruction_photos,
        doc_text, doc_audio, doc_pdf, doc_photos,
        eval_notes, eval_notes_pdf, eval_notes_photos,
        title, student_id, assignment_id, target_level, language,
        accommodations, "analysis", ui_language)
    sub = db.get_submission(staged["submission_id"])
    if db.job_active_for(staged["analysis_id"], ("analyze",)):
        db.delete_submission(staged["submission_id"])
        raise HTTPException(409, "an analysis for this submission is already in the queue")
    handle = await _enqueue_and_handle("analyze", staged["payload"],
                                       staged["submission_id"],
                                       staged["analysis_id"], sub)
    return await _job_events(handle["job_id"])

# --------------------------------------------------- evaluate first (no AI)
@router.post("/api/evaluate")
async def evaluate(written_text: str = Form(""),
                   kind: str = Form("written"),
                   rubric_id: str = Form(""),
                   student_id: int = Form(0),
                   assignment_id: int = Form(0),
                   title: str = Form(""),
                   language: str = Form("en"),
                   target_level: str = Form(""),
                   instruction: str = Form(""),
                   doc_text: str = Form(""),
                   image: UploadFile | None = None,
                   images: List[UploadFile] = Form([]),
                   audio: UploadFile | None = None,
                   written_pdf: UploadFile | None = None,
                   doc_audio: UploadFile | None = None,
                   instruction_pdf: UploadFile | None = None,
                   doc_pdf: UploadFile | None = None,
                   instruction_photos: List[UploadFile] = Form([]),
                   doc_photos: List[UploadFile] = Form([]),
                   eval_notes: str = Form(""),
                   eval_notes_pdf: UploadFile | None = None,
                   eval_notes_photos: List[UploadFile] = Form([]),
                   accommodations: str = Form(""),
                   ui_language: str = Form("")):
    """Enqueue the "evaluate first" job: stage the submission (+ transcribe
    oral audio in the worker), then create the empty skeleton matrix. No LLM.
    Returns the job handle; follow it at `follow_url`."""
    staged = await _stage_submission_payloads(
        kind, written_text, rubric_id, image, images, audio, written_pdf,
        instruction, instruction_pdf, instruction_photos,
        doc_text, doc_audio, doc_pdf, doc_photos,
        eval_notes, eval_notes_pdf, eval_notes_photos,
        title, student_id, assignment_id, target_level, language,
        accommodations, "evaluation", ui_language)
    sub = db.get_submission(staged["submission_id"])
    if db.job_active_for(staged["analysis_id"], ("evaluate",)):
        db.delete_submission(staged["submission_id"])
        raise HTTPException(409, "an evaluation for this submission is already in the queue")
    return await _enqueue_and_handle("evaluate", staged["payload"],
                                     staged["submission_id"],
                                     staged["analysis_id"], sub)

# ------------------------------------------------------- AI after (SSE)
@router.post("/api/analyses/{analysis_id}/run-ai")
async def run_ai(analysis_id: int, body: dict = {}):
    """Run (or re-run) the AI analysis on an EXISTING evaluation — now a
    queued background job.

    body: {"mode": "blind" | "aware", "ui_language": "fr" | ...}
    Blind = the AI grades independently; aware = the AI receives the
    teacher's current per-criterion levels and must confirm or refute each.
    ui_language = the teacher's active UI language; the AI writes its
    prose fields (executive summary, justifications, feedback) in it —
    verbatim quotes from the student's English work stay in English.
    The AI result is stored in ai_matrix_json — re-running OVERWRITES the
    previous AI opinion. The teacher's levels (matrix_json) are never
    touched. Returns the job handle; follow it at `follow_url`."""
    mode = str((body or {}).get("mode") or "blind").strip().lower()
    if mode not in ("blind", "aware"):
        raise HTTPException(422, "mode must be blind|aware")
    ui_language = assess._ui_language(
        str((body or {}).get("ui_language") or ""))
    a = db.get_analysis(analysis_id)
    if not a:
        raise HTTPException(404, "analysis not found")
    if db.job_active_for(analysis_id, ("run_ai",)):
        raise HTTPException(409, "an AI run for this analysis is already in the queue")
    handle = await _enqueue_and_handle("run_ai", {"analysis_id": analysis_id,
                                                  "mode": mode,
                                                  "ui_language": ui_language},
                                       a.get("submission_id"), analysis_id,
                                       a)
    return handle


# ------------------------------------------------------- report translation
@router.post("/api/analyses/{analysis_id}/translate-report")
async def translate_report(analysis_id: int, body: dict = {}):
    """Translate an EXISTING structured report into another language — a
    queued background job (2026-12-29, feat-eval-language).

    body: {"ui_language": "en" | "fr" | "es" | "de"} — the TARGET language
    of the re-written prose (executive summary, justifications, feedback…).
    The job re-writes ONLY the prose fields; the criterion names, the
    verbatim evidence quotes, the [mm:ss] timestamps and the teacher's
    CEFR levels are enforced back deterministically, so the /120
    attestation score and the validation status stay untouched. Returns
    the job handle; follow it at `follow_url`.
    """
    ui_language = assess._ui_language(
        str((body or {}).get("ui_language") or ""))
    if not assess.UI_LANG_NAMES.get(ui_language):
        raise HTTPException(422, "ui_language must be one of en|fr|es|de")
    a = db.get_analysis(analysis_id)
    if not a:
        raise HTTPException(404, "analysis not found")
    try:
        matrix = json.loads(a["matrix_json"]) if a.get("matrix_json") else None
    except Exception:
        matrix = None
    if not (isinstance(matrix, dict)
            and isinstance(matrix.get("rubric_mapping"), list)):
        raise HTTPException(
            422, "this analysis has no structured report to translate")
    if db.job_active_for(analysis_id, ("translate", "run_ai", "reanalyze")):
        raise HTTPException(
            409, "a job is already running on this report")
    handle = await _enqueue_and_handle(
        "translate", {"analysis_id": analysis_id,
                      "ui_language": ui_language},
        a.get("submission_id") or 0, analysis_id, a)
    return handle


@router.post("/api/analyses/{analysis_id}/reanalyze")
async def reanalyze(analysis_id: int, body: dict = {}):
    """Re-run the FULL grading LLM on this analysis's stored submission and
    replace its grade in place — the "Nouvelle analyse" retry.

    Unlike /run-ai (which only refreshes the AI opinion in ai_matrix_json),
    this rewrites matrix_json + overall_level + raw_markdown and clears the
    previous teacher validation / 20-point note / AI snapshot, so a failed or
    unstructured analysis can be retried without re-uploading the work.
    The submission already holds the student's materials + assignment
    context. The job's analysis_id is this row — no new submission/analysis
    is created. Returns the job handle; follow it at `follow_url`.
    """
    a = db.get_analysis(analysis_id)
    if not a:
        raise HTTPException(404, "analysis not found")
    sub = db.get_submission(a.get("submission_id") or 0)
    if not sub:
        raise HTTPException(404, "submission not found")
    if db.job_active_for(analysis_id, ("reanalyze",)):
        raise HTTPException(409, "a re-analysis for this analysis is already in the queue")
    ui_language = assess._ui_language(str((body or {}).get("ui_language") or ""))
    handle = await _enqueue_and_handle(
        "reanalyze", {"analysis_id": analysis_id, "ui_language": ui_language},
        sub["id"], analysis_id, a)
    return handle

