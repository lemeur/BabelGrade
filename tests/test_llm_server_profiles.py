"""In-process suite for the named LLM server profiles (2026-12-09).

Covers the new /api/jobs/llm-servers surface and the resolution chain:
  profile file  <  db setting (Jobs-view selector)  <  BABELGRADE_LLM_* env.

Hermetic: points llm_servers.PROFILE_FILE at a throwaway file (one profile
aimed at the in-process mock, one at an unreachable address), the temp DB via
db.DB_PATH, and never touches the real data/llm_servers.json.

Run:  python3 tests/test_llm_server_profiles.py
"""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

PROJ = str(Path(__file__).resolve().parent.parent)
sys.path.insert(0, PROJ)
sys.path.insert(0, PROJ + "/tests")

import mock_llm_server as mms

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading


class KeyGate:
    """Minimal OpenAI-compatible mock that (a) REQUIRES a Bearer token on
    every endpoint and (b) ECHOES the chat-completions request body, so the
    suite can verify what the LLM client actually sends (options merge,
    protected keys) and can serve a 401 detail for the error-path check."""
    KEY = "k123"
    PORT = 0
    LAST_BODY = None
    MODELS_AUTH_SEEN = []
    _httpd = None

    class _H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, obj, status=200):
            body = json.dumps(obj).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _authed(self):
            return (self.headers.get("Authorization") or "") == "Bearer " + KeyGate.KEY

        def do_GET(self):
            if self.path.rstrip("/").endswith("/v1/models") or self.path == "/v1/models":
                KeyGate.MODELS_AUTH_SEEN.append(
                    self.headers.get("Authorization"))
                if not self._authed():
                    return self._send({"error": "missing API key"}, 401)
                return self._send({"data": [{"id": "mock-llm"}]})
            return self._send({"error": "not found"}, 404)

        def do_POST(self):
            if not self.path.rstrip("/").endswith("/v1/chat/completions"):
                return self._send({"error": "not found"}, 404)
            n = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(n).decode("utf-8"))
            KeyGate.LAST_BODY = body
            if not self._authed():
                return self._send(
                    {"error": {"message": "invalid api key: 401"}}, 401)
            return self._send({"id": "chatcmpl-gate", "object": "chat.completion",
                               "choices": [{"message": {"role": "assistant",
                                                       "content": "OK"},
                                            "finish_reason": "stop"}]})

    @classmethod
    def start(cls):
        cls._httpd = ThreadingHTTPServer(("127.0.0.1", 0), cls._H)
        cls.PORT = cls._httpd.server_address[1]
        threading.Thread(target=cls._httpd.serve_forever, daemon=True).start()
        return cls

    @classmethod
    def base_url(cls):
        return "http://127.0.0.1:%d/v1" % cls.PORT

    @classmethod
    def stop(cls):
        if cls._httpd:
            try:
                cls._httpd.shutdown()
                cls._httpd.server_close()
            except Exception:
                pass


mock = mms.MockLLMServer().start()
key = KeyGate.start()
BAD_BASE = "http://127.0.0.1:1/v1"  # unreachable (port 1)

TMP = Path(tempfile.mkdtemp(prefix="elt_llmservers_"))
import app.db as db
db.DB_PATH = TMP / "test.db"           # temp DB, BEFORE app.main boots it

import app.main as app_main             # noqa: F401  (boots init_db)
from fastapi.testclient import TestClient
from app import llm_servers, llm_client

app = app_main.app

# Redirect the profile file to a throwaway so the test NEVER touches the
# real data/llm_servers.json (which holds tibo's local endpoints).
llm_servers.PROFILE_FILE = TMP / "llm_servers.json"

RESULTS = []
def check(name, cond, extra=""):
    RESULTS.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name
          + (f"  [{extra}]" if extra and not cond else ""))


def write_profile_file(servers: dict, default, mtime: float):
    """Write the throwaway profile file with a DISTINCT mtime so the
    llm_servers read-cache (keyed on mtime) reloads it."""
    llm_servers.PROFILE_FILE.write_text(
        json.dumps({"default": default, "servers": servers}))
    os.utime(llm_servers.PROFILE_FILE, (mtime, mtime))


with TestClient(app) as client:
    # first user on the fresh temp DB
    r = client.post("/api/auth/register",
                    json={"username": "tibo", "password": "pw-12345678"})
    check("register first user", r.status_code == 200, r.text[:120])

    # two profiles: mock (reachable) + bad (unreachable)
    T0 = time.time() + 1000
    write_profile_file({
        "mock": {"name": "Mock LLM", "base_url": mock.base_url,
                 "model": "mock-llm", "api_key": ""},
        "bad": {"name": "Unreachable", "base_url": BAD_BASE,
                "model": "nope", "api_key": ""},
    }, "mock", T0)

    # ---------------------------------------------------------------- GET
    r = client.get("/api/jobs/llm-servers")
    check("GET llm-servers 200 (route not swallowed by /api/jobs/{job_id})",
          r.status_code == 200, r.text[:200])
    body = r.json()
    check("GET lists both profiles",
          [s["id"] for s in body["servers"]] == ["mock", "bad"],
          json.dumps(body.get("servers")))
    check("GET: file default is active", body["default"]["id"] == "mock"
          and body["default"]["source"] == "file-default",
          json.dumps(body["default"]))
    check("GET: is_active flag on the mock profile only",
          [s["id"] for s in body["servers"] if s["is_active"]] == ["mock"])
    check("GET: api_key never leaked (has_api_key only)",
          all("api_key" not in s for s in body["servers"])
          and all("has_api_key" in s for s in body["servers"]))

    # ---------------------------------------------------------------- POST
    r = client.post("/api/jobs/llm-servers",
                    json={"default": "bad"})
    check("POST switches default to 'bad'", r.status_code == 200
          and r.json()["default"]["id"] == "bad"
          and r.json()["default"]["source"] == "setting", r.text[:200])

    r = client.get("/api/jobs/llm-servers")
    check("GET reflects the new default",
          r.json()["default"]["id"] == "bad"
          and [s["id"] for s in r.json()["servers"] if s["is_active"]]
          == ["bad"], r.text[:200])

    # back to the file default
    r = client.post("/api/jobs/llm-servers", json={"default": None})
    check("POST null restores the file default", r.status_code == 200
          and r.json()["default"]["source"] == "file-default"
          and r.json()["default"]["id"] == "mock", r.text[:200])

    # invalid inputs
    r = client.post("/api/jobs/llm-servers", json={"default": "nullepart"})
    check("POST unknown profile -> 422", r.status_code == 422, str(r.status_code))
    r = client.post("/api/jobs/llm-servers", json={"default": 7})
    check("POST non-string profile -> 422", r.status_code == 422,
          str(r.status_code))

    # ---------------------------------------------------------------- probes
    r = client.post("/api/jobs/llm-servers/mock/probe")
    check("probe mock profile -> ok", r.status_code == 200
          and r.json()["ok"] is True and "mock-llm" in r.json()["models"],
          r.text[:200])
    r = client.post("/api/jobs/llm-servers/bad/probe")
    check("probe unreachable profile -> ok:false", r.status_code == 200
          and r.json()["ok"] is False and r.json().get("error"),
          r.text[:200])

    # ---------------------------------------------------------------- health
    r = client.get("/api/health")
    llm = r.json().get("llm") or {}
    check("/api/health probes the ACTIVE profile (mock)",
          r.status_code == 200 and llm.get("ok") is True
          and llm.get("profile") == "mock", json.dumps(llm)[:200])

    # ---------------------------------------------------------------- no profiles
    T1 = time.time() + 2000
    llm_servers.PROFILE_FILE.write_text("not json at all")
    os.utime(llm_servers.PROFILE_FILE, (T1, T1))
    r = client.get("/api/jobs/llm-servers")
    check("corrupt profile file -> empty servers, built-in default",
          r.status_code == 200 and r.json()["servers"] == []
          and r.json()["default"]["source"] == "builtin", r.text[:200])
    r = client.post("/api/jobs/llm-servers", json={"default": "mock"})
    check("POST default with no profiles -> 422", r.status_code == 422,
          str(r.status_code))

    # ---------------------------------------------------------------- env wins
    os.environ["BABELGRADE_LLM_BASE"] = mock.base_url
    os.environ["BABELGRADE_LLM_MODEL"] = "mock-llm"
    r = client.get("/api/jobs/llm-servers")
    check("env override beats the file (env_overridden)",
          r.status_code == 200 and r.json()["env_overridden"] is True
          and r.json()["default"]["source"] == "env", r.text[:200])
    r = client.get("/api/health")
    check("/api/health under env override still reaches the mock",
          r.status_code == 200 and (r.json().get("llm") or {}).get("ok") is True,
          json.dumps(r.json().get("llm"))[:200])
    del os.environ["BABELGRADE_LLM_BASE"]
    del os.environ["BABELGRADE_LLM_MODEL"]

    # ---------------------------------------------------------- model override
    # the "no profiles" section left the throwaway file corrupt — restore it
    # (distinct mtime so the read-cache reloads) so the override checks run
    # against the mock/bad profiles again.
    write_profile_file({
        "mock": {"name": "Mock LLM", "base_url": mock.base_url,
                 "model": "mock-llm", "api_key": ""},
        "bad": {"name": "Unreachable", "base_url": BAD_BASE,
                "model": "nope", "api_key": ""},
    }, "mock", time.time() + 3000)

    r = client.get("/api/jobs/llm-servers")
    check("GET: model_override is null at start",
          r.status_code == 200 and r.json()["model_override"] is None,
          r.text[:200])

    r = client.post("/api/jobs/llm-servers/model", json={"model": " "})
    check("POST model: whitespace -> treated as clear",
          r.status_code == 200 and r.json()["model_override"] is None
          and r.json()["default"]["model"] == "mock-llm", r.text[:200])

    r = client.post("/api/jobs/llm-servers/model", json={"model": 42})
    check("POST model: non-string -> 422", r.status_code == 422,
          str(r.status_code))

    r = client.post("/api/jobs/llm-servers/model",
                    json={"model": "mock-llm-v2"})
    check("POST model: sets the global override",
          r.status_code == 200 and r.json()["model_override"]
          == "mock-llm-v2"
          and r.json()["default"]["model"] == "mock-llm-v2", r.text[:200])

    r = client.get("/api/jobs/llm-servers")
    check("GET: override persisted + effective model on the active profile",
          r.json()["model_override"] == "mock-llm-v2"
          and r.json()["default"]["model"] == "mock-llm-v2"
          and r.json()["default"]["id"] == "mock", r.text[:200])

    # the override is GLOBAL: survives switching the active profile
    r = client.post("/api/jobs/llm-servers", json={"default": "bad"})
    check("POST switch profile keeps the model override",
          r.status_code == 200 and r.json()["default"]["id"] == "bad"
          and r.json()["default"]["model"] == "mock-llm-v2", r.text[:200])
    r = client.post("/api/jobs/llm-servers", json={"default": None})
    check("POST null profile back to mock, override still active",
          r.status_code == 200 and r.json()["default"]["id"] == "mock"
          and r.json()["default"]["model"] == "mock-llm-v2", r.text[:200])

    # env BABELGRADE_LLM_MODEL beats the stored override
    os.environ["BABELGRADE_LLM_BASE"] = mock.base_url
    os.environ["BABELGRADE_LLM_MODEL"] = "env-model"
    r = client.get("/api/jobs/llm-servers")
    check("env BABELGRADE_LLM_MODEL wins over the stored override",
          r.json()["default"]["source"] == "env"
          and r.json()["default"]["model"] == "env-model"
          and r.json()["model_override"] == "mock-llm-v2", r.text[:200])
    del os.environ["BABELGRADE_LLM_BASE"]
    del os.environ["BABELGRADE_LLM_MODEL"]
    r = client.get("/api/jobs/llm-servers")
    check("env removed: stored override applies again",
          r.json()["default"]["model"] == "mock-llm-v2", r.text[:200])

    r = client.post("/api/jobs/llm-servers/model", json={"model": None})
    check("POST model null: override cleared, profile model back",
          r.status_code == 200 and r.json()["model_override"] is None
          and r.json()["default"]["model"] == "mock-llm", r.text[:200])


    # ============================================================ profile options
    # NOTE: the "no profiles" section above left the throwaway file corrupt —
    # restore clean profiles (distinct mtime so the read-cache reloads) before
    # exercising the options contract.
    T2 = time.time() + 4000
    write_profile_file({
        "mock": {"name": "Mock LLM", "base_url": mock.base_url,
                 "model": "mock-llm", "api_key": ""},
        "bad": {"name": "Unreachable", "base_url": BAD_BASE,
                "model": "nope", "api_key": ""},
    }, "mock", T2)

    # generic per-profile options: merged into the chat-completions body;
    # model/messages/stream stay protected. Invalid options skip the profile.
    T2b = time.time() + 4500
    write_profile_file({
        "mock": {"name": "Mock LLM", "base_url": mock.base_url,
                 "model": "mock-llm", "api_key": "",
                 "options": {"reasoning_effort": "none",
                             "stream": False, "model": "hijack"}},
        "bad": {"name": "Unreachable", "base_url": BAD_BASE,
                "model": "nope", "api_key": ""},
        "broken": {"name": "Broken", "base_url": mock.base_url,
                   "model": "mock-llm", "api_key": "",
                   "options": "not-a-dict"},
    }, "mock", T2)

    r = client.get("/api/jobs/llm-servers")
    body = r.json()
    check("GET: profile options surfaced, invalid-options profile skipped",
          [s["id"] for s in body["servers"]] == ["mock", "bad"]
          and body["servers"][0]["options"].get("reasoning_effort") == "none",
          json.dumps(body.get("servers")))

    # options merge into the chat body via the PROFILE path (no env override,
    # so resolve() picks the file-default profile carrying the options);
    # protected keys are NOT overridden by the options object.
    mms.REQUEST_LOG.clear()
    llm_client.chat([{"role": "user", "content": "ping"}],
                    temperature=0.1, max_tokens=100, timeout=10)
    lb = mms.REQUEST_LOG[-1] if mms.REQUEST_LOG else None
    check("options merged into the request body",
          lb is not None and lb.get("reasoning_effort") == "none",
          json.dumps(lb) if lb else "no body captured")
    check("model/messages/stream stay protected against options",
          lb is not None and lb.get("model") == "mock-llm"
          and lb.get("stream") is False and isinstance(lb.get("messages"), list),
          json.dumps({k: lb.get(k) for k in ("model", "stream")} if lb else {}))

    # env override carries options:{} (no profile options leak into env mode)
    os.environ["BABELGRADE_LLM_BASE"] = key.base_url()
    os.environ["BABELGRADE_LLM_MODEL"] = "mock-llm"
    srv = llm_client._active_server()
    check("env override carries options:{}", srv.get("options") == {},
          json.dumps(srv.get("options")))
    del os.environ["BABELGRADE_LLM_BASE"]
    del os.environ["BABELGRADE_LLM_MODEL"]

    # ------------------------------------------------------------- health auth
    # A profile that REQUIRES a Bearer token: /api/health must authenticate
    # (pre-fix it probed with an empty header -> ok:false even though chat works).
    T3 = time.time() + 5000
    write_profile_file({
        "keygate": {"name": "Key Gate",
                    "base_url": key.base_url(), "model": "mock-llm",
                    "api_key": key.KEY},
    }, "keygate", T3)
    key.MODELS_AUTH_SEEN.clear()
    r = client.get("/api/health")
    llm = r.json().get("llm") or {}
    check("/api/health authenticates a key-gated profile",
          llm.get("ok") is True and llm.get("profile") == "keygate",
          json.dumps(llm)[:200])
    check("health probe carried the Authorization header",
          key.MODELS_AUTH_SEEN
          and key.MODELS_AUTH_SEEN[-1] == "Bearer " + key.KEY,
          str(key.MODELS_AUTH_SEEN[-3:]))

    # ------------------------------------------------------- HTTP error detail
    # Wrong key on the active profile -> the client must surface the server's
    # 401 detail (not a bare "HTTP Error 401: Unauthorized").
    T4 = time.time() + 6000
    write_profile_file({
        "keygate": {"name": "Key Gate",
                    "base_url": key.base_url(), "model": "mock-llm",
                    "api_key": "wrong-key"},
    }, "keygate", T4)
    err = None
    try:
        llm_client.chat([{"role": "user", "content": "ping"}],
                        temperature=0.1, max_tokens=100, timeout=10)
    except Exception as e:
        err = str(e)
    check("chat surfaces the server's HTTP error detail",
          err is not None and "invalid api key: 401" in err
          and "HTTP 401" in err, str(err)[:200])

    # restore the clean profiles (distinct mtime -> read-cache reload)
    write_profile_file({
        "mock": {"name": "Mock LLM", "base_url": mock.base_url,
                 "model": "mock-llm", "api_key": ""},
        "bad": {"name": "Unreachable", "base_url": BAD_BASE,
                "model": "nope", "api_key": ""},
    }, "mock", time.time() + 7000)

mock.stop()
key.stop()

passed = sum(1 for _, ok in RESULTS if ok)
print()
print(f"{passed}/{len(RESULTS)} checks passed")
print("ALL PASS" if passed == len(RESULTS) else "SOME FAILED")
sys.exit(0 if passed == len(RESULTS) else 1)
