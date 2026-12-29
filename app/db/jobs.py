"""Job queue + app settings — persistence."""
import json

from . import db_tx, now_iso, _owner, _scoped
def get_setting(key: str, default: str | None = None) -> str | None:
    with db_tx() as c:
        row = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row[0] if row else default


def set_setting(key: str, value: str) -> None:
    with db_tx() as c:
        c.execute("INSERT INTO settings (key,value) VALUES (?,?) "
                  "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))
        c.commit()


def create_job(kind: str, payload: dict,
               submission_id: int | None = None,
               analysis_id: int | None = None,
               owner: int | None = None) -> int:
    with db_tx() as c:
        cur = c.execute(
            "INSERT INTO jobs (kind,status,payload_json,submission_id,analysis_id,created_at,owner_id) "
            "VALUES (?,'queued',?,?,?, ?,?)",
            (kind, json.dumps(payload, ensure_ascii=False), submission_id,
             analysis_id, now_iso(),
             owner if owner is not None else _owner()),
        )
        c.commit()
        return cur.lastrowid


def job_claim_next() -> dict | None:
    """Atomically take the next queued job (oldest first) and mark it running."""
    with db_tx() as c:
        row = c.execute(
            "SELECT id FROM jobs WHERE status='queued' ORDER BY id LIMIT 1").fetchone()
        if not row:
            return None
        c.execute("UPDATE jobs SET status='running', started_at=? WHERE id=?",
                  (now_iso(), row[0]))
        c.commit()
        return job_get(row[0])


def job_update(job_id: int, *, status: str | None = None,
               submission_id: int | None = None,
               analysis_id: int | None = None,
               error: str | None = None,
               cancel_flag: int | None = None,
               elapsed_s: float | None = None,
               phase: str | None = None,
               result: dict | None = None,
               retry_count: int | None = None,
               finished: bool = False) -> None:
    sets, args = [], []
    for col, val in (("status", status), ("submission_id", submission_id),
                     ("analysis_id", analysis_id), ("error", error),
                     ("cancel_flag", cancel_flag), ("elapsed_s", elapsed_s),
                     ("phase", phase), ("retry_count", retry_count)):
        if val is not None:
            sets.append(f"{col}= ?")
            args.append(val)
    if result is not None:
        sets.append("result_json=?")
        args.append(json.dumps(result, ensure_ascii=False))
    if finished:
        sets.append("finished_at=?")
        args.append(now_iso())
    if not sets:
        return
    args.append(job_id)
    with db_tx() as c:
        c.execute(f"UPDATE jobs SET {', '.join(sets)} WHERE id=?", args)
        c.commit()


def job_requeue(job_id: int) -> None:
    """Manual retry (2026-12-29): flip a TERMINAL job back to 'queued' so the
    scheduler re-runs it. Used by the Jobs view's ⟳ button on error/cancelled
    rows. Resets the run-specific columns (a fresh run) but keeps the
    payload/kind/submission/analysis the runner re-stages idempotently —
    the same row, no new job. The in-memory stream is NOT reset here:
    the caller (route) drops it so a fresh one is built on the re-claim,
    otherwise the old terminal log would replay to a new live subscriber.

    No status check here — the route owns the 409 guard (it must also read
    the job for the error message, owner-scoped)."""
    with db_tx() as c:
        c.execute(
            "UPDATE jobs SET status='queued', started_at=NULL, finished_at=NULL, "
            "elapsed_s=NULL, error=NULL, retry_count=0, cancel_flag=0 "
            "WHERE id=?", (job_id,))
        c.commit()


def job_get(job_id: int) -> dict | None:
    where, wargs = _scoped("jobs")
    q = "SELECT * FROM jobs WHERE id=?"
    a2: list = [job_id]
    if where:
        q += f" AND {where}"
        a2 += wargs
    with db_tx() as c:
        row = c.execute(q, a2).fetchone()
    if not row:
        return None
    d = dict(row)
    if d.get("payload_json"):
        try:
            d["payload"] = json.loads(d["payload_json"])
        except Exception:
            d["payload"] = None
    return d


def job_queue_positions() -> dict:
    """V5-C3 (2026-11-24): map queued job id -> 1-based position (oldest=1).

    The queue is global (job_claim_next is not owner-scoped), so positions are
    global. Let 3 simultaneous users see "job n°X, waiting" in the Jobs view,
    the live follow card, and the run chip."""
    with db_tx() as c:
        qids = [r[0] for r in c.execute(
            "SELECT id FROM jobs WHERE status='queued' ORDER BY id")]
    return {jid: i for i, jid in enumerate(qids, 1)}


def job_list(status: str = "", limit: int = 100) -> list[dict]:
    q = ("SELECT j.*, sub.title AS submission_title, sub.kind AS submission_kind, "
         "r.name AS rubric_name, st.name AS student_name "
         "FROM jobs j "
         "LEFT JOIN submissions sub ON sub.id=j.submission_id "
         "LEFT JOIN analyses a ON a.id=j.analysis_id "
         "LEFT JOIN rubrics r ON r.id=a.rubric_id "
         "LEFT JOIN students st ON st.id=sub.student_id")
    args: list = []
    conds: list = []
    ow, owargs = _scoped("jobs", "j")
    if ow:
        conds.append(ow)
        args += owargs
    if status:
        conds.append("j.status=?")
        args.append(status)
    if conds:
        q += " WHERE " + " AND ".join(conds)
    q += " ORDER BY j.id DESC LIMIT ?"
    args.append(limit)
    with db_tx() as c:
        rows = c.execute(q, args).fetchall()
    out = []
    for row in rows:
        d = dict(row)
        if d.get("payload_json"):
            try:
                d["payload"] = json.loads(d["payload_json"])
            except Exception:
                d["payload"] = None
        out.append(d)
    # V5-C3: annotate queued jobs with their 1-based queue position.
    pos = job_queue_positions() if any(d.get("status") == "queued" for d in out) else {}
    for d in out:
        d["queue_pos"] = pos.get(d["id"]) if d.get("status") == "queued" else None
    return out


def job_counts() -> dict:
    """Job status counts, scoped to the caller when an owner is set (the
    scheduler calls this in a system context = all jobs)."""
    o = _owner()
    where = " WHERE owner_id=?" if o is not None else ""
    args = (o,) if o is not None else ()
    with db_tx() as c:
        rows = c.execute(
            f"SELECT status, COUNT(*) FROM jobs{where} GROUP BY status", args).fetchall()
    counts = {"queued": 0, "running": 0, "done": 0, "error": 0, "cancelled": 0}
    for r in rows:
        counts[r[0]] = r[1]
    return counts


def job_active_for(analysis_id: int, kinds: tuple | None = None) -> int:
    """Count of jobs in queued|running state for a given analysis (scoped)."""
    o = _owner()
    where = " AND owner_id=?" if o is not None else ""
    q = (f"SELECT COUNT(*) FROM jobs WHERE analysis_id=?{where} "
         "AND status IN ('queued','running')")
    args: list = [analysis_id]
    if o is not None:
        args.append(o)
    if kinds:
        q += " AND kind IN (%s)" % ",".join("?" * len(kinds))
        args.extend(kinds)
    with db_tx() as c:
        row = c.execute(q, args).fetchone()
    return row[0] if row else 0


def job_cleanup(limit: int = 500) -> int:
    """Delete finished jobs older than the `limit` most recent finished ones."""
    with db_tx() as c:
        cur = c.execute("DELETE FROM jobs WHERE status IN ('done','error','cancelled') "
                        "AND id NOT IN (SELECT id FROM jobs "
                        "WHERE status IN ('done','error','cancelled') ORDER BY id DESC LIMIT ?)",
                        (limit,))
        c.commit()
        return cur.rowcount
