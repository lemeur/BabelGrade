"""ASR engine switch (2027-01-02) — which worker transcribes oral audio.

Two engines share the EXACT same output contract (the dict returned by
``whisper.transcribe``, consumed by jobs.py / media.py / assess.py):

* ``whisper``  — the local faster-whisper worker (``app.whisper``, offline,
  cached model — the historical default);
* ``tinyasr``  — a remote TinyASR service (Telegram's on-device ASR, served
  as a small FastAPI app) reached over HTTP; the request is a multipart
  POST to ``<base>/transcribe`` and the response already has the BabelGrade
  shape (text / segments / word timings / duration_s / wpm).

Resolution priority (checked on every transcription, so the choice is
switchable at runtime and applies to the next job at the latest):

  1. explicit ``BABELGRADE_ASR_ENGINE`` / ``BABELGRADE_TINYASR_URL``
     environment variables — keeps hermetic test suites authoritative;
  2. the in-app choice stored in ``db.settings`` (keys ``asr_engine`` and
     ``asr_tinyasr_url``), set from the AI settings modal;
  3. the built-in defaults (engine ``whisper``).

An unknown/invalid stored value degrades to ``whisper`` (never blocks an
analysis on a preference lookup).
"""
import json
import os
import re
import time
import uuid
import urllib.error
import urllib.request

from . import db
from . import whisper as _whisper

# db.settings keys.
ENGINE_SETTING_KEY = "asr_engine"
URL_SETTING_KEY = "asr_tinyasr_url"

ENGINES = ("whisper", "tinyasr")

# default base URL of a TinyASR service (no trailing slash).
DEFAULT_TINYASR_URL = "http://127.0.0.1:8686"

# http:// or https://, no fragment.
_VALID_URL = re.compile(r"^https?://[^\s/]+(\S*)$")

_TRANSCRIBE_TIMEOUT_S = 300
_HEALTH_TIMEOUT_S = 5


def _stored_setting(key: str) -> str | None:
    try:
        v = db.get_setting(key)
    except Exception:
        return None
    return v or None


def _normalize_engine(v) -> str | None:
    v = str(v or "").strip().lower()
    return v if v in ENGINES else None


def _normalize_url(v) -> str | None:
    v = str(v or "").strip()
    if not _VALID_URL.match(v):
        return None
    return v.rstrip("/")


def resolve() -> dict:
    """The active ASR engine as {id, name, source, tinyasr_url}.

    ``source`` is one of ``env`` / ``setting`` / ``builtin`` — the UI shows
    it the way the LLM-server modal shows the env lock."""
    env_engine = _normalize_engine(os.environ.get("BABELGRADE_ASR_ENGINE"))
    env_url = _normalize_url(os.environ.get("BABELGRADE_TINYASR_URL"))
    if env_engine:
        url = env_url or _stored_setting(URL_SETTING_KEY) or DEFAULT_TINYASR_URL
        return {"id": env_engine, "name": _name(env_engine),
                "tinyasr_url": url, "source": "env"}
    stored = _normalize_engine(_stored_setting(ENGINE_SETTING_KEY))
    if stored:
        url = _stored_setting(URL_SETTING_KEY) or DEFAULT_TINYASR_URL
        return {"id": stored, "name": _name(stored),
                "tinyasr_url": url, "source": "setting"}
    url = _stored_setting(URL_SETTING_KEY) or DEFAULT_TINYASR_URL
    return {"id": "whisper", "name": _name("whisper"),
            "tinyasr_url": url, "source": "builtin"}


def _name(engine_id: str) -> str:
    return ("Whisper (local)" if engine_id == "whisper"
            else "Service ASR (API)")


def list_engines() -> list[dict]:
    """Both engines with their active flag, for the selector."""
    active = resolve()
    out = []
    for eid in ENGINES:
        entry = {"id": eid, "name": _name(eid),
                 "is_active": active["id"] == eid}
        if eid == "tinyasr":
            entry["url"] = active["tinyasr_url"]
        out.append(entry)
    return out


def set_engine(engine_id: str | None) -> dict:
    """Persist the in-app engine choice (or None to clear it and fall back
    to the built-in default = whisper). Raises ValueError on an unknown
    id — the route turns that into a 422."""
    if engine_id is not None:
        engine_id = _normalize_engine(engine_id)
        if engine_id is None:
            raise ValueError(f"unknown ASR engine {engine_id!r} "
                             f"(expected one of: {', '.join(ENGINES)})")
        db.set_setting(ENGINE_SETTING_KEY, engine_id)
    else:
        with db.db_tx() as c:
            c.execute("DELETE FROM settings WHERE key=?",
                      (ENGINE_SETTING_KEY,))
            c.commit()
    return {"engine": resolve()}


def set_url(url: str | None) -> dict:
    """Persist (or clear) the TinyASR base URL. ``url`` must be an
    http(s):// base (the service answers POST /transcribe + GET /health
    under it)."""
    if url is not None:
        url = _normalize_url(url)
        if url is None:
            raise ValueError("the TinyASR URL must be an http:// or "
                             f"https:// base URL (e.g. {DEFAULT_TINYASR_URL})")
        db.set_setting(URL_SETTING_KEY, url)
    else:
        with db.db_tx() as c:
            c.execute("DELETE FROM settings WHERE key=?", (URL_SETTING_KEY,))
            c.commit()
    return {"engine": resolve()}


def health() -> dict:
    """Probe the ACTIVE engine. whisper = the local lazy-load status (no
    network). tinyasr = GET <url>/health with a short timeout."""
    active = resolve()
    if active["id"] == "whisper":
        status = _whisper.model_status()
        return {"ok": status.get("available", False), "engine": "whisper",
                "model": status.get("model"), "local": True}
    url = active["tinyasr_url"]
    try:
        with urllib.request.urlopen(url + "/health",
                                    timeout=_HEALTH_TIMEOUT_S) as r:
            payload = json.load(r)
        return {"ok": True, "engine": "tinyasr", "url": url,
                "engines_loaded": payload.get("engines"),
                "error": payload.get("pending_error")}
    except Exception as e:
        return {"ok": False, "engine": "tinyasr", "url": url,
                "error": f"{type(e).__name__}: {e}"}


# ------------------------------------------------------------------ dispatch


def transcribe(audio_path: str, language: str = "en") -> dict:
    """Transcribe an audio file with the ACTIVE engine.

    Returns the BabelGrade transcript dict (same shape on both engines):
    ``{text, language, language_probability, duration_s, elapsed_s,
    word_count, wpm, words:[{w,start,end,prob}], segments:[{start,end,text}]}``.

    Raises ``RuntimeError`` when the active engine is a TinyASR service that
    cannot be reached or fails — the job surfaces the error instead of
    silently degrading (the teacher sees the reason and can switch back).
    """
    active = resolve()
    if active["id"] == "whisper":
        return _whisper.transcribe(audio_path, language)
    return _tinyasr_transcribe(active["tinyasr_url"], audio_path, language)


def _multipart(fields: dict, file_field: str, filename: str,
               file_bytes: bytes) -> tuple[bytes, str]:
    boundary = "----babelgrade-asr-" + uuid.uuid4().hex
    lines = []
    for k, v in fields.items():
        lines.append(f"--{boundary}".encode())
        lines.append(
            f'Content-Disposition: form-data; name="{k}"'.encode())
        lines.append(b"")
        lines.append(str(v).encode())
    lines.append(f"--{boundary}".encode())
    lines.append(
        (f'Content-Disposition: form-data; name="{file_field}"; '
         f'filename="{filename}"').encode())
    lines.append(b"Content-Type: application/octet-stream")
    lines.append(b"")
    lines.append(file_bytes)
    lines.append(f"--{boundary}--".encode())
    lines.append(b"")
    body = b"\r\n".join(lines)
    return body, f"multipart/form-data; boundary={boundary}"


def _tinyasr_transcribe(base_url: str, audio_path: str,
                        language: str) -> dict:
    import pathlib
    p = pathlib.Path(audio_path)
    if not p.exists():
        raise FileNotFoundError(audio_path)
    t0 = time.time()
    body, ctype = _multipart(
        {"language": language or "en"}, "file", p.name, p.read_bytes())
    req = urllib.request.Request(
        base_url + "/transcribe", data=body,
        headers={"Content-Type": ctype}, method="POST")
    try:
        with urllib.request.urlopen(req,
                                    timeout=_TRANSCRIBE_TIMEOUT_S) as r:
            payload = json.load(r)
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = e.read().decode("utf-8", "replace")[:300]
        except Exception:
            pass
        raise RuntimeError(
            f"TinyASR service error ({e.code}) at {base_url}: {detail}")
    except Exception as e:
        raise RuntimeError(
            f"TinyASR service unreachable at {base_url} — "
            f"{type(e).__name__}: {e}. Is the service running "
            f"(systemctl --user status tinyasr)? You can switch the ASR "
            f"engine back to Whisper (local) in the AI settings.")

    # Normalize the service response onto the BabelGrade contract (it is
    # already the shape, but be explicit so a drifted service can't
    # silently break the fluency metrics).
    words = [{"w": str(w.get("w") or "").strip(),
              "start": round(float(w.get("start") or 0.0), 2),
              "end": round(float(w.get("end") or 0.0), 2),
              "prob": round(float(w.get("prob") or 1.0), 3)}
             for w in (payload.get("words") or [])]
    segments = [{"start": round(float(s.get("start") or 0.0), 2),
                 "end": round(float(s.get("end") or 0.0), 2),
                 "text": str(s.get("text") or "").strip()}
                for s in (payload.get("segments") or [])]
    text = str(payload.get("text") or "").strip() or \
        " ".join(s["text"] for s in segments).strip()
    dur = round(float(payload.get("duration_s") or 0.0), 2)
    word_count = len([w for w in words if w["w"]])
    wpm = round(word_count / (dur / 60.0), 1) if dur > 0 else 0
    return {
        "text": text,
        "language": str(payload.get("language") or language or "en"),
        "language_probability": round(
            float(payload.get("language_probability") or 0.0), 3),
        "duration_s": dur,
        "elapsed_s": round(time.time() - t0, 2),
        "word_count": word_count,
        "wpm": wpm,
        "words": words,
        "segments": segments,
        "engine": "tinyasr",
        "model": str(payload.get("model") or ""),
    }
