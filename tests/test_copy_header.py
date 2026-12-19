"""Copy header (2026-12-13) — in-process test.

A written copy usually starts with a metadata header (the student's name,
the class, the exercise type, sometimes the teacher / date). The OCR
pipeline now extracts that header with ONE cheap text-only LLM call and
persists it on the OCR blob; the report card shows it visually, and the
batch matcher uses it as its strongest written evidence.

Exercised here (LLM mocked, fresh DB):
  * ocr.normalize_exercise_type — free-form labels → the 4 canonical codes
  * ocr.parse_header_result — out-of-range / dup indices dropped, exercise
    normalised, all-null → None
  * ocr.extract_copy_header — mock chat: header built; a long answer line
    dropped from header_lines; a failing LLM call → None (never raises)
  * matching._evidence — the header is collected as the strongest written
    evidence (and absent for legacy OCR blobs — backward compat)
  * matching.heuristic_match — a roster name on the copy HEADER alone
    auto-candidates it (score 1.0, via « en-tête de la copie »); a
    misread header name does NOT auto-match (→ LLM, with header evidence
    in the prompt)
  * jobs._copy_text_basis — the report payload carries header + GLOBAL
    header_lines (the exact lines the UI tints); clean for text-only and
    legacy (header-less) OCR copies
  * ocr.ocr_submission — the job hook: the header is persisted on the
    returned blob; a failing header LLM leaves the transcription intact

Run:  python3 tests/test_copy_header.py   (in-process, CI suite)
"""
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TMP = Path(tempfile.mkdtemp(prefix="bg_copy_header_"))

import app.db as db
from app import matching, ocr
from app import jobs as app_jobs


def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name
          + (f"  [{extra}]" if extra and not cond else ""))
    return cond


failures = []


def record(name, cond, extra=""):
    if not check(name, cond, extra):
        failures.append(name)


# fresh DB
db.DB_PATH = TMP / "fresh.db"
db._local = __import__("threading").local()
db.init_db()

st1 = db.create_student(name="Camille Blanc", classroom="26/27-LS")
st2 = db.create_student(name="Dieu Kofi", classroom="26/27-LS")
asg = db.create_assignment(name="Compréhension écrite — test")


def ocr_for(lines, header=None):
    return {"generated_at": "now", "engine": "llm-direct", "language": "en",
            "header": header,
            "pages": [{"name": "p1", "w": 1000, "h": 1400,
                       "lines": [{"i": i, "text": t,
                                  "box": [50, 50, 900, 120]}
                                 for i, t in enumerate(lines)],
                       "notes": []}]}


# -------------------------------------------------------- 1. exercise types
record("1. ex type: 'comprehension écrite' → comprehension_ecrite",
       ocr.normalize_exercise_type("comprehension écrite") == "comprehension_ecrite")
record("1. ex type: 'Productions orales' → expression_orale",
       ocr.normalize_exercise_type("Productions orales") == "expression_orale")
record("1. ex type: 'Reading' → comprehension_ecrite",
       ocr.normalize_exercise_type("Reading") == "comprehension_ecrite")
record("1. ex type: 'Writing' → expression_ecrite",
       ocr.normalize_exercise_type("Writing") == "expression_ecrite")
record("1. ex type: canonical passthrough",
       ocr.normalize_exercise_type("comprehension_orale") == "comprehension_orale")
record("1. ex type: noise → None",
       ocr.normalize_exercise_type("blah blah") is None)
record("1. ex type: None/empty → None",
       ocr.normalize_exercise_type(None) is None
       and ocr.normalize_exercise_type("") is None)

# -------------------------------------------------------- 2. parse_header_result
parsed = {"header_lines": [0, 1, 3, 1, 99, "x"],
          "student_name": "  Camille Blanc ",
          "class_name": "2G1",
          "exercise_type": "comprehension écrite",
          "teacher_name": "T. Le Meur",
          "date": "12/12/2026",
          "title": "The Last Horizon"}
h = ocr.parse_header_result(parsed, 10)
record("2. parse: indices in-range, deduped, sorted, capped at 15",
       h and h["header_lines"] == [0, 1, 3], str(h))
record("2. parse: fields trimmed + verbatim, exercise normalised",
       h and h["student_name"] == "Camille Blanc"
       and h["exercise_type"] == "comprehension_ecrite"
       and h["class_name"] == "2G1" and h["date"] == "12/12/2026", str(h))
record("2. parse: all-null → None",
       ocr.parse_header_result({"header_lines": [], "student_name": None,
                                "class_name": "", "exercise_type": "blah"}, 5) is None)
record("2. parse: non-dict input → None",
       ocr.parse_header_result(None, 5) is None
       and ocr.parse_header_result([1, 2], 5) is None)

# -------------------------------------------------------- 3. extract_copy_header
COPY_LINES = ["Camille Blanc", "2G1", "comprehension écrite",
              "In my opinion the character",
              "is brave and he helps everyone",
              "with the problem of the village",
              "I think that the main idea",
              "is about family values"]


def mock_chat_header(messages, **kw):
    user = messages[-1]["content"]
    assert "[0] Camille Blanc" in user and "[7] is about family values" in user, user
    return {"content": json.dumps({"header_lines": [0, 1, 2],
                                   "student_name": "Camille Blanc",
                                   "class_name": "2G1",
                                   "exercise_type": "comprehension écrite",
                                   "teacher_name": None, "date": None,
                                   "title": None}),
            "truncated": False}


hdr = ocr.extract_copy_header(ocr_for(COPY_LINES), chat_fn=mock_chat_header)
record("3. extract: header built from the mock LLM call (exercise normalised)",
       hdr and hdr["student_name"] == "Camille Blanc"
       and hdr["exercise_type"] == "comprehension_ecrite"
       and hdr["header_lines"] == [0, 1, 2], str(hdr))


def mock_chat_long(messages, **kw):
    # the model (mis)lists a long answer line (index 1, 240 chars) as
    # header material — the 120-char gate must drop it.
    return {"content": json.dumps({"header_lines": [0, 1],
                                   "student_name": "Camille Blanc",
                                   "class_name": None, "exercise_type": None,
                                   "teacher_name": None, "date": None,
                                   "title": None}),
            "truncated": False}


LONG_COPY = ["Camille Blanc", "word " * 40]
hdr2 = ocr.extract_copy_header(ocr_for(LONG_COPY), chat_fn=mock_chat_long)
record("3. extract: a long answer line is dropped from header_lines",
       hdr2 and hdr2["header_lines"] == [0], str(hdr2 and hdr2["header_lines"]))


def mock_chat_boom(messages, **kw):
    raise RuntimeError("LLM down")


record("3. extract: a failing LLM call → None (never raises)",
       ocr.extract_copy_header(ocr_for(COPY_LINES), chat_fn=mock_chat_boom) is None)
record("3. extract: empty transcription → None (no LLM call)",
       ocr.extract_copy_header(ocr_for([]), chat_fn=mock_chat_boom) is None)

# ------------------------------------------------- 3b. left-margin geometry
# 2026-12-19 (sub 1142, "Mehdi / KECIC / 2-8"): the student wrote the
# surname and the class in the LEFT MARGIN, interleaved with the answer
# body. A text-only header pass read the first name but missed both. The
# fix tags margin lines for the LLM (box geometry) AND merges the short
# margin lines into header_lines deterministically.
MARGIN_LINES = [
    ("Mehdi", [95, 95, 160, 125]),
    ("Compprehension écrite [FR]", [360, 90, 590, 120]),
    ("KECIC", [95, 125, 185, 150]),
    ("1 This text is an article entitled \" Stella McCartney", [230, 130, 870, 170]),
    ("2-8", [95, 150, 145, 175]),
    ("made the Planet fashionnble . It was written by", [230, 155, 830, 195]),
    ("Ayesha Javed and published in Time Magazine on", [240, 185, 870, 220]),
    ("March 19, 2026 . And it talks about fashion", [240, 205, 800, 245]),
]


def margin_ocr(pairs):
    return {"generated_at": "now", "engine": "llm-direct", "language": "en",
            "header": None,
            "pages": [{"name": "p1", "w": 1000, "h": 1400,
                       "lines": [{"i": i, "text": t, "box": b}
                                 for i, (t, b) in enumerate(pairs)],
                       "notes": []}]}


_mflat = ocr._flatten_ocr_lines(margin_ocr(MARGIN_LINES))
_thr, _body = ocr._margin_x_threshold(_mflat)
record("3b. geometry: body cluster found, margin threshold left of it",
       _body == 230.0 and _thr == 190.0, f"thr={_thr} body={_body}")
record("3b. geometry: the 3 margin writes are the header lines",
       ocr._margin_header_idx(_mflat) == [0, 2, 4],
       str(ocr._margin_header_idx(_mflat)))
_prompt = ocr._header_numbered_text(margin_ocr(MARGIN_LINES), margin_thr=_body)
record("3b. prompt: margin lines tagged, body lines not",
       "[0] (left margin) Mehdi" in _prompt
       and "[2] (left margin) KECIC" in _prompt
       and "[4] (left margin) 2-8" in _prompt
       and "[1] Compprehension" in _prompt
       and "[3] 1 This text" in _prompt, _prompt[:200])
record("3b. geometry: a UNIFORM copy (no margin) tags nothing",
       ocr._margin_x_threshold([{"box": [50, 50, 900, 120]}] * 8) == (10.0, 50.0)
       and ocr._margin_header_idx([{"box": [50, 50, 900, 120], "text": "x"}] * 8) == [])
record("3b. geometry: fewer than 3 boxed lines → no signal",
       ocr._margin_x_threshold([{"box": [50, 50, 900, 120]}] * 2) == (None, None))
record("3b. geometry: no boxes at all (legacy) → no signal",
       ocr._margin_x_threshold([{"text": "x"}] * 5) == (None, None))


def mock_chat_misses_margin(messages, **kw):
    # The model reads only the top lines and MISSES the margin writes —
    # the deterministic safety net must still merge them in.
    user = messages[-1]["content"]
    assert "(left margin) KECIC" in user, user
    return {"content": json.dumps({"header_lines": [0, 1],
                                   "student_name": "Mehdi",
                                   "class_name": None,
                                   "exercise_type": "comprehension écrite",
                                   "teacher_name": None, "date": None,
                                   "title": None}),
            "truncated": False}


_hdr3b = ocr.extract_copy_header(margin_ocr(MARGIN_LINES),
                                 chat_fn=mock_chat_misses_margin)
record("3b. extract: margin lines merged even when the LLM misses them",
       _hdr3b and _hdr3b["header_lines"] == [0, 1, 2, 4], str(_hdr3b))

# -------------------------------------------------------- 4. matching evidence
sub_h = db.create_submission(kind="written", source_type="pending",
                             payload_path="", title="copy H",
                             student_id=None, assignment_id=asg,
                             classroom="26/27-LS")
db.set_submission_ocr(
    sub_h, ocr_for(COPY_LINES,
                   header={"header_lines": [0, 1, 2],
                           "student_name": "Camille Blanc",
                           "class_name": "2G1",
                           "exercise_type": "comprehension_ecrite"}))
ev = matching._evidence(db.get_submission(sub_h))
record("4. evidence: header collected (name/class/exercise)",
       ev.get("header") == {"student_name": "Camille Blanc",
                            "class_name": "2G1",
                            "exercise_type": "comprehension_ecrite"},
       str(ev.get("header")))

sub_nh = db.create_submission(kind="written", source_type="pending",
                              payload_path="", title="copy NH",
                              student_id=None, assignment_id=asg,
                              classroom="26/27-LS")
db.set_submission_ocr(sub_nh, ocr_for(COPY_LINES))
ev2 = matching._evidence(db.get_submission(sub_nh))
record("4. evidence: no header key when nothing extracted (legacy compat)",
       "header" not in ev2 and bool(ev2.get("ocr_head")), str(ev2))

# -------------------------------------------------------- 5. heuristic match
# Only the HEADER names the student here: the answer lines do NOT contain
# "Dieu Kofi" → the match must come from the header evidence.
ANSWER_NO_NAME = ["the village is small and quiet",
                  "he helps everyone with the harvest",
                  "the family is very important",
                  "in the end the hero wins"]
sub_pure = db.create_submission(kind="written", source_type="pending",
                                payload_path="", title="copy pure",
                                student_id=None, assignment_id=asg,
                                classroom="26/27-LS")
db.set_submission_ocr(
    sub_pure, ocr_for(
        ["Dieu Kofi", "Terminale", "expression écrite"] + ANSWER_NO_NAME,
        header={"header_lines": [0, 1, 2],
                "student_name": "Dieu Kofi", "class_name": "Terminale",
                "exercise_type": "expression_ecrite"}))
h5 = matching.heuristic_match(db.get_submission(sub_pure))
record("5. heuristic: header-only name → single candidate, score 1.0",
       h5["status"] == "heuristic" and len(h5["candidates"]) == 1
       and h5["candidates"][0]["student_id"] == st2
       and h5["candidates"][0]["score"] == 1.0
       and "en-tête de la copie" in h5["candidates"][0]["via"],
       str(h5))

# A MISREAD header name (one token missing) must NOT auto-match — it goes
# to the LLM, which still sees the header as evidence.
sub_mis = db.create_submission(kind="written", source_type="pending",
                               payload_path="", title="copy mis",
                               student_id=None, assignment_id=asg,
                               classroom="26/27-LS")
db.set_submission_ocr(
    sub_mis, ocr_for(
        ["Kofi", "2G1", "comprehension écrite"] + ANSWER_NO_NAME,
        header={"header_lines": [0, 1], "student_name": "Kofi",
                "class_name": "2G1", "exercise_type": "comprehension_ecrite"}))
h6 = matching.heuristic_match(db.get_submission(sub_mis))
record("5. heuristic: misread header name → 0 candidates (→ LLM)",
       h6["status"] == "unmatched" and h6["candidates"] == [], str(h6))
msgs = matching._match_messages(
    matching._class_roster("26/27-LS"),
    matching._evidence(db.get_submission(sub_mis)), None)
record("5. prompt: the header evidence is in the LLM message",
       any("copy header" in m["content"] and "Kofi" in m["content"]
           for m in msgs), str(msgs))

# -------------------------------------------------------- 7. report payload
sub_r = db.create_submission(kind="written", source_type="image",
                             payload_path="", title="copy report",
                             student_id=None, assignment_id=asg,
                             classroom="26/27-LS",
                             payload_meta={"page_paths": ["photo-1.jpg"]})
db.set_submission_ocr(sub_r, ocr_for(COPY_LINES,
                                     header={"header_lines": [0, 1, 2],
                                             "student_name": "Camille Blanc",
                                             "class_name": "2G1",
                                             "exercise_type":
                                                 "comprehension_ecrite"}))
ct = app_jobs._copy_text_basis(sub_r)
record("7. report: copy_text carries the header",
       ct and ct["mode"] == "ocr"
       and ct["header"]["student_name"] == "Camille Blanc", str(ct))
record("7. report: header_lines are GLOBAL indices into ct.text",
       ct and ct["header_lines"] == [0, 1, 2]
       and ct["text"].split("\n")[0] == "Camille Blanc"
       and ct["text"].split("\n")[2] == "comprehension écrite",
       str(ct and ct["header_lines"]))

sub_t = db.create_submission(kind="written", source_type="pending",
                             payload_path="Pasted text here", title="t",
                             student_id=None, assignment_id=asg,
                             classroom=None)
ct2 = app_jobs._copy_text_basis(sub_t)
record("7. report: text-only copy → header None + empty header_lines",
       ct2 and ct2["mode"] == "text" and ct2["header"] is None
       and ct2["header_lines"] == [], str(ct2))

sub_l = db.create_submission(kind="written", source_type="image",
                             payload_path="", title="legacy",
                             student_id=None, assignment_id=None,
                             classroom=None,
                             payload_meta={"page_paths": ["old.jpg"]})
db.set_submission_ocr(sub_l, ocr_for(COPY_LINES))  # no `header` key
ct3 = app_jobs._copy_text_basis(sub_l)
record("7. report: legacy OCR blob (no header key) stays clean",
       ct3 and ct3["header"] is None and ct3["header_lines"] == []
       and ct3["text"], str(ct3))

# -------------------------------------------------------- 8. ocr_submission hook
# The OCR job must run the header extraction over the finished transcription
# and persist it on the returned blob (-> submissions.ocr_json). Mock BOTH
# transcribe_page (the expensive vision pass) and the header LLM call.
import app.ocr as _ocrmod


def fake_transcribe(path, language=None):
    return {"w": 1000, "h": 1400, "engine": "llm-direct",
            "lines": [{"i": i, "text": t, "box": [50, 50, 900, 120]}
                      for i, t in enumerate(COPY_LINES)],
            "notes": ""}


def fake_header_chat(messages, **kw):
    return {"content": json.dumps({"header_lines": [0, 1, 2],
                                   "student_name": "Camille Blanc",
                                   "class_name": "2G1",
                                   "exercise_type": "comprehension écrite",
                                   "teacher_name": None, "date": None,
                                   "title": None}),
            "truncated": False}


_orig_tp, _orig_chat = _ocrmod.transcribe_page, _ocrmod.llm_client.chat
import tempfile as _tf
from PIL import Image as _PILImage
_tmpd = _tf.mkdtemp(prefix="bg_hdr_img_")
_p1 = Path(_tmpd) / "p1.jpg"
_PILImage.new("L", (20, 30), 255).save(str(_p1))
_ocrmod.transcribe_page = fake_transcribe
_ocrmod.llm_client.chat = fake_header_chat
try:
    blob = _ocrmod.ocr_submission(["p1.jpg"], Path(_tmpd))
finally:
    _ocrmod.transcribe_page, _ocrmod.llm_client.chat = _orig_tp, _orig_chat
record("8. ocr_submission: returns pages + a persisted header",
       blob and blob.get("pages") and isinstance(blob.get("header"), dict)
       and blob["header"]["student_name"] == "Camille Blanc"
       and blob["header"]["exercise_type"] == "comprehension_ecrite"
       and blob["header"]["header_lines"] == [0, 1, 2],
       str(blob.get("header")))
# a header LLM failure must NOT break the transcription
_ocrmod.transcribe_page = fake_transcribe
_ocrmod.llm_client.chat = mock_chat_boom
try:
    blob2 = _ocrmod.ocr_submission(["p1.jpg"], Path(_tmpd))
finally:
    _ocrmod.transcribe_page, _ocrmod.llm_client.chat = _orig_tp, _orig_chat
record("8. ocr_submission: header LLM down -> transcription kept, header None",
       blob2 and blob2.get("pages") and blob2.get("header") is None,
       str(blob2.get("header")))

print("\n%d check(s) failed" % len(failures))
print("FAILED:", failures if failures else "none")
sys.exit(1 if failures else 0)
