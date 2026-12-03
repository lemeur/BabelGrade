"""Students — persistence."""
from . import _LOCK, _conn, now_iso, _owner, _scoped
from . import submissions as _subs
# ---------------------------------------------------------------- students
def create_student(name: str, classroom: str = "") -> int:
    with _LOCK:
        c = _conn()
        cur = c.execute(
            "INSERT INTO students (name, classroom, created_at, owner_id) VALUES (?,?,?,?)",
            (name, classroom or None, now_iso(), _owner()))
        c.commit()
        return cur.lastrowid


def update_student(student_id: int, *, name: str | None = None,
                   classroom: str | None = None) -> dict | None:
    where, args = _scoped("students")
    if where:
        where = f"id=? AND {where}"
        args = [student_id] + args
    else:
        where = "id=?"
        args = [student_id]
    with _LOCK:
        c = _conn()
        row = c.execute(f"SELECT * FROM students WHERE {where}", args).fetchone()
        if not row:
            return None
        # UPDATE re-uses the same owner clause (one extra ? when scoped)
        uargs = [
            (name or row["name"]).strip() or row["name"],
            classroom if classroom is not None else row["classroom"],
            student_id,
        ] + (args[1:] if where != "id=?" else [])
        c.execute(
            f"UPDATE students SET name=?, classroom=? WHERE {where}", uargs)
        c.commit()
    return get_student(student_id)


def list_students() -> list[dict]:
    where, args = _scoped("students", "s")
    # The owner clause is used TWICE in this query (subquery + outer WHERE),
    # so it needs two bound values — one per `?`.
    q = (
        "SELECT s.*, "
        "(SELECT COUNT(*) FROM submissions sub "
        + (f"WHERE sub.student_id=s.id AND {where}" if where
           else "WHERE sub.student_id=s.id")
        + ") AS submissions FROM students s"
    )
    if where:
        q += f" WHERE {where}"
    q += " ORDER BY COALESCE(s.classroom,'') COLLATE NOCASE, s.name COLLATE NOCASE"
    with _LOCK:
        rows = _conn().execute(q, args * (2 if where else 1)).fetchall()
    return [dict(r) for r in rows]


def get_student(student_id: int) -> dict | None:
    where, args = _scoped("students")
    q = "SELECT * FROM students WHERE id=?"
    a: list = [student_id]
    if where:
        q += f" AND {where}"
        a += args
    with _LOCK:
        row = _conn().execute(q, a).fetchone()
    return dict(row) if row else None


def delete_student(student_id: int, cascade: bool = False) -> dict:
    """Delete one student of the caller. With `cascade=True` their
    submissions (and the analyses attached to them, via the FK) are removed
    too; otherwise the submissions are kept but lose their student link
    (ON DELETE SET NULL)."""
    # ownership check first (another user's student = not found)
    if get_student(student_id) is None:
        return {"deleted": [], "submissions_deleted": 0,
                "submissions_unlinked": 0, "not_found": True}
    ids = [student_id]
    res = _delete_students(ids, cascade)
    res["deleted"] = [student_id]
    return res


def _delete_students(ids: list, cascade: bool) -> dict:
    ids = [i for i in ids if i is not None]
    if not ids:
        return {"deleted": [], "submissions_deleted": 0, "submissions_unlinked": 0}
    o = _owner()
    own_sub = " AND owner_id=?" if o is not None else ""
    own_stu = " AND owner_id=?" if o is not None else ""
    with _LOCK:
        c = _conn()
        marks = ",".join("?" * len(ids))
        sub_count = c.execute(
            f"SELECT COUNT(*) FROM submissions WHERE student_id IN ({marks}){own_sub}",
            ids + ([o] if o is not None else [])).fetchone()[0]
        sub_ids: list = []
        if cascade:
            sub_ids = [r["id"] for r in c.execute(
                f"SELECT id FROM submissions WHERE student_id IN ({marks}){own_sub}",
                ids + ([o] if o is not None else []))]
            # Capture the files each submission references BEFORE deleting it.
            own_files = {sid: _subs._referenced_file_names("WHERE id=?", (sid,))
                         for sid in sub_ids}
            # Delete the submissions first (analyses are removed explicitly —
            # the live DB predates the FK ON DELETE CASCADE definition).
            for sid in sub_ids:
                c.execute("DELETE FROM analyses WHERE submission_id=?", (sid,))
                c.execute("DELETE FROM submissions WHERE id=?", (sid,))
        else:
            own_files = {}
        c.execute(f"DELETE FROM students WHERE id IN ({marks}){own_stu}",
                  ids + ([o] if o is not None else []))
        c.commit()
    if cascade:
        for sid in sub_ids:
            _subs._remove_orphaned_files(own_files[sid], also_assignments=True)
        return {"deleted": ids, "submissions_deleted": len(sub_ids),
                "submissions_unlinked": 0}
    return {"deleted": ids, "submissions_deleted": 0,
            "submissions_unlinked": sub_count}


def count_students_classroom_prefix(prefix: str) -> list[dict]:
    """Students whose classroom starts with `prefix` (prefix match, e.g. '25/26').

    Returns the matching students with their submission counts, so the caller
    can preview a purge before doing it.
    """
    prefix = (prefix or "").strip()
    if not prefix:
        return []
    o = _owner()
    own = " AND s.owner_id=?" if o is not None else ""
    with _LOCK:
        rows = _conn().execute(
            "SELECT s.id, s.name, s.classroom, "
            "(SELECT COUNT(*) FROM submissions sub WHERE sub.student_id=s.id) AS submissions "
            f"FROM students s WHERE s.classroom LIKE ? ESCAPE '\\'{own} "
            "ORDER BY COALESCE(s.classroom,'') COLLATE NOCASE, s.name COLLATE NOCASE",
            (prefix.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%",)
            + ((o,) if o is not None else ()),
        ).fetchall()
    return [dict(r) for r in rows]


def delete_students_classroom_prefix(prefix: str, cascade: bool = False) -> dict:
    """Delete all students whose classroom starts with `prefix` (prefix match,
    e.g. '25/26'), scoped to the caller. With `cascade=True` their submissions
    and analyses are removed too; otherwise submissions keep their analyses
    but lose the student link (ON DELETE SET NULL).

    Returns {"deleted": ids, "submissions_deleted": N, "submissions_unlinked": M}.
    """
    prefix = (prefix or "").strip()
    if not prefix:
        raise ValueError("classroom prefix required")
    esc = prefix.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    o = _owner()
    own = " AND owner_id=?" if o is not None else ""
    with _LOCK:
        c = _conn()
        ids = [r["id"] for r in c.execute(
            f"SELECT id FROM students WHERE classroom LIKE ? ESCAPE '\\'{own}",
            (esc,) + ((o,) if o is not None else ()))]
        if not ids:
            return {"deleted": [], "submissions_deleted": 0, "submissions_unlinked": 0}
    return _delete_students(ids, cascade)


def students_as_rows() -> list[dict]:
    """Flat rows for CSV export/import (scoped to the caller)."""
    o = _owner()
    own = " WHERE owner_id=?" if o is not None else ""
    with _LOCK:
        rows = _conn().execute(
            f"SELECT id, name, classroom, created_at FROM students{own} "
            "ORDER BY id", (o,) if o is not None else ()).fetchall()
    return [dict(r) for r in rows]


def upsert_student_csv(*, name: str, classroom: str,
                       student_id: int | None = None) -> int:
    """Import path: update the student with `student_id` if it exists (and
    belongs to the caller), else create it for the caller.
    `name` required; `classroom` optional."""
    name = (name or "").strip()
    classroom = (classroom or "").strip()
    if not name:
        raise ValueError("student name required")
    o = _owner()
    with _LOCK:
        c = _conn()
        if student_id:
            q = "SELECT id FROM students WHERE id=?"
            a = [student_id]
            if o is not None:
                q += " AND owner_id=?"
                a.append(o)
            row = c.execute(q, a).fetchone()
            if row:
                q2 = "UPDATE students SET name=?, classroom=? WHERE id=?"
                a2 = [name, classroom or None, student_id]
                if o is not None:
                    q2 += " AND owner_id=?"
                    a2.append(o)
                c.execute(q2, a2)
                c.commit()
                return int(student_id)
        cur = c.execute(
            "INSERT INTO students (name, classroom, created_at, owner_id) VALUES (?,?,?,?)",
            (name, classroom or None, now_iso(), o))
        c.commit()
        return cur.lastrowid


