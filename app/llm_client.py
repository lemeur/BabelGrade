"""LLM client for the BabelGrade.

Targets the SGLang OpenAI-compatible endpoint that serves qwen38-27b.
- chat_json: non-streaming call, best-effort JSON extraction
- stream_chat: server-sent-events generator for live UI display

Logging (2026-12-07, "A"): every non-trivial LLM event (retries, timeouts,
per-attempt duration, token counts) is written to data/app.log under the
``elt.llm`` logger, with a ``context`` string (usually ``"job 395 analyze"``)
so a failed job's LLM history is reconstructable in a single grep.
"""
import json
import logging
import os
import re
import time
import urllib.error
import urllib.request

BASE_URL = os.environ.get("BABELGRADE_LLM_BASE", "http://127.0.0.1:8078/v1")
MODEL = os.environ.get("BABELGRADE_LLM_MODEL", "qwen38-27b")
API_KEY = os.environ.get("BABELGRADE_LLM_API_KEY", "")

# c1 (2026-12-07): 600 s -> 900 s.  A max_tokens=10000 + thinking_budget=4000
# analyze call under GPU contention can legitimately need >600 s; the batch
# of 3 concurrent analyze jobs on 2026-12-06 all hit the 600 s limit and
# marked 'error'.  Override with BABELGRADE_LLM_TIMEOUT (seconds).
_TIMEOUT = int(os.environ.get("BABELGRADE_LLM_TIMEOUT", "900"))
_MAX_RETRIES = 3

logger = logging.getLogger("elt.llm")


def _active_server() -> tuple[str, str, str]:
    """Resolve the active LLM backend at call time -> (base_url, model, api_key).

    Priority (see ``llm_servers`` for the full chain):
      1. explicit ``BABELGRADE_LLM_*`` env vars — authoritative, so hermetic
         test suites that pin ``BABELGRADE_LLM_BASE`` to a mock are unaffected
         by a local ``data/llm_servers.json``;
      2. the in-app default (db setting) > the file's ``default`` > first
         profile;
      3. the built-in module defaults (``BASE_URL``/``MODEL``/``API_KEY``).

    ``llm_servers`` is imported lazily so there is no import cycle (it imports
    the module-level defaults from here)."""
    env_base = os.environ.get("BABELGRADE_LLM_BASE")
    if env_base:
        return (env_base,
                os.environ.get("BABELGRADE_LLM_MODEL") or MODEL,
                os.environ.get("BABELGRADE_LLM_API_KEY") or API_KEY)
    try:
        from . import llm_servers
        srv = llm_servers.resolve()
        return (srv["base_url"], srv["model"], srv["api_key"])
    except Exception:
        return (BASE_URL, MODEL, API_KEY)


def _post(path: str, body: dict, timeout: int = _TIMEOUT) -> dict:
    base, _model, key = _active_server()
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    req = urllib.request.Request(
        base + path, data=json.dumps(body).encode(), headers=headers,
        method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def _post_stream(path: str, body: dict, timeout: int = _TIMEOUT):
    """Yield raw SSE lines. Caller closes the response."""
    base, _model, key = _active_server()
    headers = {"Content-Type": "application/json", "Accept": "text/event-stream"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    req = urllib.request.Request(
        base + path, data=json.dumps(body).encode(), headers=headers, method="POST")
    return urllib.request.urlopen(req, timeout=timeout)


def extract_json(text: str):
    """Best-effort: pull the first JSON object/array from a model reply."""
    if not text:
        return None
    text = text.strip()
    # strip code fences
    m = re.search(r"```(?:json)?\s*(.+)```", text, re.S)
    candidates = [m.group(1).strip()] if m else []
    candidates.append(text)
    for cand in candidates:
        try:
            return json.loads(cand)
        except Exception:
            pass
    # brace/bracket balancing scan
    for opener, closer in (("{", "}"), ("[", "]")):
        start = cand.find(opener)
        depth = 0
        for i in range(start, len(cand)):
            ch = cand[i]
            if ch == opener:
                depth += 1
            elif ch == closer:
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(cand[start:i + 1])
                    except Exception:
                        break
        cand = text
    return None


def chat(messages: list[dict], *, temperature: float = 0.1,
         max_tokens: int = 2000, timeout: int = _TIMEOUT,
         thinking_budget: int | None = None,
         context: str | None = None) -> dict:
    """Non-streaming chat. Returns {content, usage, raw, truncated}.

    thinking_budget: optional cap on the model's reasoning tokens (SGLang
    `thinking_budget`). Keeps structured-output tasks from spending the whole
    token cap on extended reasoning.
    context: optional "job 395 analyze" tag for logging (A, 2026-12-07).
    """
    _base, active_model, _key = _active_server()
    body = {"model": active_model, "messages": messages,
            "temperature": temperature, "max_tokens": max_tokens, "stream": False}
    if thinking_budget is not None:
        body["thinking_budget"] = thinking_budget
    ctx = context or ""
    last_err = None
    for attempt in range(_MAX_RETRIES):
        t0 = time.time()
        try:
            data = _post("/chat/completions", body, timeout=timeout)
            dt = time.time() - t0
            if attempt:
                logger.info("%s LLM ok after retry %d (%.1fs)",
                            ctx, attempt, dt)
            choice = data["choices"][0]
            return {"content": choice["message"].get("content") or "",
                    "usage": data.get("usage") or {}, "raw": data,
                    "truncated": choice.get("finish_reason") == "length"}
        except urllib.error.HTTPError as e:
            dt = time.time() - t0
            last_err = e
            logger.warning("%s LLM HTTP %s after %.1fs (attempt %d/%d)",
                           ctx, e.code, dt, attempt + 1, _MAX_RETRIES)
            if 400 <= e.code < 500:
                break  # do not retry client errors
        except Exception as e:
            dt = time.time() - t0
            last_err = e
            msg = str(e)
            if "timed out" in msg:
                logger.error("%s LLM timed out after %.1fs (attempt %d/%d; "
                             "model=%s base=%s timeout=%ds)",
                             ctx, dt, attempt + 1, _MAX_RETRIES,
                             active_model, _base, timeout)
            else:
                logger.error("%s LLM error after %.1fs (attempt %d/%d): %s",
                             ctx, dt, attempt + 1, _MAX_RETRIES, e)
        if attempt + 1 < _MAX_RETRIES:
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"LLM call failed: {last_err}")


def stream_chat(messages: list[dict], *, temperature: float = 0.1,
                max_tokens: int = 2000, timeout: int = _TIMEOUT,
                thinking_budget: int | None = None,
                truncated: dict | None = None,
                context: str | None = None):
    """Generator yielding text deltas from an SSE chat completion.

    thinking_budget: optional cap on the model's reasoning tokens (SGLang).
    truncated: optional dict — set to {"truncated": bool} when the stream ends
    (True when finish_reason == "length").
    context: optional "job 395 analyze" tag for logging (A, 2026-12-07).
    """
    _base, active_model, _key = _active_server()
    body = {"model": active_model, "messages": messages,
            "temperature": temperature, "max_tokens": max_tokens, "stream": True}
    if thinking_budget is not None:
        body["thinking_budget"] = thinking_budget
    ctx = context or ""
    t0 = time.time()
    n_pieces = 0
    n_chars = 0
    finish_reason: str | None = None
    try:
        resp = _post_stream("/chat/completions", body, timeout=timeout)
    except Exception as e:
        dt = time.time() - t0
        msg = str(e)
        if "timed out" in msg:
            logger.error("%s LLM stream connect timed out after %.1fs "
                         "(model=%s base=%s timeout=%ds)",
                         ctx, dt, active_model, _base, timeout)
            if truncated is not None:
                truncated["truncated"] = False
            # RICH ERROR (A, c3): the raw urllib "timed out" is stored in
            # jobs.error and shown verbatim in the Jobs UI — re-raise with
            # context so the UI row + app.log both explain WHAT happened.
            raise RuntimeError(
                f"LLM stream timed out waiting for a response after "
                f"{dt:.0f}s (model={active_model} {_base}; no tokens received; "
                f"timeout={timeout}s)") from e
        logger.error("%s LLM stream connect failed after %.1fs: %s",
                     ctx, dt, e)
        if truncated is not None:
            truncated["truncated"] = False
        raise
    try:
        for raw in resp:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            payload = line[len("data:"):].strip()
            if payload == "[DONE]":
                break
            try:
                data = json.loads(payload)
            except json.JSONDecodeError:
                continue
            choice = (data.get("choices") or [{}])[0]
            delta = choice.get("delta") or {}
            if choice.get("finish_reason"):
                finish_reason = choice["finish_reason"]
            piece = delta.get("content")
            if piece:
                n_pieces += 1
                n_chars += len(piece)
                yield piece
        dt = time.time() - t0
        logger.info("%s LLM stream ok in %.1fs (%d chunks, %d chars, finish=%s)",
                    ctx, dt, n_pieces, n_chars, finish_reason)
    except Exception as e:
        dt = time.time() - t0
        msg = str(e)
        if "timed out" in msg:
            logger.error("%s LLM stream timed out after %.1fs "
                         "(%d chunks, %d chars received before failure; "
                         "model=%s base=%s timeout=%ds)",
                         ctx, dt, n_pieces, n_chars, active_model, _base,
                         timeout)
            if truncated is not None:
                truncated["truncated"] = False
            raise RuntimeError(
                f"LLM stream timed out after {dt:.0f}s mid-generation "
                f"(received {n_chars} chars in {n_pieces} chunks before "
                f"the timeout; model={active_model}; timeout={timeout}s) — the "
                f"model may be under load or slow") from e
        logger.error("%s LLM stream error after %.1fs "
                     "(%d chunks, %d chars received): %s",
                     ctx, dt, n_pieces, n_chars, e)
        if truncated is not None:
            truncated["truncated"] = False
        raise
    finally:
        if truncated is not None:
            truncated["truncated"] = finish_reason == "length"
        try:
            resp.close()
        except Exception:
            pass


def health() -> dict:
    """Probe the ACTIVE server's /v1/models. Also reports, when a profile
    file is in use, which profile the active server came from (so the UI
    can show it next to the health dot)."""
    base, active_model, _key = _active_server()
    try:
        with urllib.request.urlopen(base.removesuffix("/v1") + "/v1/models",
                                    timeout=8) as r:
            models = json.load(r).get("data", [])
        out = {"ok": True, "model": active_model,
               "models": [m.get("id") for m in models], "base_url": base}
        try:
            from . import llm_servers
            srv = llm_servers.resolve()
            if srv.get("id"):
                out["profile"] = srv["id"]
                out["profile_source"] = srv.get("source")
        except Exception:
            pass
        return out
    except Exception as e:
        return {"ok": False, "error": str(e), "base_url": base,
                "model": active_model}
