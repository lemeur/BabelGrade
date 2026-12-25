"""Assignment "lots" (Phase 2.5, 2026-12-23, feat-assignment-lots).

A subject is composed of an ORDERED list of **lots**. A lot is a batch of
files (photos / a pdf / an audio) and/or a typed text, TAGGED by the teacher
with the roles it plays in the evaluation prompt:

- ``roles``: any subset of ``{document, instruction, eval_notes}`` — the
  teacher ticks the checkboxes that describe what this batch contains;
- ``re_read``: "re-read the original at every evaluation" (applies to the
  lot's photos/pdfs);
- ``auto_classified``: the roles were suggested by the extractor (the
  teacher ticked nothing) — the UI shows a "classified by the AI" badge;
- ``text``: the typed text of the lot (a lot may be files OR text OR both);
- ``files``: the lot's files, IN ORDER (photos are ordered within the lot).

Storage: ``assignments.lots_json`` (migration v8) — the editor's source of
truth. Until the teacher first SAVES via the lots UI the column is NULL and
the lots are DERIVED from the stored pieces / legacy columns at read time
(no destructive rewrite).

Why "lots" and not just "pieces": the Phase-2 piece model (one piece = one
file, roles per piece) is the right PROMPT-ROUTING unit, but the TEACHER'S
mental model is "I drop a batch of sheets, and I tag the batch." A lot is
that batch. The pipeline below it (evaluation prompt, doc_extract cache,
orphan-file cleanup, export) still consumes the classic FLAT piece list —
``lots_to_pieces`` flattens the lots into per-file pieces (one piece per
file, inheriting the lot's roles/re_read) so NOTHING downstream changes.

The physical per-role columns (``document_photo_names``, ``instruction_*``,
``document_text``, …) are STILL the file storage: the editor ships the new
files under the same fixed multipart parts, grouped by the lot's PRIMARY
role, and the ``lots`` field carries only the ANNOTATION (grouping + roles +
re_read + text + auto_classified) keyed by the same deterministic ids the
piece model uses (``dph0`` / ``iph0`` / ``dpdf`` / …). The backend resolves
those refs against the effective file columns (which carry the real
server-generated names) to materialise ``lots_json`` + the flat
``pieces_json``.

Primary role: the first of ``[document, instruction, eval_notes]`` present in
a lot's ``roles`` (default ``document``) — that is where the lot's files are
physically filed by the editor. Multi-role lots route to every declared block
in the prompt (the piece's ``roles`` is the lot's ``roles``).
"""
from __future__ import annotations

import json

from . import pieces as _pieces

ROLES = _pieces.ROLES
RE_READ_KINDS = _pieces.RE_READ_KINDS
PRIMARY_ORDER = ("document", "instruction", "eval_notes")
# The editor's DOCUMENT FORMATS (2026-12-25, feat-assignment-docs): one
# format per document. "text" means no file (typed text only); the other
# three are the file kinds — photos are the only multi-file format
# (an ordered batch of page photos), a pdf / an audio = one file.
FORMATS = ("photo", "pdf", "audio", "text")


def lot_format(lot: dict) -> str:
    """A document's format: its stored ``format`` when set, otherwise
    DERIVED from its content (first file's kind; typed text alone =
    ``text``; empty = ``text``). Derived formats are what pre-documents
    data (and read-time lot derivation) gets — the first save via the
    documents UI persists the chosen format."""
    f = str(lot.get("format") or "").strip().lower()
    if f in FORMATS:
        return f
    files = lot.get("files") or []
    for fl in files:
        kind = str(fl.get("kind") or "").strip().lower()
        if kind in FORMATS:
            return kind
    return "text"


def _as_list(v) -> list:
    return _pieces._as_list(v)


def primary_role(roles) -> str:
    """The lot's primary role: the first of the canonical order present in
    ``roles``; ``document`` when the lot is untagged (untagged material is
    source-document material by default)."""
    for r in PRIMARY_ORDER:
        if r in (roles or []):
            return r
    return "document"


def normalize_lot(raw, index: int = 0) -> dict | None:
    """Coerce one raw lot (from stored JSON) to the canonical shape, or None
    when it is unusable (not a dict)."""
    if not isinstance(raw, dict):
        return None
    roles = [r for r in ROLES if r in (raw.get("roles") or [])]
    re_read = bool(raw.get("re_read"))
    lot_id = str(raw.get("id") or "").strip() or f"l{index + 1}"
    files: list = []
    for f in (raw.get("files") or []):
        if not isinstance(f, dict):
            continue
        kind = str(f.get("kind") or "").strip().lower()
        if kind not in _pieces.KINDS:
            continue
        ref = str(f.get("ref") or f.get("id") or "").strip()
        files.append({
            "ref": ref,
            "kind": kind,
            "name": str(f.get("name") or "").strip() or None,
        })
    stored_format = str(raw.get("format") or "").strip().lower()
    return {
        "id": lot_id,
        "roles": roles,
        "re_read": re_read,
        "auto_classified": bool(raw.get("auto_classified")),
        "text": str(raw.get("text") or "").strip(),
        "files": files,
        "format": stored_format if stored_format in FORMATS else "",
    }


def parse_lots_json(raw: str | None) -> list | None:
    """The stored lots column: a list, or None when NULL/broken (the caller
    then falls back to the pieces / legacy derivation)."""
    if not raw or not isinstance(raw, str):
        return None
    try:
        out = json.loads(raw)
    except Exception:
        return None
    if not isinstance(out, list):
        return None
    return [lot for lot in (normalize_lot(x, i) for i, x in enumerate(out))
            if lot is not None]


def lots_to_pieces(lots: list) -> list:
    """Flatten the lots into the classic per-file piece list the prompt /
    cache / media pipeline consumes. Each file of each lot (in lot order,
    then in-file order) becomes ONE piece inheriting the lot's roles +
    re_read; the piece id IS the lot file's ``ref`` (the deterministic
    legacy-column id), so the doc_extract material fingerprint + the form-2
    per-piece cache stay stable across saves. A lot's typed text is NOT a
    piece here — it stays in the physical text column (the block's typed
    base), matching the Phase-2 lot-B behaviour (typed text is not a piece).
    """
    out: list = []
    for lot in lots or []:
        roles = [r for r in ROLES if r in (lot.get("roles") or [])]
        re_read = bool(lot.get("re_read"))
        auto = bool(lot.get("auto_classified"))
        for f in lot.get("files") or []:
            kind = f.get("kind")
            piece = _pieces.normalize_piece({
                "id": f.get("ref"),
                "kind": kind,
                "roles": roles,
                "re_read": re_read,
                "name": f.get("name"),
                "text": "",
                "auto_classified": auto,
            })
            if piece:
                out.append(piece)
    return out


def pieces_to_lots(pieces: list) -> list:
    """Group a flat piece list into lots by PRIMARY ROLE (the read-time
    fallback for subjects stored without ``lots_json``: the legacy columns or
    a Phase-2 ``pieces_json``). Each role becomes one lot; a piece's
    multi-role is kept on the lot. Photo order within the lot is the piece
    order (the stored column order)."""
    groups: dict = {}
    order: list = []
    for p in pieces or []:
        pr = primary_role(p.get("roles"))
        if pr not in groups:
            groups[pr] = []
            order.append(pr)
        groups[pr].append(p)
    lots: list = []
    for i, pr in enumerate(order):
        ps = groups[pr]
        roles = [r for r in ROLES if any(r in (p.get("roles") or []) for p in ps)]
        kinds = [p.get("kind") for p in ps]
        lots.append({
            "id": f"l{i + 1}",
            "roles": roles or [pr],
            "re_read": any(p.get("re_read") for p in ps),
            "auto_classified": any(p.get("auto_classified") for p in ps),
            "text": "",
            "files": [{"ref": p["id"], "kind": p["kind"],
                       "name": p.get("name")} for p in ps],
            "format": (kinds[0] if kinds and kinds[0] in ("photo", "pdf",
                          "audio") else ""),
        })
    return lots


def lots_from_assignment(assignment: dict) -> list:
    """The subject's lot list: the stored ``lots_json`` when present,
    otherwise DERIVED from the stored pieces / legacy columns (deterministic,
    lossless — it reproduces the pre-lots prompt assembly)."""
    stored = parse_lots_json(assignment.get("lots_json"))
    if stored is not None:
        return stored
    pieces = _pieces.parse_pieces_json(assignment.get("pieces_json"))
    if pieces is None:
        pieces = _pieces.derive_pieces(assignment)
    return pieces_to_lots(pieces)


def materialize_lots(assignment: dict, annotation: list) -> list:
    """Merge the client's lot annotation onto the server's effective pieces.

    The annotation is a list of ``{id, roles, re_read, auto_classified,
    text, format, files:[{ref}]}`` where each file ``ref`` is the
    deterministic legacy-column id (``dph0`` / ``iph0`` / ``dpdf`` / …) — the
    same ids ``derive_pieces`` / the piece annotation use. The client cannot
    know the server-generated ``pg-…`` names, so a save carries only this
    annotation; here it is resolved against ``derive_pieces(assignment)``
    (the EFFECTIVE file columns, which carry the real names + kinds): each
    ref is mapped to its derived piece's kind/name. Refs with no derived
    piece are dropped (that file was removed this save). A lot's ``text`` is
    kept verbatim.

    Returns the canonical lot list (names resolved). An empty ``roles`` list
    is honoured (the lot is inert in the prompt — "not explicitly
    classified"); the extractor's suggested roles surface it in the UI.
    """
    derived = _pieces.derive_pieces(assignment)
    by_id = {p["id"]: p for p in derived}
    lots: list = []
    for a in (annotation or []):
        if not isinstance(a, dict):
            continue
        roles = [r for r in ROLES if r in (a.get("roles") or [])]
        re_read = bool(a.get("re_read"))
        auto = bool(a.get("auto_classified"))
        text = str(a.get("text") or "").strip()
        lot_id = str(a.get("id") or "").strip()
        stored_format = str(a.get("format") or "").strip().lower()
        files: list = []
        for f in (a.get("files") or []):
            if not isinstance(f, dict):
                continue
            ref = str(f.get("ref") or "").strip()
            p = by_id.get(ref)
            if p is None:
                continue  # removed / unknown this save
            files.append({"ref": ref, "kind": p["kind"],
                          "name": p.get("name")})
        if not lot_id:
            lot_id = f"l{len(lots) + 1}"
        lots.append({
            "id": lot_id,
            "roles": roles,
            "re_read": re_read,
            "auto_classified": auto,
            "text": text,
            "files": files,
            "format": stored_format if stored_format in FORMATS else "",
        })
    return lots


def materialize_lots_json(assignment: dict, raw: str | None) -> str | None:
    """The ``lots`` multipart field -> canonical ``lots_json`` materialised
    against the assignment's effective file columns. An empty value returns
    None (the column stays as-is / stays NULL; the pieces annotation path
    is used instead). A broken/absent annotation falls back to None (the
    caller keeps the previous lots)."""
    raw = (raw or "").strip()
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except Exception:
        return None
    if not isinstance(data, list) or not data:
        return None
    return json.dumps(materialize_lots(assignment, data), ensure_ascii=False)


def lots_to_text_columns(lots: list) -> dict:
    """The lot typed texts, grouped by PRIMARY ROLE into the physical text
    columns: ``{"instruction": str, "document_text": str, "eval_notes": str}``.

    A lot's ``text`` feeds its primary role's column (the block the lot is
    tagged as). Several lots sharing a primary role are joined with a blank
    line (their order is the lot order). Empty when no lot carries text. The
    flat pieces never carry this text (a lot's text is NOT a piece — it stays
    the block's typed base, matching the Phase-2 lot-B behaviour)."""
    out = {"instruction": "", "document_text": "", "eval_notes": ""}
    for lot in lots or []:
        text = str(lot.get("text") or "").strip()
        if not text:
            continue
        pr = primary_role(lot.get("roles"))
        col = {"instruction": "instruction", "document": "document_text",
               "eval_notes": "eval_notes"}[pr]
        out[col] = (out[col] + "\n\n" + text).strip() if out[col] else text
    return out


def lots_fingerprint(lots: list) -> int:
    """Fingerprint of the extractable material across the lots (every
    photo/pdf file, in lot order, with the lot's roles) — changes whenever
    the material or its roles are edited -> the doc_extract cache is stale."""
    pieces = lots_to_pieces(lots)
    names = [f"{p['id']}:{p['name'] or ''}:{p['kind']}:{','.join(p['roles'])}"
             for p in pieces if p["kind"] in ("photo", "pdf")]
    import hashlib
    return int(hashlib.sha1("\n".join(names).encode()).hexdigest()[:15], 16)
