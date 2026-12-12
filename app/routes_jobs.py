"""Job-queue routes: counts, list, get, cancel, settings, SSE events.

Extracted from main.py (2026-10-16 split). The live SSE generator is imported
from routes_analyze (the module that owns the shared _job_events helper).
"""
from fastapi import APIRouter, HTTPException

from . import db, jobs, llm_servers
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


