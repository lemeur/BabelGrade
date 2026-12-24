"""Assignment multi-role pieces (Phase 2, 2026-12-22, feat-assignment-pieces).

A subject (assignment) is composed of an ORDERED list of "pieces" — a photo,
a PDF, a typed text, or an audio file. Each piece declares:

- ``roles``: the blocks of the evaluation prompt it feeds — any subset of
  ``{document, instruction, eval_notes}`` (a comprehension sheet that
  carries BOTH the article and the printed questions is ONE piece with two
  roles: ``["document", "instruction"]`` — the McCartney case);
- ``re_read``: "re-read the original at every evaluation" (photos/pdfs
  only). When set, the raw image is sent to the LLM instead of this
  piece's cached text — for landscape/art photos where a transcription
  is not enough;
- ``auto_classified``: the roles were guessed by the extractor (the teacher
  checked nothing) — the UI shows a "classified by the AI" badge.

Storage: ``assignments.pieces_json`` (migration v7). Until the teacher
first SAVES an edited subject the column is NULL and the pieces are
DERIVED from the legacy columns at read time (no destructive rewrite):

- ``document_photo_names`` / ``document_pdf*`` / ``document_audio_name`` /
  ``document_text``      -> pieces with role ``document``
- ``instruction_photo_names`` / ``instruction_pdf_name`` -> ``instruction``
- ``eval_notes_pdf*`` / ``eval_notes_photo_names``       -> ``eval_notes``

and ``doc_view_mode == "photos"`` maps to ``re_read=True`` on the document
photo/pdf pieces. The first teacher save materialises ``pieces_json``.

The evaluation-prompt blocks are assembled FROM THE ROLES (one source of
truth): instruction block = typed instruction + pieces with the
instruction role; document block = typed document text + pieces with the
document role; evaluation-instructions block = typed eval_notes + pieces
with the eval_notes role. A piece with ``re_read`` contributes its RAW
IMAGE to the block, never its cached text.
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Callable

KINDS = ("photo", "pdf", "text", "audio")
ROLES = ("document", "instruction", "eval_notes")
RE_READ_KINDS = ("photo", "pdf")


def _as_list(v) -> list:
    """A JSON list column as a Python list (empty on NULL/broken JSON)."""
    if isinstance(v, list):
        return v
    if isinstance(v, str) and v.strip():
        try:
            out = json.loads(v)
            return out if isinstance(out, list) else []
        except Exception:
            return []
    return []


def normalize_piece(raw, index: int = 0) -> dict | None:
    """Coerce one raw piece (from form data / stored JSON) to the canonical
    shape, or None when it is unusable (unknown kind)."""
    if not isinstance(raw, dict):
        return None
    kind = str(raw.get("kind") or "").strip().lower()
    if kind not in KINDS:
        return None
    roles = [r for r in ROLES if r in (raw.get("roles") or [])]
    re_read = bool(raw.get("re_read")) and kind in RE_READ_KINDS
    name = str(raw.get("name") or "").strip()
    text = str(raw.get("text") or "").strip()
    piece_id = str(raw.get("id") or "").strip() or f"p{index + 1}"
    return {
        "id": piece_id,
        "kind": kind,
        "roles": roles,
        "re_read": re_read,
        "name": name or None,
        "text": text,
        "auto_classified": bool(raw.get("auto_classified")),
    }


def parse_pieces_json(raw: str | None) -> list | None:
    """The stored pieces column: a list, or None when NULL/broken (the caller
    then falls back to the legacy-column derivation)."""
    if not raw or not isinstance(raw, str):
        return None
    try:
        out = json.loads(raw)
    except Exception:
        return None
    if not isinstance(out, list):
        return None
    return [p for p in (normalize_piece(x, i) for i, x in enumerate(out))
            if p is not None]


def derive_pieces(assignment: dict) -> list:
    """The deterministic legacy-column derivation (ignores any stored
    ``pieces_json``): rebuilds the piece list from the file columns so the
    server can recover the real stored names/kinds for a save that only
    carried the role/re-read annotation (the client cannot know the
    server-generated ``pg-…`` names)."""
    pieces: list = []
    photo_names = _as_list(assignment.get("document_photo_names"))
    pdf_pages = _as_list(assignment.get("document_pdf_page_names"))
    view_photos = (assignment.get("doc_view_mode") or "text") == "photos"
    for i, name in enumerate(photo_names):
        pieces.append(normalize_piece({
            "id": f"dph{i}", "kind": "photo", "roles": ["document"],
            "re_read": view_photos, "name": name}))
    if assignment.get("document_pdf_name") or pdf_pages:
        pieces.append(normalize_piece({
            "id": "dpdf", "kind": "pdf", "roles": ["document"],
            "re_read": view_photos,
            "name": assignment.get("document_pdf_name") or None,
            "text": ""}))
    if (assignment.get("document_audio_name")):
        pieces.append(normalize_piece({
            "id": "dau", "kind": "audio", "roles": ["document"],
            "name": assignment.get("document_audio_name")}))
    # NOTE: the typed ``document_text`` is NOT turned into a text piece here —
    # it stays the typed text of the document block (the pre-Phase-2
    # behaviour). In the NEW model the UI stores a typed document as a
    # kind=text piece inside pieces_json; the legacy derivation must not
    # duplicate it.
    for i, name in enumerate(_as_list(
            assignment.get("instruction_photo_names"))):
        pieces.append(normalize_piece({
            "id": f"iph{i}", "kind": "photo", "roles": ["instruction"],
            "name": name}))
    if assignment.get("instruction_pdf_name"):
        pieces.append(normalize_piece({
            "id": "ipdf", "kind": "pdf", "roles": ["instruction"],
            "name": assignment.get("instruction_pdf_name")}))
    en_pdf_pages = _as_list(assignment.get("eval_notes_pdf_page_names"))
    if assignment.get("eval_notes_pdf_name") or en_pdf_pages:
        pieces.append(normalize_piece({
            "id": "epdf", "kind": "pdf", "roles": ["eval_notes"],
            "name": assignment.get("eval_notes_pdf_name") or None}))
    for i, name in enumerate(_as_list(
            assignment.get("eval_notes_photo_names"))):
        pieces.append(normalize_piece({
            "id": f"eph{i}", "kind": "photo", "roles": ["eval_notes"],
            "name": name}))
    return [p for p in pieces if p]


def pieces_from_assignment(assignment: dict) -> list:
    """The subject's piece list — the source of truth the prompt / cache /
    media pipeline consume. Priority:

    1. the stored ``lots_json`` (Phase 2.5): flattened to per-file pieces —
       the lots ARE the editor's model, so they win when present;
    2. the stored ``pieces_json`` (Phase 2 lot B);
    3. DERIVED from the legacy columns (deterministic, lossless — it
       reproduces exactly the pre-Phase-2 prompt assembly).

    ``lots_to_pieces`` yields the same ids/kinds the derive/materialize
    paths use, so the doc_extract fingerprint + the form-2 per-piece cache
    stay stable across the lots <-> pieces transition."""
    from . import lots as _lots  # lazy: lots imports pieces (no module-level cycle)
    stored_lots = _lots.parse_lots_json(assignment.get("lots_json"))
    if stored_lots is not None:
        return _lots.lots_to_pieces(stored_lots)
    stored = parse_pieces_json(assignment.get("pieces_json"))
    if stored is not None:
        return stored
    return derive_pieces(assignment)


def materialize_pieces(assignment: dict, annotation: list) -> list:
    """Merge the client's role/re-read annotation onto the server-derived
    pieces.

    The client cannot know the server-generated ``pg-…`` filenames, so a
    save carries only the ANNOTATION — a list of ``{id, roles, re_read,
    auto_classified}`` keyed by the deterministic legacy-column ids
    (``dph0``/``iph0``/``dpdf``/…). This merges that annotation onto
    ``derive_pieces(assignment)`` (which carries the real stored names +
    kinds): each derived piece keeps its name/kind, and its
    roles/re_read/auto_classified come from the annotation when present.

    The BASE for a piece with no annotation entry is the piece's own
    LAST-STORED roles/re_read when ``pieces_json`` already carries it
    (an update that only re-annotates some of the pieces must not reset
    the others to the column defaults), falling back to the pure
    column-derived roles. Annotation entries whose id has no derived
    piece are dropped (that file was removed this save).

    An empty ``roles`` list is honoured (the piece becomes inert in the
    prompt — "not explicitly classified"); the extractor's suggested roles
    + the ``auto_classified`` badge surface it in the UI, they do not
    silently route the piece."""
    derived = derive_pieces(assignment)
    stored = {p["id"]: p for p in (parse_pieces_json(
        assignment.get("pieces_json")) or [])}
    ann: dict = {}
    for a in (annotation or []):
        if isinstance(a, dict):
            pid = str(a.get("id") or "").strip()
            if pid:
                ann[pid] = a
    out: list = []
    for p in derived:
        a = ann.get(p["id"])
        if a is not None:
            roles = [r for r in ROLES if r in (a.get("roles") or [])]
            p = {**p,
                 "roles": roles,
                 "re_read": bool(a.get("re_read"))
                 and p["kind"] in RE_READ_KINDS,
                 "auto_classified": bool(a.get("auto_classified"))}
        else:
            s = stored.get(p["id"])
            if s is not None:
                p = {**p, "roles": list(s.get("roles") or []),
                     "re_read": bool(s.get("re_read")),
                     "auto_classified": bool(s.get("auto_classified"))}
        out.append(p)
    return out


def materialize_pieces_json(assignment: dict, raw: str | None) -> str | None:
    """The ``pieces`` multipart field -> canonical ``pieces_json`` materialised
    against the assignment's current file columns. An empty value returns
    None (the column stays as-is / stays NULL). 422 is raised by the caller
    on broken JSON via ``parse_pieces_json``'s contract — here we just
    tolerate a broken/absent annotation (falls back to the pure derivation,
    which is never worse than the pre-save state)."""
    raw = (raw or "").strip()
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except Exception:
        data = None
    if not isinstance(data, list):
        data = None
    return json.dumps(materialize_pieces(assignment, data or []),
                      ensure_ascii=False)



def pieces_fingerprint(pieces: list) -> int:
    """Fingerprint of the extractable material: every photo/pdf piece, in
    order, with its roles. Changes whenever the material or its roles are
    edited -> the text cache is stale and the doc_extract job re-runs."""
    names = [f"{p['id']}:{p['name'] or p['text'][:40]}:{p['kind']}:"
             f"{','.join(p['roles'])}" for p in pieces
             if p["kind"] in ("photo", "pdf")]
    return int(hashlib.sha1("\n".join(names).encode()).hexdigest()[:15], 16)


def piece_images(piece: dict, assignment: dict) -> list:
    """The filenames an extraction/prompt pass must load for ONE piece.

    photo -> its stored name; pdf -> the PAGE names of the legacy page
    column that matches the piece's role (a subject can carry at most one
    pdf per role: document / instruction / eval_notes); text/audio -> []."""
    if piece["kind"] == "photo":
        return [piece["name"]] if piece.get("name") else []
    if piece["kind"] == "pdf":
        for r in piece["roles"]:
            col = {"document": "document_pdf_page_names",
                   "instruction": "instruction_pdf_page_names",
                   "eval_notes": "eval_notes_pdf_page_names"}.get(r)
            if col:
                return _as_list(assignment.get(col))
        return _as_list(assignment.get("document_pdf_page_names"))
    return []


def extractable_images(pieces: list, assignment: dict) -> list[dict]:
    """The pieces the doc_extract vision pass must read, in order: each
    photo/pdf piece with the filenames it covers (a pdf piece may cover
    several scanned pages). Typed text / audio pieces are not read."""
    out = []
    for p in pieces:
        if p["kind"] not in ("photo", "pdf"):
            continue
        names = piece_images(p, assignment)
        if p["kind"] == "photo" and not names:
            continue
        out.append({"id": p["id"], "kind": p["kind"],
                    "names": names, "roles": list(p["roles"])})
    return out


def piece_text(cache: dict | None, piece_id: str) -> str:
    """The cached extracted text of ONE piece.

    form 2 (per-piece): ``cache["pieces"][piece_id]["text"]``.
    form 1 (legacy, pre-Phase-2): the whole cache is ONE text — every piece
    shares it (the document pieces all saw the same single-pass
    transcription); the legacy ``instruction`` fold (Phase 1) is applied on
    top. Empty string when the cache does not cover the piece."""
    if not isinstance(cache, dict):
        return ""
    form = cache.get("form")
    if form == 2:
        entry = cache.get("pieces") or {}
        t = entry.get(piece_id) if isinstance(entry, dict) else None
        if isinstance(t, dict):
            return str(t.get("text") or "").strip()
        return ""
    # form 1 / legacy (and the "no form" shape written by Phase 1): fold the
    # cached instruction back into the text exactly like Phase 1.
    text = str(cache.get("text") or "").strip()
    instr = str(cache.get("instruction") or "").strip()
    if instr and instr not in text:
        text = (text + "\n\n" + instr).strip() if text else instr
    return text


def piece_segments(cache: dict | None, piece_id: str) -> list[dict]:
    """The validated ROLE SEGMENTS of one piece (feat-doc-segments).

    A multi-role piece (a comprehension sheet carrying BOTH the source text
    and the printed task statement) is split by the extractor into
    contiguous verbatim blocks, one per role, stored on
    ``cache["pieces"][piece_id]["segments"]`` (form 2 only). Each entry is
    ``{"role": "document"|"instruction"|"eval_notes", "text": "…"}``.
    Empty list when the cache has no segments for the piece (single-role
    piece, legacy cache, or the extractor replied [] / the partition failed
    validation in the job) — the caller then routes the piece's FULL text
    into every declared role (the pre-segments behaviour)."""
    if not isinstance(cache, dict) or cache.get("form") != 2:
        return []
    entry = cache.get("pieces") or {}
    e = entry.get(piece_id) if isinstance(entry, dict) else None
    segs = e.get("segments") if isinstance(e, dict) else None
    if not isinstance(segs, list):
        return []
    out = []
    for s in segs:
        if not isinstance(s, dict):
            continue
        role = str(s.get("role") or "").strip()
        txt = str(s.get("text") or "").strip()
        if role in ROLES and txt:
            out.append({"role": role, "text": txt})
    return out


def _typed_base(assignment: dict, role: str) -> str:
    """The typed base text of a block, straight from the legacy column.

    The teacher's typed instruction / eval-notes stay in their columns in
    BOTH the legacy and the new model (they are the "consigne principale" /
    "repères principaux"). The typed DOCUMENT text is the exception: in the
    new model the editor stores it as a kind=text piece (so the UI clears the
    ``document_text`` column once pieces are materialised); for legacy
    subjects it stays in the column. The block assembly just reads whatever
    is in the column and adds the piece contributions on top — deduping is
    the pieces' job (a text piece's fragment only lands when it is non-empty).
    """
    col = {"instruction": "instruction", "document": "document_text",
           "eval_notes": "eval_notes"}[role]
    return str(assignment.get(col) or "").strip()


def role_blocks(pieces: list, cache: dict | None, assignment: dict,
                page_names_of: "Callable[[str], list] | None" = None) -> dict:
    """Assemble the three prompt blocks from the ROLES.

    Returns ``{"instruction": b, "document": b, "eval_notes": b}`` where each
    ``b`` is ``{"photo_names": [..], "pdf_page_names": [..],
    "text_fragments": [..], "warnings": [..]}``. The caller converts the
    ``*_names`` lists to data-URLs and slots them into the legacy context
    fields that ``assess.build_messages`` already consumes.

    form 2 (per-piece cache): each piece's CACHED TEXT feeds the block of
    every role it declares — EXCEPT when the piece carries validated ROLE
    SEGMENTS (feat-doc-segments): a multi-role piece (a sheet holding both
    the source text and the printed task statement) then feeds each declared
    role ONLY that role's verbatim segment, so the document and instruction
    blocks no longer carry the same full text twice. A declared role with no
    matching segment falls back to the piece's full text (+ a warning), and
    a piece with no segments at all routes its full text into every declared
    role (single-role pieces, legacy caches). The block's images come from the piece when the
    teacher set ``re_read`` ("re-read the original" — landscape/art photos
    where a transcription is not enough), or when the cache does not cover
    the piece (fallback to the raw image + a warning). re_read NEVER drops
    the text: the text block is fed to the class insight too, which has no
    image channel at all (PR #15), and it mirrors the pre-Phase-2 "photos"
    mode, which sent the raw images alongside the cached text.

    form 1 (legacy single-transcription cache): the whole extracted material
    is ONE shared text — it is folded into the DOCUMENT block exactly once
    (the Phase-1 fold: the cached ``instruction`` field, printed questions
    filed there by the extractor, lands in the document text). Instruction /
    eval pieces of a legacy subject keep their RAW images (there is no
    per-piece text to replace them with); a document piece is covered by the
    shared transcription instead.

    kind=text pieces contribute their typed text; kind=audio contributes
    nothing here (its transcription already lives in the document text).

    ``page_names_of(piece_id)`` resolves a pdf piece to its stored page
    filenames; pass None for the pure-text paths (no pdf pieces expected).
    """
    blocks = {r: {"photo_names": [], "pdf_page_names": [],
                  "text_fragments": [], "warnings": []} for r in ROLES}
    cache_form2 = isinstance(cache, dict) and cache.get("form") == 2

    def _add_images(b: dict, p: dict, img_names: list) -> None:
        if p["kind"] == "pdf":
            if img_names and img_names not in b["pdf_page_names"]:
                b["pdf_page_names"].extend(img_names)
        elif img_names and img_names not in b["photo_names"]:
            b["photo_names"].extend(img_names)

    for p in pieces:
        if p["kind"] == "text":
            for r in p["roles"]:
                if p["text"]:
                    blocks[r]["text_fragments"].append(p["text"])
            continue
        if p["kind"] == "audio":
            continue
        # photo / pdf
        if p["kind"] == "photo":
            img_names = [p["name"]] if p.get("name") else []
        else:
            img_names = list((page_names_of(p["id"]) or [])
                             if page_names_of else [])
        for r in p["roles"]:
            b = blocks[r]
            if cache_form2:
                txt = piece_text(cache, p["id"])
                if txt:
                    # feat-doc-segments: a MULTI-role piece whose extraction
                    # carried a complete validated partition (every declared
                    # role has its verbatim segment) feeds each block ONLY
                    # that role's segment — the full text is no longer
                    # duplicated across blocks. Any other shape (single-role
                    # piece, legacy cache, missing segment, unsplit text)
                    # routes the full text into every declared role, as
                    # before: nothing is ever dropped, only duplicated.
                    segs = (piece_segments(cache, p["id"])
                            if len(p["roles"]) > 1 else [])
                    seg_by_role: dict = {}
                    for s in segs:
                        seg_by_role.setdefault(s["role"], s["text"])
                    if segs and all(x in seg_by_role for x in p["roles"]):
                        b["text_fragments"].append(seg_by_role[r])
                    else:
                        b["text_fragments"].append(txt)
                        if segs:
                            b["warnings"].append(
                                f"Piece {p['id']} declares the '{r}' role "
                                f"but the extraction has no matching "
                                f"segment — its full text is used.")
                elif img_names:
                    _add_images(b, p, img_names)
                    b["warnings"].append(
                        f"No extracted text for piece {p['id']} — the raw "
                        f"image is sent instead.")
                if p["re_read"] and img_names:
                    _add_images(b, p, img_names)
            else:
                # form-1 legacy / no cache: there is no per-piece text. A
                # document piece is covered by the shared transcription
                # (folded into the document block below); every other piece
                # keeps its raw image — including a document piece when
                # there is no cache at all (pre-Phase-2 behaviour). re_read
                # (the "photos" mode) puts the raw image back even on a
                # cached document piece — images AND text, as before.
                if p["re_read"]:
                    _add_images(b, p, img_names)
                elif not (r == "document" and isinstance(cache, dict)):
                    _add_images(b, p, img_names)
    if not cache_form2 and isinstance(cache, dict):
        # The Phase-1 fold: the shared form-1 transcription (with the cached
        # ``instruction`` field folded in) always lands in the DOCUMENT block.
        shared = piece_text(cache, "shared")
        if shared and shared not in blocks["document"]["text_fragments"]:
            blocks["document"]["text_fragments"].append(shared)
    return blocks
