"""Generate the versioned-migration test fixtures (plan-migrations lot 1).

Two SYNTHETIC databases (no real student data — rule of content), both
deterministic (fixed ids/timestamps) and committed under tests/fixtures/:

  db-v010-era.db — pre-rename "tasks"-era schema + era-appropriate
    intermediate-era column orders + synthetic rows, NO `migrations`
    registry. Exercises the FULL one-shot chain in init_db():
    tasks->assignments rename, submissions task_id->assignment_id,
    analyses raw_markdown NOT NULL relax (table rebuild), all the
    ALTER ADD COLUMN backfills, owner_id backfill, kind-from-name
    backfill — then the v1 registry stamp.
    (Column orders are the intermediate-era ones the one-shot
    positional INSERTs were written against, so data maps 1:1.)

  db-v020-era.db — the current schema exactly as released since v0.2.0
    (no schema difference vs today, verified by diffing the DDLs) +
    synthetic rows, still NO `migrations` registry. Exercises the
    clean-stamp path — the real-world case: every existing install
    (including the live production DB) looks exactly like this.

Regenerate: python3 scripts/make_fixture_db.py  (from the repo root)
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "tests" / "fixtures"

TS = "2026-09-01T09:00:00+00:00"


def _connect(path: Path):
    import sqlite3
    if path.exists():
        path.unlink()
    for suffix in ("-wal", "-shm"):
        p = path.with_name(path.name + suffix)
        if p.exists():
            p.unlink()
    c = sqlite3.connect(str(path))
    c.execute("PRAGMA foreign_keys=ON")
    return c


def make_v010_era(path: Path) -> None:
    """Pre-rename, pre-owner, pre-registry schema (intermediate era)."""
    c = _connect(path)
    c.executescript("""
        CREATE TABLE users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE,
            username_lower TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE sessions (
            token TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            created_at TEXT NOT NULL
        );
        CREATE TABLE rubrics (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            mode TEXT NOT NULL CHECK (mode IN ('written','oral')),
            criteria_json TEXT NOT NULL,
            is_preset INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );
        CREATE TABLE students (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        -- pre-rename: still "tasks"; full modern column set so the
        -- clean RENAME path carries everything over.
        CREATE TABLE tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            description TEXT,
            target_level TEXT,
            instruction TEXT,
            instruction_pdf_name TEXT,
            instruction_photo_names TEXT,
            document_text TEXT,
            document_pdf_name TEXT,
            document_pdf_page_names TEXT,
            document_photo_names TEXT,
            document_audio_name TEXT,
            eval_notes TEXT,
            eval_notes_pdf_name TEXT,
            eval_notes_pdf_page_names TEXT,
            created_at TEXT NOT NULL
        );
        -- intermediate-era order: the task link is the LAST column
        -- (added by an earlier ALTER), which is exactly the order the
        -- FK-rebuild one-shot's positional INSERT assumes.
        CREATE TABLE submissions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER REFERENCES students(id) ON DELETE SET NULL,
            kind TEXT NOT NULL CHECK (kind IN ('written','oral')),
            title TEXT,
            source_type TEXT NOT NULL,
            payload_path TEXT,
            language TEXT,
            duration_s REAL,
            target_level TEXT,
            created_at TEXT NOT NULL,
            payload_meta_json TEXT,
            context_json TEXT,
            eval_notes_json TEXT,
            task_id INTEGER REFERENCES tasks(id) ON DELETE SET NULL
        );
        -- pre-relax: raw_markdown NOT NULL; fluency/transcript already
        -- present (the relax rebuild's positional INSERT assumes this
        -- order); note20_json & co not yet (added later by ALTERs).
        CREATE TABLE analyses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            submission_id INTEGER NOT NULL,
            rubric_id TEXT,
            overall_level TEXT,
            raw_markdown TEXT NOT NULL,
            matrix_json TEXT,
            feedback TEXT,
            fluency_json TEXT,
            transcript_json TEXT,
            status TEXT NOT NULL DEFAULT 'done',
            error TEXT,
            created_at TEXT NOT NULL
        );
        CREATE TRIGGER trg_analyses_raw_default
        AFTER INSERT ON analyses
        WHEN NEW.raw_markdown IS NULL
        BEGIN UPDATE analyses SET raw_markdown = '' WHERE id = NEW.id; END;
        -- jobs as created in 2026-10-06 (phase in DDL; result_json came
        -- later by ALTER, owner_id later by the multi-user backfill).
        CREATE TABLE jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            kind TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'queued',
            payload_json TEXT NOT NULL,
            submission_id INTEGER,
            analysis_id INTEGER,
            cancel_flag INTEGER NOT NULL DEFAULT 0,
            phase TEXT,
            created_at TEXT NOT NULL,
            started_at TEXT,
            finished_at TEXT,
            elapsed_s REAL,
            error TEXT
        );
        CREATE TABLE settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        CREATE TABLE annotations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            submission_id INTEGER NOT NULL REFERENCES submissions(id) ON DELETE CASCADE,
            analysis_id INTEGER,
            kind TEXT NOT NULL CHECK (kind IN ('written','oral')),
            page_idx INTEGER,
            span_json TEXT NOT NULL,
            quote TEXT,
            sticker TEXT,
            level TEXT,
            note TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT
        );
        CREATE TABLE passage_links (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            analysis_id INTEGER NOT NULL REFERENCES analyses(id) ON DELETE CASCADE,
            annotation_id INTEGER NOT NULL REFERENCES annotations(id) ON DELETE CASCADE,
            criterion TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
    """)
    c.executemany(
        "INSERT INTO users (id, username, username_lower, password_hash, created_at) "
        "VALUES (?,?,?,?,?)",
        [(1, "tibo", "tibo", "pbkdf2$fixture$0000", TS)])
    c.execute("INSERT INTO sessions (token, user_id, created_at) VALUES ('tok-1', 1, ?)", (TS,))
    c.execute("INSERT INTO rubrics (id, name, mode, criteria_json, is_preset, created_at) "
              "VALUES ('att-exp-ecrite', 'Attestation LVB - Expression écrite', "
              "'written', '[{\"key\": \"content\"}]', 1, ?)", (TS,))
    c.execute("INSERT INTO students (id, name, created_at) VALUES (1, 'Élève Alpha', ?)", (TS,))
    c.execute("INSERT INTO students (id, name, created_at) VALUES (2, 'Élève Beta', ?)", (TS,))
    # name convention "... (written)" → the kind backfill must derive 'written'
    c.execute("INSERT INTO tasks (id, name, description, target_level, created_at) "
              "VALUES (1, 'Expression écrite (written)', 'Rédige 150 mots.', 'B1', ?)",
              (TS,))
    c.execute("INSERT INTO submissions (id, student_id, kind, title, source_type, "
              "payload_path, language, target_level, created_at, task_id) "
              "VALUES (1, 1, 'written', 'Copie A', 'text', 'fixture-copy-a.txt', "
              "'fr', 'B1', ?, 1)", (TS,))
    c.execute("INSERT INTO submissions (id, student_id, kind, title, source_type, "
              "payload_path, language, created_at) "
              "VALUES (2, 2, 'oral', 'Oral B', 'audio', 'fixture-oral-b.ogg', 'fr', ?)",
              (TS,))
    c.execute("INSERT INTO analyses (id, submission_id, rubric_id, overall_level, "
              "raw_markdown, matrix_json, feedback, status, created_at) "
              "VALUES (1, 1, 'att-exp-ecrite', 'B1', '# Rapport', '{\"rubric_mapping\": []}', "
              "'Bien structuré.', 'done', ?)", (TS,))
    c.execute("INSERT INTO jobs (id, kind, status, payload_json, submission_id, analysis_id, "
              "cancel_flag, created_at, started_at, finished_at, elapsed_s) "
              "VALUES (1, 'analyze', 'done', '{\"submission_id\": 1}', 1, 1, 0, ?, ?, ?, 12.5)",
              (TS, TS, TS))
    c.execute("INSERT INTO annotations (id, submission_id, analysis_id, kind, page_idx, "
              "span_json, quote, sticker, level, note, created_at) "
              "VALUES (1, 1, 1, 'written', 0, '{\"line\": 0, \"from\": 3, \"to\": 7}', "
              "'bonne introduction', ':thumbsup:', 'B1', 'à souligner', ?)", (TS,))
    c.execute("INSERT INTO passage_links (id, analysis_id, annotation_id, criterion, created_at) "
              "VALUES (1, 1, 1, 'content', ?)", (TS,))
    c.commit()
    c.close()


def make_v020_era(path: Path) -> None:
    """Current released schema (== v0.2.0 DDL), synthetic data, no registry."""
    c = _connect(path)
    c.executescript("""
        CREATE TABLE users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE,
            username_lower TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE sessions (
            token TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            created_at TEXT NOT NULL
        );
        CREATE TABLE rubrics (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            mode TEXT NOT NULL CHECK (mode IN ('written','oral')),
            criteria_json TEXT NOT NULL,
            meta_json TEXT,
            is_preset INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            owner_id INTEGER
        );
        CREATE TABLE students (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            created_at TEXT NOT NULL,
            classroom TEXT,
            owner_id INTEGER
        );
        CREATE TABLE assignments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            description TEXT,
            target_level TEXT,
            instruction TEXT,
            instruction_pdf_name TEXT,
            instruction_photo_names TEXT,
            document_text TEXT,
            document_pdf_name TEXT,
            document_pdf_page_names TEXT,
            document_photo_names TEXT,
            document_audio_name TEXT,
            eval_notes TEXT,
            eval_notes_pdf_name TEXT,
            eval_notes_pdf_page_names TEXT,
            created_at TEXT NOT NULL,
            skill TEXT,
            kind TEXT,
            eval_notes_photo_names TEXT,
            owner_id INTEGER
        );
        CREATE TABLE submissions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER REFERENCES students(id) ON DELETE SET NULL,
            kind TEXT NOT NULL CHECK (kind IN ('written','oral')),
            title TEXT,
            source_type TEXT NOT NULL,
            payload_path TEXT,
            language TEXT,
            duration_s REAL,
            target_level TEXT,
            created_at TEXT NOT NULL,
            payload_meta_json TEXT,
            context_json TEXT,
            eval_notes_json TEXT,
            assignment_id INTEGER REFERENCES assignments(id) ON DELETE SET NULL,
            accommodations TEXT,
            ocr_json TEXT,
            owner_id INTEGER
        );
        CREATE TABLE analyses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            submission_id INTEGER NOT NULL,
            rubric_id TEXT,
            overall_level TEXT,
            raw_markdown TEXT DEFAULT '',
            matrix_json TEXT,
            feedback TEXT,
            fluency_json TEXT,
            transcript_json TEXT,
            status TEXT NOT NULL DEFAULT 'done',
            error TEXT,
            created_at TEXT NOT NULL,
            note20_json TEXT,
            validated_at TEXT,
            ai_matrix_json TEXT,
            ai_mode TEXT,
            ai_at TEXT,
            transcript_correction_json TEXT,
            transcript_mode TEXT,
            owner_id INTEGER
        );
        CREATE TRIGGER trg_analyses_raw_default
        AFTER INSERT ON analyses
        WHEN NEW.raw_markdown IS NULL
        BEGIN UPDATE analyses SET raw_markdown = '' WHERE id = NEW.id; END;
        CREATE TABLE jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            kind TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'queued',
            payload_json TEXT NOT NULL,
            submission_id INTEGER,
            analysis_id INTEGER,
            cancel_flag INTEGER NOT NULL DEFAULT 0,
            phase TEXT,
            created_at TEXT NOT NULL,
            started_at TEXT,
            finished_at TEXT,
            elapsed_s REAL,
            error TEXT,
            result_json TEXT,
            owner_id INTEGER
        );
        CREATE TABLE settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        CREATE TABLE annotations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            submission_id INTEGER NOT NULL REFERENCES submissions(id) ON DELETE CASCADE,
            analysis_id INTEGER,
            kind TEXT NOT NULL CHECK (kind IN ('written','oral')),
            page_idx INTEGER,
            span_json TEXT NOT NULL,
            quote TEXT,
            sticker TEXT,
            level TEXT,
            note TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT,
            owner_id INTEGER
        );
        CREATE TABLE passage_links (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            analysis_id INTEGER NOT NULL REFERENCES analyses(id) ON DELETE CASCADE,
            annotation_id INTEGER NOT NULL REFERENCES annotations(id) ON DELETE CASCADE,
            criterion TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
    """)
    c.executemany(
        "INSERT INTO users (id, username, username_lower, password_hash, created_at) "
        "VALUES (?,?,?,?,?)",
        [(1, "tibo", "tibo", "pbkdf2$fixture$0000", TS)])
    c.execute("INSERT INTO rubrics (id, name, mode, criteria_json, is_preset, "
              "created_at, owner_id) VALUES ('att-comp', 'Attestation LVB - Compréhension', "
              "'written', '[{\"key\": \"content\"}]', 1, ?, NULL)", (TS,))
    c.execute("INSERT INTO students (id, name, created_at, classroom, owner_id) "
              "VALUES (1, 'Élève Alpha', ?, '2026/26-FAKE-3A', 1)", (TS,))
    c.execute("INSERT INTO assignments (id, name, description, target_level, skill, kind, "
              "created_at, owner_id) VALUES (1, 'Expression écrite (written)', "
              "'Rédige 150 mots.', 'B1', 'expression', 'written', ?, 1)", (TS,))
    c.execute("INSERT INTO submissions (id, student_id, kind, title, source_type, "
              "payload_path, language, target_level, created_at, assignment_id, owner_id) "
              "VALUES (1, 1, 'written', 'Copie A', 'text', 'fixture-copy-a.txt', "
              "'fr', 'B1', ?, 1, 1)", (TS,))
    c.execute("INSERT INTO analyses (id, submission_id, rubric_id, overall_level, "
              "raw_markdown, matrix_json, status, created_at, owner_id) "
              "VALUES (1, 1, 'att-comp', 'B1', '# Rapport', '{\"rubric_mapping\": []}', "
              "'done', ?, 1)", (TS,))
    c.execute("INSERT INTO jobs (id, kind, status, payload_json, submission_id, "
              "analysis_id, cancel_flag, created_at, owner_id) "
              "VALUES (1, 'analyze', 'done', '{\"submission_id\": 1}', 1, 1, 0, ?, 1)",
              (TS,))
    c.commit()
    c.close()


def main() -> int:
    FIX.mkdir(parents=True, exist_ok=True)
    make_v010_era(FIX / "db-v010-era.db")
    make_v020_era(FIX / "db-v020-era.db")
    for p in sorted(FIX.glob("db-v0*.db")):
        print(f"{p.name}: {p.stat().st_size} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
