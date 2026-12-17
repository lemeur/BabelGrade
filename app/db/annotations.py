"""Annotations (passages prof) + passage_links — persistence."""
import json

from . import db_tx, now_iso, _owner, _scoped
# ---------------------------------------------------------------- annotations
def _annotation_dict(row) -> dict:
    d = dict(row)
    if d.get("span_json"):
        try:
            d["span"] = json.loads(d["span_json"])
        except Exception:
            d["span"] = None
    d.pop("span_json", None)
    return d


def create_annotation(*, submission_id: int, kind: str, span: dict,
                      quote: str = "", sticker: str | None = None,
                      level: str | None = None, note: str | None = None,
                      page_idx: int | None = None,
                      analysis_id: int | None = None) -> int:
    """Insert one teacher annotation (a highlighted passage on the copy or the
    transcript). `span` is the machine-readable range:
      written: {"page": 0, "start_line": 3, "start_char": 10,
                     "end_line": 5, "end_char": 42}   (line idxs + char offsets
                                                         within that line's text)
      oral:    {"start_s": 12.4, "end_s": 18.9}
    Both are clamped/validated by the API layer before this call."""
    with db_tx() as c:
        cur = c.execute(
            "INSERT INTO annotations (submission_id, analysis_id, kind, page_idx, "
            "span_json, quote, sticker, level, note, created_at, owner_id) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (submission_id, analysis_id, kind, page_idx,
             json.dumps(span, ensure_ascii=False), quote or None,
             sticker or None, level or None, note or None, now_iso(),
             _owner()),
        )
        c.commit()
        return cur.lastrowid


def get_annotation(annotation_id: int) -> dict | None:
    where, wargs = _scoped("annotations", "a")
    q = ("SELECT a.*, sub.kind AS sub_kind FROM annotations a "
         "JOIN submissions sub ON sub.id=a.submission_id WHERE a.id=?")
    a2: list = [annotation_id]
    if where:
        q += f" AND {where}"
        a2 += wargs
    with db_tx() as c:
        row = c.execute(q, a2).fetchone()
    return _annotation_dict(row) if row else None


def list_annotations(submission_id: int, analysis_id: int | None = None) -> list[dict]:
    where, wargs = _scoped("annotations", "a")
    q = "SELECT a.*, sub.kind AS sub_kind FROM annotations a " \
        "JOIN submissions sub ON sub.id=a.submission_id WHERE a.submission_id=?"
    args: list = [submission_id]
    if where:
        q += f" AND {where}"
        args += wargs
    if analysis_id is not None:
        q += " AND (a.analysis_id = ? OR a.analysis_id IS NULL)"
        args.append(analysis_id)
    # ordering: portable JSON access (D5) — SQLite json_extract / PG ::jsonb->>
    from . import dialect as _d
    from . import engine as _eng
    _sq = _eng.IS_SQLITE
    q += " ORDER BY " \
         f"CASE WHEN sub.kind='oral' " \
         f"  THEN {_d.json_num('a.span_json', 'start_s', 'float', _sq)} " \
         f"  ELSE a.page_idx*10000 + {_d.json_num('a.span_json', 'start_line', 'int', _sq)}*100 " \
         + f"     + {_d.json_num('a.span_json', 'start_char', 'int', _sq)} END, a.id"
    with db_tx() as c:
        rows = c.execute(q, args).fetchall()
    return [_annotation_dict(r) for r in rows]


def update_annotation(annotation_id: int, *, quote: str | None = None,
                      sticker: str | None = None, level: str | None = None,
                      note: str | None = None,
                      span: dict | None = None,
                      page_idx: int | None = None) -> dict | None:
    row = get_annotation(annotation_id)
    if not row:
        return None
    new_quote = row["quote"] if quote is None else quote
    new_sticker = row["sticker"] if sticker is None else sticker
    new_level = row["level"] if level is None else level
    new_note = row["note"] if note is None else note
    new_span = row.get("span") or {}
    if span is not None:
        new_span = span
    new_page = row["page_idx"] if page_idx is None else page_idx
    with db_tx() as c:
        c.execute(
            "UPDATE annotations SET span_json=?, quote=?, sticker=?, level=?, note=?, "
            "page_idx=?, updated_at=? WHERE id=?",
            (json.dumps(new_span, ensure_ascii=False), new_quote or None,
             new_sticker or None, new_level or None, new_note or None,
             new_page, now_iso(), annotation_id))
        c.commit()
    return get_annotation(annotation_id)


def delete_annotation(annotation_id: int) -> bool:
    where, wargs = _scoped("annotations")
    q = "DELETE FROM annotations WHERE id=?"
    a2: list = [annotation_id]
    if where:
        q += f" AND {where}"
        a2 += wargs
    with db_tx() as c:
        c.execute("DELETE FROM passage_links WHERE annotation_id=?", (annotation_id,))
        n = c.execute(q, a2).rowcount
        c.commit()
    return n > 0


def link_passage(analysis_id: int, annotation_id: int, criterion: str) -> int:
    """Link an annotated passage to a rubric criterion (for the criterion-by-
    criterion evaluation). Idempotent."""
    with db_tx() as c:
        existing = c.execute(
            "SELECT id FROM passage_links WHERE analysis_id=? AND annotation_id=? "
            "AND criterion=?", (analysis_id, annotation_id, criterion)).fetchone()
        if existing:
            return existing["id"]
        cur = c.execute(
            "INSERT INTO passage_links (analysis_id, annotation_id, criterion, created_at) "
            "VALUES (?,?,?,?)", (analysis_id, annotation_id, criterion, now_iso()))
        c.commit()
        return cur.lastrowid


def unlink_passage(analysis_id: int, annotation_id: int, criterion: str) -> bool:
    with db_tx() as c:
        n = c.execute(
            "DELETE FROM passage_links WHERE analysis_id=? AND annotation_id=? "
            "AND criterion=?", (analysis_id, annotation_id, criterion)).rowcount
        c.commit()
    return n > 0


def passage_links(analysis_id: int) -> list[dict]:
    """All criterion<->passage links for one analysis, each hydrated with the
    annotation's quote/sticker/level/span."""
    with db_tx() as c:
        rows = c.execute(
            "SELECT pl.*, a.quote, a.sticker, a.level, a.span_json, a.page_idx, "
            "a.note, sub.kind AS sub_kind "
            "FROM passage_links pl "
            "JOIN annotations a ON a.id=pl.annotation_id "
            "JOIN submissions sub ON sub.id=a.submission_id "
            "WHERE pl.analysis_id=? "
            "ORDER BY sub.kind, a.page_idx, a.id", (analysis_id,)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        if d.get("span_json"):
            try:
                d["span"] = json.loads(d["span_json"])
            except Exception:
                d["span"] = None
        d.pop("span_json", None)
        out.append(d)
    return out


def annotations_for_prompt(submission_id: int) -> list[dict]:
    """Annotations shaped for the LLM prompt: written passages carry the quoted
    text + estimated level; oral passages carry [mm:ss] time ranges + text."""
    out = []
    for a in list_annotations(submission_id):
        out.append({
            "id": a["id"],
            "kind": a.get("sub_kind") or a["kind"],
            "page": a.get("page_idx"),
            "quote": a.get("quote") or "",
            "sticker": a.get("sticker"),
            "level": a.get("level"),
            "note": a.get("note"),
            "span": a.get("span") or {},
        })
    return out


