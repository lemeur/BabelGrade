"""In-process suite for the ASR engine switch (2027-01-02).

Covers the new /api/jobs/asr surface, the resolution chain
  BABELGRADE_ASR_* env  <  db.settings (in-app selector)  <  built-in
  default (whisper), and the transcribe() dispatch:
    * engine=whisper   -> the local app.whisper worker (monkeypatched here
      so no model download / no real inference in CI);
    * engine=tinyasr   -> a ThreadingHTTPServer mock of the TinyASR service
      (POST /transcribe multipart, GET /health), including the response
      normalization onto the BabelGrade transcript contract and the
      unreachable-service error path.

Run:  python3 tests/test_asr_engine_switch.py
"""
import json
import os
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PROJ = str(Path(__file__).resolve().parent.parent)
sys.path.insert(0, PROJ)

TMP = Path(tempfile.mkdtemp(prefix="elt_asr_"))
import app.db as db
db.DB_PATH = TMP / "test.db"           # temp DB, BEFORE app.main boots it

import app.main as app_main            # noqa: F401  (boots init_db)
from fastapi.testclient import TestClient
from app import asr, whisper as whisper_mod

app = app_main.app
client = TestClient(app)

RESULTS = []
def check(name, cond, extra=""):
    RESULTS.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + ("  " + extra if extra else ""))


# ---------------------------------------------------------------- mock service
class TinyASRMock:
    """Mimics the TinyASR FastAPI service: GET /health + POST /transcribe
    (multipart). Records what it received; the /transcribe answer carries
    the BabelGrade shape (text/segments/words/duration_s/wpm)."""
    PORT = 0
    _httpd = None
    TRANSCRIPT_REQS = []
    HEALTH_HITS = 0

    class _H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, obj, status=200, ctype="application/json"):
            body = json.dumps(obj).encode() if ctype == "application/json" \
                else obj
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path.rstrip("/") == "/health":
                TinyASRMock.HEALTH_HITS += 1
                return self._send({"available": True, "engines": ["fr-de"]})
            return self._send({"error": "not found"}, 404)

        def do_POST(self):
            if self.path.rstrip("/") != "/transcribe":
                return self._send({"detail": "not found"}, 404)
            n = int(self.headers.get("Content-Length", 0))
            raw = self.rfile.read(n)
            ct = self.headers.get("Content-Type", "")
            TinyASRMock.TRANSCRIPT_REQS.append({
                "path": self.path, "ctype": ct, "bytes": len(raw),
                "has_language_field": b'name="language"' in raw,
                "has_file_field": b'name="file"' in raw,
            })
            return self._send({
                "text": "bonjour le monde",
                "language": "fr",
                "language_probability": 0.99,
                "duration_s": 4.0,
                "elapsed_s": 0.1,
                "word_count": 3,
                "wpm": 45.0,
                "words": [
                    {"w": "bonjour", "start": 0.1, "end": 0.6, "prob": 1.0},
                    {"w": "le", "start": 0.7, "end": 0.8},
                    {"w": "monde.", "start": 0.9, "end": 1.4},
                ],
                "segments": [{"start": 0.1, "end": 1.4,
                              "text": "bonjour le monde."}],
                "engine": "tinyasr", "model": "fr-de",
            })

    @classmethod
    def start(cls):
        cls._httpd = ThreadingHTTPServer(("127.0.0.1", 0), cls._H)
        cls.PORT = cls._httpd.server_address[1]
        threading.Thread(target=cls._httpd.serve_forever,
                         daemon=True).start()
        return cls

    @classmethod
    def base_url(cls):
        return "http://127.0.0.1:%d" % cls.PORT

    @classmethod
    def stop(cls):
        if cls._httpd:
            try:
                cls._httpd.shutdown()
                cls._httpd.server_close()
            except Exception:
                pass


mock = TinyASRMock.start()
MOCK_URL = mock.base_url()
BAD_URL = "http://127.0.0.1:1"          # unreachable (port 1)

# a tiny audio file standing in for an upload
AUDIO = TMP / "oral.ogg"
AUDIO.write_bytes(b"\x00" * 64)


def _db_get(key):
    return db.get_setting(key)


def _clear():
    for k in (asr.ENGINE_SETTING_KEY, asr.URL_SETTING_KEY):
        with db.db_tx() as c:
            c.execute("DELETE FROM settings WHERE key=?", (k,))
            c.commit()


# ------------------------------------------------------------- resolution
# --- built-in default: whisper ---
_clear()
a = asr.resolve()
check("default engine is whisper", a["id"] == "whisper", str(a))
check("default source is builtin", a["source"] == "builtin")
check("default URL = built-in", a["tinyasr_url"] == asr.DEFAULT_TINYASR_URL)

# --- db.settings override (in-app selector) ---
asr.set_engine("tinyasr")
check("set_engine stores the setting",
      _db_get(asr.ENGINE_SETTING_KEY) == "tinyasr")
a = asr.resolve()
check("tinyasr active from setting", a["id"] == "tinyasr"
      and a["source"] == "setting", str(a))
lst = asr.list_engines()
check("list_engines: two engines, tinyasr active",
      [e["id"] for e in lst] == ["whisper", "tinyasr"]
      and lst[1]["is_active"] and lst[0]["is_active"] is False)
check("list_engines: tinyasr entry carries the url",
      lst[1].get("url") == asr.DEFAULT_TINYASR_URL)
asr.set_engine(None)
check("set_engine(None) clears the setting",
      _db_get(asr.ENGINE_SETTING_KEY) is None)
check("after clear, back to built-in whisper", asr.resolve()["id"] == "whisper")

# --- URL setting ---
asr.set_url(MOCK_URL + "/")
check("set_url strips trailing slash",
      _db_get(asr.URL_SETTING_KEY) == MOCK_URL)
check("url visible in resolve()", asr.resolve()["tinyasr_url"] == MOCK_URL)
asr.set_url(None)
check("set_url(None) clears", _db_get(asr.URL_SETTING_KEY) is None)

# --- env override wins ---
os.environ["BABELGRADE_ASR_ENGINE"] = "tinyasr"
os.environ["BABELGRADE_TINYASR_URL"] = MOCK_URL
a = asr.resolve()
check("env engine wins", a["id"] == "tinyasr" and a["source"] == "env", str(a))
check("env url wins", a["tinyasr_url"] == MOCK_URL)
os.environ.pop("BABELGRADE_ASR_ENGINE", None)
os.environ.pop("BABELGRADE_TINYASR_URL", None)

# ------------------------------------------------------------- dispatch
# --- whisper engine: monkeypatch the local worker (no model in CI) ---
class _FakeWhisper:
    calls = []
    @staticmethod
    def transcribe(path, language="en"):
        _FakeWhisper.calls.append((path, language))
        return {"text": "local whisper text", "language": "en",
                "language_probability": 1.0, "duration_s": 1.0,
                "elapsed_s": 0.1, "word_count": 4, "wpm": 240.0,
                "words": [{"w": "a", "start": 0, "end": 0.1, "prob": 1.0}],
                "segments": [{"start": 0, "end": 1.0, "text": "a b c d"}]}

asr._whisper = _FakeWhisper
clear_state = asr.resolve()["id"]
out = asr.transcribe(str(AUDIO), "en")
check("whisper dispatch reaches the local worker",
      _FakeWhisper.calls == [(str(AUDIO), "en")])
check("whisper dispatch returns the worker's transcript",
      out["text"] == "local whisper text")
asr._whisper = whisper_mod   # restore

# --- tinyasr engine: real HTTP to the mock service ---
asr.set_engine("tinyasr")
asr.set_url(MOCK_URL)
n_reqs = len(TinyASRMock.TRANSCRIPT_REQS)
out = asr.transcribe(str(AUDIO), "fr")
check("tinyasr dispatch hit the service",
      len(TinyASRMock.TRANSCRIPT_REQS) == n_reqs + 1)
req = TinyASRMock.TRANSCRIPT_REQS[-1]
check("request is a multipart with file + language fields",
      req["ctype"].startswith("multipart/form-data")
      and req["has_file_field"] and req["has_language_field"])
check("normalized text", out["text"] == "bonjour le monde")
check("normalized language", out["language"] == "fr")
check("normalized duration_s", out["duration_s"] == 4.0)
check("normalized words (3, prob backfilled)",
      len(out["words"]) == 3 and out["words"][0]["prob"] == 1.0
      and out["words"][1]["prob"] == 1.0)
check("normalized segments",
      out["segments"] == [{"start": 0.1, "end": 1.4,
                           "text": "bonjour le monde."}])
check("engine + model reported", out["engine"] == "tinyasr"
      and out["model"] == "fr-de")
check("elapsed_s present", isinstance(out["elapsed_s"], (int, float)))

# --- tinyasr unreachable -> RuntimeError with an actionable message ---
asr.set_url(BAD_URL)
try:
    asr.transcribe(str(AUDIO), "fr")
    check("unreachable tinyasr raises", False)
except RuntimeError as e:
    msg = str(e)
    check("unreachable tinyasr raises", True)
    check("error mentions the URL", BAD_URL in msg, msg[:80])
except Exception as e:
    check("unreachable tinyasr raises RuntimeError (got %s)"
          % type(e).__name__, False)

# --- missing file: FileNotFoundError, not a service call ---
n_reqs = len(TinyASRMock.TRANSCRIPT_REQS)
try:
    asr.transcribe(str(TMP / "nope.ogg"), "fr")
    check("missing file raises FileNotFoundError", False)
except FileNotFoundError:
    check("missing file raises FileNotFoundError", True)
check("missing file did not hit the service",
      len(TinyASRMock.TRANSCRIPT_REQS) == n_reqs)
asr.set_url(MOCK_URL)

# ---------------------------------------------------------------- health
h = asr.health()
check("active=tinyasr: health probes the service", h["ok"] is True
      and h["engine"] == "tinyasr" and h.get("engines_loaded") == ["fr-de"])
asr.set_engine("whisper")
h = asr.health()
check("active=whisper: health = local lazy status",
      h["engine"] == "whisper" and h.get("local") is True
      and h["ok"] in (True, False))
asr.set_url(BAD_URL)
asr.set_engine("tinyasr")
h = asr.health()
check("unreachable: health ok=False with error", h["ok"] is False
      and "error" in h)
asr.set_url(MOCK_URL)
asr.set_engine(None)

# ---------------------------------------------------------------- routes
# the /api/jobs/* surface is behind the auth gate: register the first user
# (cookie session) then hit the endpoints through that client.
client.post("/api/auth/register",
            json={"username": "tibo", "password": "tibo-test-pw-1"})
check("test user registered", client.cookies.get("session") is not None
      or len(client.cookies) > 0)

# --- GET /api/jobs/asr ---
r = client.get("/api/jobs/asr")
check("GET /api/jobs/asr: 200", r.status_code == 200, str(r.status_code))
d = r.json()
check("GET: engines list + default + env_overridden + health",
      set(d) >= {"engines", "default", "env_overridden", "health"}
      and d["default"]["id"] == "whisper"
      and d["env_overridden"] is False)

# --- POST /api/jobs/asr (switch to tinyasr) ---
r = client.post("/api/jobs/asr", json={"engine": "tinyasr"})
check("POST /api/jobs/asr tinyasr: 200", r.status_code == 200)
check("POST: active engine flipped", r.json()["default"]["id"] == "tinyasr")
check("POST: persisted in db.settings",
      _db_get(asr.ENGINE_SETTING_KEY) == "tinyasr")
check("POST: health now probes tinyasr",
      r.json()["health"]["engine"] == "tinyasr")

# --- POST /api/jobs/asr with a bad engine -> 422 ---
r = client.post("/api/jobs/asr", json={"engine": "gpt-4o"})
check("POST bad engine: 422", r.status_code == 422)
check("POST bad engine: state untouched",
      _db_get(asr.ENGINE_SETTING_KEY) == "tinyasr")

# --- POST /api/jobs/asr with null -> clear (back to built-in whisper) ---
r = client.post("/api/jobs/asr", json={"engine": None})
check("POST null engine: 200", r.status_code == 200)
check("POST null: back to whisper", r.json()["default"]["id"] == "whisper")
check("POST null: setting cleared",
      _db_get(asr.ENGINE_SETTING_KEY) is None)

# --- POST /api/jobs/asr/url ---
r = client.post("/api/jobs/asr/url", json={"url": MOCK_URL})
check("POST url: 200 + stripped", r.status_code == 200
      and r.json()["default"]["tinyasr_url"] == MOCK_URL)
check("POST url: persisted", _db_get(asr.URL_SETTING_KEY) == MOCK_URL)
r = client.post("/api/jobs/asr/url", json={"url": "not-a-url"})
check("POST bad url: 422", r.status_code == 422)
r = client.post("/api/jobs/asr/url", json={"url": None})
check("POST null url: reset to built-in default",
      r.json()["default"]["tinyasr_url"] == asr.DEFAULT_TINYASR_URL
      and _db_get(asr.URL_SETTING_KEY) is None)

# --- /api/jobs/asr is NOT swallowed by /api/jobs/{job_id} ---
r = client.get("/api/jobs/1234")
check("int job id still resolves (no route collision)",
      r.status_code in (200, 404))

# --- /api/health now reports the active ASR engine ---
r = client.get("/api/health")
check("/api/health: whisper.engine = active engine",
      r.status_code == 200 and r.json()["whisper"]["engine"] == "whisper")

# ---------------------------------------------------------------- summary
mock.stop()
fails = [n for n, ok in RESULTS if not ok]
print("\n%d/%d checks passed" % (len(RESULTS) - len(fails), len(RESULTS)))
if fails:
    print("FAILED:", fails)
    sys.exit(1)
print("OK")
