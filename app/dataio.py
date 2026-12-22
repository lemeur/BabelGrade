"""Per-owner data export / import (2026-12-12, step 3 of the accounts lot).

A teacher (any role) can export *their own* data to a portable zip, and import
a backup they previously made, without touching anyone else's rows. This is the
"exporter / importer de ses propres données" requirement from tibo: a non-admin
moves their students, assignments, submissions, analyses, annotations, custom
grids + referenced media files between machines / accounts.

Export (``export_data``)
    A zip built in memory:
      manifest.json  — export_id (uuid4), schema/app version, counts, ts
      data/<table>.json — the owner's rows, raw (original ids kept verbatim)
      media/<name>    — every media file referenced by the owner's
                        submissions / assignments (copied by ORIGINAL name)

Import (``import_data``)
    Idempotent per (owner, export_id) via the ``data_imports`` registry:
    re-importing the same backup for the same account is a no-op (409 at the
    route layer). Everything else is remapped fresh:
      * integer-PK rows (students/assignments/submissions/analyses/
        annotations) get new ids (above the current MAX per table) so a
        same-named existing row is never touched;
      * custom rubric text-ids are reused when free, else ``custom-…``;
      * every owner_id is set to the importing account;
      * media files are copied by ORIGINAL name (uuid4 → collisions are
        practically impossible) and NEVER overwrite an existing file, so a
        friend's import can't clobber the importer's media;
      * all of it runs in ONE transaction — any failure rolls back, leaving
        the importer's DB exactly as it was.

Media filenames are deliberately NOT renamed on import: the reference sites
(payload_meta_json / context_json / eval_notes_json / the assignment file-name
columns) all carry the uuid4 name, and uuid4 names are unguessable + effectively
unique, so copying under the same name is both simpler and collision-safe. The
re-import guard is the export_id registry, not a filename check.
"""
import io
import json
import os
import uuid
import zipfile
from pathlib import Path

from . import db

EXPORT_VERSION = 1
# Zip size guard for import (a teacher's data is bounded; refuse absurd
# uploads before we even open the archive).
MAX_IMPORT_BYTES = 400 * 1024 * 1024

# The owner-scoped tables that make up "a teacher's data". ``passage_links``
# carries no owner_id of its own — it is reached through the owner's analyses.
_DATA_TABLES = ("students", "assignments", "submissions", "analyses",
                "annotations")


# --------------------------------------------------------------------------- helpers
def _read_table_rows(owner_id: int, table: str) -> list[dict]:
    """All of the owner's rows in an owned table, as raw dicts (original ids)."""
    with db.db_tx() as c:
        rows = c.execute(
            f"SELECT * FROM {table} WHERE owner_id=? ORDER BY id", (owner_id,
            )).fetchall()
    return [dict(r) for r in rows]


def _custom_rubrics(owner_id: int) -> list[dict]:
    with db.db_tx() as c:
        rows = c.execute(
            "SELECT * FROM rubrics WHERE owner_id=? ORDER BY id", (owner_id,
            )).fetchall()
    return [dict(r) for r in rows]


def _passage_links(owner_id: int) -> list[dict]:
    """The owner's passage links: those whose analysis belongs to the owner."""
    with db.db_tx() as c:
        rows = c.execute(
            "SELECT pl.* FROM passage_links pl JOIN analyses a ON a.id=pl.analysis_id "
            "WHERE a.owner_id=? ORDER BY pl.id", (owner_id,)).fetchall()
    return [dict(r) for r in rows]


def _media_names(owner_id: int) -> set:
    """Every media filename the owner's rows reference (submissions +
    assignments), reusing the proven extraction in ``media_owner_map`` and
    keeping only the files owned by ``owner_id``."""
    m = db.media_owner_map()
    return {name for name, o in m.items() if o == owner_id}


def _counts(rows_by_table: dict) -> dict:
    return {t: len(rows_by_table.get(t) or []) for t in _DATA_TABLES}


# --------------------------------------------------------------------------- export
def export_data(owner_id: int, upload_dir) -> bytes:
    """Build the owner's portable backup as an in-memory zip (bytes)."""
    upload_dir = Path(upload_dir)
    export_id = uuid.uuid4().hex
    rows: dict = {}
    rows["students"] = _read_table_rows(owner_id, "students")
    rows["assignments"] = _read_table_rows(owner_id, "assignments")
    rows["submissions"] = _read_table_rows(owner_id, "submissions")
    rows["analyses"] = _read_table_rows(owner_id, "analyses")
    rows["annotations"] = _read_table_rows(owner_id, "annotations")
    rows["rubrics"] = _custom_rubrics(owner_id)
    rows["passage_links"] = _passage_links(owner_id)

    # schema version for the manifest (target can warn on a mismatch).
    from .db import migrations as _mig
    schema_version = _mig.SCHEMA_VERSION

    manifest = {
        "format": "babelgrade-export",
        "version": EXPORT_VERSION,
        "export_id": export_id,
        "exported_at": db.now_iso(),
        "schema_version": schema_version,
        "owner": owner_id,
        "counts": _counts(rows) | {"rubrics": len(rows["rubrics"]),
                                   "passage_links": len(rows["passage_links"])},
    }

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json",
                    json.dumps(manifest, ensure_ascii=False, indent=2))
        for t in (*_DATA_TABLES, "rubrics", "passage_links"):
            zf.writestr(f"data/{t}.json",
                        json.dumps(rows[t], ensure_ascii=False))
        # media: copy by original name; skip names that vanished from disk.
        for name in sorted(_media_names(owner_id)):
            p = upload_dir / name
            if p.is_file():
                zf.write(p, arcname=f"media/{name}")
    return buf.getvalue()


# --------------------------------------------------------------------------- import
def _new_id_base(c, table: str) -> int:
    row = c.execute(f"SELECT COALESCE(MAX(id),0) FROM {table}").fetchone()
    return int(row[0]) + 1


def _make_id_map(c, table: str, rows: list) -> dict:
    """original-id -> new-id for every row in ``rows``. New ids start just
    above the current max of the table, assigned in the rows' given order
    (export order = original id order). Keyed on the ACTUAL original ids, not
    0..n-1: a row's ``id`` is its real DB primary key (gaps allowed)."""
    base = _new_id_base(c, table)
    return {r["id"]: base + i for i, r in enumerate(rows)}


def _rubric_id_map(c, rubrics: list[dict]) -> dict:
    existing = {r[0] for r in c.execute("SELECT id FROM rubrics")}
    out = {}
    for r in rubrics:
        rid = r["id"]
        if rid not in existing:
            out[rid] = rid
        else:
            new = f"custom-{uuid.uuid4().hex[:8]}"
            out[rid] = new
            existing.add(new)
    return out


def _copy_media(zipf: zipfile.ZipFile, upload_dir) -> dict:
    """Copy media members into upload_dir by original name. Never overwrite
    an existing file (a same-uuid file is already the same logical upload).
    Returns {copied, skipped_existing, missing_dir}."""
    upload_dir = Path(upload_dir)
    copied, skipped = 0, 0
    for info in zipf.infolist():
        if not info.filename.startswith("media/"):
            continue
        name = os.path.basename(info.filename)
        if not name:
            continue
        dest = upload_dir / name
        if dest.exists():
            skipped += 1
            continue
        with zipf.open(info) as src, open(dest, "wb") as out:
            out.write(src.read())
        copied += 1
    return {"media_copied": copied, "media_skipped_existing": skipped}


def import_data(owner_id: int, blob: bytes, upload_dir) -> dict:
    """Import a backup zip into ``owner_id``. Idempotent per (owner,
    export_id): the registry is checked first and, on success, stamped.
    Raises ``ValueError`` on a bad/unsupported archive, ``LookupError`` when
    the export_id was already imported for this account."""
    if len(blob) > MAX_IMPORT_BYTES:
        raise ValueError("backup too large")
    try:
        zf = zipfile.ZipFile(io.BytesIO(blob))
    except zipfile.BadZipFile as e:
        raise ValueError("not a valid BabelGrade backup zip") from e

    try:
        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
    except (KeyError, json.JSONDecodeError) as e:
        raise ValueError("backup missing a valid manifest.json") from e
    if manifest.get("format") != "babelgrade-export":
        raise ValueError("not a BabelGrade export (bad format tag)")
    if int(manifest.get("version") or 0) > EXPORT_VERSION:
        raise ValueError(
            f"backup was made by a newer BabelGrade (v{manifest.get('version')})")

    export_id = manifest.get("export_id")
    if not export_id:
        raise ValueError("backup manifest has no export_id")

    # Idempotency: same backup, same account → refuse (route maps to 409).
    with db.db_tx() as c0:
        already = c0.execute(
            "SELECT 1 FROM data_imports WHERE owner_id=? AND export_id=?",
            (owner_id, export_id)).fetchone()
    if already:
        raise LookupError("already imported")

    def load(table: str) -> list[dict]:
        try:
            raw = zf.read(f"data/{table}.json")
        except KeyError:
            return []
        data = json.loads(raw.decode("utf-8"))
        return data if isinstance(data, list) else []

    with db.db_tx() as c:
        # One transaction covers every row + the registry stamp: a clean
        # exit commits (atomic), any failure rolls back and undoes a
        # half-finished import. FK ordering is satisfied by the insert order
        # (rubrics → students → assignments → submissions → analyses →
        # annotations → passage_links), so foreign_keys=ON stays happy.
        try:
            # --- id maps -----------------------------------------------------
            students = load("students")
            assignments = load("assignments")
            submissions = load("submissions")
            analyses = load("analyses")
            annotations = load("annotations")
            rubrics = load("rubrics")
            links = load("passage_links")

            stu_map = _make_id_map(c, "students", students)
            asg_map = _make_id_map(c, "assignments", assignments)
            sub_map = _make_id_map(c, "submissions", submissions)
            ana_map = _make_id_map(c, "analyses", analyses)
            ann_map = _make_id_map(c, "annotations", annotations)
            rub_map = _rubric_id_map(c, rubrics)

            # --- rubrics (text PK, may be re-keyed on collision) -----------
            for r in rubrics:
                c.execute(
                    "INSERT INTO rubrics (id, name, mode, criteria_json, "
                    "meta_json, is_preset, created_at, owner_id) "
                    "VALUES (?,?,?,?,?,?,?,?)",
                    (rub_map[r["id"]], r["name"], r["mode"],
                     r["criteria_json"], r.get("meta_json"),
                     int(r.get("is_preset") or 0), r["created_at"],
                     owner_id))

            # --- integer-PK rows, owner reassigned + FKs remapped ----------
            for s in students:
                c.execute(
                    "INSERT INTO students (id, name, classroom, created_at, "
                    "owner_id) VALUES (?,?,?,?,?)",
                    (stu_map[s["id"]], s["name"], s.get("classroom"),
                     s["created_at"], owner_id))

            for a in assignments:
                c.execute(
                    "INSERT INTO assignments (id, name, description, "
                    "target_level, instruction, instruction_pdf_name, "
                    "instruction_photo_names, document_text, "
                    "document_pdf_name, document_pdf_page_names, "
                    "document_photo_names, document_audio_name, eval_notes, "
                    "eval_notes_pdf_name, eval_notes_pdf_page_names, "
                    "skill, kind, eval_notes_photo_names, created_at, "
                    "doc_extract_json, doc_view_mode, pieces_json, "
                    "owner_id) VALUES "
                    "(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (asg_map[a["id"]], a["name"], a.get("description"),
                     a.get("target_level"), a.get("instruction"),
                     a.get("instruction_pdf_name"),
                     a.get("instruction_photo_names"),
                     a.get("document_text"), a.get("document_pdf_name"),
                     a.get("document_pdf_page_names"),
                     a.get("document_photo_names"),
                     a.get("document_audio_name"), a.get("eval_notes"),
                     a.get("eval_notes_pdf_name"),
                     a.get("eval_notes_pdf_page_names"), a.get("skill"),
                     a.get("kind"), a.get("eval_notes_photo_names"),
                     a["created_at"],
                     a.get("doc_extract_json"), a.get("doc_view_mode"),
                     a.get("pieces_json"),
                     owner_id))

            for s in submissions:
                sid = s["id"]
                c.execute(
                    "INSERT INTO submissions (id, student_id, assignment_id, "
                    "kind, title, source_type, payload_path, language, "
                    "duration_s, target_level, payload_meta_json, "
                    "context_json, eval_notes_json, accommodations, ocr_json, "
                    "classroom, student_match_json, created_at, owner_id) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (sub_map[sid],
                     stu_map.get(s["student_id"]),
                     asg_map.get(s["assignment_id"]),
                     s["kind"], s.get("title"), s["source_type"],
                     s.get("payload_path"), s.get("language"),
                     s.get("duration_s"), s.get("target_level"),
                     s.get("payload_meta_json"), s.get("context_json"),
                     s.get("eval_notes_json"), s.get("accommodations"),
                     s.get("ocr_json"), s.get("classroom"),
                     s.get("student_match_json"), s["created_at"], owner_id))

            for a in analyses:
                aid = a["id"]
                c.execute(
                    "INSERT INTO analyses (id, submission_id, rubric_id, "
                    "overall_level, raw_markdown, matrix_json, feedback, "
                    "fluency_json, transcript_json, status, error, "
                    "created_at, note20_json, validated_at, ai_matrix_json, "
                    "ai_mode, ai_at, transcript_correction_json, "
                    "transcript_mode, owner_id) VALUES "
                    "(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (ana_map[aid], sub_map.get(a["submission_id"]),
                     (rub_map.get(a["rubric_id"])
                      if a.get("rubric_id") in rub_map
                      else a.get("rubric_id")),
                     a.get("overall_level"), a.get("raw_markdown") or "",
                     a.get("matrix_json"), a.get("feedback"),
                     a.get("fluency_json"), a.get("transcript_json"),
                     a.get("status") or "done", a.get("error"),
                     a["created_at"], a.get("note20_json"),
                     a.get("validated_at"), a.get("ai_matrix_json"),
                     a.get("ai_mode"), a.get("ai_at"),
                     a.get("transcript_correction_json"),
                     a.get("transcript_mode"), owner_id))

            for n in annotations:
                nid = n["id"]
                c.execute(
                    "INSERT INTO annotations (id, submission_id, "
                    "analysis_id, kind, page_idx, span_json, quote, sticker, "
                    "level, note, created_at, updated_at, owner_id) VALUES "
                    "(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (ann_map[nid], sub_map.get(n["submission_id"]),
                     ana_map.get(n["analysis_id"]), n["kind"],
                     n.get("page_idx"), n["span_json"], n.get("quote"),
                     n.get("sticker"), n.get("level"), n.get("note"),
                     n["created_at"], n.get("updated_at"), owner_id))

            for lk in links:
                c.execute(
                    "INSERT INTO passage_links (analysis_id, annotation_id, "
                    "criterion, created_at) VALUES (?,?,?,?)",
                    (ana_map.get(lk["analysis_id"]),
                     ann_map.get(lk["annotation_id"]), lk["criterion"],
                     lk["created_at"]))

            # --- stamp the import registry ---------------------------------
            counts = _counts({"students": students, "assignments": assignments,
                              "submissions": submissions, "analyses": analyses,
                              "annotations": annotations})
            counts["rubrics"] = len(rubrics)
            counts["passage_links"] = len(links)
            c.execute(
                "INSERT INTO data_imports (owner_id, export_id, "
                "imported_at, counts_json) VALUES (?,?,?,?)",
                (owner_id, export_id, db.now_iso(),
                 json.dumps(counts)))
            c.commit()
        except Exception:
            c.rollback()
            raise

    # Media last, OUTSIDE the db transaction (file copy is not atomic with
    # the rows, but a missing media file only degrades the display of a few
    # copies — the relational data is already committed and correct). The
    # media map cache is bumped so ownership reflects the new files.
    media_res = _copy_media(zf, upload_dir)
    try:
        db._media_map_bump()
    except AttributeError:
        pass

    return {"export_id": export_id, "counts": counts, **media_res}
