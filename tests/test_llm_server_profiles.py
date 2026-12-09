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

mock = mms.MockLLMServer().start()
BAD_BASE = "http://127.0.0.1:1/v1"  # unreachable (port 1)

TMP = Path(tempfile.mkdtemp(prefix="elt_llmservers_"))
import app.db as db
db.DB_PATH = TMP / "test.db"           # temp DB, BEFORE app.main boots it

import app.main as app_main             # noqa: F401  (boots init_db)
from fastapi.testclient import TestClient
from app import llm_servers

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

mock.stop()

passed = sum(1 for _, ok in RESULTS if ok)
print()
print(f"{passed}/{len(RESULTS)} checks passed")
print("ALL PASS" if passed == len(RESULTS) else "SOME FAILED")
sys.exit(0 if passed == len(RESULTS) else 1)
