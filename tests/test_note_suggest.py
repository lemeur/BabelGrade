"""suggest_note20 — official /20 note suggestion from the B.O. conversion bands.

In-process suite (no live server):
  1. unit checks on `app.rubrics.suggest_note20` — the official rule
     (2026-12-28): each /120 band carries its official /20 range (`n20`,
     positionally aligned on the fixed 8-column grid 0 · 1-4 · 5-7 · 8-10 ·
     11-13 · 14-16 · 17-19 · 20, tibo's transcription of the B.O. tables).
     The single indicative note interpolates the score's position within its
     /120 band onto that band's /20 range (clamped, rounded).
  2. endpoint checks on `/api/note-suggest` (422s + suggestion payload).

The app never auto-fills the note field — this is a suggestion the teacher
applies via the UI button (covered by the live UI test).
"""
import sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import app.db as db

TMP = Path(tempfile.mkdtemp(prefix="bg_notesug_"))
db.DB_PATH = TMP / "test.db"

import app.config as cfg
cfg.UPLOAD_DIR = TMP / "uploads"
cfg.UPLOAD_DIR.mkdir(parents=True)

from fastapi.testclient import TestClient
import app.main as m

app = m.create_app()
ok = True


def check(name, cond, extra=""):
    global ok
    print(("PASS " if cond else "FAIL ") + name +
          (f"  [{extra}]" if extra and not cond else ""))
    ok &= cond


# ---------------- unit: suggest_note20 ----------------
from app.rubrics import suggest_note20

# nothing rated / invalid -> no suggestion
check("score 0 -> None", suggest_note20(0, "expression", "premiere", "LVA") is None)
check("negative -> None", suggest_note20(-3, "expression", "premiere", "LVA") is None)
check("None -> None", suggest_note20(None, "expression", "premiere", "LVA") is None)

# Rule (2026-12-28): the suggestion = the official /20 range of the band
# containing the /120 score, plus a single note interpolated from the score's
# position within that band onto the band's /20 range.
# expression premiere LVA: bands 0 / 1-4 / 5-11 / 12-14 / 15-17 / 18-19 / 20-29 / 30+
# -> /20 0 / 1-4 / 5-7 / 8-10 / 11-13 / 14-16 / 17-19 / 20
r = suggest_note20(4, "expression", "premiere", "LVA")
check("4 -> band 1-4 A1, /20 [1,4], note 4", r and r["range"] == {"min": 1, "max": 4}
      and r["band"]["level"] == "A1" and r["note"] == 4, r)
r = suggest_note20(8, "expression", "premiere", "LVA")
check("8 -> band 5-11 A1, /20 [5,7], note 6 (interpolated)", r and r["range"] == {"min": 5, "max": 7}
      and r["band"]["level"] == "A1" and r["note"] == 6, r)
r = suggest_note20(13, "expression", "premiere", "LVA")
check("13 -> band 12-14 A2, /20 [8,10], note 9 (interpolated)", r and r["range"] == {"min": 8, "max": 10}
      and r["band"]["level"] == "A2" and r["note"] == 9, r)
# Tibo's case (2026-12-28): comprehension 15/120, visé B1/B2, première LVA
# -> band 15-20 (B1) -> /20 [17,18,19] -> note 17/20 (was 15 under min(score,20)).
r = suggest_note20(15, "comprehension", "premiere", "LVA")
check("comp 15 LVA (Tibo) -> band 15-20 B1, /20 [17,19], note 17", r and r["range"] == {"min": 17, "max": 19}
      and r["band"]["level"] == "B1" and r["note"] == 17, r)
r = suggest_note20(19, "comprehension", "premiere", "LVA")
check("comp 19 LVA -> note 19 (band top 17-19)", r and r["range"] == {"min": 17, "max": 19}
      and r["band"]["level"] == "B1" and r["note"] == 19, r)
# Tibo's confirmation 1: comp première LVA > 20 points (colonne «20+») -> 20/20
r = suggest_note20(21, "comprehension", "premiere", "LVA")
check("comp 21 LVA -> band 21+ B2, /20 [20], note 20", r and r["range"] == {"min": 20, "max": 20}
      and r["band"]["level"] == "B2" and r["note"] == 20, r)
r = suggest_note20(20, "comprehension", "premiere", "LVA")
check("comp 20 LVA stays in band 15-20 B1 (17-19), note 19", r and r["band"]["level"] == "B1"
      and r["range"] == {"min": 17, "max": 19} and r["note"] == 19, r)
r = suggest_note20(25, "expression", "premiere", "LVA")
check("expr 25 -> band 20-29 B1, /20 [17,19], note 18 (interpolated)", r and r["range"] == {"min": 17, "max": 19}
      and r["band"]["level"] == "B1" and r["note"] == 18, r)
r = suggest_note20(60, "expression", "premiere", "LVA")
check("expr 60 -> band 30+ B2, /20 [20], note 20", r and r["range"] == {"min": 20, "max": 20}
      and r["band"]["level"] == "B2" and r["note"] == 20, r)

# same score, different grid -> different /20 range (grille LVA vs LVB)
r_lva = suggest_note20(13, "expression", "premiere", "LVA")
r_lvb = suggest_note20(13, "expression", "premiere", "LVB")
check("13 LVA band 12-14 -> /20 [8,10]", r_lva and r_lva["range"] == {"min": 8, "max": 10}, r_lva)
check("13 LVB band 12-15 A2 -> /20 [14,16], note 15", r_lvb and r_lvb["range"] == {"min": 14, "max": 16}
      and r_lvb["band"]["level"] == "A2" and r_lvb["note"] == 15, r_lvb)
check("same score LVA/LVB ranges differ", r_lva["range"] != r_lvb["range"])

# Tibo's confirmation 2: comp LVB visée A2/B1, > 11 points (colonne «11+») -> 20/20
r = suggest_note20(11, "comprehension", "premiere", "LVB")
check("comp 11 LVB -> band 11+ B1, /20 [20], note 20", r and r["range"] == {"min": 20, "max": 20}
      and r["band"]["level"] == "B1" and r["note"] == 20, r)
# the LVB «A2/9» column is the 14-16 /20 group (15 printed centered, tibo's
# note_interne) — 9/120 -> /20 [14,16], note 14
r = suggest_note20(9, "comprehension", "premiere", "LVB")
check("comp 9 LVB -> band 9 A2, /20 [14,16], note 14", r and r["range"] == {"min": 14, "max": 16}
      and r["band"]["level"] == "A2" and r["note"] == 14, r)

# terminale LVB expression: 0 / 1-5 / 6-8 / 9-12 / 13-15 / 16-17 / 18-19 / 20+
r = suggest_note20(14, "expression", "terminale", "LVB")
check("term LVB 14 -> band 13-15 A2+, /20 [11,13], note 12 (interpolated)", r and r["range"] == {"min": 11, "max": 13}
      and r["band"]["level"] == "A2+" and r["note"] == 12, r)
r = suggest_note20(20, "expression", "terminale", "LVB")
check("term LVB 20 -> band 20+ B1, /20 [20], note 20", r and r["range"] == {"min": 20, "max": 20}
      and r["band"]["level"] == "B1" and r["note"] == 20, r)

# unknown combo -> None (no crash)
check("unknown track -> None", suggest_note20(10, "expression", "premiere", "LVC") is None)

# "Seconde" (teacher practice, 2026-12-21): the premiere band tables, but a
# distinct A2 / B1 target. suggest_note20 (bands only) is identical to
# premiere; note_vise carries the distinct label; unknown classes -> None.
from app.rubrics import note_vise
r_s = suggest_note20(13, "expression", "seconde", "LVA")
r_p = suggest_note20(13, "expression", "premiere", "LVA")
check("seconde bands == premiere bands", r_s is not None and r_s["range"] == r_p["range"], r_s)
check("seconde vise A2 / B1", note_vise("expression", "seconde", "LVA") == "A2 / B1"
      and note_vise("comprehension", "seconde", "LVB") == "A2 / B1")
check("premiere vise unchanged", note_vise("expression", "premiere", "LVA") == "B1 / B2")
check("terminale vise unchanged", note_vise("expression", "terminale", "LVB") == "B1")
check("unknown classe -> None", suggest_note20(13, "expression", "lycee", "LVA") is None)

# ---------------- endpoint: /api/note-suggest ----------------
client = TestClient(app, raise_server_exceptions=True)
client.post("/api/auth/register", json={"username": "tibo", "password": "notesug-pw-1"})

# Tibo's exact case (2026-12-28): 15/120 comp première LVA -> note 17, plage 17-19
r = client.get("/api/note-suggest?score=15&modalite=comprehension&classe=premiere&track=LVA")
check("endpoint comp 15 LVA -> 200 + note 17 + range 17-19 + band B1",
      r.status_code == 200 and r.json().get("note") == 17
      and r.json().get("range") == {"min": 17, "max": 19}
      and r.json().get("n20") == [17, 19]
      and r.json().get("band", {}).get("level") == "B1", r.text[:300])
r = client.get("/api/note-suggest?score=16&modalite=expression&classe=premiere&track=LVA")
check("endpoint expr 16 LVA -> 200 + range 11-13 + note 12 (interpolated)",
      r.status_code == 200 and r.json().get("range") == {"min": 11, "max": 13}
      and r.json().get("note") == 12, r.text[:300])
r = client.get("/api/note-suggest?score=0&modalite=expression&classe=premiere&track=LVA")
check("endpoint score 0 -> suggestion null",
      r.status_code == 200 and r.json().get("suggestion") is None, r.text[:200])
r = client.get("/api/note-suggest?score=10&modalite=expression&classe=premiere&track=XXX")
check("endpoint unknown track -> suggestion null",
      r.status_code == 200 and r.json().get("suggestion") is None, r.text[:200])
r = client.get("/api/note-suggest?modalite=expression&classe=premiere&track=LVA")
check("endpoint missing score -> 422", r.status_code == 422, r.status_code)
r = client.get("/api/note-suggest?score=-5&modalite=expression&classe=premiere&track=LVA")
check("endpoint negative score -> 422", r.status_code == 422, r.status_code)

# ---------------- endpoint: /api/assignments note grid (feat-note-suggest) ----------------
# The subject's official grid (LVA/LVB × Seconde/Première/Terminale) — CRUD
# + validation + inheritance into the report payload (note20_inherited).
r = client.post("/api/assignments", data={
    "name": "Notesug grid test", "note_track": "LVA", "note_classe": "seconde"})
check("POST assignment note grid -> 200", r.status_code == 200, r.text[:200])
aid = r.json().get("id")
check("POST assignment note grid echoed",
      r.json().get("note_track") == "LVA" and r.json().get("note_classe") == "seconde",
      r.text[:200])
r = client.post("/api/assignments", data={
    "name": "Notesug bad grid", "note_track": "LVC", "note_classe": "premiere"})
check("POST assignment bad track -> 422", r.status_code == 422, r.status_code)
r = client.post("/api/assignments", data={
    "name": "Notesug bad grid", "note_track": "LVA", "note_classe": "lycee"})
check("POST assignment bad classe -> 422", r.status_code == 422, r.status_code)
r = client.put(f"/api/assignments/{aid}", data={
    "name": "Notesug grid test", "note_track": "LVB", "note_classe": "premiere"})
check("PUT assignment note grid -> updated", r.status_code == 200
      and r.json().get("note_track") == "LVB" and r.json().get("note_classe") == "premiere",
      r.text[:200])
# inheritance into the report payload: the subject's grid reaches
# note20_inherited via _report_payload (DB-level, deterministic — the live
# flow is the same payload the SSE result event carries).
from app import auth as _auth
from app.db import create_submission, create_analysis
from app.jobs import _report_payload
_auth.owner_var.set(1)   # same owner as the API user above
sub_id = create_submission(kind="written", source_type="text",
                           payload_path="text", assignment_id=aid)
an_id = create_analysis(sub_id, "att-exp-ecrite")
payload = _report_payload(an_id)
check("report payload note20_inherited = subject grid",
      payload.get("note20_inherited") == {"classe": "premiere", "track": "LVB"},
      str(payload.get("note20_inherited")))
sub2 = create_submission(kind="written", source_type="text", payload_path="text")
an2 = create_analysis(sub2, "att-exp-ecrite")
payload2 = _report_payload(an2)
check("report payload no-subject -> note20_inherited null",
      payload2.get("note20_inherited") is None,
      str(payload2.get("note20_inherited")))

# unauthenticated -> 401 (auth gate applies)
anon = TestClient(app)
r = anon.get("/api/note-suggest?score=10&modalite=expression&classe=premiere&track=LVA")
check("endpoint anonymous -> 401", r.status_code == 401, r.status_code)

print(f"\n{'OK' if ok else 'FAILED'} — test_note_suggest")
sys.exit(0 if ok else 1)
