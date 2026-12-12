// ui-annoter.js — P2.8 gen 2, Génération 2 (tâche 9, audit front 2026-12-02)
// Annoter (2026-10-08): teacher's pre-annotation overlay. Written =
// interleaved photo crops + OCR lines (click/click-drag a range → sticker +
// estimated level + note). Oral = synced audio + editable transcript.
// Document-level delegation registered ONCE (survives the history flow's
// innerHTML re-serialisation). Local state: ANNOT, ANNOT_STICKERS, AE,
// _anPageImgs. Loaded between ui-evaluator.js and app.js.
//
// NOTE: the app boot IIFE (applyI18n()/wireAuth()/authBoot()) is NOT here —
// it stays in app.js, which loads LAST, because it calls the auth + i18n
// wiring and must run after every module is defined.
/* ==================================================================
   Annoter (2026-10-08) — teacher's pre-annotation overlay.
   Written : interleaved photo crops + OCR lines; click / click-drag a
             range of lines → sticker + estimated level + note → save.
   Oral    : synchronized audio player, clickable/editable transcript;
             click a time range → same annotation tools; "Edit transcript"
             lets the teacher correct the ASR text (correction replaces
             the original for the evaluator, original kept in grey).
   All listener wiring is document-level delegation registered ONCE, so
   it survives the history flow's innerHTML re-serialisation (same
   robustness pattern as the attestation card / eval overlay).
   ================================================================== */
let ANNOT=null;
const ANNOT_STICKERS=['👍','👎','⭐','🔥','😠','🤔'];

function anAid(){
  const L=window.__last;
  if(L&&L.d&&L.d.id)return L.d.id;
  if(HIST_SEL&&HIST_SEL._aid)return HIST_SEL._aid;
  return null;
}
function anTranscript(){
  const L=window.__last;
  let tr=null;
  if(ANNOT&&ANNOT.tr)return ANNOT.tr;
  if(L&&L.d){
    if(L.d.transcript_correction&&L.d.transcript_correction.segments
       &&L.d.transcript_mode==='corrected'){
      /* corrected segments carry no word timings -> fall back to the
         original blob's words when the texts still match? NO: word
         indices are position-based; use original words only when the
         correction didn't change text (rare) — otherwise no words. */
      const orig=L.d.transcript||{};
      const sameText=(orig.segments||[]).length===(L.d.transcript_correction.segments||[]).length
        &&(orig.segments||[]).every((s,i)=>s.text===(L.d.transcript_correction.segments[i]||{}).text);
      tr={segments:L.d.transcript_correction.segments,duration_s:orig.duration_s||0,language:orig.language||'',
          words:sameText?(orig.words||[]):[]};
    } else if(L.d.transcript)tr=Object.assign({},L.d.transcript,{words:L.d.transcript.words||[]});
  }
  return tr;
}
async function openAnnot(btn){
  const aid=anAid();
  if(!aid)return toast(t('annot.noSub'));
  $('#annot').hidden=false;
  ANNOT={aid:aid,sid:null,sub:null,ocr:null,kind:null,pages:null,page:0,zoom:1,
        sel:null,segs:null,tr:null,annotations:[],links:[],editTr:false,
        linksLoaded:false,loading:false};
  anFillPanel();
  $('#an-written').innerHTML='';$('#an-oral').innerHTML='';
  $('#an-list').innerHTML='';$('#an-pagenav').innerHTML='';
  try{
    /* fetch the analysis once: authoritative submission_id + oral transcript */
    const a=await api('/api/analyses/'+aid);
    const sid=a.submission_id;
    if(!sid)throw new Error('no submission');
    ANNOT.sid=sid;
    const sub=await api('/api/submissions/'+sid);
    ANNOT.sub=sub;ANNOT.kind=sub.kind;
    let ocrState=null;try{ocrState=await api(`/api/submissions/${sid}.ocr`);}catch(e){}
    ANNOT.ocr=(ocrState&&ocrState.ocr&&ocrState.ocr.pages)?ocrState.ocr:null;
    /* auto-OCR (2026-11-21): the backend enqueues the OCR job right after
       the AI analysis — when the teacher opens the Annoter in that window,
       `running` is true and the Annoter follows the job instead of showing
       a re-launch button that would 409. */
    ANNOT.ocrRunning=!!(ocrState&&ocrState.running);
    ANNOT.ocrJobId=ocrState?ocrState.job_id:null;
    if(sub.kind==='written'){
      const pp=(sub.payload_meta&&sub.payload_meta.page_paths)||[];
      if(!pp.length&&(!ANNOT.ocr||!ANNOT.ocr.pages.length)){
        /* 2026-11-29 (tibo): a text-based written copy (pasted text, or a
           text-layer PDF whose pages were extracted to text) has NOTHING to
           OCR — never offer a useless "Run OCR". Render the stored text as
           one virtual page of lines instead: the word-selection + annotation
           machinery (anPageLines/anPageWords/anSpanNow + the server's text
           fallback in _validate_annotation_span) all work on it unchanged. */
        const txt=(sub.payload_path||'').trim();
        if(txt){
          ANNOT.textMode=true;
          ANNOT.pages=[];
          ANNOT.ocr={pages:[{lines:txt.split('\n').map((ln,i)=>({i:i,text:ln}))}]};
        } else {
          $('#annot').hidden=true;ANNOT=null;return toast(t('annot.noPhotos'));
        }
      } else {
        ANNOT.pages=pp;
      }
    } else {
      if(!(sub.payload_meta&&sub.payload_meta.audio_name)){
        $('#annot').hidden=true;ANNOT=null;return toast(t('annot.noAudio'));
      }
      let tr=null;
      try{tr=JSON.parse(a.transcript_json);}catch(e){}
      if(tr&&tr.segments)ANNOT.tr={segments:tr.segments,duration_s:tr.duration_s||sub.duration_s||0,language:tr.language||'',words:tr.words||[]};
      ANNOT.transcriptMode=a.transcript_mode||'original';
      try{ANNOT.correction=JSON.parse(a.transcript_correction_json)||null;}catch(e){ANNOT.correction=null;}
    }
    const ann=(await api(`/api/submissions/${sid}/annotations`)).annotations||[];
    ANNOT.annotations=ann;
    await anLoadLinks();
  }catch(e){
    $('#annot').hidden=true;ANNOT=null;
    return toast(t('annot.loadErr')+' '+(e.message||''));
  }
  anPaintHeader();
  anPaintPageNav();
  anPaintModeControls();
  if(ANNOT.kind==='written')anRenderWritten(); else anRenderOral();
  anRenderList();
  $('#an-ocr-btn').textContent=t('annot.ocr');
  /* 2026-11-29 (tibo): a text-based copy (pasted text / text-layer PDF) has
     NOTHING to OCR — the header OCR button is useless there, hide it. */
  $('#an-ocr-btn').style.display=(ANNOT.kind==='written'&&ANNOT.textMode===true)?'none':'';
}
function anPaintModeControls(){
  /* zoom only makes sense for written copies with pages */
  const w=ANNOT.kind==='written'&&!!(ANNOT.pages||[]).length;
  const zc=$('#an-zoomctl');if(zc)zc.style.display=w?'flex':'none';
}
function anPaintHeader(){
  $('#an-title-txt').textContent=(ANNOT.sub&&(ANNOT.sub.title||''))||'';
  $('#an-kind-pill').textContent=(ANNOT.sub&&ANNOT.sub.kind)==='oral'?t('annot.kindOral'):t('annot.kindWritten');
}
function anPaintPageNav(){
  if(ANNOT.kind!=='written'||!ANNOT.ocr)return;
  const n=ANNOT.ocr.pages.length;
  $('#an-pagenav').innerHTML=n>1?[...Array(n).keys()].map(i=>
    `<button data-annpg="${i}" class="${i===ANNOT.page?'on':''}">${i+1}</button>`).join(''):'';
}
function anPageLines(){
  const p=(ANNOT.ocr&&ANNOT.ocr.pages[ANNOT.page])||{lines:[]};
  /* new OCR format: line.box=[x0,y0,x1,y1] (0..1000); legacy: line.y0/y1
     (px). The LLM returns lines already in reading order, so this sort is
     only a safety net — fall back to the stored index when no y is present. */
  return (p.lines||[]).slice().sort((a,b)=>{
    const ya=(a.box&&a.box[1]!=null)?a.box[1]:(a.y0||0);
    const yb=(b.box&&b.box[1]!=null)?b.box[1]:(b.y0||0);
    if(ya!==yb)return ya-yb;
    return (a.i||0)-(b.i||0);
  });
}
/* one decoded page image per page (the v2 fake "#t=fragment" crop never worked:
   browsers ignore URL fragments, so every band re-rendered the WHOLE page) */
const _anPageImgs=new Map();
function anPageImg(page){
  if(_anPageImgs.has(page))return _anPageImgs.get(page);
  const p=new Promise((res,rej)=>{
    const img=new Image();
    img.onload=()=>res(img);
    img.onerror=()=>rej(new Error('page image load failed'));
    img.src=`/api/files/${ANNOT.pages[page]}?v=${Date.now()}`;
  });
  _anPageImgs.set(page,p);
  return p;
}
function anZoomApply(){
  const z=Math.min(3,Math.max(.6,ANNOT.zoom||1));
  ANNOT.zoom=z;
  /* zoom = transcript font scale (CSS var --anzoom on the dual view): the
     photo keeps its own scroll/zoom, only the transcript text scales. */
  const dual=$('#an-written .an-dual');
  if(dual)dual.style.setProperty('--anzoom',z);
  const lbl=$('#an-zoom-lbl');if(lbl)lbl.textContent='×'+z.toFixed(1);
}
function anZoom(dir){
  if(!ANNOT||ANNOT.kind!=='written')return;
  const z=Math.min(3,Math.max(.6,(ANNOT.zoom||1)+(dir>0?0.25:-0.25)));
  ANNOT.zoom=+(Math.round(z*100)/100);
  anZoomApply();
}
/* ---------------------------------------------------------------------------
   OCR text markers (2026-10-17): the LLM transcribes ratures / tape / French
   / illegible words with inline markers. Rendered per word by
   anOcrWordsHtml() with dedicated styling:
     [X:word] -> <span class="mk-x">word</span>  (struck through, rature)
     [TAPE]   -> <span class="mk-tape">TAPE</span>
     [FR]     -> <sup class="mk-fr">FR</sup>      (word is in French)
     [?]      -> <span class="mk-q">?</span>      (illegible word slot)
   NOTE: the RAW text (markers included) is what the word tokenization
   (anPageWords) and the server's quote are built from, so markers stay
   whole tokens. */
/* normalized 0..1000 box -> CSS % value for the page image. box =
   [x0,y0,x1,y1]. When the LLM gave no usable box (older OCR blobs or a line
   it couldn't locate), fall back to a band estimated from the line's position
   among the page's lines (full width for x, proportional slice for y). */
function anBoxPct(ln,coord){
  const b=ln.box;
  if(Array.isArray(b)&&b.length===4)return b[['x0','y0','x1','y1'].indexOf(coord)];
  const lines=anPageLines();
  const n=lines.length||1;
  const i=Math.max(0,lines.findIndex(l=>l.i===ln.i));
  if(coord==='x0')return 0;
  if(coord==='x1')return 1000;
  if(coord==='y0')return i*1000/n;
  return Math.min(1000,(i+1)*1000/n);
}
/* Word tokenization of the CURRENT page (2026-10-18 word selection).
   Global list + each word's owning stored line index. MUST stay
   byte-identical to the server `_page_words()` in app/routes_annotate.py
   (same split(" "), same line ORDER = anPageLines() order). The server
   derives start_line/end_line from these, so a desync would silently
   mis-highlight. Word index = position in ANNOT._wwords (page-scoped,
   rebuilt on every page render). */
function anPageWords(){
  const words=[],lineOf=[];
  anPageLines().forEach(ln=>{
    const toks=(ln.text||'').split(' ');
    for(let k=0;k<toks.length;k++){words.push(toks[k]);lineOf.push(ln.i);}
  });
  return {words, lineOf};
}
function anPageLineStarts(){
  /* stored line index -> its position (0-based) in the anPageLines() order,
     plus the global word index of that line's first word */
  const lines=anPageLines();
  const pos={};lines.forEach((ln,idx)=>pos[ln.i]=idx);
  const firstWord={};let g=0;
  lines.forEach(ln=>{firstWord[ln.i]=g;g+=(ln.text||'').split(' ').length;});
  return {lines,pos,firstWord};
}
/* 2026-12-10 word-annotation chip fix — the EXACT set of stored line indices
   an annotation's WORD span covers, instead of the server's contiguous
   [start_line..end_line] range. The range is only valid when the OCR logical
   line order equals the box reading order; when it does NOT (a page whose
   lines' y0 order differs from their stored index `i`), the range over-covers
   intermediate lines and can MISS lines that actually hold selected words.
   `ANNOT._wlineOf` (page-scoped, global word idx -> stored line i) is the
   byte-identical mirror of the server's `_page_words()`, so iterating the
   word range gives the precise covered lines. Returns null when the span is
   not word-based or the page word map is unavailable (text-mode copies /
   legacy), in which case callers fall back to the contiguous range. */
function anWordCoveredSet(s){
  if(!s||s.start_word==null)return null;
  const m=ANNOT&&ANNOT._wlineOf;
  if(!m||!m.length||((s.page||0)!==ANNOT.page))return null;
  const set=new Set();
  for(let i=+s.start_word;i<=+s.end_word&&i<m.length;i++)set.add(m[i]);
  return set.size?set:null;
}
/* Does annotation `a` cover stored line `lineI`? Word-based spans use the
   exact word->line map; legacy line/char spans keep the contiguous range. */
function annCoversLine(a,lineI){
  const s=a.span||{};
  const ws=anWordCoveredSet(s);
  if(ws)return ws.has(lineI);
  const sl=s.start_line||0,el=s.end_line!=null?s.end_line:sl;
  return lineI>=sl&&lineI<=el;
}
function anOcrWordsHtml(txt,globalStart){
  /* render the line's text as clickable .an-w word spans; `globalStart` is
     the global word index of the first token (page-scoped). Marker tokens
     ([X:word] / [TAPE] / [FR] / [?]) stay ONE token and inherit the
     dedicated marker styling through the .an-w wrapper. */
  const toks=(txt||'').split(' ');
  let s=globalStart;
  return toks.map(tk=>{
    const w=s++;
    let inner=esc(tk);
    if(tk.indexOf('[X:')===0){
      const m=tk.match(/^\[X:([^\]]+)\]$/);
      inner=m?`<span class="mk-x" title="rature (mot biffé par l'élève)">${esc(m[1])}</span>`:esc(tk);
    } else if(tk==='[TAPE]'){
      inner=`<span class="mk-tape" title="mot recouvert de scotch, illisible">TAPE</span>`;
    } else if(tk==='[FR]'){
      inner=`<sup class="mk-fr" title="mot en français">FR</sup>`;
    } else if(tk==='[?]'){
      inner=`<span class="mk-q" title="illisible">?</span>`;
    }
    const sel=ANNOT.wsel&&w>=ANNOT.wsel.i0&&w<=ANNOT.wsel.i1;
    const anchor=sel&&ANNOT.wsel.anchor===w;
    const cls='an-w'+(sel?' an-wsel':'')+(anchor?' an-wsel-anchor':'');
    return `<span class="${cls}" data-anw="${w}">${inner}</span>`;
  }).join(' ');
}
async function anRenderWritten(){
  const pg=ANNOT.ocr?ANNOT.ocr.pages[ANNOT.page]:null;
  if(!pg){
    if(ANNOT.ocrRunning){
      /* auto-OCR in flight (enqueued by the backend after the analysis) —
         follow it: poll the submission's OCR and re-render when it lands. */
      $('#an-written').innerHTML=`<div class="card muted">${t('annot.ocrRunning')}<br><span class="pill">⏳ ${t('annot.ocr')}…</span></div>`;
      anWatchOcr();
    } else {
      /* No OCR page AND not in flight. A photo copy that simply has no OCR yet
         still offers the manual "Run OCR" button; a TEXT-based copy (no photos
         to OCR) must NOT — it has nothing to OCR, so just show the note. */
      const canOcr = !ANNOT.textMode;
      $('#an-written').innerHTML=`<div class="card muted">${t('annot.noOcr')}${canOcr?`<br><button class="btn" data-annocr="1">${t('annot.ocr')}</button>`:''}</div>`;
    }
    return;
  }
  const lines=anPageLines();
  /* rebuild the page's global word index (MUST mirror the server's
     `_page_words` byte-identically, incl. the anPageLines() order) */
  const pw=anPageWords();
  ANNOT._wwords=pw.words;ANNOT._wlineOf=pw.lineOf;
  const anns=ANNOT.annotations.filter(a=>((a.span||{}).page||0)===ANNOT.page);
  const annLines=new Set();
  /* 2026-12-10: highlight (.an-hl) only the lines an annotation ACTUALLY
     covers. Word-based spans use the exact word->line map (anWordCoveredSet)
     so a page whose logical order != box order doesn't over/under-highlight;
     legacy line/char spans keep the contiguous [start_line..end_line] range. */
  anns.forEach(a=>{
    const ws=anWordCoveredSet(a.span||{});
    if(ws){ws.forEach(li=>annLines.add(li));return;}
    const s=a.span||{};const sl=s.start_line||0,el=s.end_line!=null?s.end_line:sl;
    for(let i=sl;i<=el;i++)annLines.add(i);
  });
  /* render token: a fast page switch must not let a stale async render win */
  ANNOT._writTok=(ANNOT._writTok||0)+1;
  const tok=ANNOT._writTok,myPage=ANNOT.page;
  if(ANNOT.textMode){
    /* 2026-11-29: text-based copy — no photo column, transcript-only view.
       Same line cards / word selection / annotation chips as the photo
       view; the geometry-less `ph-box` painting is simply skipped. */
    $('#an-written').innerHTML=
      `<div class="an-viewbar">${t('annot.kindWritten')} · ${esc((ANNOT.sub&&(ANNOT.sub.payload_path)||'').split('\n')[0]||'').slice(0,40)}…</div>
      <div class="an-transcol only" id="an-transcol"></div>`;
  } else {
    /* DUAL VIEW: page photo (left, with per-line marker boxes) + transcript
       line cards (right). The photo is the single source of geometry. */
    const url=ANNOT.pages[ANNOT.page];
    $('#an-written').innerHTML=
      `<div class="an-viewbar">${t('annot.page')}${ANNOT.page+1} · ${t('annot.hintWritten')}</div>
      <div class="an-dual">
        <div class="an-photocol"><div class="an-phwrap" id="an-phwrap">
          <img id="an-phimg" src="/api/files/${url}?v=${Date.now()}" alt="">
        </div></div>
        <div class="an-transcol" id="an-transcol"></div>
      </div>`;
    anZoomApply();
  }
  const host=$('#an-transcol');
  if(!host)return;
  const starts=anPageLineStarts();
  for(const ln of lines){
    /* 2026-12-10: chip a line card only when the annotation ACTUALLY covers
       that line. Word-based spans -> exact word->line set (annCoversLine),
       so the chip count = the distinct covered lines the test counts from
       .an-w.an-wsel; the old contiguous [start_line..end_line] range
       over-covered when the OCR logical order != the box reading order. */
    const annsL=anns.filter(a=>annCoversLine(a,ln.i));
    const chips=annsL.map(a=>`<span class="an-chip" data-ann="${a.id}">${a.sticker||'✏️'}${a.level?`<b class="an-chip-lvl">${esc(a.level)}</b>`:''}</span>`).join('');
    /* is this line touched by the word selection? Mirror the server's
       start_line/end_line derivation: covered lines = [lineOf[i0] ..
       lineOf[i1]] over the anPageLines() order (contiguous, since the
       word indices are ordered). */
    let lineSel=false;
    if(ANNOT.wsel){
      const lo=starts.pos[ANNOT._wlineOf[ANNOT.wsel.i0]];
      const hi=starts.pos[ANNOT._wlineOf[ANNOT.wsel.i1]];
      lineSel=starts.pos[ln.i]>=lo&&starts.pos[ln.i]<=hi;
    }
    const card=document.createElement('div');
    card.className='line-card';
    card.dataset.line=ln.i;
    card.innerHTML=`${chips}
      <div class="lc-ocr"><span class="lc-lno">${ln.i+1}</span><span class="lc-text">${anOcrWordsHtml(ln.text||'',starts.firstWord[ln.i])}</span></div>`;
    if(lineSel)card.classList.add('an-sel');
    if(annLines.has(ln.i))card.classList.add('an-hl');
    host.appendChild(card);
  }
  await anPaintPhotoBoxes();
  $('#an-written').hidden=false;$('#an-oral').hidden=true;
  anSyncSel();
}
/* paint one .ph-box over the page photo for every OCR line (absolute, % of
   the image), then apply the current selection. Called by anRenderWritten
   and by anSyncSel (cheap DOM patch). */
async function anPaintPhotoBoxes(){
  if(!ANNOT||ANNOT.kind!=='written')return;
  const img=$('#an-phimg');const wrap=$('#an-phwrap');
  if(!img||!wrap)return;
  if(img.naturalWidth===0){await anPageImg(ANNOT.page).catch(()=>{});}
  const lines=anPageLines();
  const old=wrap.querySelectorAll('.ph-box');old.forEach(b=>b.remove());
  for(const ln of lines){
    const d=document.createElement('div');
    d.className='ph-box';
    d.dataset.line=ln.i;
    const x0=anBoxPct(ln,'x0'),x1=anBoxPct(ln,'x1'),y0=anBoxPct(ln,'y0'),y1=anBoxPct(ln,'y1');
    d.style.cssText=`left:${x0/10}%;top:${y0/10}%;width:${Math.max(1,(x1-x0)/10)}%;height:${Math.max(1,(y1-y0)/10)}%`;
    wrap.appendChild(d);
  }
  anSyncPhotoSel();
}
/* highlight the photo boxes of the selected lines (+ peek the hovered one),
   and while a word selection is open CROP the photo: 4 opaque masks (children
   of a wrapper sized exactly like the image) hide everything outside the
   covered lines' bbox (+ margin) so only the relevant band stays visible.
   Without a selection the full photo shows. */
function anSyncPhotoSel(){
  if(!ANNOT||ANNOT.kind!=='written')return;
  /* covered line SET: for a word selection, the exact lines the selected
     words own (via the _wlineOf map). The old code used the contiguous
     [lineOf[i0]..lineOf[i1]] range, which over-lights intermediate lines and
     over-crops the photo when the OCR logical order != the box reading order
     (same root cause as the 2026-12-10 chip fix). Legacy (no word selection)
     falls back to a single-line peek range. */
  let covered=null;
  if(ANNOT.wsel&&ANNOT._wlineOf){
    covered=new Set();
    for(let i=ANNOT.wsel.i0;i<=ANNOT.wsel.i1&&i<ANNOT._wlineOf.length;i++)covered.add(ANNOT._wlineOf[i]);
  }
  const inSel=i=>covered&&covered.has(i);
  $$('#an-phwrap .ph-box').forEach(b=>{
    const i=+b.dataset.line;
    const sel=inSel(i);
    const peek=!!(ANNOT._peekLine!=null&&i===ANNOT._peekLine);
    b.classList.toggle('on',sel);
    b.classList.toggle('peek',peek&&!sel);
  });
  anCropPhoto(covered);
}
/* (re)build the crop masks for the covered line SET (null = no selection ->
   full photo). The mask host is a position:relative div that wraps the <img>
   so percentages map to the image pixels, NOT the column. */
function anCropPhoto(covered){
  const wrap=$('#an-phwrap');if(!wrap)return;
  const img=$('#an-phimg');if(!img)return;
  /* always rebuild (cheap: a handful of divs) so page/selection changes
     never leave stale masks behind. The <img> may currently live INSIDE the
     old .an-croph — re-parent it back to the wrap first, otherwise removing
     the wrapper would delete the image with it. */
  const stale=wrap.querySelector('.an-croph');
  if(stale){wrap.insertBefore(img,stale);stale.remove();}
  if(!covered||!covered.size)return;
  const lines=anPageLines();
  const boxes=[];
  covered.forEach(i=>{const ln=lines.find(l=>l.i===i);if(ln&&Array.isArray(ln.box)&&ln.box.length===4)boxes.push(ln.box);});
  if(!boxes.length)return;
  /* margins in 0..1000 space (~ a few px on real pages) */
  const MX=20,MY=45;
  const x0=Math.max(0,Math.min(...boxes.map(b=>b[0]))-MX);
  const x1=Math.min(1000,Math.max(...boxes.map(b=>b[2]))+MX);
  const y0=Math.max(0,Math.min(...boxes.map(b=>b[1]))-MY);
  const y1=Math.min(1000,Math.max(...boxes.map(b=>b[3]))+MY);
  const host=document.createElement('div');
  host.className='an-croph';host.style.cssText='position:relative;display:inline-block;line-height:0';
  wrap.insertBefore(host,img);
  host.appendChild(img);
  const add=(style)=>{const d=document.createElement('div');d.className='an-crop';d.style.cssText=style;host.appendChild(d);};
  add(`left:0;top:0;width:100%;height:${y0/10}%`);
  add(`left:0;bottom:0;width:100%;height:${(100-y1)/10}%`);
  add(`left:0;top:${y0/10}%;width:${x0/10}%;height:${(y1-y0)/10}%`);
  add(`right:0;top:${y0/10}%;width:${(100-x1)/10}%;height:${(y1-y0)/10}%`);
  const ctag=document.createElement('div');
  ctag.className='an-crop-tag';
  ctag.style.cssText=`top:${y0/10}%;left:${Math.max(x0,0)/10}%;margin-top:2px;margin-left:4px`;
  ctag.textContent=t('annot.cropSel');
  host.appendChild(ctag);
}
function anRenderOral(){
  const sub=ANNOT.sub,tm=sub.payload_meta||{};
  const url=tm.audio_name?`/api/files/${tm.audio_name}`:'';
  const tr=anTranscript();
  const segs=(tr&&tr.segments)||[];
  /* word timings: new analyses persist `words` [{w,start,end}] in the
     transcript blob; legacy analyses (pre 2026-10-18) have none -> fall
     back to segment-level selection (the span API is unchanged either way) */
  const owords=(tr&&tr.words)||[];
  const owordSegs=[]; /* owordSegs[segIdx] = global word indices inside that segment */
  if(owords.length){
    segs.forEach(()=>owordSegs.push([]));
    owords.forEach((w,gi)=>{
      let s=-1;
      for(let i=0;i<segs.length;i++){
        if(w.start>=segs[i].start&&w.start<=(segs[i].end||segs[i].start)){s=i;break;}
      }
      owordSegs[Math.max(0,s)].push(gi);
    });
  }
  const hasCorr=!!ANNOT.correction&&!!(ANNOT.correction.segments||[]).length;
  /* segments covered by at least one saved oral annotation -> yellow
     highlight + clickable chip (parity with the written .line-card.an-hl) */
  const annCov=new Set();
  ANNOT.annotations.filter(a=>((a.span||{}).start_s)!=null).forEach(a=>{
    const s0=(a.span||{}).start_s||0,s1=(a.span||{}).end_s||0;
    segs.forEach((s,i)=>{if(s.start< s1&&(s.end||s.start)>s0)annCov.add(i);});
  });
  /* segments covered by the PENDING word selection */
  let selS0=-1,selS1=-1;
  if(ANNOT.ow&&owords.length){
    selS0=owords[ANNOT.ow.i0].start;selS1=owords[ANNOT.ow.i1].end;
  } else if(ANNOT.segs&&ANNOT.segs.size){
    selS0=1e9;selS1=-1;
    ANNOT.segs.forEach(i=>{const s=segs[i];if(s){selS0=Math.min(selS0,s.start||0);selS1=Math.max(selS1,(s.end||s.start)||0);}});
  }
  const segSel=i=>selS1>selS0&&segs[i]&&segs[i].start<selS1&&(segs[i].end||segs[i].start)>selS0;
  $('#an-oral').innerHTML=`
  <div class="an-player">
    <audio controls ${url?`preload="metadata"`:'hidden'} data-an-audio></audio>
    <div class="an-tl"><span data-an-cur>00:00</span> / ${fmtTs((tr&&tr.duration_s)||sub.duration_s||0)}
      <span style="flex:1"></span>
      <button class="btn sm" id="an-tsedit" data-an-tsedit>${t('annot.editTranscript')}</button>
      <button class="btn sm ghost" id="an-tssave" data-an-tssave hidden>${t('annot.saveTranscript')}</button>
      ${hasCorr?`<button class="btn sm ghost" id="an-tdisc" data-an-tdisc>${t('annot.discardTranscript')}</button>`:''}
    </div>
    <div class="an-mode-seg">
      <button data-an-mode="original" class="${(ANNOT.transcriptMode||'original')==='original'?'on':''}">${t('annot.transOrig')}</button>
      <button data-an-mode="corrected" class="${ANNOT.transcriptMode==='corrected'?'on':''}" ${hasCorr?'':'disabled'}>${t('annot.transCorr')}</button>
    </div>
  </div>
  <div class="an-trans" data-an-trans>
    ${segs.map((s,i)=>{const cov=annCov.has(i);
      const chips=ANNOT.annotations.filter(a=>cov&&((a.span||{}).start_s||0)>= (s.start||0)&&((a.span||{}).start_s||0)<=(s.end||s.start))
        .map(a=>`<span class="an-chip" data-ann="${a.id}">${a.sticker||'✏️'}${a.level?`<b class="an-chip-lvl">${esc(a.level)}</b>`:''}</span>`).join('');
      const gis=owordSegs[i]||[];
      const body=gis.length
        ?gis.map(gi=>{
          const on=!!(ANNOT.ow&&gi>=ANNOT.ow.i0&&gi<=ANNOT.ow.i1);
          const anchor=on&&ANNOT.ow.anchor===gi;
          return `<span class="an-w${on?' an-wsel':''}${anchor?' an-wsel-anchor':''}" data-awn="${gi}">${esc(owords[gi].w)}</span>`;
        }).join(' ')
        :esc(s.text||'');
      return `<div class="an-tseg${cov?' an-hl':''}${segSel(i)?' an-sel':''}" data-idx="${i}">${chips}<span class="ts">[${fmtTs(s.start||0)}]</span><span class="an-tsegt">${body}</span></div>`;}).join('')}
  </div>`;
  $('#an-oral').hidden=false;$('#an-written').hidden=true;
  const au=$('#an-oral audio');
  if(url)au.src=url; else au.hidden=true;
  /* one timeupdate listener per element (re-renders replace the <audio>) */
  au.addEventListener('timeupdate',anTimeUpdate);
  if(ANNOT._lastAudio)ANNOT._lastAudio.pause&&ANNOT._lastAudio.pause();
  ANNOT._lastAudio=au;
  anTimeUpdate();
  anSyncSel();
}
/* seek the player to a transcript segment + immediately mark it active */
function anSeekTo(idx){
  if(!ANNOT)return;
  const tr=anTranscript();const segs=(tr&&tr.segments)||[];
  const s=segs[idx];const au=$('#an-oral audio');
  if(!s||!au||!au.src)return;
  au.currentTime=Math.max(0,s.start||0);
  au.currentTime=au.currentTime;   /* commit the seek */
  anTimeUpdate();
}
/* seek the player to an absolute time (word selection, 2026-10-18) */
function anSeekToTime(sec){
  const au=$('#an-oral audio');
  if(!au||!au.src)return;
  au.currentTime=Math.max(0,sec);
  anTimeUpdate();
}
function anTimeUpdate(){
  const au=$('#an-oral audio');
  if(!au)return;
  const cur=au.currentTime||0;
  const c=$('[data-an-cur]');if(c)c.textContent=fmtTs(cur);
  const tr=anTranscript();const segs=(tr&&tr.segments)||[];
  let activeEl=null;
  $$('#an-oral .an-tseg').forEach(el=>{
    const i=+el.dataset.idx,s=segs[i];
    const on=!!s&&cur>=s.start&&cur<s.end;
    el.classList.toggle('on',on);
    if(on)activeEl=el;
  });
  /* follow the playhead: keep the active line in view while the audio is
     actually playing (never fight the user's scroll when paused). 'nearest'
     only scrolls when the active line has left the pane. */
  if(activeEl&&!au.paused&&ANNOT&&ANNOT.kind==='oral')
    activeEl.scrollIntoView({block:'nearest'});
  /* auto-stop at the end of a pending word selection (seek-to-start +
     stop-at-end, tibo 2026-10-18) */
  if(au.dataset.stopAt&&!au.paused&&cur>=+au.dataset.stopAt){
    au.pause();delete au.dataset.stopAt;
  }
}
/* ---- selection (written word range / oral word-or-segment range) ---- */
/* written word selection: click (or drag) a first word, then a last word.
   ANNOT.wsel={i0,i1,anchor}; i0<=i1 always, anchor = the FIRST-clicked word
   (a second click on the anchor clears the selection). Word indices are
   GLOBAL per page (ANNOT._wwords), rebuilt on each anRenderWritten. */
function anSelectWord(w){
  if(!ANNOT||ANNOT.kind!=='written')return;
  const words=ANNOT._wwords||[];
  if(w<0||w>=words.length)return;
  if(ANNOT.wsel){
    if(ANNOT.wsel.anchor===w){ANNOT.wsel=null;anSyncSel();anPanelFill();return;}
    const i0=Math.min(ANNOT.wsel.anchor,w),i1=Math.max(ANNOT.wsel.anchor,w);
    ANNOT.wsel={i0,i1,anchor:w};
  } else {
    ANNOT.wsel={i0:w,i1:w,anchor:w};
  }
  anSyncSel();anPanelFill();
}
/* oral word selection (when the transcript blob carries word timings).
   ANNOT.ow={i0,i1,anchor}; the player seeks to the first word and auto-stops
   at the last word's end (see anTimeUpdate). */
function anSelectOwWord(w){
  if(!ANNOT||ANNOT.kind!=='oral')return;
  const words=(anTranscript()||{}).words||[];
  if(w<0||w>=words.length)return;
  if(ANNOT.ow){
    if(ANNOT.ow.anchor===w){ANNOT.ow=null;anSyncSel();anPanelFill();return;}
    const i0=Math.min(ANNOT.ow.anchor,w),i1=Math.max(ANNOT.ow.anchor,w);
    ANNOT.ow={i0,i1,anchor:w};
  } else {
    ANNOT.ow={i0:w,i1:w,anchor:w};
  }
  anSyncSel();anPanelFill();
  /* seek the player to the selection start (auto-stop armed in anPanelFill) */
  anSeekToTime(words[ANNOT.ow.i0].start||0);
}
function anSelect(line,ext){
  if(!ANNOT)return;
  if(ANNOT.kind==='written'){
    /* written selection is now WORD-based (2026-10-18); clicking the card
       background (line number / padding) selects the FIRST word of that
       line (extending from the current anchor, like clicking any word) */
    let gi=-1;
    for(let i=0;i<(ANNOT._wlineOf||[]).length;i++){
      if(ANNOT._wlineOf[i]===line){gi=i;break;}
    }
    if(gi>=0)anSelectWord(gi);
    return;
  }
  /* oral: word-based when word timings exist, otherwise the classic
     contiguous segment range (unchanged behavior for legacy analyses) */
  const owords=((anTranscript()||{}).words)||[];
  if(owords.length){
    /* clicking the card background falls back to a segment anchor */
    if(ANNOT.ow){ANNOT.ow=null;ANNOT.segs=new Set([line]);anSyncSel();anPanelFill();return;}
    ANNOT.segs=new Set([line]);
    anSyncSel();anPanelFill();
    return;
  }
  if(ANNOT.segs&&ANNOT.segs.size===1&&ANNOT.segs.has(line)){
    ANNOT.segs=null;anSyncSel();anPanelFill();return;
  }
  if(ANNOT.segs&&ANNOT.segs.size){
    /* i0 comes from a NON-EMPTY set, so it's always finite — spreading an
       empty Set gives Math.min()=Infinity and the range loop below would
       run to Infinity ("Set maximum size exceeded", renderer crash). */
    const i0=Math.min(...ANNOT.segs);
    const s=new Set();
    const lo=Math.min(i0,line),hi=Math.max(i0,line);
    for(let i=lo;i<=hi;i++)s.add(i);
    ANNOT.segs=s;
  } else {
    ANNOT.segs=new Set([line]);
  }
  anSyncSel();anPanelFill();
}
function anClearSel(){
  ANNOT.segs=null;ANNOT.wsel=null;ANNOT.ow=null;
  anSyncSel();anPanelFill();
}
/* keep the top-bar clear icon visible only while a selection exists
   (moved from the bottom panel 2026-10-10 — tibo wanted it up top) */
function anSyncClearBtn(){
  const b=$('#an-clear-sel');
  if(!b||!ANNOT)return;
  const has=ANNOT.kind==='written'
    ?!!ANNOT.wsel
    :!!((ANNOT.ow)||(ANNOT.segs&&ANNOT.segs.size));
  b.style.display=has?'':'none';
  b.title=t('annot.clearSel');
}
function anSyncSel(){
  if(!ANNOT)return;
  if(ANNOT.kind==='written'){
    $$('#an-written .line-card').forEach(el=>{
      const i=+el.dataset.line;
      el.classList.toggle('an-sel',anLineInWordSel(i));
    });
    $$('#an-written .an-w').forEach(el=>{
      const w=+el.dataset.anw;
      const on=!!(ANNOT.wsel&&w>=ANNOT.wsel.i0&&w<=ANNOT.wsel.i1);
      el.classList.toggle('an-wsel',on);
      el.classList.toggle('an-wsel-anchor',on&&ANNOT.wsel&&ANNOT.wsel.anchor===w);
    });
    anSyncPhotoSel();
  } else {
    $$('#an-oral .an-tseg').forEach(el=>{
      const i=+el.dataset.idx;
      el.classList.toggle('an-sel',anOralSegSelected(i));
    });
    $$('#an-oral .an-w').forEach(el=>{
      const w=+el.dataset.awn;
      const on=!!(ANNOT.ow&&w>=ANNOT.ow.i0&&w<=ANNOT.ow.i1);
      el.classList.toggle('an-wsel',on);
      el.classList.toggle('an-wsel-anchor',on&&ANNOT.ow&&ANNOT.ow.anchor===w);
    });
  }
}
/* is stored line index i covered by the written word selection? (mirrors
   the server's start_line/end_line derivation) */
function anLineInWordSel(i){
  if(!ANNOT||!ANNOT.wsel||!ANNOT._wlineOf)return false;
  const lo=ANNOT._wlineOf[ANNOT.wsel.i0],hi=ANNOT._wlineOf[ANNOT.wsel.i1];
  return i>=lo&&i<=hi;
}
/* is oral segment i covered by the pending selection (words or segments)? */
function anOralSegSelected(i){
  if(!ANNOT)return false;
  const segs=((anTranscript()||{}).segments)||[];
  const s=segs[i];if(!s)return false;
  if(ANNOT.ow){
    const words=(anTranscript()||{}).words||[];
    if(!words.length)return false;
    const s0=words[ANNOT.ow.i0].start,s1=words[ANNOT.ow.i1].end;
    return s.start<s1&&(s.end||s.start)>s0;
  }
  if(ANNOT.segs&&ANNOT.segs.size){
    let s0=1e9,s1=-1;
    ANNOT.segs.forEach(j=>{const x=segs[j];if(x){s0=Math.min(s0,x.start||0);s1=Math.max(s1,x.end||0);}});
    return s.start<s1&&(s.end||s.start)>s0;
  }
  return false;
}
function anPanelFill(){
  if(!ANNOT)return;
  const q=$('#an-quote');
  anSyncClearBtn();
  if(ANNOT.kind==='written'&&ANNOT.wsel){
    const words=ANNOT._wwords||[];
    const out=[];for(let i=ANNOT.wsel.i0;i<=ANNOT.wsel.i1;i++)out.push(words[i]);
    const qq=out.join(' ').trim();
    const lo=ANNOT._wlineOf[ANNOT.wsel.i0],hi=ANNOT._wlineOf[ANNOT.wsel.i1];
    q.innerHTML=qq?`« ${esc(qq.slice(0,220))}${qq.length>220?'…':''} »`:`<span class="an-qmuted">${t('annot.select')}</span>`;
    $('#an-hint').textContent=`${ANNOT.wsel.i0+1}→${ANNOT.wsel.i1+1} · ${lo+1}–${hi+1} / ${t('annot.page')} ${ANNOT.page+1}`;
  } else if(ANNOT.kind==='oral'){
    const tr=anTranscript();const segs=(tr&&tr.segments)||[];
    const words=(tr&&tr.words)||[];
    let s0=1e9,s1=-1;
    if(ANNOT.ow&&words.length){
      s0=words[ANNOT.ow.i0].start||0;s1=words[ANNOT.ow.i1].end||0;
      const out=[];for(let i=ANNOT.ow.i0;i<=ANNOT.ow.i1;i++)out.push(words[i].w||'');
      const qq=out.join(' ').trim();
      q.innerHTML=qq?`« ${esc(qq.slice(0,220))}${qq.length>220?'…':''} »`:`<span class="an-qmuted">${t('annot.select')}</span>`;
      $('#an-hint').textContent=`${ANNOT.ow.i0+1}→${ANNOT.ow.i1+1} · [${fmtTs(s0)} → ${fmtTs(s1)}]`;
      /* arm the auto-stop: player seeks to s0 (done on selection) and stops
         at s1 — the player is the single source of truth for the seek */
      const au=$('#an-oral audio');
      if(au){au.dataset.stopAt=+s1.toFixed(2);}
    } else if(ANNOT.segs&&ANNOT.segs.size){
      ANNOT.segs.forEach(i=>{s0=Math.min(s0,segs[i].start||0);s1=Math.max(s1,segs[i].end||0);});
      const qq=[...ANNOT.segs].sort((a,b)=>a-b).map(i=>segs[i].text||'').filter(Boolean).join(' ');
      q.innerHTML=qq?`« ${esc(qq.slice(0,220))}${qq.length>220?'…':''} »`:`<span class="an-qmuted">${t('annot.select')}</span>`;
      $('#an-hint').textContent=`[${fmtTs(s0)} → ${fmtTs(s1)}]`;
    } else {
      q.innerHTML=`<span class="an-qmuted">${t('annot.select')}</span>`;
      $('#an-hint').textContent='';
      const au=$('#an-oral audio');
      if(au)delete au.dataset.stopAt;
    }
  } else {
    q.innerHTML=`<span class="an-qmuted">${t('annot.select')}</span>`;
    $('#an-hint').textContent='';
  }
}
function anSpanNow(){
  if(!ANNOT)return null;
  if(ANNOT.kind==='written'&&ANNOT.wsel)
    return {page:ANNOT.page,start_word:ANNOT.wsel.i0,end_word:ANNOT.wsel.i1};
  if(ANNOT.kind==='oral'){
    const tr=anTranscript();const segs=(tr&&tr.segments)||[];
    const words=(tr&&tr.words)||[];
    let s0=1e9,s1=-1;
    if(ANNOT.ow&&words.length){
      s0=words[ANNOT.ow.i0].start||0;s1=words[ANNOT.ow.i1].end||0;
    } else if(ANNOT.segs&&ANNOT.segs.size){
      ANNOT.segs.forEach(i=>{s0=Math.min(s0,segs[i].start||0);s1=Math.max(s1,segs[i].end||0);});
    }
    if(s1<=0||s1-s0<0.2)return null;
    return {start_s:+s0.toFixed(2),end_s:+s1.toFixed(2)};
  }
  return null;
}
async function anSave(){
  if(!ANNOT)return;
  const span=anSpanNow();
  if(!span)return toast(t('annot.select'));
  const sticker=anPanelSticker();
  const level=$('#an-level').value||null;
  const note=$('#an-note').value.trim()||null;
  const b=$('#an-save');b.disabled=true;
  try{
    const r=await api(`/api/submissions/${ANNOT.sub.id}/annotations`,{method:'POST',body:JSON.stringify({
      span:span,sticker:sticker,level:level,note:note})});
    ANNOT.annotations.push(Object.assign({},r,{span:r.span||span}));
    ANNOT.segs=null;ANNOT.wsel=null;ANNOT.ow=null;
    const au=$('#an-oral audio');if(au)delete au.dataset.stopAt;
    anSyncClearBtn();
    toast(t('annot.saved'));
    await anRefreshView();
  }catch(e){toast(t('annot.saveErr')+' '+(e.message||''),6000);}
  b.disabled=false;
}
async function anRefreshView(){
  if(!ANNOT)return;
  anSyncSel();
  if(ANNOT.kind==='written')anRenderWritten(); else anRenderOral();
  anRenderList();
  anPanelFill();
}
function anRenderList(){
  const L=window.__last;
  const n=ANNOT.annotations.length;
  let out=`<div style="font-size:12px;color:var(--muted);font-weight:700">${t('annot.list')} (${n})</div>`;
  /* linked passages of the CURRENT criterion (Mode Évaluation flow) */
  if(ANNOT.kind&&L&&L.d&&L.d.id&&ANNOT.links.length){
    out+=`<div style="margin-top:6px;font-size:12px;font-weight:700;color:var(--acc)">${t('annot.linkedPassages')} (${ANNOT.links.length})</div>`
      +ANNOT.links.map(l=>`<div class="an-item" style="cursor:default;background:var(--acc-soft)"><span class="an-loc">${l.sticker||'✏️'} ${l.level?esc(l.level)+' · ':''}${l.criterion||''}</span><span class="an-quote-t">« ${esc((l.quote||'').slice(0,90))} »</span></div>`).join('');
  }
  out+=ANNOT.annotations.map(a=>{
    const loc=ANNOT.kind==='oral'
      ?`[${fmtTs((a.span||{}).start_s||0)} → ${fmtTs((a.span||{}).end_s||0)}]`
      :`${t('annot.page')} ${(a.span&&a.span.page!=null?a.span.page:0)+1} · ${((a.span&&a.span.start_line)||0)+1}–${((a.span&&a.span.end_line!=null?a.span.end_line:a.span.start_line)||0)+1}`;
    return `<div class="an-item" data-annitem="${a.id}">
      <div class="an-top"><span>${a.sticker||'✏️'}</span><span class="an-loc">${loc}</span>
      ${a.level?`<b style="margin-left:auto;font-size:11px;color:var(--acc)">${esc(a.level)}</b>`:''}</div>
      <span class="an-quote-t">« ${esc((a.quote||'').slice(0,110))}${(a.quote||'').length>110?'…':''} »</span>
    </div>`;
  }).join('')||`<div class="an-item" style="cursor:default"><span class="an-qmuted">${t('annot.empty')}</span></div>`;
  $('#an-list').innerHTML=out;
}
async function anLoadLinks(){
  if(!ANNOT.aid||ANNOT.kind==null)return;
  try{
    const L=window.__last;
    const crit=(L&&L.d&&L.d.data&&L.d.data.rubric_mapping)?null:null;
    const l=(await api(`/api/analyses/${ANNOT.aid}/passage-links`)).links||[];
    ANNOT.links=l;
    ANNOT.linksLoaded=true;
  }catch(e){ANNOT.links=[];}
}
async function anRefreshLinks(){
  if(!ANNOT.aid)return;
  try{ANNOT.links=(await api(`/api/analyses/${ANNOT.aid}/passage-links`)).links||[];}catch(e){ANNOT.links=[];}
}
function anOpenEdit(id){
  const a=(ANNOT.annotations||[]).find(x=>x.id===id);
  if(!a)return;
  const L=window.__last;
  const crits=(L&&L.d&&L.d.data&&L.d.data.rubric_mapping)?L.d.data.rubric_mapping.map(m=>m.criterion).filter(Boolean):[];
  AE={id:id};
  $('#ae-title').textContent=t('annot.editTitle');
  const st=$('#ae-stickers');
  st.innerHTML=ANNOT_STICKERS.map(s=>`<button data-annst="${s}" class="${(a.sticker===s)?'on':''}">${s}</button>`).join('')
    +`<button data-annst="" class="${!a.sticker?'on':''}">∅</button>`;
  $('#ae-level').value=a.level||'';
  $('#ae-note').value=a.note||'';
  $('#ae-quote').textContent=`« ${a.quote||''} »`;
  /* link row: only when there's an analysis + criteria */
  const linkRow=$('#ae-linkrow');
  if(linkRow){
    linkRow.style.display=(ANNOT.aid&&crits.length)?'flex':'none';
    if(linkRow.style.display==='flex'){
      const sel=$('#ae-crit');
      sel.innerHTML='<option value="">'+'—</option>'+crits.map(c=>`<option value="${esc(c)}">${esc(c)}</option>`).join('');
      const linked=(ANNOT.links||[]).some(l=>l.annotation_id===id&&l.criterion===sel.value);
      $('#ae-linkbtn').textContent=linked?t('annot.unlink'):t('annot.link');
    }
  }
  $('#annot-edit').hidden=false;
}
function anCloseEdit(){$('#annot-edit').hidden=true;AE=null;}
async function anSaveEdit(){
  if(!AE)return;
  const sticker=$('#ae-sticker')?null:null;
  const stBtn=$('#ae-stickers .on');
  const stickerV=stBtn?(stBtn.dataset.annst||null):null;
  const body={sticker:stickerV,level:$('#ae-level').value||null,note:$('#ae-note').value.trim()||null};
  try{
    const r=await api(`/api/annotations/${AE.id}`,{method:'PUT',body:JSON.stringify(body)});
    const i=ANNOT.annotations.findIndex(x=>x.id===AE.id);
    if(i>=0)ANNOT.annotations[i]=Object.assign({},ANNOT.annotations[i],r,{span:(r&&r.span)||ANNOT.annotations[i].span});
    anCloseEdit();
    await anRefreshView();
    toast(t('annot.saved'));
  }catch(e){toast(t('annot.saveErr')+' '+(e.message||''),6000);}
}
async function anDeleteEdit(){
  if(!AE)return;
  try{
    await api(`/api/annotations/${AE.id}`,{method:'DELETE'});
    ANNOT.annotations=ANNOT.annotations.filter(x=>x.id!==AE.id);
    await anRefreshLinks();
    anCloseEdit();
    await anRefreshView();
    toast(t('annot.deleted'));
  }catch(e){toast(t('annot.saveErr')+' '+(e.message||''));}
}
async function anToggleLink(){
  if(!ANNOT.aid)return;
  const sel=$('#ae-crit');const crit=sel?sel.value:'';
  if(!crit)return toast(t('annot.link'));
  const l=(ANNOT.links||[]).find(x=>x.annotation_id===AE.id&&x.criterion===crit);
  try{
    if(l){await api(`/api/analyses/${ANNOT.aid}/passage-links?annotation_id=${AE.id}&criterion=${encodeURIComponent(crit)}`,{method:'DELETE'});}
    else {await api(`/api/analyses/${ANNOT.aid}/passage-links`,{method:'POST',body:JSON.stringify({annotation_id:AE.id,criterion:crit})});}
    await anRefreshLinks();
    const linked=(ANNOT.links||[]).some(x=>x.annotation_id===AE.id&&x.criterion===crit);
    $('#ae-linkbtn').textContent=linked?t('annot.unlink'):t('annot.link');
    anRenderList();
  }catch(e){toast(t('annot.saveErr')+' '+(e.message||''));}
}
function anClose(){
  const au=$('#an-oral audio');if(au)au.pause();
  if(ANNOT&&ANNOT._ocrWatch){clearInterval(ANNOT._ocrWatch);ANNOT._ocrWatch=null;}
  $('#annot').hidden=true;
  ANNOT=null;AE=null;
  _anPageImgs.clear();
}
async function anRunOcr(){
  if(!ANNOT||ANNOT.kind!=='written')return;
  const b=$('#an-ocr-btn');if(b)b.disabled=true;
  if(ANNOT.ocrRunning){anWatchOcr();return;/* job already in flight — just follow it */}
  try{
    const h=await api(`/api/submissions/${ANNOT.sub.id}/ocr`,{method:'POST'});
    if(h.job_id)await anFollowJob(h.job_id);
    await anRefreshOcr();
  }catch(e){
    if(String(e.message).indexOf('409')>=0||/already/i.test(e.message)){
      /* someone (the auto-OCR) enqueued it in the meantime — follow instead */
      ANNOT.ocrRunning=true;anWatchOcr();
    } else toast(t('annot.ocrErr')+' '+(e.message||''));
  }
  if(b)b.disabled=false;
}
async function anFollowJob(jobId){
  const res=await fetch(`/api/jobs/${jobId}/events`);
  const rd=res.body.getReader(),dec=new TextDecoder();let buf='';
  while(true){
    const {value,done}=await rd.read();if(done)break;
    buf+=dec.decode(value,{stream:true});
    let i;
    while((i=buf.indexOf('\n\n'))>=0){
      const ch=buf.slice(0,i);buf=buf.slice(i+2);
      const ev=ch.split('\n').find(l=>l.startsWith('event:'))?.slice(6).trim()||'message';
      const data=ch.split('\n').filter(l=>l.startsWith('data:')).map(l=>l.slice(5)).join('\n');
      if(ev==='done'||ev==='error')return;
    }
  }
}
async function anRefreshOcr(){
  const o=(await api(`/api/submissions/${ANNOT.sub.id}.ocr`)).ocr;
  ANNOT.ocr=o&&o.pages?o:null;
  ANNOT.page=0;
  anPaintPageNav();anRenderWritten();
}
/* auto-OCR watcher (2026-11-21): while an OCR job is queued/running (the
   backend enqueues it right after the analysis), poll the submission's OCR
   and re-render the Annoter when it lands — the dual pane appears by
   itself, no re-launch needed. One timer per Annoter session. */
function anWatchOcr(){
  if(ANNOT._ocrWatch)return;
  ANNOT._ocrWatch=setInterval(async()=>{
    if(!ANNOT){clearInterval(ANNOT._ocrWatch);return;}
    try{
      const r=await api(`/api/submissions/${ANNOT.sub.id}.ocr`);
      if(r.ocr&&r.ocr.pages){
        clearInterval(ANNOT._ocrWatch);ANNOT._ocrWatch=null;
        ANNOT.ocr=r.ocr;ANNOT.ocrRunning=false;ANNOT.page=0;
        anPaintPageNav();anRenderWritten();
      } else if(!r.running){
        /* job vanished without a result (error/cancelled) — fall back to
           the manual re-launch button. */
        clearInterval(ANNOT._ocrWatch);ANNOT._ocrWatch=null;
        ANNOT.ocrRunning=false;anRenderWritten();
      }
    }catch(e){/* transient — keep polling */}
  },8000);
}
function anToggleTransEdit(){
  if(!ANNOT)return;
  ANNOT.editTr=!ANNOT.editTr;
  $$('#an-oral .an-tsegt').forEach(el=>el.contentEditable=ANNOT.editTr?'true':'false');
  $('#an-tsedit').hidden=ANNOT.editTr;
  $('#an-tssave').hidden=!ANNOT.editTr;
  if(ANNOT.editTr)toast(t('annot.editTranscriptHint'));
}
async function anSaveTrans(){
  if(!ANNOT||!ANNOT.aid)return;
  const tr=anTranscript();
  if(!tr)return;
  /* original timing + edited text */
  let orig=null;
  try{orig=ANNOT.tr;}catch(e){}
  const base=orig&&orig.segments?orig.segments:tr.segments;
  const segs=[];
  $$('#an-oral .an-tsegt').forEach((el,i)=>{
    const o=base[i]||tr.segments[i]||{};
    segs.push({start:o.start||0,end:o.end||0,text:el.textContent.trim()});
  });
  const b=$('#an-tssave');b.disabled=true;
  try{
    await api(`/api/analyses/${ANNOT.aid}/transcript-correction`,{method:'POST',
      body:JSON.stringify({segments:segs,mode:'corrected'})});
    ANNOT.transcriptMode='corrected';
    ANNOT.correction={segments:segs};
    ANNOT.tr={segments:segs,duration_s:tr.duration_s,language:tr.language};
    ANNOT.editTr=false;
    anRenderOral();
    toast(t('annot.transSaved'));
  }catch(e){toast(t('annot.saveErr')+' '+(e.message||''),6000);}
  b.disabled=false;
}
async function anDiscardTrans(){
  if(!ANNOT||!ANNOT.aid)return;
  try{
    await api(`/api/analyses/${ANNOT.aid}/transcript-correction`,{method:'DELETE'});
    ANNOT.transcriptMode='original';ANNOT.correction=null;
    const a=await api('/api/analyses/'+ANNOT.aid);
    try{const tr=JSON.parse(a.transcript_json);if(tr&&tr.segments)ANNOT.tr={segments:tr.segments,duration_s:tr.duration_s,language:tr.language};}catch(e){}
    anRenderOral();
    toast(t('annot.transDiscarded'));
  }catch(e){toast(t('annot.saveErr')+' '+(e.message||''));}
}
/* switch original/corrected view */
async function anSetMode(mode){
  if(!ANNOT)return;
  if(mode==='corrected'&&!(ANNOT.correction&&ANNOT.correction.segments))return;
  ANNOT.transcriptMode=mode;
  if(mode==='corrected'&&ANNOT.correction)
    ANNOT.tr={segments:ANNOT.correction.segments,duration_s:ANNOT.tr?ANNOT.tr.duration_s:0,language:ANNOT.tr?ANNOT.tr.language:''};
  else {
    try{
      const a=await api('/api/analyses/'+ANNOT.aid);
      const tr=JSON.parse(a.transcript_json);
      if(tr&&tr.segments)ANNOT.tr={segments:tr.segments,duration_s:tr.duration_s,language:tr.language};
    }catch(e){}
  }
  anRenderOral();
}
let AE=null;
/* populate the static panel controls once, then keep labels i18n-synced */
function anInitPanel(){
  const lvl=['A1','A2','B1','B2','C1','C2'];
  $('#an-level').innerHTML='<option value="">—</option>'+lvl.map(L=>`<option value="${L}">${L}</option>`).join('');
  $('#ae-level').innerHTML='<option value="">—</option>'+lvl.map(L=>`<option value="${L}">${L}</option>`).join('');
  const stk=$('#an-stickers');
  /* add-a-marker panel: explicit "no sticker" button + toggle-off the active
     one by clicking it again (the edit popup already has the ∅ button) */
  stk.innerHTML=ANNOT_STICKERS.map(s=>`<button data-annstk="${s}">${s}</button>`).join('')
    +`<button data-annstk="" title="—">${'∅'}</button>`;
  anSyncPanelLabels();
}
function anSyncPanelLabels(){
  const set=(id,k)=>{const el=$(id);if(el)el.textContent=t(k);};
  set('#an-panel-title','annot.panelTitle');
  set('#an-lbl-level','annot.level');
  set('#an-lbl-note','annot.note');
  set('#an-save','annot.save');
  /* #an-clear-sel is a top-bar ICON (✕) — its label lives in the title,
     kept in sync by anSyncClearBtn(); never set its textContent here */
  set('#ae-lbl-level','annot.level');
  set('#ae-lbl-note','annot.note');
  set('#ae-save','annot.save');
  set('#ae-delete','annot.delete');
}
function anFillPanel(){
  anSyncPanelLabels();
  anPanelFill();
}
function anPanelSticker(){
  const b=$('#an-stickers .on');
  return b?(b.dataset.annstk||null):null;
}
/* ---------------- delegated wiring (registered ONCE) ---------------- */
document.addEventListener('click',function(e){
  const an=ANNOT;
  if(e.target.closest('#an-close')){anClose();return;}
  if(!an)return;
  if(e.target.closest('#an-clear-sel')){anClearSel();return;}
  if(e.target.closest('#an-save')){anSave();return;}
  if(e.target.closest('#an-ocr-btn')){anRunOcr();return;}
  if(e.target.closest('[data-annocr]')){anRunOcr();return;}
  if(e.target.closest('#ae-close')){anCloseEdit();return;}
  if(e.target.closest('#ae-save')){anSaveEdit();return;}
  if(e.target.closest('#ae-delete')){anDeleteEdit();return;}
  if(e.target.closest('#ae-linkbtn')){anToggleLink();return;}
  if(e.target.closest('#an-tsedit')){anToggleTransEdit();return;}
  if(e.target.closest('#an-tssave')){anSaveTrans();return;}
  if(e.target.closest('#an-tdisc')){anDiscardTrans();return;}
  const mBtn=e.target.closest('[data-an-mode]');
  if(mBtn){anSetMode(mBtn.dataset.anMode);return;}
  const pgBtn=e.target.closest('[data-annpg]');
  if(pgBtn){an.page=+pgBtn.dataset.annpg;anPaintPageNav();anRenderWritten();return;}
  const stBtn=e.target.closest('[data-annst],[data-annstk]');
  if(stBtn){
    const attr=stBtn.hasAttribute('data-annst')?'data-annst':'data-annstk';
    const parent=stBtn.parentElement;
    if(parent){
      /* toggle: re-clicking the ACTIVE sticker (or the ∅ "no sticker" button)
         deselects it — 2026-10-10 tibo asked for a way to deselect */
      const wasOn=stBtn.classList.contains('on');
      parent.querySelectorAll('button').forEach(b=>b.classList.toggle('on',!wasOn&&b===stBtn));
    }
    return;
  }
  const chip=e.target.closest('.an-chip');
  if(chip){anOpenEdit(+chip.dataset.ann);
    /* oral: a chip tap also seeks the player to that segment (the chip
       lives inside the .an-tseg, which a plain tap would already seek) */
    const tseg=chip.closest('.an-tseg');
    if(tseg)anSeekTo(+tseg.dataset.idx);
    return;}
  const item=e.target.closest('.an-item[data-annitem]');
  if(item){anOpenEdit(+item.dataset.annitem);return;}
  /* zoom control (written only) */
  const zBtn=e.target.closest('[data-anzoom]');
  if(zBtn){anZoom(+zBtn.dataset.anzoom);return;}
  /* word select (written, 2026-10-18): a word span is always more specific
     than its .line-card, so it must be tested FIRST. */
  const ww=e.target.closest('#an-written .an-w');
  if(ww){anSelectWord(+ww.dataset.anw);return;}
  /* written line select: clicking the card background (line number /
     padding) selects the first word of that line — the words themselves
     are the primary selection target */
  const ln=e.target.closest('.line-card');
  if(ln){anSelect(+ln.dataset.line,false);return;}
  /* oral word select (word timings present, 2026-10-18): more specific than
     the .an-tseg, tested first. In transcript-edit mode a tap only positions
     the caret — no selection, no seek. */
  const ow=e.target.closest('.an-tseg .an-w');
  if(ow){
    const sg=ow.closest('.an-tseg');
    const editing=sg&&sg.querySelector('.an-tsegt')&&sg.querySelector('.an-tsegt').isContentEditable;
    if(!editing)anSelectOwWord(+ow.dataset.awn);
    return;
  }
  /* oral segment select: a plain tap ALSO seeks the audio player to that
     segment (transcript/player sync); in transcript-edit mode the tap only
     positions the caret — no seek. */
  const sg=e.target.closest('.an-tseg');
  if(sg){
    const idx=+sg.dataset.idx;
    const editing=sg.querySelector('.an-tsegt')&&sg.querySelector('.an-tsegt').isContentEditable;
    anSelect(idx,false);
    if(!editing)anSeekTo(idx);
    return;
  }
},false);
document.addEventListener('pointerdown',function(e){
  const an=ANNOT;if(!an)return;
  /* written: a word span under the pointer starts a word-drag; otherwise
     the line-card starts a line-drag (the first word of that line is the
     selection target on release) */
  const ww=e.target.closest('#an-written .an-w');
  if(ww){an._dragWord=+ww.dataset.anw;e.preventDefault();return;}
  const ln=e.target.closest('.line-card');
  if(ln&&!(e.target.closest('.an-chip'))){an._dragLine=+ln.dataset.line;e.preventDefault();return;}
  /* oral: a word span starts a word-drag; the segment a segment-drag
     (legacy analyses without word timings) */
  const ow=e.target.closest('.an-tseg .an-w');
  if(ow&&!(e.target.closest('.an-chip'))){
    const sg=ow.closest('.an-tseg');
    const editing=sg&&sg.querySelector('.an-tsegt')&&sg.querySelector('.an-tsegt').isContentEditable;
    if(!editing){an._dragOw=+ow.dataset.awn;e.preventDefault();return;}
  }
  const sg=e.target.closest('.an-tseg');
  if(sg&&!(sg.querySelector('.an-tsegt')&&sg.querySelector('.an-tsegt').isContentEditable)){
    an._dragIdx=+sg.dataset.idx;
  }
},false);
document.addEventListener('pointerover',function(e){
  const an=ANNOT;if(!an)return;
  /* hover a transcript line -> peek its band on the page photo */
  if(an.kind==='written'){
    const pc=e.target.closest('.line-card');
    if(pc){an._peekLine=+pc.dataset.line;anSyncPhotoSel();}
    else if(an._peekLine!=null){an._peekLine=null;anSyncPhotoSel();}
  }
  if(an._dragWord!=null){
    const ww=e.target.closest('#an-written .an-w');
    if(ww)anSelectWord(+ww.dataset.anw);
  } else if(an._dragLine!=null){
    const ln=e.target.closest('.line-card');
    if(ln)anSelect(+ln.dataset.line,true);
  } else if(an._dragOw!=null){
    const ow=e.target.closest('.an-tseg .an-w');
    if(ow)anSelectOwWord(+ow.dataset.awn);
  } else if(an._dragIdx!=null){
    const sg=e.target.closest('.an-tseg');
    if(sg)anSelect(+sg.dataset.idx,true);
  }
},false);
document.addEventListener('pointerup',function(e){
  const an=ANNOT;if(!an)return;
  if(an._dragWord!=null){an._dragWord=null;anPanelFill();}
  if(an._dragLine!=null){an._dragLine=null;anPanelFill();}
  if(an._dragOw!=null){an._dragOw=null;anPanelFill();}
  if(an._dragIdx!=null){an._dragIdx=null;anPanelFill();}
},false);
/* keep the "Annoter" report button always available (delegated, survives re-render) */
document.addEventListener('click',function(e){
  const b=e.target.closest('[data-annot-open]');
  if(b){openAnnot(b);}
},false);
/* "Nouvelle analyse" — re-run the grading LLM on this submission and replace
   the analysis's grade in place. Wired through a document-level delegation
   (the history flow re-serializes #hist-report, which would detach a
   per-element listener). The live progress card (#job-follow) only exists in
   the Jobs view, so we navigate there while the job runs, then back to the
   detail — the nav reconciler keeps it open (HIST_SEL._aid == stack top),
   and we re-render it so the fresh structured report shows in place. */
document.addEventListener('click',async function(e){
  const b=e.target.closest('[data-rerun]');
  if(!b||!b.dataset.rerun)return;
  const aid=+b.dataset.rerun;
  if(AIOP&&AIOP.running){toast(t('ai.runFailed')+' — '+(t('jobs.st.running')||''),4000);return;}
  if(!confirm(t('rep.newAnalysisHint')))return;
  b.disabled=true;
  const inHist=!!(b.closest&&b.closest('#hist-report'));
  try{
    const handle=await api(`/api/analyses/${aid}/reanalyze`,{method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({ui_language:LANG})});
    navGo('jobs');                       /* live progress card renders there */
    followJob(handle.job_id,{onDone:(ok,report)=>{
      if(inHist){
        navGo('history',aid);            /* back to the detail (reconciler keeps it open) */
        if(HIST_SEL&&String(HIST_SEL._aid)===String(aid))
          renderHistoryDetail(Object.assign({},HIST_SEL._row||{},{sub:HIST_SEL._sub,aid}));
      }
      if(ok)toast('✓ '+t('ai.received'),5000);
      else toast(t('ai.runFailed'),6000);
    }});
  }catch(err){
    toast(t('ai.runFailed')+': '+(err.message||''),6000);
    b.disabled=false;
  }
},false);
