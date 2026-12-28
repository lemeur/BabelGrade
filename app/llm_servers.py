"""Named LLM server profiles for the workers (2026-12-09).

A local deployment can define several OpenAI-compatible LLM backends in
``data/llm_servers.json`` (gitignored — the repo ships only a placeholder
template, so real endpoints/credentials never get committed) and switch
which one the background jobs use, from the Jobs view or the API, with no
restart.

File shape::

    {
      "default": "sglang-local",
      "servers": {
        "sglang-local": {
          "name": "SGLang local (qwen3.8-27B)",
          "base_url": "http://127.0.0.1:8078/v1",
          "model": "qwen38-27b",
          "api_key": ""
        }
      }
    }

Resolution priority (checked on every LLM call, so the choice is switchable
at runtime and applies to the next job at the latest):

  1. explicit ``BABELGRADE_LLM_BASE`` / ``BABELGRADE_LLM_MODEL`` /
     ``BABELGRADE_LLM_API_KEY`` environment variables — keeps hermetic test
     suites and env-pinned deployments authoritative;
  2. the in-app default stored in ``db.settings`` (key ``llm_server``), set
     by the Jobs-view selector;
  3. the file's ``default`` entry;
  4. the first defined server;
  5. the built-in defaults (``llm_client.BASE_URL`` / ``MODEL``).

Profiles are re-read from disk on every resolution (the file is tiny; a
teacher may edit it between jobs without a restart).  A corrupt or missing
file degrades gracefully to the built-in defaults.
"""
import json
import os
import re
import threading
from pathlib import Path

from . import db
from .llm_client import API_KEY, BASE_URL, MODEL

PROFILE_FILE = Path(__file__).resolve().parent.parent / "data" / "llm_servers.json"

# db.settings key holding the active profile id ("" = follow the file).
SETTING_KEY = "llm_server"

# db.settings key holding a GLOBAL model override (applies to the active
# server whatever profile it is; env BABELGRADE_LLM_MODEL still wins).
MODEL_SETTING_KEY = "llm_model"

# profile ids: short, URL-safe, unique per deployment
_VALID_ID = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")

# read-only cache so the (small) file is parsed once per process, not once
# per LLM call; invalidated on mtime change (file is re-checked every read,
# so an external edit is picked up without a restart). RLock: the file
# editors (save_profile / delete_profile) hold it while _write_raw_file
# invalidates the cache under the SAME lock.
_lock = threading.RLock()
_cache: tuple[float, dict, str | None] | None = None


def _mtime() -> float:
    try:
        return PROFILE_FILE.stat().st_mtime
    except OSError:
        return -1.0


def _load_raw() -> tuple[dict, str | None]:
    """Parse the profile file. Returns (servers, default_id); both may be
    empty/None. Never raises."""
    global _cache
    mt = _mtime()
    with _lock:
        if _cache and _cache[0] == mt:
            return _cache[1], _cache[2]
    servers: dict = {}
    default_id: str | None = None
    try:
        raw = json.loads(PROFILE_FILE.read_text())
        if isinstance(raw, dict):
            defs = raw.get("servers")
            if isinstance(defs, dict):
                for pid, prof in defs.items():
                    if not isinstance(prof, dict):
                        continue
                    base = (prof.get("base_url") or "").strip()
                    model = (prof.get("model") or "").strip()
                    if not (base and model and _VALID_ID.match(pid)):
                        continue  # incomplete/invalid entry — skip, keep the rest
                    options = prof.get("options") or {}
                    if not isinstance(options, dict):
                        continue  # invalid options — skip this profile
                    servers[pid] = {
                        "id": pid,
                        "name": (prof.get("name") or pid).strip() or pid,
                        "base_url": base,
                        "model": model,
                        "api_key": (prof.get("api_key") or "").strip(),
                        "options": options,
                    }
            dflt = raw.get("default")
            if isinstance(dflt, str) and dflt in servers:
                default_id = dflt
    except Exception:
        servers, default_id = {}, None
    with _lock:
        _cache = (mt, servers, default_id)
    return servers, default_id


def list_profiles() -> list[dict]:
    """Sanitized profiles for the UI/API (api_key is never returned in
    clear — only whether one is set)."""
    servers, default_id = _load_raw()
    active = resolve()
    out = []
    for prof in servers.values():
        out.append({
            "id": prof["id"],
            "name": prof["name"],
            "base_url": prof["base_url"],
            "model": prof["model"],
            "has_api_key": bool(prof["api_key"]),
            "options": prof.get("options") or {},
            "is_active": active["id"] == prof["id"],
        })
    return out


def file_default() -> str | None:
    """The file's ``default`` id (informational; the effective default may
    be overridden by the in-app setting or env vars)."""
    return _load_raw()[1]


def _stored_setting(key: str) -> str | None:
    """Read a db.settings value, returning None on any DB error so a caller
    never blocks on the DB for a pure preference lookup."""
    try:
        v = db.get_setting(key)
    except Exception:
        return None
    return v or None


def resolve() -> dict:
    """The active LLM server as {id, name, base_url, model, api_key, source}.

    See the module docstring for the priority order. The env branch mirrors
    the pre-profile behavior of llm_client exactly, so hermetic suites that
    point BABELGRADE_LLM_BASE at a mock are unaffected by a local profile
    file."""
    env_base = os.environ.get("BABELGRADE_LLM_BASE")
    if env_base:
        return {"id": "env", "name": "Environment (BABELGRADE_LLM_*)",
                "base_url": env_base,
                "model": os.environ.get("BABELGRADE_LLM_MODEL") or MODEL,
                "api_key": os.environ.get("BABELGRADE_LLM_API_KEY") or API_KEY,
                "options": {},
                "source": "env"}
    # A GLOBAL model override (db.settings, set from the Jobs-view model
    # selector) applies to whichever profile is active. An explicit
    # BABELGRADE_LLM_MODEL (only reachable here when BASE is NOT pinned —
    # see the env branch above) still wins over the override.
    model_override = None
    if not os.environ.get("BABELGRADE_LLM_MODEL"):
        model_override = _stored_setting(MODEL_SETTING_KEY)
    servers, file_default = _load_raw()
    if servers:
        chosen = None
        stored = _stored_setting(SETTING_KEY)
        if stored and stored in servers:
            chosen, source = stored, "setting"
        else:
            chosen = file_default if file_default in servers else next(iter(servers))
            source = "file-default" if chosen == file_default else "first"
        prof = dict(servers[chosen])
        if model_override:
            prof["model"] = model_override
        return {**prof, "source": source}
    return {"id": None, "name": "Built-in default", "base_url": BASE_URL,
            "model": model_override or MODEL, "api_key": API_KEY,
            "options": {}, "source": "builtin"}


def model_override() -> str | None:
    """The stored GLOBAL model override (None = use the profile's model)."""
    return _stored_setting(MODEL_SETTING_KEY)


def set_model(model: str | None) -> dict:
    """Persist (or clear with None) the GLOBAL model override for the
    active server. ``model`` is a free-text model id (the UI feeds it from
    the server's /v1/models list, but any id the endpoint accepts is fine).
    Returns the current override + the effective resolve() for the UI to
    refresh from."""
    if model is not None:
        model = str(model).strip()
        if not model:
            model = None
    if model:
        db.set_setting(MODEL_SETTING_KEY, model)
    else:
        with db.db_tx() as c:
            c.execute(
                "DELETE FROM settings WHERE key=?", (MODEL_SETTING_KEY,))
            c.commit()
    return {"model_override": model, "default": resolve()}


def set_default(profile_id: str | None) -> dict:
    """Persist the in-app default (profile id, or None to follow the file).
    Validates against the current profile file when one exists."""
    servers, _ = _load_raw()
    if profile_id is not None:
        if not servers:
            raise ValueError("no LLM server profiles are defined "
                             f"(create {PROFILE_FILE} first)")
        if profile_id not in servers:
            raise ValueError(f"unknown LLM server profile '{profile_id}'")
        db.set_setting(SETTING_KEY, profile_id)
    else:
        # clear the override: delete the row (settings is a key/value table).
        # set_setting can't express "no value", so delete in a transaction.
        with db.db_tx() as c:
            c.execute(
                "DELETE FROM settings WHERE key=?", (SETTING_KEY,))
            c.commit()
    return {"default": profile_id}


# --------------------------------------------------------------- file edits
# (Settings UI, 2026-12-28: profiles are no longer hand-edited JSON — the
#  AI settings modal rewrites the file atomically, preserving unknown
#  top-level keys like the shipped "_comment".)

# option values the UI/API may store: JSON scalars only.
_OPTION_SCALARS = (str, int, float, bool)


def _read_raw_file() -> dict:
    """The profile file as a plain dict (unknown top-level keys preserved —
    the shipped template carries a "_comment"). Corrupt/missing → {}."""
    try:
        raw = json.loads(PROFILE_FILE.read_text())
        return raw if isinstance(raw, dict) else {}
    except Exception:
        return {}


def _write_raw_file(raw: dict) -> None:
    """Atomically write the profile file (temp + os.replace) and invalidate
    the read cache so the very next resolve() sees the new content."""
    global _cache
    PROFILE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = PROFILE_FILE.with_name(PROFILE_FILE.name + ".tmp")
    tmp.write_text(json.dumps(raw, indent=2, ensure_ascii=False) + "\n")
    os.replace(tmp, PROFILE_FILE)
    with _lock:
        _cache = None


def _validate_options(options: dict) -> dict:
    """Validate the profile's extra request fields. Protected keys
    (model/messages/stream) are REJECTED — BabelGrade keeps control of
    them (llm_client._request_options strips them anyway; erroring here
    is more honest for the editor)."""
    if not isinstance(options, dict):
        raise ValueError("options must be an object (key: value pairs)")
    out = {}
    for k, v in options.items():
        k = str(k).strip()
        if not k:
            raise ValueError("an option key is empty")
        if k in ("model", "messages", "stream"):
            raise ValueError(f"option '{k}' is reserved — BabelGrade "
                             "keeps control of it")
        if v is None or isinstance(v, _OPTION_SCALARS):
            out[k] = v
        else:
            raise ValueError(f"option '{k}' must be a string, number "
                             "or boolean")
        if isinstance(v, str) and not v.strip():
            raise ValueError(f"option '{k}' must not be empty")
    return out


def save_profile(profile_id: str, name: str, base_url: str, model: str,
                 api_key: str | None = None, clear_api_key: bool = False,
                 options: dict | None = None) -> dict:
    """Create or update ONE LLM server profile in the profile file.

    ``api_key`` semantics: non-empty → store it; empty/None → keep the
    existing key (or none for a new profile); ``clear_api_key=True`` →
    wipe the stored key. Raises ValueError on any validation failure —
    the file is left untouched (all-or-nothing)."""
    pid = (profile_id or "").strip()
    if not _VALID_ID.match(pid):
        raise ValueError("profile id must start with a letter or digit and "
                         "use only a-z 0-9 . _ - (max 64 chars)")
    base_url = (base_url or "").strip()
    if not base_url.startswith(("http://", "https://")):
        raise ValueError("base_url must be an http:// or https:// URL "
                         "(OpenAI-compatible, ending with /v1)")
    model = (model or "").strip()
    if not model:
        raise ValueError("model is required")
    clean_opts = _validate_options(options or {})

    with _lock:
        raw = _read_raw_file()
        servers = raw.get("servers")
        if not isinstance(servers, dict):
            servers = {}
            raw["servers"] = servers
        existing = servers.get(pid)
        if clear_api_key:
            key = ""
        elif api_key is not None and str(api_key).strip():
            key = str(api_key).strip()
        else:
            key = ((existing or {}).get("api_key") or "").strip()
        entry = {
            "name": (name or pid).strip() or pid,
            "base_url": base_url,
            "model": model,
            "api_key": key,
        }
        if clean_opts:
            entry["options"] = clean_opts
        servers[pid] = entry
        # a brand-new profile becomes the file default when no file default
        # exists yet (first profile on the box = the one to use); an edit
        # never moves the file default.
        if raw.get("default") not in servers:
            raw["default"] = pid if pid in servers else next(
                iter(servers), None)
        if raw.get("default") is None and servers:
            raw["default"] = next(iter(servers))
        _write_raw_file(raw)
    # resolve()/list_profiles() re-read the file under the same lock —
    # compute the response AFTER releasing it.
    return {"default": resolve(), "servers": list_profiles()}


def delete_profile(profile_id: str) -> dict:
    """Remove ONE LLM server profile from the profile file. If it was the
    in-app active choice (db.settings), that override is cleared so the
    workers fall back to the file default / first profile."""
    pid = (profile_id or "").strip()
    with _lock:
        raw = _read_raw_file()
        servers = raw.get("servers")
        if not isinstance(servers, dict) or pid not in servers:
            raise ValueError(f"unknown LLM server profile '{pid}'")
        del servers[pid]
        if raw.get("default") == pid:
            raw["default"] = next(iter(servers), None)
            if raw["default"] is None:
                raw.pop("default", None)
        _write_raw_file(raw)
    if _stored_setting(SETTING_KEY) == pid:
        with db.db_tx() as c:
            c.execute("DELETE FROM settings WHERE key=?", (SETTING_KEY,))
            c.commit()
    return {"default": resolve(), "servers": list_profiles()}


def health(profile_id: str | None = None) -> dict:
    """GET /v1/models probe of one profile (or the active server when
    profile_id is None). The active-server variant is what /api/health uses."""
    import urllib.request
    if profile_id is None:
        srv = resolve()
    else:
        servers, _ = _load_raw()
        if profile_id not in servers:
            return {"ok": False, "error": f"unknown profile '{profile_id}'",
                    "profile": profile_id}
        srv = servers[profile_id]
    base = srv["base_url"].removesuffix("/v1")
    try:
        req = urllib.request.Request(base + "/v1/models")
        if srv["api_key"]:
            req.add_header("Authorization", f"Bearer {srv['api_key']}")
        with urllib.request.urlopen(req, timeout=8) as r:
            models = json.load(r).get("data", [])
        return {"ok": True, "model": srv["model"],
                "models": [m.get("id") for m in models],
                "base_url": srv["base_url"], "profile": srv["id"]}
    except Exception as e:
        return {"ok": False, "error": str(e), "base_url": srv["base_url"],
                "profile": srv["id"]}
