"""Assignments (sujets) — persistence."""
import json

from . import db_tx, now_iso, _owner, _scoped
from . import submissions as _subs
# ---------------------------------------------------------------- assignments
ASSIGNMENT_LIST_COLS = ("instruction_photo_names", "document_pdf_page_names",
                  "document_photo_names", "eval_notes_pdf_page_names",
                  "eval_notes_photo_names")


def _assignment_dict(row) -> dict:
    d = dict(row)
    for col in ASSIGNMENT_LIST_COLS:
        if d.get(col):
            try:
                d[col] = json.loads(d[col])
            except Exception:
                d[col] = []
    return d


def create_assignment(*, name: str, description: str = "",
                target_level: str | None = None,
                skill: str | None = None,
                kind: str | None = None,
                note_track: str | None = None,
                note_classe: str | None = None,
                instruction: str = "",
                instruction_pdf_name: str | None = None,
                instruction_photo_names: list | None = None,
                document_text: str = "",
                document_pdf_name: str | None = None,
                document_pdf_page_names: list | None = None,
                document_photo_names: list | None = None,
                document_audio_name: str | None = None,
                eval_notes: str = "",
                eval_notes_pdf_name: str | None = None,
                eval_notes_pdf_page_names: list | None = None,
                eval_notes_photo_names: list | None = None,
                doc_extract_json: str | None = None,
                doc_view_mode: str | None = None,
                pieces_json: str | None = None,
                lots_json: str | None = None,
                owner: int | None = None) -> int:
    with db_tx() as c:
        cur = c.execute(
            "INSERT INTO assignments (name, description, target_level, skill, kind, "
            "note_track, note_classe, instruction, "
            "instruction_pdf_name, instruction_photo_names, document_text, "
            "document_pdf_name, document_pdf_page_names, document_photo_names, "
            "document_audio_name, eval_notes, eval_notes_pdf_name, "
            "eval_notes_pdf_page_names, eval_notes_photo_names, "
            "doc_extract_json, doc_view_mode, pieces_json, lots_json, "
            "created_at, owner_id) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (name, description or None, target_level, skill, kind,
             note_track, note_classe, instruction or None,
             instruction_pdf_name,
             json.dumps(instruction_photo_names) if instruction_photo_names else None,
             document_text or None, document_pdf_name,
             json.dumps(document_pdf_page_names) if document_pdf_page_names else None,
             json.dumps(document_photo_names) if document_photo_names else None,
             document_audio_name, eval_notes or None,
             eval_notes_pdf_name,
             json.dumps(eval_notes_pdf_page_names) if eval_notes_pdf_page_names else None,
             json.dumps(eval_notes_photo_names) if eval_notes_photo_names else None,
             doc_extract_json, doc_view_mode, pieces_json, lots_json,
             now_iso(), owner if owner is not None else _owner()),
        )
        c.commit()
        _subs._media_map_bump()
        return cur.lastrowid


def get_assignment(assignment_id: int) -> dict | None:
    where, args = _scoped("assignments")
    q = "SELECT * FROM assignments WHERE id=?"
    a: list = [assignment_id]
    if where:
        q += f" AND {where}"
        a += args
    with db_tx() as c:
        row = c.execute(q, a).fetchone()
    return _assignment_dict(row) if row else None


def list_assignments() -> list[dict]:
    where, args = _scoped("assignments", "t")
    q = ("SELECT t.*, (SELECT COUNT(*) FROM submissions sub "
         + (f"WHERE sub.assignment_id=t.id AND {where.replace('t.', 'sub.')}"
            if where else "WHERE sub.assignment_id=t.id")
         + ") AS submission_count FROM assignments t")
    if where:
        q += f" WHERE {where}"
    q += " ORDER BY t.id DESC"
    with db_tx() as c:
        rows = c.execute(q, args * (2 if where else 1)).fetchall()
    return [_assignment_dict(r) for r in rows]


def update_assignment(assignment_id: int, **fields) -> int:
    """Update editable assignment fields: text columns (name, description,
    target_level, instruction, document_text, eval_notes) AND file columns
    (instruction_pdf_name, instruction_photo_names, document_pdf_name,
    document_pdf_page_names, document_photo_names, document_audio_name,
    eval_notes_pdf_name, eval_notes_pdf_page_names) AND the doc-cache
    columns (doc_extract_json, doc_view_mode).

    Semantics: a key NOT in fields is left untouched; a key present with a
    value is written; a key present with None forces the column to NULL
    (i.e. "remove this file"). After the update, media files that the assignment
    no longer references are deleted UNLESS a surviving submission or assignment
    still references them (shared files survive). Returns the number of
    orphaned files removed.
    """
    text_allowed = {"name", "description", "target_level", "skill", "kind",
                    "note_track", "note_classe",
                    "instruction",
                    "document_text", "eval_notes",
                    # doc-extract-cache (2026-12-21): the one-pass source
                    # document text cache + the text|photos view switch.
                    "doc_extract_json", "doc_view_mode",
                    # feat-assignment-pieces (2026-12-22): the ordered
                    # multi-role piece list (NULL = derive from legacy cols).
                    "pieces_json",
                    # feat-assignment-lots (2026-12-23): the ordered lot
                    # list — the editor's source of truth (NULL = derive
                    # from the pieces / legacy columns at read time).
                    "lots_json"}
    file_allowed = {"instruction_pdf_name", "document_pdf_name",
                    "document_audio_name", "eval_notes_pdf_name"}
    list_allowed = set(ASSIGNMENT_LIST_COLS)
    allowed = text_allowed | file_allowed | list_allowed
    sets: list = []
    args: list = []
    for k, v in fields.items():
        if k not in allowed:
            continue
        if v is None:
            sets.append(f"{k}= NULL")
        elif k in list_allowed:
            sets.append(f"{k}= ?")
            args.append(json.dumps(v))
        else:
            sets.append(f"{k}= ?")
            args.append(v)
    if not sets:
        return 0
    old = get_assignment(assignment_id)
    old_files = _assignment_file_names(old) if old else set()
    where, wargs = _scoped("assignments")
    q = f"UPDATE assignments SET {', '.join(sets)} WHERE id=?"
    a2: list = list(args)
    a2.append(assignment_id)
    if where:
        q += f" AND {where}"
        a2 += wargs
    with db_tx() as c:
        c.execute(q, a2)
        c.commit()
        _subs._media_map_bump()
    new = get_assignment(assignment_id)
    new_files = _assignment_file_names(new) if new else set()
    return _subs._remove_orphaned_files(old_files - new_files, also_assignments=True)


def _assignment_file_names(assignment: dict) -> set:
    """Media filenames referenced by one assignment (list columns + single names)."""
    out: set = set()
    for col in ASSIGNMENT_LIST_COLS:
        v = assignment.get(col)
        if isinstance(v, list):
            out.update(x for x in v if isinstance(x, str))
    for col in ("instruction_pdf_name", "document_pdf_name",
                "document_audio_name", "eval_notes_pdf_name"):
        v = assignment.get(col)
        if isinstance(v, str) and v:
            out.add(v)
    return out


def delete_assignment(assignment_id: int) -> dict:
    """Delete one assignment of the caller. Linked submissions keep their
    context snapshot and lose the link (FK ON DELETE SET NULL); assignment
    media files are removed when no surviving submission or assignment still
    references them."""
    where, wargs = _scoped("assignments")
    q = "DELETE FROM assignments WHERE id=?"
    a2: list = [assignment_id]
    if where:
        q += f" AND {where}"
        a2 += wargs
    with db_tx() as c:
        linked = c.execute(
            "SELECT COUNT(*) FROM submissions WHERE assignment_id=?"
            + (f" AND {where.replace('assignments', 'submissions')}"
               if where else ""),
            ((assignment_id,) + tuple(wargs))).fetchone()[0]
        assignment = _assignment_dict(c.execute(
            "SELECT * FROM assignments WHERE id=?"
            + (f" AND {where}" if where else ""),
            ((assignment_id,) + tuple(wargs))).fetchone())
        c.execute(q, a2)
        c.commit()
        _subs._media_map_bump()
    own = _assignment_file_names(assignment) if assignment else set()
    removed = _subs._remove_orphaned_files(own)
    return {"deleted": assignment_id, "submissions_unlinked": linked,
            "files_removed": removed}


def assignments_rows_all():
    """Generator over every assignment row (the shared read surface for the
    media-ownership map + the referencing-file count — one pooled op each)."""
    with db_tx() as c:
        for row in c.execute("SELECT * FROM assignments"):
            yield row


def assignments_referencing_file(filename: str) -> int:
    """Count assignments referencing a media filename (list columns or single-name
    columns). Used to avoid deleting a file an assignment still points at."""
    rows = list(assignments_rows_all())
    n = 0
    for row in rows:
        d = _assignment_dict(row)
        in_lists = any(filename in (d.get(col) or []) for col in ASSIGNMENT_LIST_COLS)
        in_names = any(d.get(col) == filename for col in (
            "instruction_pdf_name", "document_pdf_name",
            "document_audio_name", "eval_notes_pdf_name"))
        if in_lists or in_names:
            n += 1
    return n


