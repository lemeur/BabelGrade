"""Declarative schema spec — source of truth for verify() (lot 1).

v1 = baseline 2026-12-05 (post all legacy one-shots). Generated from the
live DB state (scripts/_dump_spec.py) and reviewed; verify() checks a
connection against this spec. When a future migration M00n changes the
schema, it MUST update this spec in the same commit.
"""

# Column spec per table: {name: (type, notnull, default)}; pk noted separately.
TABLES: dict = {}
TABLES["analyses"] = {
    "id": ("INTEGER", False, None),
    "submission_id": ("INTEGER", True, None),
    "rubric_id": ("TEXT", False, None),
    "overall_level": ("TEXT", False, None),
    "raw_markdown": ("TEXT", False, "''"),
    "matrix_json": ("TEXT", False, None),
    "feedback": ("TEXT", False, None),
    "fluency_json": ("TEXT", False, None),
    "transcript_json": ("TEXT", False, None),
    "status": ("TEXT", True, "'done'"),
    "error": ("TEXT", False, None),
    "created_at": ("TEXT", True, None),
    "note20_json": ("TEXT", False, None),
    "validated_at": ("TEXT", False, None),
    "ai_matrix_json": ("TEXT", False, None),
    "ai_mode": ("TEXT", False, None),
    "ai_at": ("TEXT", False, None),
    "transcript_correction_json": ("TEXT", False, None),
    "transcript_mode": ("TEXT", False, None),
    "report_lang": ("TEXT", False, None),
    "feedback_report_json": ("TEXT", False, None),
    "owner_id": ("INTEGER", False, None),
}
TABLES["annotations"] = {
    "id": ("INTEGER", False, None),
    "submission_id": ("INTEGER", True, None),
    "analysis_id": ("INTEGER", False, None),
    "kind": ("TEXT", True, None),
    "page_idx": ("INTEGER", False, None),
    "span_json": ("TEXT", True, None),
    "quote": ("TEXT", False, None),
    "sticker": ("TEXT", False, None),
    "level": ("TEXT", False, None),
    "note": ("TEXT", False, None),
    "created_at": ("TEXT", True, None),
    "updated_at": ("TEXT", False, None),
    "owner_id": ("INTEGER", False, None),
}
TABLES["assignments"] = {
    "id": ("INTEGER", False, None),
    "name": ("TEXT", True, None),
    "description": ("TEXT", False, None),
    "target_level": ("TEXT", False, None),
    "instruction": ("TEXT", False, None),
    "instruction_pdf_name": ("TEXT", False, None),
    "instruction_photo_names": ("TEXT", False, None),
    "document_text": ("TEXT", False, None),
    "document_pdf_name": ("TEXT", False, None),
    "document_pdf_page_names": ("TEXT", False, None),
    "document_photo_names": ("TEXT", False, None),
    "document_audio_name": ("TEXT", False, None),
    "eval_notes": ("TEXT", False, None),
    "eval_notes_pdf_name": ("TEXT", False, None),
    "eval_notes_pdf_page_names": ("TEXT", False, None),
    "created_at": ("TEXT", True, None),
    "skill": ("TEXT", False, None),
    "kind": ("TEXT", False, None),
    "note_track": ("TEXT", False, None),
    "note_classe": ("TEXT", False, None),
    "doc_extract_json": ("TEXT", False, None),
    "doc_view_mode": ("TEXT", False, None),
    "pieces_json": ("TEXT", False, None),
    "lots_json": ("TEXT", False, None),
    "eval_notes_photo_names": ("TEXT", False, None),
    "owner_id": ("INTEGER", False, None),
}
TABLES["jobs"] = {
    "id": ("INTEGER", False, None),
    "kind": ("TEXT", True, None),
    "status": ("TEXT", True, "'queued'"),
    "payload_json": ("TEXT", True, None),
    "submission_id": ("INTEGER", False, None),
    "analysis_id": ("INTEGER", False, None),
    "cancel_flag": ("INTEGER", True, '0'),
    "phase": ("TEXT", False, None),
    "created_at": ("TEXT", True, None),
    "started_at": ("TEXT", False, None),
    "finished_at": ("TEXT", False, None),
    "elapsed_s": ("REAL", False, None),
    "error": ("TEXT", False, None),
    "result_json": ("TEXT", False, None),
    "owner_id": ("INTEGER", False, None),
    "retry_count": ("INTEGER", True, "0"),
}
TABLES["passage_links"] = {
    "id": ("INTEGER", False, None),
    "analysis_id": ("INTEGER", True, None),
    "annotation_id": ("INTEGER", True, None),
    "criterion": ("TEXT", True, None),
    "created_at": ("TEXT", True, None),
}
TABLES["rubrics"] = {
    "id": ("TEXT", False, None),
    "name": ("TEXT", True, None),
    "mode": ("TEXT", True, None),
    "criteria_json": ("TEXT", True, None),
    "meta_json": ("TEXT", False, None),
    "is_preset": ("INTEGER", True, '0'),
    "created_at": ("TEXT", True, None),
    "owner_id": ("INTEGER", False, None),
}
TABLES["sessions"] = {
    "token": ("TEXT", False, None),
    "user_id": ("INTEGER", True, None),
    "created_at": ("TEXT", True, None),
}
TABLES["settings"] = {
    "key": ("TEXT", False, None),
    "value": ("TEXT", True, None),
}
TABLES["students"] = {
    "id": ("INTEGER", False, None),
    "name": ("TEXT", True, None),
    "created_at": ("TEXT", True, None),
    "classroom": ("TEXT", False, None),
    "owner_id": ("INTEGER", False, None),
}
TABLES["submissions"] = {
    "id": ("INTEGER", False, None),
    "student_id": ("INTEGER", False, None),
    "kind": ("TEXT", True, None),
    "title": ("TEXT", False, None),
    "source_type": ("TEXT", True, None),
    "payload_path": ("TEXT", False, None),
    "language": ("TEXT", False, None),
    "duration_s": ("REAL", False, None),
    "target_level": ("TEXT", False, None),
    "created_at": ("TEXT", True, None),
    "payload_meta_json": ("TEXT", False, None),
    "context_json": ("TEXT", False, None),
    "eval_notes_json": ("TEXT", False, None),
    "assignment_id": ("INTEGER", False, None),
    "accommodations": ("TEXT", False, None),
    "ocr_json": ("TEXT", False, None),
    "owner_id": ("INTEGER", False, None),
    # batch-eval lot A (migration v2, 2026-12-05): the class a submission is
    # FILED under (kept when the student is later linked) + the matching audit
    "classroom": ("TEXT", True, None),
    "student_match_json": ("TEXT", True, None),
    # feat-eval-language (migration v9, 2026-12-29): the language of the
    # report's prose for the submission's latest analysis (mirrors
    # analyses.report_lang so the history list carries it without the blob).
    "report_lang": ("TEXT", False, None),
}
TABLES["users"] = {
    "id": ("INTEGER", False, None),
    "username": ("TEXT", True, None),
    "username_lower": ("TEXT", True, None),
    "password_hash": ("TEXT", True, None),
    "created_at": ("TEXT", True, None),
    "role": ("TEXT", True, "'user'"),
}
# v4 (2026-12-12): per-owner import registry for the data export/import
# feature — one row per (account, backup) so a re-import is a no-op.
TABLES["data_imports"] = {
    "owner_id": ("INTEGER", True, None),
    "export_id": ("TEXT", True, None),
    "imported_at": ("TEXT", True, None),
    "counts_json": ("TEXT", True, None),
}

# Primary keys (SQLite INTEGER PK / TEXT PK)
PRIMARY_KEYS: dict = {}
PRIMARY_KEYS["analyses"] = ['id']
PRIMARY_KEYS["annotations"] = ['id']
PRIMARY_KEYS["assignments"] = ['id']
PRIMARY_KEYS["jobs"] = ['id']
PRIMARY_KEYS["passage_links"] = ['id']
PRIMARY_KEYS["rubrics"] = ['id']
PRIMARY_KEYS["sessions"] = ['token']
PRIMARY_KEYS["settings"] = ['key']
PRIMARY_KEYS["students"] = ['id']
PRIMARY_KEYS["submissions"] = ['id']
PRIMARY_KEYS["users"] = ['id']
# v4 composite PK (data_imports): one row per (account, backup) so a
# re-import of the same export is a no-op — verify() checks the PK set, so it
# must be declared here exactly as the DDL's PRIMARY KEY (owner_id, export_id).
PRIMARY_KEYS["data_imports"] = ['owner_id', 'export_id']

# Foreign keys: {table: [(col, ref_table, ref_col, on_delete), ...]}
FOREIGN_KEYS: dict = {}
FOREIGN_KEYS["annotations"] = [('submission_id', 'submissions', 'id', 'CASCADE')]
FOREIGN_KEYS["passage_links"] = [('annotation_id', 'annotations', 'id', 'CASCADE'), ('analysis_id', 'analyses', 'id', 'CASCADE')]
FOREIGN_KEYS["sessions"] = [('user_id', 'users', 'id', 'CASCADE')]
FOREIGN_KEYS["submissions"] = [('assignment_id', 'assignments', 'id', 'SET NULL'), ('student_id', 'students', 'id', 'SET NULL')]

# Named indexes (none at v1; autoindex PK/UNIQUE are excluded by verify)
INDEXES: dict = {}

# Triggers: name -> normalized DDL (whitespace-collapsed). Blocking on mismatch.
TRIGGERS: dict = {}
TRIGGERS["trg_analyses_raw_default"] = (
    "CREATE TRIGGER trg_analyses_raw_default AFTER INSERT ON analyses "
    "WHEN NEW.raw_markdown IS NULL "
    "BEGIN UPDATE analyses SET raw_markdown = '' WHERE id = NEW.id; END"
)
