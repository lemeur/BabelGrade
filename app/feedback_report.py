"""Student feedback report (2026-12-30, feat/feedback-report-pdf).

The DIFFUSE-TO-STUDENT feedback report: an editable text report
(executive summary + feedback + strong points + areas for improvement),
pre-filled from the AI's draft, plus a READ-ONLY per-criterion grid
re-derived live from the (teacher-validated) attestation. The teacher
edits + saves (analyses.feedback_report_json) and exports a PDF.

The PDF is rendered server-side by PyMuPDF ``Story`` (HTML/CSS subset)
— already a project dependency (OCR/pose use it), no browser needed.
This is a feedback report, NOT an official attestation: the grid mirrors
the official levels but the document says so.

The public publish-by-code flow is deliberately out of scope for now.
"""
from __future__ import annotations

import html
import io
import json

import pymupdf

from . import db
from .rubrics import compute_attestation

# Editable-field caps (abuse-proof, generous).
MAX_TEXT_CHARS = 12000          # executive summary / feedback
MAX_BULLET_CHARS = 2000         # one bullet
MAX_BULLETS = 60

_TEXT_FIELDS = ("executive_summary", "feedback")


# ---------------------------------------------------------------- helpers
def _matrix_of(analysis: dict) -> dict:
    m = analysis.get("matrix")
    if not m:
        raw = analysis.get("matrix_json")
        if raw:
            try:
                m = json.loads(raw)
            except Exception:
                m = None
    return m if isinstance(m, dict) else {}


def prefill_report(analysis: dict) -> dict:
    """The AI pre-fill of the editable fields, straight from matrix_json.

    * strong_points  : one line per AI strong point —
      ``type · level: note — "verbatim quote"`` (quote kept: it is evidence).
    * areas_for_improvement : ``domain: pattern — evidence[0]`` (max 2 quotes).
    * feedback       : the AI's ready-to-send comment (student_feedback),
      falling back to key_success + target_area when no comment.
    * executive_summary : verbatim from the matrix.
    """
    m = _matrix_of(analysis)
    strong: list[str] = []
    for s in m.get("strong_points") or []:
        if not isinstance(s, dict):
            continue
        label = " · ".join(x for x in ((s.get("type") or "").strip(),
                                       (s.get("level") or "").strip()) if x)
        note = (s.get("note") or "").strip()
        text = f"{label}: {note}" if label and note else (label or note)
        quote = (s.get("quote") or "").strip()
        if text and quote:
            text += f" — “{quote}”"
        if text:
            strong.append(text[:MAX_BULLET_CHARS])
    areas: list[str] = []
    for a in m.get("areas_for_improvement") or []:
        if not isinstance(a, dict):
            continue
        domain = (a.get("domain") or "").strip()
        pattern = (a.get("pattern") or "").strip()
        text = f"{domain}: {pattern}" if domain and pattern else (domain or pattern)
        ev = [e for e in (a.get("evidence") or []) if isinstance(e, str) and e.strip()]
        if text and ev:
            text += " — " + "; ".join(f"“{e.strip()}”" for e in ev[:2])
        if text:
            areas.append(text[:MAX_BULLET_CHARS])
    fb = m.get("student_feedback") or {}
    if not isinstance(fb, dict):
        fb = {}
    feedback = (fb.get("comment") or "").strip()
    if not feedback:
        feedback = " ".join(x for x in ((fb.get("key_success") or "").strip(),
                                        (fb.get("target_area") or "").strip())
                            if x).strip()
    return {
        "executive_summary": (m.get("executive_summary") or "").strip(),
        "feedback": feedback,
        "strong_points": strong[:MAX_BULLETS],
        "areas_for_improvement": areas[:MAX_BULLETS],
        "lang": analysis.get("report_lang") or None,
    }


def grid_of(analysis: dict) -> dict | None:
    """The READ-ONLY per-criterion grid, re-derived live from the stored
    (teacher-validated) matrix — never stored on the report itself."""
    att = analysis.get("attestation")
    if not isinstance(att, dict) or not att.get("breakdown"):
        return None
    rows = []
    for b in att.get("breakdown") or []:
        lvl = b.get("level_norm") or b.get("level") or ""
        rows.append({"criterion": b.get("criterion") or "",
                     "level": lvl, "points": b.get("points")})
    return {"modalite": att.get("modalite") or "",
            "level": att.get("attestation") or "",
            "score": att.get("score"),
            "score_max": att.get("score_max"),
            "rows": rows}


def build_report(analysis: dict) -> dict:
    """GET shape: the saved editable text (or the AI pre-fill per field),
    the live grid, the report language and the context header line."""
    saved = analysis.get("feedback_report")
    if not isinstance(saved, dict):
        saved = {}
    pre = prefill_report(analysis)
    rep = {}
    for k in ("executive_summary", "feedback", "strong_points",
              "areas_for_improvement"):
        rep[k] = saved.get(k, pre[k])
    rep["lang"] = saved.get("lang") or pre.get("lang") or "fr"
    rep["updated_at"] = saved.get("updated_at")
    rep["grid"] = grid_of(analysis)
    rep["context"] = _context_of(analysis)
    return rep


def _context_of(analysis: dict) -> dict:
    """Student / class / subject / target for the report header + PDF."""
    sid = analysis.get("submission_id")
    sub = db.get_submission(sid) if isinstance(sid, int) else None
    asg = None
    if sub and sub.get("assignment_id"):
        asg = db.get_assignment(sub["assignment_id"])
    date = (analysis.get("validated_at") or analysis.get("created_at") or "")
    return {
        "student": analysis.get("student_name") or "",
        "classroom": (sub or {}).get("classroom") or "",
        "assignment": (asg or {}).get("name") or "",
        "title": (sub or {}).get("title") or "",
        "target_level": (sub or {}).get("target_level") or "",
        "date": date[:10] if date else "",
    }


def clean_saved(body: dict) -> dict:
    """Validate a PUT body (all four fields are sent by the UI).

    Returns the normalised dict to persist (with lang + updated_at).
    Raises nothing — the caller 422s on ValueError.
    """
    if not isinstance(body, dict):
        raise ValueError("body must be an object")
    out: dict = {}
    for k in _TEXT_FIELDS:
        v = body.get(k)
        if not isinstance(v, str):
            raise ValueError(f"{k} must be a string")
        v = v.strip()
        if len(v) > MAX_TEXT_CHARS:
            raise ValueError(f"{k} exceeds {MAX_TEXT_CHARS} chars")
        out[k] = v
    for k in ("strong_points", "areas_for_improvement"):
        v = body.get(k)
        if not isinstance(v, list) or len(v) > MAX_BULLETS:
            raise ValueError(f"{k} must be a list of at most {MAX_BULLETS} bullets")
        items = []
        for it in v:
            if not isinstance(it, str):
                raise ValueError(f"{k} items must be strings")
            it = it.strip()
            if it and len(it) > MAX_BULLET_CHARS:
                raise ValueError(f"{k} bullets exceed {MAX_BULLET_CHARS} chars")
            if it:
                items.append(it)
        out[k] = items
    lang = str(body.get("lang") or "").strip()[:8]
    out["lang"] = lang or None
    out["updated_at"] = db.now_iso()
    return out


# ---------------------------------------------------------------- PDF
# PDF labels follow the REPORT language (the text is distributed to the
# student), not the teacher's interface language.
_PDF_LANGS = {
    "en": {
        "title": "Feedback report", "student": "Student", "class": "Class",
        "assignment": "Assignment", "date": "Date", "level": "Overall level",
        "score": "Score", "sec_exec": "Executive summary",
        "sec_grid": "Evaluation by criterion", "criterion": "Criterion",
        "points": "Points", "sec_feedback": "Feedback",
        "sec_strong": "Strong points", "sec_areas": "Areas for improvement",
        "footer": ("Generated by BabelGrade — student feedback report "
                   "(not an official certificate)."),
    },
    "fr": {
        "title": "Rapport de feedback", "student": "Élève", "class": "Classe",
        "assignment": "Sujet", "date": "Date", "level": "Niveau global",
        "score": "Score", "sec_exec": "Synthèse",
        "sec_grid": "Évaluation par critère", "criterion": "Critère",
        "points": "Points", "sec_feedback": "Feedback",
        "sec_strong": "Points forts", "sec_areas": "Axes d'amélioration",
        "footer": ("Généré par BabelGrade — rapport de feedback élève "
                   "(pas une attestation officielle)."),
    },
    "es": {
        "title": "Informe de retroalimentación", "student": "Estudiante",
        "class": "Clase", "assignment": "Tarea", "date": "Fecha",
        "level": "Nivel global", "score": "Puntuación",
        "sec_exec": "Resumen ejecutivo", "sec_grid": "Evaluación por criterio",
        "criterion": "Criterio", "points": "Puntos",
        "sec_feedback": "Retroalimentación", "sec_strong": "Puntos fuertes",
        "sec_areas": "Áreas de mejora",
        "footer": ("Generado por BabelGrade — informe de retroalimentación "
                   "(no es un certificado oficial)."),
    },
    "de": {
        "title": "Feedback-Bericht", "student": "Schüler:in", "class": "Klasse",
        "assignment": "Aufgabe", "date": "Datum", "level": "Gesamtstufe",
        "score": "Punktzahl", "sec_exec": "Zusammenfassung",
        "sec_grid": "Bewertung nach Kriterien", "criterion": "Kriterium",
        "points": "Punkte", "sec_feedback": "Feedback",
        "sec_strong": "Stärken", "sec_areas": "Entwicklungsfelder",
        "footer": ("Erstellt mit BabelGrade — Schüler-Feedback-Bericht "
                   "(kein offizielles Zertifikat)."),
    },
}

_PDF_CSS = """
body { font-family: sans-serif; font-size: 10.5pt; line-height: 1.4; }
h1 { font-size: 17pt; margin-bottom: 3pt; color: #10243a; }
h2 { font-size: 11.5pt; color: #10243a; margin: 13pt 0 4pt 0;
     border-bottom: 0.75pt solid #10243a; padding-bottom: 2pt; }
p { margin: 4pt 0; }
ul { margin: 4pt 0; }
li { margin-bottom: 3pt; }
table.meta { width: 100%; border-collapse: collapse; font-size: 9.5pt;
             margin-bottom: 2pt; }
table.meta td { padding: 2pt 12pt 2pt 0; }
table.meta td.k { font-weight: 600; color: #556; width: 22%; }
table.grid { width: 100%; border-collapse: collapse; font-size: 9.5pt; }
table.grid th, table.grid td { border: 0.5pt solid #8a97a8;
                               padding: 3pt 6pt; }
table.grid th { background: #e9eff6; text-align: left; }
table.grid td.lv { font-weight: 700; }
.footer { margin-top: 16pt; font-size: 8pt; color: #778; }
"""


def _pdf_text(s: str | None) -> str:
    """Escaped text; newlines become <br> (textarea reports may wrap)."""
    return html.escape(s or "").replace("\n", "<br>")


def _pdf_bullets(items: list[str] | None) -> str:
    if not items:
        return ""
    return "<ul>" + "".join(f"<li>{_pdf_text(x)}</li>" for x in items) + "</ul>"


def build_pdf_bytes(report: dict) -> bytes:
    """Render the saved/merged report to PDF bytes (A4, paginated)."""
    lang = (report.get("lang") or "fr").lower()[:2]
    L = _PDF_LANGS.get(lang, _PDF_LANGS["en"])
    ctx = report.get("context") or {}
    grid = report.get("grid") or {}

    meta_rows = [
        (L["student"], ctx.get("student")),
        (L["class"], ctx.get("classroom")),
        (L["assignment"], ctx.get("assignment")),
        (L["date"], ctx.get("date")),
    ]
    if grid.get("level"):
        meta_rows.append((L["level"], grid.get("level") or ""))
        meta_rows.append((L["score"],
                          f"{grid.get('score')} / {grid.get('score_max')}"))
    meta = ("<table class=\"meta\">"
            + "".join(f"<tr><td class=\"k\">{html.escape(k)}</td>"
                      f"<td>{_pdf_text(v)}</td></tr>"
                      for k, v in meta_rows if (v or "").strip())
            + "</table>")

    grid_html = ""
    if grid.get("rows"):
        body = "".join(
            f"<tr><td>{html.escape(r.get('criterion') or '')}</td>"
            f"<td class=\"lv\">{html.escape(r.get('level') or '—')}</td>"
            f"<td>{'' if r.get('points') is None else r.get('points')} / "
            f"{grid.get('score_max')}</td></tr>"
            for r in grid["rows"])
        grid_html = (f"<h2>{html.escape(L['sec_grid'])}</h2>"
                     f"<table class=\"grid\"><tr>"
                     f"<th>{html.escape(L['criterion'])}</th>"
                     f"<th>{html.escape(L['level'])}</th>"
                     f"<th>{html.escape(L['points'])}</th></tr>{body}</table>")

    parts = [f"<h1>{html.escape(L['title'])}</h1>", meta]
    if (report.get("executive_summary") or "").strip():
        parts.append(f"<h2>{html.escape(L['sec_exec'])}</h2>"
                     f"<p>{_pdf_text(report.get('executive_summary'))}</p>")
    parts.append(grid_html)
    if (report.get("feedback") or "").strip():
        parts.append(f"<h2>{html.escape(L['sec_feedback'])}</h2>"
                     f"<p>{_pdf_text(report.get('feedback'))}</p>")
    if report.get("strong_points"):
        parts.append(f"<h2>{html.escape(L['sec_strong'])}</h2>"
                     + _pdf_bullets(report.get("strong_points")))
    if report.get("areas_for_improvement"):
        parts.append(f"<h2>{html.escape(L['sec_areas'])}</h2>"
                     + _pdf_bullets(report.get("areas_for_improvement")))
    parts.append(f"<p class=\"footer\">{html.escape(L['footer'])}</p>")
    doc_html = "\n".join(parts)

    story = pymupdf.Story(html=doc_html, user_css=_PDF_CSS)
    buf = io.BytesIO()
    writer = pymupdf.DocumentWriter(buf)
    mediabox = pymupdf.paper_rect("a4")
    where = mediabox + (50, 50, -50, -60)
    more = 1
    pages = 0
    while more:
        dev = writer.begin_page(mediabox)
        more, _filled = story.place(where)
        story.draw(dev)
        writer.end_page()
        pages += 1
        if pages > 40:  # runaway guard (impossible with the caps above)
            break
    writer.close()
    return buf.getvalue()


def recompute_if_needed(analysis: dict) -> dict:
    """Ensure analysis['attestation'] is fresh (the detail endpoint already
    enriches; the PDF route re-enriches to be safe on any code path)."""
    if not analysis.get("attestation") and analysis.get("matrix"):
        rubric = db.get_rubric(analysis.get("rubric_id") or "")
        if rubric and rubric.get("attestation"):
            analysis["attestation"] = compute_attestation(
                rubric, analysis["matrix"].get("rubric_mapping", []))
    return analysis
