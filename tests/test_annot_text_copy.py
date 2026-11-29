#!/usr/bin/env python3
"""Text-based written copy → annotable WITHOUT OCR (2026-11-29, tibo).

Regression: when a written submission's payload is TEXT (pasted text, or a
text-layer PDF whose pages were extracted to text but never rendered to JPEGs),
there is NOTHING to OCR. Previously the Annoter offered a useless "Run OCR"
button; now it renders the stored text as ONE virtual page of lines and the
word-selection / annotation machinery works unchanged.

Checks (live, read-only on existing text-based written analyses):
 1. Annoter opens the TEXT view: line cards, NO photo column, NO zoom control,
    NO "Run OCR" button (neither the header one nor an in-body re-launch).
 2. The report's "Copy transcription" card is mode=text ("pasted text" pill),
    NOT offering "Run OCR".

The test discovers a text-based written analysis via /api/analyses +
/api/submissions (source_type 'text', no page_paths) — nothing is mutated.

Run (live server on :8090 required):
  /tmp/bg_venv/bin/python tests/test_annot_text_copy.py
"""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
import _testpw as T
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8090"
FAILS, TOTAL = [], 0
def check(name, ok, extra=""):
    global TOTAL
    TOTAL += 1
    print(("PASS " if ok else "FAIL ") + name + ((f"  [{extra}]") if extra and not ok else ""))
    if not ok:
        FAILS.append(name)

def login(pg):
    pg.add_init_script("localStorage.setItem('babelgrade-lang','fr')")
    pg.goto(BASE, wait_until="networkidle")
    pg.wait_for_selector("#auth-username", state="visible")
    pg.fill("#auth-username", T.USERNAME); pg.fill("#auth-password", T.pw())
    pg.click("#auth-login-btn")
    pg.wait_for_selector("#user-chip-wrap:not(.hide)", timeout=20000)
    pg.wait_for_timeout(900)

def find_text_analysis(pg):
    """A written submission whose payload is plain text (no page photos) with a
    related analysis. /api/analyses list rows are SUBMISSION rows: `id`=sid,
    `analysis_id`=aid."""
    return pg.evaluate("""async ()=>{
      const an = await (await fetch('/api/analyses?limit=200')).json();
      let best = null;
      for (const a of an) {
        const sid = a.id, aid = a.analysis_id;
        if (sid == null || aid == null) continue;
        const s = await (await fetch('/api/submissions/'+sid)).json();
        if (!s || s.kind !== 'written') continue;
        const pages = (s.payload_meta && s.payload_meta.page_paths) || [];
        if (pages.length) continue;                       // want text-only copies
        const txt = (s.payload_path||'').trim();
        if (s.source_type === 'text' && txt.length >= 30) {
          if (!best || txt.length > best.txtLen)
            best = {aid, sid, txtLen: txt.length};        // prefer a substantial copy
        }
      }
      return best;
    }""")

def open_hist_detail(pg, aid, timeout=25000):
    pg.evaluate("(aid)=>{ navGo('history', aid, {reload:true}); }", str(aid))
    for _ in range(80):
        if pg.evaluate("!!document.querySelector('#hist-report .detail-head')"):
            break
        pg.wait_for_timeout(300)
    else:
        raise AssertionError("#hist-report .detail-head never appeared")
    pg.wait_for_timeout(400)

def open_annot(pg):
    pg.evaluate("""()=>{
      const b=[...document.querySelectorAll('#hist-report [data-annot-open]')].find(x=>x);
      if (b) b.click();
    }""")
    for _ in range(40):
        if pg.evaluate("!document.getElementById('annot').hidden && (ANNOT&&ANNOT.sub)"):
            break
        pg.wait_for_timeout(300)
    pg.wait_for_timeout(400)

def main():
    pw = sync_playwright().start()
    b = pw.chromium.launch(headless=True)
    ctx = b.new_context(viewport={"width":390,"height":844}, device_scale_factor=2,
                        user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15")
    pg = ctx.new_page(); errs = []
    pg.on("pageerror", lambda e: errs.append("PAGEERROR: " + str(e)))
    try:
        login(pg)
        target = find_text_analysis(pg)
        check("found a text-based written analysis", target is not None,
              "need a written submission with source_type=text + a related analysis")
        if not target:
            return
        aid, sid = target["aid"], str(target["sid"])
        print(f"    -> submission {sid} (analysis {aid}, {target['txtLen']} chars)")

        open_hist_detail(pg, aid)

        # 2) report copy-text card is mode=text, no OCR offer
        card = pg.evaluate("""(sid)=>{
          const c = document.querySelector('#hist-report .copytext-card[data-cts="'+sid+'"]');
          if (!c) return null;
          const pill = c.querySelector('summary .pill');
          const runOcr = [...c.querySelectorAll('button')].some(b=>/OCR/i.test(b.textContent));
          return {present:true, mode:c.dataset.ct,
                  pill: pill?pill.textContent.trim():'', runOcr:runOcr,
                  boxLen:(c.querySelector('.copytext-box')||{textContent:''}).textContent.length};
        }""", sid)
        check("report: copy-text card present", bool(card and card["present"]), "no .copytext-card")
        if card:
            check("report: card mode=text", card["mode"] == "text", f"mode={card['mode']}")
            check("report: card does NOT offer Run OCR", card["runOcr"] is False, f"runOcr={card['runOcr']}")
            check("report: card contains the pasted text", card["boxLen"] > 10, f"boxLen={card['boxLen']}")

        # 1) Annoter text view
        open_annot(pg)
        st = pg.evaluate("""()=>({
          hidden: document.getElementById('annot').hidden,
          textMode: ANNOT ? ANNOT.textMode : null,
          cards: document.querySelectorAll('#an-written .line-card').length,
          photoImg: !!document.getElementById('an-phimg'),
          dual: !!document.querySelector('#an-written .an-dual'),
          zoom: (()=>{const z=document.getElementById('an-zoomctl');return z?getComputedStyle(z).display:'x';})(),
          headerOcr: (()=>{const o=document.getElementById('an-ocr-btn');return o?getComputedStyle(o).display:'x';})(),
          runOcrBtn: document.querySelectorAll('#an-written [data-annocr]').length,
        })""")
        check("annoter: panel open", st["hidden"] is False, str(st))
        check("annoter: textMode flag set", st["textMode"] is True, str(st))
        check("annoter: line cards rendered", st["cards"] >= 1, str(st))
        check("annoter: NO photo column", st["photoImg"] is False and st["dual"] is False, str(st))
        check("annoter: zoom control hidden", st["zoom"] in ("none", "x"), str(st))
        check("annoter: header OCR button HIDDEN", st["headerOcr"] == "none", str(st))
        check("annoter: NO in-body Run-OCR button", st["runOcrBtn"] == 0, str(st))

        js_errs = [e for e in errs if "favicon" not in e.lower()]
        check("no JS errors", not js_errs, str(js_errs[:3]))
    finally:
        pg.close(); b.close(); pw.stop()

    print(f"\n{TOTAL-len(FAILS)}/{TOTAL} checks passed")
    print("FAILED:", FAILS if FAILS else "none")
    sys.exit(1 if FAILS else 0)

if __name__ == "__main__":
    main()
