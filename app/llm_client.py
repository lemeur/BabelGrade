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

# 2026-12-11: halogen-qwen4 (http://192.168.1.29:8731) rejects with HTTP 400
# any single image whose RAW pixel count exceeds 14,745,600 before its own
# server-side resize ("image is WxH; the limit before resizing is 14745600
# pixels"). Real student copy photos (3588x4658 = 16.7 MP) trip it, while the
# default SGLang qwen38 accepted them. Policy: keep the longest side at
# 3000 px (worst case 3000x3000 = 9 MP, far under the limit; ~1000 visual
# tokens at the ~560px patch size) and JPEG q85 — plenty for OCR/rubric work
# on a written copy, and it keeps the data-URL payloads small on the LAN.
_IMG_MAX_SIDE = 3000
_IMG_MAX_PIXELS = 14_745_600
_IMG_JPEG_QUALITY = 85


def _fit_images_in_messages(body: dict) -> dict:
    """In-place-safe: shrink oversized inline base64 images in a chat body.

    The server rejects images above its raw-pixel cap, so any data-URL whose
    decoded size exceeds it is re-encoded smaller (longest side capped).
    Non-data URLs (http/https, remote) are left untouched. Returns the same
    body object; messages without images are returned as-is.
    """
    import base64
    import io
    from PIL import Image

    for msg in body.get("messages", []):
        content = msg.get("content")
        if not isinstance(content, list):
            continue
        for part in content:
            if part.get("type") != "image_url":
                continue
            url = (part.get("image_url") or {}).get("url") or ""
            if not url.startswith("data:image/"):
                continue
            try:
                b64 = url.split(",", 1)[1]
                raw = base64.b64decode(b64)
                img = Image.open(io.BytesIO(raw))
                w, h = img.size
                if w * h >= _IMG_MAX_PIXELS or max(w, h) > _IMG_MAX_SIDE:
                    scale = min(1.0, _IMG_MAX_SIDE / max(w, h))
                    img = img.convert("RGB").resize(
                        (max(1, round(w * scale)), max(1, round(h * scale))))
                    buf = io.BytesIO()
                    img.save(buf, "JPEG", quality=_IMG_JPEG_QUALITY)
                    part["image_url"]["url"] = (
                        "data:image/jpeg;base64,"
                        + base64.b64encode(buf.getvalue()).decode())
                    logger.info(
                        "elt.llm | resized inline image %dx%d -> %dx%d before "
                        "send (server raw-pixel cap %d)",
                        w, h, *img.size, _IMG_MAX_PIXELS)
            except Exception as e:
                logger.warning("elt.llm | image pre-fit failed (%s), sending "
                               "original: %s", type(e).__name__,
                               (url[:40] + "…") if len(url) > 40 else url)
    return body


def _active_server() -> dict:
    """Resolve the active LLM backend at call time.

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
        return {
            "base_url": env_base,
            "model": os.environ.get("BABELGRADE_LLM_MODEL") or MODEL,
            "api_key": os.environ.get("BABELGRADE_LLM_API_KEY") or API_KEY,
            "options": {},
        }
    try:
        from . import llm_servers
        return llm_servers.resolve()
    except Exception:
        return {
            "base_url": BASE_URL,
            "model": MODEL,
            "api_key": API_KEY,
            "options": {},
        }


def _request_options(server: dict) -> dict:
    """Return JSON-serialisable request options for an OpenAI-compatible API.

    Profile options are deliberately generic: they are merged into the request
    body, while BabelGrade keeps control of ``model``, ``messages`` and
    ``stream``. Unknown keys are passed through so each backend can declare
    its own API-specific options without application changes.
    """
    options = server.get("options") or {}
    if not isinstance(options, dict):
        raise ValueError("LLM profile 'options' must be a JSON object")
    return {k: v for k, v in options.items()
            if k not in {"model", "messages", "stream"}}


def _post(path: str, body: dict, timeout: int = _TIMEOUT,
          server: dict | None = None) -> dict:
    server = server or _active_server()
    base = server["base_url"]
    key = server.get("api_key") or ""
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    body = dict(body)
    body.update(_request_options(server))
    body["model"] = server["model"]
    req = urllib.request.Request(
        base + path, data=json.dumps(_fit_images_in_messages(body)).encode(),
        headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def _post_stream(path: str, body: dict, timeout: int = _TIMEOUT,
                 server: dict | None = None):
    """Yield raw SSE lines. Caller closes the response."""
    server = server or _active_server()
    base = server["base_url"]
    key = server.get("api_key") or ""
    headers = {"Content-Type": "application/json", "Accept": "text/event-stream"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    body = dict(body)
    body.update(_request_options(server))
    body["model"] = server["model"]
    req = urllib.request.Request(
        base + path,
        data=json.dumps(_fit_images_in_messages(body)).encode(),
        headers=headers, method="POST")
    return urllib.request.urlopen(req, timeout=timeout)


def _http_error_detail(exc: urllib.error.HTTPError) -> str:
    """Extract a useful error message from an HTTP error response."""
    try:
        raw = exc.read().decode("utf-8", "replace")
        payload = json.loads(raw)
        error = payload.get("error") if isinstance(payload, dict) else None
        if isinstance(error, dict):
            return str(error.get("message") or raw)
        if isinstance(error, str):
            return error
        return raw
    except Exception:
        return str(exc)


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
    server = _active_server()
    active_model = server["model"]
    _base = server["base_url"]
    body = {"messages": messages,
            "temperature": temperature, "max_tokens": max_tokens, "stream": False}
    if thinking_budget is not None:
        body["thinking_budget"] = thinking_budget
    ctx = context or ""
    last_err = None
    for attempt in range(_MAX_RETRIES):
        t0 = time.time()
        try:
            data = _post("/chat/completions", body, timeout=timeout,
                         server=server)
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
            detail = _http_error_detail(e)
            last_err = RuntimeError(
                f"LLM HTTP {e.code}: {detail or e.reason}")
            logger.warning("%s LLM HTTP %s after %.1fs (attempt %d/%d): %s",
                           ctx, e.code, dt, attempt + 1, _MAX_RETRIES, detail)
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
    server = _active_server()
    active_model = server["model"]
    _base = server["base_url"]
    body = {"messages": messages,
            "temperature": temperature, "max_tokens": max_tokens, "stream": True}
    if thinking_budget is not None:
        body["thinking_budget"] = thinking_budget
    ctx = context or ""
    t0 = time.time()
    n_pieces = 0
    n_chars = 0
    finish_reason: str | None = None
    try:
        resp = _post_stream("/chat/completions", body, timeout=timeout,
                            server=server)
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
    server = _active_server()
    base = server["base_url"]
    active_model = server["model"]
    key = server.get("api_key") or ""
    try:
        headers = {}
        if key:
            headers["Authorization"] = f"Bearer {key}"
        req = urllib.request.Request(
            base.removesuffix("/v1") + "/v1/models", headers=headers)
        with urllib.request.urlopen(req, timeout=8) as r:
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
