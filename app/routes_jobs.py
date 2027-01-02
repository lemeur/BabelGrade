"""Job-queue routes: counts, list, get, cancel, settings, SSE events.

Extracted from main.py (2026-10-16 split). The live SSE generator is imported
from routes_analyze (the module that owns the shared _job_events helper).
"""
from fastapi import APIRouter, HTTPException

from . import asr, db, jobs, llm_servers
from .routes_analyze import _job_events

router = APIRouter()


@router.get("/api/jobs/counts")
def job_counts():
    return {"counts": db.job_counts(), "max_workers": jobs.max_workers()}

@router.get("/api/jobs")
def list_jobs(status: str = "", limit: int = 100):
    """Job queue + history. status: queued|running|done|error|cancelled|''."""
    return {"jobs": db.job_list(status=status, limit=min(max(limit, 1), 500)),
            "counts": db.job_counts(),
            "max_workers": jobs.max_workers()}

@router.get("/api/jobs/llm-servers")
def list_llm_servers():
    """Defined LLM server profiles + which one the workers currently use.

    (Declared BEFORE /api/jobs/{job_id} — the path would otherwise match the
    int converter and 422.)"""
    active = llm_servers.resolve()
    return {"servers": llm_servers.list_profiles(),
            "default": active,
            "model_override": llm_servers.model_override(),
            "env_overridden": active["source"] == "env",
            "profile_file": str(llm_servers.PROFILE_FILE)}


@router.post("/api/jobs/llm-servers")
def set_llm_server(payload: dict):
    """Set the in-app default LLM server for the workers (persisted in
    db.settings; takes effect for the NEXT job — running jobs keep the
    server they started on). {"default": "<profile_id>"} or {"default": null}
    to follow the profile file's default again."""
    pid = (payload or {}).get("default")
    if pid is not None and not isinstance(pid, str):
        raise HTTPException(422, "default must be a profile id or null")
    try:
        llm_servers.set_default(pid or None)
    except ValueError as e:
        raise HTTPException(422, str(e))
    return {"default": llm_servers.resolve()}


@router.post("/api/jobs/llm-servers/model")
def set_llm_model(payload: dict):
    """Set the GLOBAL model override for the active LLM server (persisted in
    db.settings, applies whichever profile is selected). {"model": "<id>"} or
    {"model": null} to follow the profile's own model again. Free text — the
    UI feeds it from the server's /v1/models list."""
    model = (payload or {}).get("model")
    if model is not None and not isinstance(model, str):
        raise HTTPException(422, "model must be a string or null")
    return llm_servers.set_model(model or None)

@router.post("/api/jobs/llm-servers/probe")
def probe_active_llm_server():
    """GET /v1/models on the ACTIVE server — the UI feeds the model
    selector from this list. (The {profile_id} variant below needs an
    explicit id; the active server has none in the built-in fallback.)"""
    return llm_servers.health()


@router.post("/api/jobs/llm-servers/{profile_id}/probe")
def probe_llm_server(profile_id: str):
    """GET /v1/models on one profile (or the active server) — a reachability
    check for the Jobs view without enqueuing a real job."""
    return llm_servers.health(profile_id)


@router.put("/api/jobs/llm-servers/{profile_id}")
def save_llm_server_profile(profile_id: str, payload: dict):
    """Create or update ONE LLM server profile in the profile file
    (Settings UI, 2026-12-28). Body: {name, base_url, model,
    api_key?, clear_api_key?, options?}. api_key omitted/"" = keep the
    stored key; clear_api_key=true = wipe it. The file is rewritten
    atomically and re-read on the next LLM call — no restart."""
    p = payload or {}
    if not isinstance(p.get("name"), str):
        raise HTTPException(422, "name must be a string")
    if not isinstance(p.get("base_url"), str):
        raise HTTPException(422, "base_url must be a string")
    if not isinstance(p.get("model"), str):
        raise HTTPException(422, "model must be a string")
    api_key = p.get("api_key")
    if api_key is not None and not isinstance(api_key, str):
        raise HTTPException(422, "api_key must be a string")
    options = p.get("options")
    try:
        return llm_servers.save_profile(
            profile_id,
            name=p["name"], base_url=p["base_url"], model=p["model"],
            api_key=(api_key if api_key is not None else None),
            clear_api_key=bool(p.get("clear_api_key")),
            options=(options if isinstance(options, dict) else {}),
        )
    except ValueError as e:
        raise HTTPException(422, str(e))


@router.delete("/api/jobs/llm-servers/{profile_id}")
def delete_llm_server_profile(profile_id: str):
    """Remove ONE LLM server profile (Settings UI, 2026-12-28). If it was
    the in-app active choice, the override is cleared (workers fall back
    to the file default / first profile)."""
    try:
        return llm_servers.delete_profile(profile_id)
    except ValueError as e:
        raise HTTPException(404, str(e))


# ---------------------------------------------------------------- ASR engine
# (2027-01-02: the oral-transcription worker switch — Whisper local vs a
#  remote TinyASR service. Declared BEFORE /api/jobs/{job_id}, like the
#  LLM-server routes, or the int path converter would swallow the names.)


@router.get("/api/jobs/asr")
def get_asr():
    """The ASR engines + the active one + its health (for the AI settings
    modal selector + probe)."""
    active = asr.resolve()
    return {"engines": asr.list_engines(), "default": active,
            "env_overridden": active["source"] == "env",
            "health": asr.health()}


@router.post("/api/jobs/asr")
def set_asr(payload: dict):
    """Set the in-app ASR engine for the workers (persisted in db.settings;
    takes effect for the NEXT job). {"engine": "whisper"|"tinyasr"} or
    {"engine": null} to clear the choice (built-in default = whisper)."""
    eng = (payload or {}).get("engine")
    if eng is not None and not isinstance(eng, str):
        raise HTTPException(422, "engine must be an id string or null")
    try:
        asr.set_engine(eng or None)
    except ValueError as e:
        raise HTTPException(422, str(e))
    return {"default": asr.resolve(), "health": asr.health()}


@router.post("/api/jobs/asr/url")
def set_asr_url(payload: dict):
    """Set/clear the TinyASR base URL (persisted in db.settings).
    {"url": "http://host:port"} or {"url": null} to reset to the default."""
    url = (payload or {}).get("url")
    if url is not None and not isinstance(url, str):
        raise HTTPException(422, "url must be a string or null")
    try:
        asr.set_url(url or None)
    except ValueError as e:
        raise HTTPException(422, str(e))
    return {"default": asr.resolve(), "health": asr.health()}


@router.get("/api/jobs/{job_id}")
def get_job(job_id: int):
    j = db.job_get(job_id)
    if not j:
        raise HTTPException(404, "job not found")
    out = {k: j.get(k) for k in ("id", "kind", "status", "phase",
                                 "submission_id", "analysis_id",
                                 "created_at", "started_at", "finished_at",
                                 "elapsed_s", "error", "cancel_flag",
                                 "retry_count")}
    out["job_id"] = j["id"]
    out["payload"] = j.get("payload")
    # V5-C3: queue position (queued jobs only)
    out["queue_pos"] = (db.job_queue_positions().get(job_id)
                        if j.get("status") == "queued" else None)
    return out

@router.post("/api/jobs/{job_id}/cancel")
def cancel_job(job_id: int):
    """Cancel a queued job, or signal a running job to stop after its
    current step."""
    j = db.job_get(job_id)
    if not j:
        raise HTTPException(404, "job not found")
    if j["status"] not in ("queued", "running"):
        raise HTTPException(409, f"job is {j['status']}, not cancellable")
    db.job_update(job_id, cancel_flag=1)
    if j["status"] == "queued":
        db.job_update(job_id, status="cancelled", finished=True)
    return {"job_id": job_id, "cancelled": True}

@router.post("/api/jobs/{job_id}/retry")
def retry_job(job_id: int):
    """Manual retry: re-run a job that finished in ERROR or CANCELLED
    (2026-12-29, Jobs view ⟳ button). The SAME job row is flipped back to
    'queued' (run-specific columns reset) and the scheduler re-runs it with
    its stored payload — the runners re-stage idempotently (no new
    submission/analysis rows, no new job row). The linked analysis that the
    failure marked 'error' is put back to 'processing' so the Evaluations
    list shows it as in-flight again; the runner rewrites its grade on
    success. 404 unknown / not owned · 409 not in a terminal state."""
    j = db.job_get(job_id)
    if not j:
        raise HTTPException(404, "job not found")
    if j["status"] not in ("error", "cancelled"):
        raise HTTPException(409, f"job is {j['status']}, not retryable")
    if j.get("analysis_id"):
        a = db.get_analysis(j["analysis_id"])
        if a and a.get("status") == "error":
            db.update_analysis(j["analysis_id"], status="processing")
    db.job_requeue(job_id)
    jobs.drop_stream(job_id)  # the old terminal log must not replay to a new live subscriber
    return {"job_id": job_id, "status": "queued"}

@router.post("/api/jobs/settings")
def set_job_settings(payload: dict):
    """Set the number of simultaneous workers (1-4, persisted)."""
    try:
        v = int((payload or {}).get("max_workers"))
    except (TypeError, ValueError):
        raise HTTPException(422, "max_workers must be an integer")
    if not (1 <= v <= jobs.MAX_WORKERS_CAP):
        raise HTTPException(422, f"max_workers must be 1-{jobs.MAX_WORKERS_CAP}")
    db.set_setting("max_workers", str(v))
    return {"max_workers": jobs.max_workers()}

@router.get("/api/jobs/{job_id}/events")
async def job_events(job_id: int):
    return await _job_events(job_id)


