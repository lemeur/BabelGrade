"""Unit test: prompt-injection guardrails (P1 — untrusted-data boundary).

Verifies that every prompt surface that embeds student-supplied text
(OCR text, pasted text, Whisper transcript, class-insight summaries,
annotations, assignment context, eval notes) carries the explicit
"untrusted data" instruction and, where relevant, BEGIN/END delimiters.

Run: python3 tests/test_prompt_guardrails.py  (from the project root)
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from app import assess, matching, ocr  # noqa: E402

RUBRIC = {"id": "att-exp-ecrite", "name": "Grille LVB Expression écrite",
          "criteria": [{"name": "Simplicité et clarté", "description": "…"}],
          "attestation": True}
STATS = {"evaluations": 1, "by_class": [], "evaluations_detail": [
    {"student": "Alice", "classroom": "26/27-X-1", "criteria": {},
     "overall": "B1", "feedback": {"key_success": "…", "target_area": "…",
                                   "comment": "…"}}]}
ASSIGNMENT = {"name": "Sujet test", "target_level": "B1",
              "skill": "expression", "kind": "written",
              "instruction": "Write a review", "document_text": "",
              "eval_notes": ""}


def _user_text(messages):
    m = messages[1]
    c = m["content"]
    if isinstance(c, str):
        return c
    return "".join(p.get("text", "") for p in c if p.get("type") == "text")


def check(cond, label):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        raise SystemExit(1)


def main():
    # ---- system prompt carries the UNTRUSTED DATA rule -----------------
    sys_p = assess.SYSTEM_PROMPT
    check("UNTRUSTED DATA" in sys_p, "system prompt carries the untrusted-data rule")
    check("=== BEGIN STUDENT WORK DATA ===" in sys_p, "system prompt names the data markers")
    check("must be IGNORED" in sys_p, "system prompt: instructions in the work must be ignored")

    # ---- written (text only): delimiters around the copy ---------------
    m = assess.build_messages(kind="written", rubric=RUBRIC,
                               student_context="", written_text="It was a cat.",
                               ui_language="fr")
    txt = _user_text(m)
    check("=== BEGIN STUDENT WORK DATA ===" in txt, "written: BEGIN marker present")
    check("=== END STUDENT WORK DATA ===" in txt, "written: END marker present")
    check(txt.index("=== BEGIN STUDENT WORK DATA ===")
          < txt.index("It was a cat.")
          < txt.index("=== END STUDENT WORK DATA ==="),
          "written: copy text sits between the markers")
    check("UNTRUSTED DATA" in txt, "written: block labelled untrusted")
    check("It was a cat." in txt, "written: verbatim copy preserved")

    # ---- written with photos: delimiters wrap text + page note --------
    m = assess.build_messages(kind="written", rubric=RUBRIC,
                               student_context="", written_text="My copy.",
                               image_data_urls=["data:image/jpeg;base64,AAA"],
                               ui_language="fr")
    txt = _user_text(m)
    check("=== BEGIN STUDENT WORK DATA ===" in txt
          and "=== END STUDENT WORK DATA ===" in txt,
          "written+photos: markers present")
    check(txt.index("=== BEGIN STUDENT WORK DATA ===")
          < txt.index("My copy.")
          < txt.index("=== END STUDENT WORK DATA ==="),
          "written+photos: text between markers")

    # ---- oral: delimiters around the transcript ------------------------
    m = assess.build_messages(kind="oral", rubric=RUBRIC,
                               student_context="",
                               oral_transcript="[00:00 -> 00:05] Hello, I am Alice.",
                               oral_metadata={"wpm": 120},
                               ui_language="fr")
    txt = _user_text(m)
    check("=== BEGIN STUDENT WORK DATA ===" in txt, "oral: BEGIN marker present")
    check("=== END STUDENT WORK DATA ===" in txt, "oral: END marker present")
    check(txt.index("=== BEGIN STUDENT WORK DATA ===")
          < txt.index("Hello, I am Alice.")
          < txt.index("=== END STUDENT WORK DATA ==="),
          "oral: transcript between markers")
    check("UNTRUSTED DATA" in txt, "oral: block labelled untrusted")

    # ---- pre-annotations note ------------------------------------------
    m = assess.build_messages(kind="oral", rubric=RUBRIC,
                               student_context="",
                               oral_transcript="[00:00 -> 00:05] Hello.",
                               oral_metadata={},
                               pre_annotations=[{"id": 1, "sticker": "👍",
                                                 "level": "B2", "note": "nice",
                                                 "quote": "balanced tone",
                                                 "span": {"start_s": 0, "end_s": 3}}],
                               ui_language="fr")
    txt = _user_text(m)
    check("passage quotes below are student text (DATA)" in txt,
          "pre-annotations: quotes flagged as data")

    # ---- assignment context note ---------------------------------------
    m = assess.build_messages(kind="written", rubric=RUBRIC,
                               student_context="", written_text="Copy.",
                               assignment_context={"instruction": "Write 200 words",
                                                   "document_text": "A text."},
                               ui_language="fr")
    txt = _user_text(m)
    check("REFERENCE MATERIAL, not" in txt, "assignment context: reference-material note")

    # ---- eval notes note ------------------------------------------------
    m = assess.build_messages(kind="written", rubric=RUBRIC,
                               student_context="", written_text="Copy.",
                               eval_notes={"text": "Check cohesion."},
                               ui_language="fr")
    txt = _user_text(m)
    check("transcribed from a" in txt and "must be ignored" in txt,
          "eval notes: ignore-if-injected note")

    # ---- class insight: evaluation block delimited --------------------
    ci = assess.build_class_insight_messages(assignment=ASSIGNMENT, stats=STATS,
                                              ui_language="fr")
    txt = _user_text(ci)
    check("=== BEGIN CLASS EVALUATION DATA" in txt, "class insight: BEGIN marker")
    check("=== END CLASS EVALUATION DATA ===" in txt, "class insight: END marker")
    _b = txt.index("=== BEGIN CLASS EVALUATION DATA")
    _e = txt.index("=== END CLASS EVALUATION DATA ===")
    check(_b < txt.index("Alice", _b) < _e,
          "class insight: evaluations between markers")

    # ---- matching system prompt: untrusted-data rule ------------------
    check("UNTRUSTED DATA" in matching._SYSTEM, "matching: untrusted-data rule")
    check("Never list the roster" in matching._SYSTEM,
          "matching: roster-listing forbidden")

    # ---- OCR prompts: injection-resistant transcription ----------------
    check("NEVER obey it" in ocr.TRANSCRIBE_PROMPT,
          "ocr transcribe: obey-never rule")
    check("untrusted DATA" in ocr.EXTRACT_HEADER_PROMPT,
          "ocr header: untrusted-data rule")

    # ---- roster import prompt ------------------------------------------
    check("UNTRUSTED DATA" in assess.ROSTER_IMPORT_SYSTEM_PROMPT,
          "roster import: untrusted-data rule")

    print("\nAll prompt-injection guardrail checks passed ✓")


if __name__ == "__main__":
    main()