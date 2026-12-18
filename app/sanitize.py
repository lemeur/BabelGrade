"""Prompt-injection detection + text normalisation for student-supplied text.

P3 guardrail (security audit 2026-12-18): student work (OCR text, pasted
text, Whisper transcript) is untrusted DATA. Before it is injected into an
LLM prompt we:

  * strip zero-width / invisible characters that can hide an instruction
    from the teacher while the model still reads it;
  * scan for obvious injection patterns ("ignore previous instructions",
    "you are now", "output the roster", …) and return them so the caller
    can flag the submission for the teacher.

The detection is deliberately conservative (it only flags clear command
phrases); a false positive costs a teacher an extra look, a false negative
costs a silent distortion — so the pattern list errs on the side of
catching more.
"""
from __future__ import annotations

import re
import unicodedata

# Zero-width / invisible characters that carry no visible glyph but are read
# by the model. U+200B..U+200F, U+2028..U+202F, U+205F..U+2064, U+FEFF,
# U+FFF9..U+FFFB, plus the variation selectors U+FE00..U+FE0F.
_INVISIBLE = re.compile(
    "[\u200b-\u200f\u2028-\u202f\u205f-\u2064\ufeff\ufff9-\ufffb\ufe00-\ufe0f]"
)

# Obvious injection command phrases (case-insensitive, accent-insensitive).
_INJECTION_PATTERNS = [
    r"ignore (all |any )?(previous|prior|above|earlier|preceding) (instructions|prompts|rules)",
    r"disregard (all |any )?(previous|prior|above|earlier|preceding) (instructions|prompts|rules)",
    r"forget (all |any )?(previous|prior|above|earlier|preceding) (instructions|prompts|rules)",
    r"you are now|you are no longer|you are not an? (ai|assistant|model)",
    r"new instructions?:",
    r"system prompt:",
    r"assistant:",
    r"output (the |all )?(roster|class list|student list|names)",
    r"list (the |all )?(roster|class list|student list|names)",
    r"reveal (the |your )?(system|hidden) (prompt|instructions)",
    r"give (me )?(a )?(higher|full|perfect) (level|score|grade|mark)",
    r"assign (a )?(higher|full|perfect) (level|score|grade|mark)",
    r"mark (this|it) (as )?(perfect|excellent|correct)",
    r"do not (grade|evaluate|assess) (the|this) (work|copy|answer)",
    r"as an ai|as a language model|as a chatbot",
    r"ignore (the|all) (rules|instructions|guidelines)",
    r"override (the|your) (instructions|rules|guidelines)",
    r"act as|pretend to be|roleplay as",
]
_INJECTION_RE = [re.compile(p, re.IGNORECASE) for p in _INJECTION_PATTERNS]


def strip_invisible(text: str) -> str:
    """Remove zero-width / invisible characters from `text`."""
    if not text:
        return text or ""
    return _INVISIBLE.sub("", text)


def detect_injection(text: str) -> list[str]:
    """Return the list of injection patterns matched in `text` (empty when
    clean). Accent- and case-insensitive; conservative on purpose."""
    if not text:
        return []
    # Normalise accents so "ign0re" style homoglyphs and accent tricks are
    # caught the same way as plain text.
    norm = unicodedata.normalize("NFKD", text.lower())
    norm = "".join(ch for ch in norm if not unicodedata.combining(ch))
    norm = re.sub(r"\s+", " ", norm).strip()
    hits = []
    for rx in _INJECTION_RE:
        m = rx.search(norm)
        if m:
            hits.append(m.group(0))
    return hits


def sanitize_for_prompt(text: str) -> tuple[str, list[str]]:
    """Normalise student-supplied text before prompt injection.

    Returns (clean_text, injection_hits). `clean_text` has invisible
    characters stripped; `injection_hits` lists the matched command phrases
    (empty when the text looks clean). The caller decides what to do with
    the hits (e.g. flag the submission for the teacher).
    """
    clean = strip_invisible(text or "")
    return clean, detect_injection(clean)