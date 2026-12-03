"""Rubrics (grilles CEFR) — persistence."""
import json

from . import _LOCK, _conn, now_iso, _owner
# ---------------------------------------------------------------- rubrics
def _rubric_meta(r: dict) -> dict:
    """Attestation-specific fields not covered by name/mode/criteria."""
    return {k: r[k] for k in ("attestation", "modalite", "point_scale", "modes") if k in r}


def upsert_rubric(r: dict) -> None:
    with _LOCK:
        c = _conn()
        # Presets keep owner_id NULL (shared); custom rubrics belong to the
        # caller (contextvar). Seeding a preset must never clobber an
        # existing CUSTOM rubric (owned by some user) — the DO UPDATE WHERE
        # clause only rewrites preset-owned / ownerless rows.
        c.execute(
            "INSERT INTO rubrics (id,name,mode,criteria_json,meta_json,is_preset,created_at,owner_id) "
            "VALUES (?,?,?,?,?,?,?,?) "
            "ON CONFLICT(id) DO UPDATE SET name=excluded.name, "
            "mode=excluded.mode, criteria_json=excluded.criteria_json, "
            "meta_json=excluded.meta_json, is_preset=excluded.is_preset, "
            "created_at=excluded.created_at, owner_id=excluded.owner_id "
            "WHERE rubrics.owner_id IS NULL OR rubrics.is_preset=1",
            (r["id"], r["name"], r["mode"],
             json.dumps(r["criteria"], ensure_ascii=False),
             json.dumps(_rubric_meta(r), ensure_ascii=False) if _rubric_meta(r) else None,
             int(bool(r.get("is_preset"))),
             now_iso(),
             None if r.get("is_preset") else _owner()),
        )
        c.commit()


def _attach_meta(d: dict) -> dict:
    if d.get("meta_json"):
        try:
            d.update(json.loads(d["meta_json"]))
        except Exception:
            pass
    d.pop("meta_json", None)
    return d


def get_rubric(rubric_id: str) -> dict | None:
    """One rubric, visible to the caller: shared presets (owner_id NULL) or
    the caller's own custom rubric. Unauthenticated (system) sees all."""
    o = _owner()
    where = "id=?"
    args: list = [rubric_id]
    if o is not None:
        where += " AND (owner_id IS NULL OR owner_id=?)"
        args.append(o)
    with _LOCK:
        row = _conn().execute(f"SELECT * FROM rubrics WHERE {where}", args).fetchone()
    if not row:
        return None
    d = dict(row)
    d["criteria"] = json.loads(d.pop("criteria_json"))
    d["is_preset"] = bool(d["is_preset"])
    return _attach_meta(d)


def rubric_matches_mode(r: dict, mode: str) -> bool:
    """A rubric fits a mode if its mode equals it or its modes list contains it."""
    if r.get("mode") == mode:
        return True
    return mode in (r.get("modes") or [])


def list_rubrics(mode: str | None = None) -> list[dict]:
    """Rubrics visible to the caller: ALL presets (owner_id NULL, shared) +
    the caller's own custom rubrics. System context (no owner) sees all."""
    o = _owner()
    q = "SELECT * FROM rubrics"
    args: list = []
    if o is not None:
        q += " WHERE owner_id IS NULL OR owner_id=?"
        args.append(o)
    with _LOCK:
        rows = _conn().execute(q, args).fetchall()
    out = []
    for row in rows:
        d = dict(row)
        d["criteria"] = json.loads(d.pop("criteria_json"))
        d["is_preset"] = bool(d["is_preset"])
        d = _attach_meta(d)
        if mode and not rubric_matches_mode(d, mode):
            continue
        out.append(d)
    return sorted(out, key=lambda r: (not r["is_preset"], r["name"]))


def delete_rubric(rubric_id: str) -> bool:
    """Delete a rubric the caller may see (presets are delete-protected at the
    API layer; this also refuses to delete another user's custom rubric)."""
    o = _owner()
    where = "id=?"
    args: list = [rubric_id]
    if o is not None:
        where += " AND (owner_id IS NULL OR owner_id=?)"
        args.append(o)
    with _LOCK:
        n = _conn().execute(f"DELETE FROM rubrics WHERE {where}", args).rowcount
        _conn().commit()
    return n > 0


