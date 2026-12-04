// ui-evaluator.js — P2.8 gen 2, Génération 2 (tâche 9, audit front 2026-12-02)
// Mode Évaluation (criterion-by-criterion level picker, 2026-10-02): the
// #eval overlay, level cards per criterion, touch/keyboard nav, gap display,
// AI opinion banner, report print context. Loaded between ui-history.js and
// app.js. Local state (EVAL, _evWasMode, evTx) declared here.
/* ================= Mode Évaluation (criterion-by-criterion level picker) =====
   Fullscreen overlay: one criterion at a time, 3 columns (level below / entered
   level / level above). Picking a side level writes back into the report's
   .att-lvl select (existing attPaintReport /120 recalc picks it up), and the
   save button reuses PUT /api/analyses/{id} exactly like #att-save.
   Descriptors come from the rubric (rubParseLevels), 2-3 word gap chips from
   the rubric criterion `gaps`, AI level/justification/evidence from the
   analysis matrix. All state lives in EVAL; listeners are registered ONCE at
   boot so the history flow's innerHTML re-serialisation can't detach them. */
let EVAL=null;
/* mode the DOM was last rendered in: 'port' | 'wide' | 'cols' (see the resize handler) */
let _evWasMode=null;
function evalLevelsFromRubric(rubric){
  const out={};
  (rubric.criteria||[]).forEach(c=>{
    out[c.name]={levels:rubParseLevels(c.description||''),gaps:c.gaps||{}};
  });
  return out;
}
function evalAiRows(){
  // AI recommendation = the LAST AI opinion (d.ai_data, from analyses.ai_matrix_json).
  // In dual-mode, run-ai overwrites ai_matrix_json on every run (last opinion wins),
  // and the current matrix carries the teacher's levels after a counter-proposal is
  // saved — so it must NOT be the "AI" source. d.ai_data is correct for both the
  // teacher-first (run-ai) and AI-first (validate snapshot) flows.
  const L=window.__last||{};
  const P=(L.d&&L.d.ai_data)||((L.d&&L.d.data)||L.P)||{};
  const out={};
  ((P.rubric_mapping||[]).slice()).forEach(m=>{
    out[m.criterion]={ai:(normalizeCefrUI(m.suggested_level)||''),
      justification:m.justification||'',evidence:m.evidence||[]};
  });
  return out;
}
function normalizeCefrUI(tok){
  const t=(tok||'').toUpperCase().replace('É','E');
  for(const L of CEFR_ORDER)if(t===L)return L;
  const core=t.split('/')[0].trim().replace(/^[0-9+\-\s]+/,'');
  for(const L of CEFR_ORDER)if(core.startsWith(L))return L;
  return null;
}
async function openEval(btn){
  const card=btn.closest('.att-card');
  if(!card)return;
  const scope=(btn.closest('#hist-report')||btn.closest('#report')||document);
  const id=(window.__last&&window.__last.d&&window.__last.d.id)||(HIST_SEL&&HIST_SEL._aid)||null;
  if(!id){toast(t('rep.saveErr'));return;}
  const rubricId=window.__last&&window.__last.d&&window.__last.d.rubric_id;
  let crits=null;
  if(rubricId){
    try{crits=evalLevelsFromRubric(await api('/api/rubrics/'+rubricId));}catch(e){}
  }
  if(!crits)crits={};
  /* 2026-11-27 (round 2): whether this analysis has a prior AI opinion yet —
     captured at open time from __last.d.ai_data (the stored ai_matrix_json
     snapshot, written on every analyze/run-ai, null for a teacher-first
     "evaluate" skeleton). Drives the greyed AI-report button. */
  const _ld=(window.__last&&window.__last.d)||{};
  const _hasAi=!!(_ld.ai_data||_ld.ai_at);
  EVAL={open:true,scope:scope,card:card,id:id,rubricId:rubricId||null,
    crits:crits,ai:evalAiRows(),cur:0,aiOpen:false,rubricCache:null,hasAi:_hasAi};
  /* entered levels: read from the live .att-lvl selects; empty falls back to
     the AI recommendation so the overlay always has a centre to work from */
  const rows=[...card.querySelectorAll('.att-table tbody tr.att-main-row')];
  EVAL.rows=rows.map(tr=>({name:critKey(tr),sel:tr.querySelector('.att-lvl')}));
  EVAL.chosen=EVAL.rows.map(r=>{
    const v=(r.sel&&r.sel.value)||'';
    if(PTS[v]!=null)return v;
    const ai=EVAL.ai[r.name]&&EVAL.ai[r.name].ai;
    return (PTS[ai]!=null)?ai:'';
  });
  /* snapshot of the levels at open time, so "Discard & exit" can restore exactly
     what the teacher had before opening (their saved levels / AI rec) */
  EVAL.startSel=EVAL.rows.map(r=>(r.sel&&r.sel.value)||'');
  EVAL.exitPending=false;
  /* start on the first criterion whose entered level differs from the AI */
  EVAL.cur=EVAL.rows.findIndex((r,i)=>EVAL.chosen[i]&&EVAL.chosen[i]!==((EVAL.ai[r.name]||{}).ai||''));
  if(EVAL.cur<0)EVAL.cur=0;
  $('#ev-btn-ai').textContent=t('eval.aiPanel');
  $('#ev-btn-save').textContent=t('eval.save');
  $('#ev-rot-title').textContent=t('eval.rotate');
  $('#ev-rot-sub').textContent=t('eval.rotateSub');
  $('#eval').hidden=false;
  evRender();
  evExitBar(false);   /* ensure the exit bar starts hidden */
  evRefreshRotate();
}
function evalClose(){
  if(!EVAL)return;
  EVAL.open=false;EVAL=null;
  $('#eval').hidden=true;
  evSetAiPanel(false);
  evRefreshRotate();
}
function evRefreshRotate(){
  const open=!!(EVAL&&EVAL.open)&&!$('#eval').hidden;
  const coarse=window.matchMedia('(pointer:coarse)').matches;
  const portrait=window.innerHeight>window.innerWidth;
  /* V4.1 (2026-11-24): the native portrait layout means the rotate hint is
     NO LONGER needed on portrait phones — the 3x2 grid + descriptor fit the
     portrait screen. evPort() is true exactly when we render the native
     layout (coarse+portrait), so the hint only shows in that one case we no
     longer need it → it effectively never shows anymore. Kept for safety:
     the hint hides while the exit bar is up (z-order) as before. */
  const bar=$('#ev-exitbar').classList.contains('show');
  $('#eval-rotate').classList.toggle('show',open&&coarse&&portrait&&!bar&&!evPort());
}
function evSynth(txt,n=170){
  txt=String(txt||'');
  if(txt.length<=n)return esc(txt);
  const cut=txt.slice(0,n),sp=cut.lastIndexOf(' ');
  return esc(cut.slice(0,sp>120?sp:cut.length-2))+'<span class="more">…</span>';
}
/* 2026-11-26: side cards used to show the FULL descriptor with a word-level
   diff vs the centre level (<mark> per word) — tibo found it very hard to read
   (a whole paragraph of green/red patches). Now a HUMAN-READABLE SYNTHESIS:
   the two descriptors are split into CLAUSES (on ", ") and each clause kept
   only if it is genuinely NEW vs the other level (LCS word ratio < 0.5 against
   every clause of the counterpart). Result: grammatically complete short
   phrases under two labels — what this level ADDS, what it LACKS — instead of
   broken word fragments. The full official descriptor stays in a <details>. */
function evDiffPhrases(sideTxt,centreTxt){
  const clauses=(txt)=>String(txt||'').split(/,\s*/).map(s=>s.trim()).filter(Boolean);
  const norm=w=>w.toLowerCase().replace(/[^\p{L}\p{N}]/gu,'');
  const S=clauses(sideTxt),C=clauses(centreTxt);
  /* LCS word ratio between two clauses (0..1) — the similarity measure */
  const ratio=(a,b)=>{
    const A=a.split(/\s+/).filter(Boolean).map(norm);
    const B=b.split(/\s+/).filter(Boolean).map(norm);
    const n=A.length,m=B.length;
    if(!n||!m)return 0;
    const dp=Array.from({length:n+1},()=>new Array(m+1).fill(0));
    for(let i=n-1;i>=0;i--)for(let j=m-1;j>=0;j--)
      dp[i][j]=A[i]===B[j]?dp[i+1][j+1]+1:Math.max(dp[i+1][j],dp[i][j+1]);
    return dp[0][0]/Math.max(n,m);
  };
  const sim=(cl,list)=>list.length?Math.max(...list.map(o=>ratio(cl,o))):0;
  const SIM=0.5;   /* >= this = "same clause" (shared wording, not a difference) */
  const adds=S.filter(c=>sim(c,C)<SIM);
  const lacks=C.filter(c=>sim(c,S)<SIM);
  return {adds,lacks};
}
function evLevelDesc(crit,Lv){
  /* display text of one level's descriptor: the TRANSLATED grid descriptor
     for the active UI language (gLevelDesc falls back to canonical French on
     FR / custom grids / missing translations) — the eval cards must follow the
     UI language like the rest of the attestation sheet (2026-11-23). */
  return gLevelDesc((crit.levels||{})[Lv]||'');
}
function evWide(){
  /* wide viewport → one card per level, the whole A1→C2 scale (desktop, 2026-10-10) */
  return window.matchMedia('(min-width:900px)').matches;
}
function evPort(){
  /* V4.1 (2026-11-24): NATIVE portrait layout — a coarse-pointer device held
     portrait (a phone in portrait) gets the full-screen criterion + the 6
     levels in one 3x2 grid + the entered level's descriptor below, instead of
     the old forced-rotate hint. Landscape phones (<900px wide) keep the 3-col
     layout; desktops the 6-wide scale. */
  return window.matchMedia('(pointer:coarse)').matches && window.innerHeight>window.innerWidth;
}
function evMode(){return evPort()?'port':(evWide()?'wide':'cols');}
function evTotal(){return EVAL.chosen.reduce((s,L)=>s+(PTS[L]!=null?PTS[L]:0),0);}
/* 2026-11-27 (round 2): the AI-report button is only meaningful when the
   analysis has a prior AI opinion. No AI run yet (teacher-first "evaluate"
   skeleton, ai_matrix_json still null) → the button is greyed + disabled with a
   "no AI analysis yet" tooltip instead of promising an empty report. Called from
   evRender() on every render + open (applyI18n re-renders when the overlay is
   open, so the grey state tracks language switches too). */
function evSyncAiBtn(){
  if(!EVAL)return;
  const b=$('#ev-btn-ai');if(!b)return;
  const on=!!EVAL.hasAi;
  b.disabled=!on;
  b.textContent=t('eval.aiPanel');
  b.title=on?'':t('eval.aiNone');
}
/* Centre card (the entered level): full translated descriptor, AI match
   badge + "set" badge + points. Extracted from evRender (P2.8 monstre 2).
   pos is always "center" — kept as a param so the shared badge/gap/delta
   blocks (which branch on pos) stay verbatim. */
function evCenterCard(Lv,pos,name,crit,gaps,L,centerDesc){
  if(!Lv||PTS[Lv]==null)return evEmptyCol(pos);
    const pts=PTS[Lv];
    const ai=(EVAL.ai[name]||{}).ai;
    const desc=esc(evLevelDesc(crit,Lv));
    /* point 6: AI opinion sits on the COLUMN it concerns, not the centre.
       - AI level is this side column  → amber "AI: Lv" badge + "voir la preuve"
       - AI level == centre level     → green "AI ✓ Lv" match badge on the centre */
    let aiBadge='';
    if(ai&&ai===Lv){
      aiBadge=(pos==='center')
        ?'<span class="ai-match">'+esc(t('eval.ai'))+' ✓ '+Lv+'</span>'
        :'<span class="badge-ai">'+esc(t('eval.ai'))+' : '+Lv
          +'<a href="#" id="ev-ai-open" title="'+esc(t('eval.evidence'))+'">↗</a></span>';
    }
    const badgeSet=pos==='center'?'<span class="badge-set">'+esc(t('eval.set'))+'</span>':'';
    let gapChip='';
    if(pos!=='center'){
      /* keyed on the CENTRE level L: right = what Lv adds above L;
         left = what L adds above Lv (= what's missing below).
         point 6: label the chip "vs L" so it's clear which level it's relative to */
      const g=(gaps[L]||{});
      const word=gGap(pos==='right'?g.up:g.down);
      if(word)gapChip='<span class="gap-chip '+(pos==='right'?'up':'down')+'" title="'+esc(word)+'">'
        +esc(t('eval.vs').replace('{lv}',L))+(pos==='right'?'+ ':'− ')+esc(word)+'</span>';
    }
    /* point 6: live total-delta — how the /120 moves if this level were picked */
    let deltaChip='';
    if(pos!=='center'&&L&&PTS[L]!=null){
      const d=(PTS[Lv]||0)-(PTS[L]||0);
      if(d===0)deltaChip='<span class="delta-chip none">= '+evTotal()+'</span>';
      else{
        const newTot=evTotal()-(PTS[L]||0)+(PTS[Lv]||0);
        deltaChip='<span class="delta-chip" title="'+esc(t('eval.total'))+'">'
          +(d>=0?'+':'−')+Math.abs(d)+' → '+newTot+'</span>';
      }
    }
    /* 2026-11-26 (tibo): the old "Choose X" CTA at the bottom of each side card
       was removed — the WHOLE side card is already a choice (the delegated
       click handler below picks on any .ev-col[data-pos!=center]), so the
       button only wasted space. */
    return '<div class="ev-col center" data-pos="center" data-lv="'+Lv+'">'
      +'<div class="top"><span class="lv">'+Lv+'</span>'
      +'<span style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;justify-content:flex-end">'
      +aiBadge+badgeSet+gapChip+deltaChip
      +'<span class="pts"><b>'+pts+'</b> '+t('eval.pts')+'</span></span></div>'
      +'<div class="desc">'+desc+'</div></div>';
}

/* Side card (left/right of the entered level L): adds/lacks diff vs the
   centre (or the synthesized descriptor), AI badge, gap chip "vs L", live
   total-delta. Extracted from evRender (P2.8 monstre 2). pos is
   "left"|"right"; kept as a param so the shared blocks stay verbatim. */
function evSideCard(Lv,pos,name,crit,gaps,L,centerDesc){
  if(!Lv||PTS[Lv]==null)return evEmptyCol(pos);
    const pts=PTS[Lv];
    const ai=(EVAL.ai[name]||{}).ai;
    let desc;
    if(pos==='center')desc=esc(evLevelDesc(crit,Lv));
    else{
      const sideDesc=evLevelDesc(crit,Lv);
      if(centerDesc&&(crit.levels||{})[Lv]){
        /* 2026-11-27 (round 5, tibo): directional labels anchored on EACH SIDE
           LEVEL. The card to the RIGHT of the entered level reads "What it takes
           to reach {Lv}" (what that level ADDS above the entered one; when the
           synthesized diff is empty — near-identical descriptors, e.g. official
           grid B1<->B2 on some criteria — it falls back to that level's full
           descriptor). The card to the LEFT reads "At {Lv} you settle for" +
           the FULL descriptor of that lower level (what you settle for
           producing there) — the old "What you drop to fall back to" wording
           was anchored on the ENTERED level and gave no information about the
           lower level itself. ALWAYS rendered: the transition is never
           silently hidden. */
        let body;
        if(pos==='right'){
          const d=evDiffPhrases(sideDesc,centerDesc);
          const txt=d.adds.length?esc(d.adds.join(' · ')):esc(sideDesc);
          body='<div class="ds-line add"><span class="ds-lab">→&nbsp;'+esc(t('eval.gainUp'))+' '+Lv+'</span><span class="ds-txt">'+txt+'</span></div>';
        }else{
          body='<div class="ds-line lack"><span class="ds-lab">←&nbsp;'+esc(t('eval.settleFor').replace('{lv}',Lv))+'</span><span class="ds-txt">'+esc(sideDesc)+'</span></div>';
        }
        desc='<div class="ds">'+body
          +'<details class="ds-full"><summary>'+esc(t('eval.dsFull'))+'</summary><p>'+esc(sideDesc)+'</p></details></div>';
      } else desc=evSynth(evLevelDesc(crit,Lv),evWide()?Infinity:170);
    }
    /* point 6: AI opinion sits on the COLUMN it concerns, not the centre.
       - AI level is this side column  → amber "AI: Lv" badge + "voir la preuve"
       - AI level == centre level     → green "AI ✓ Lv" match badge on the centre */
    let aiBadge='';
    if(ai&&ai===Lv){
      aiBadge=(pos==='center')
        ?'<span class="ai-match">'+esc(t('eval.ai'))+' ✓ '+Lv+'</span>'
        :'<span class="badge-ai">'+esc(t('eval.ai'))+' : '+Lv
          +'<a href="#" id="ev-ai-open" title="'+esc(t('eval.evidence'))+'">↗</a></span>';
    }
    const badgeSet=pos==='center'?'<span class="badge-set">'+esc(t('eval.set'))+'</span>':'';
    let gapChip='';
    if(pos!=='center'){
      /* keyed on the CENTRE level L: right = what Lv adds above L;
         left = what L adds above Lv (= what's missing below).
         point 6: label the chip "vs L" so it's clear which level it's relative to */
      const g=(gaps[L]||{});
      const word=gGap(pos==='right'?g.up:g.down);
      if(word)gapChip='<span class="gap-chip '+(pos==='right'?'up':'down')+'" title="'+esc(word)+'">'
        +esc(t('eval.vs').replace('{lv}',L))+(pos==='right'?'+ ':'− ')+esc(word)+'</span>';
    }
    /* point 6: live total-delta — how the /120 moves if this level were picked */
    let deltaChip='';
    if(pos!=='center'&&L&&PTS[L]!=null){
      const d=(PTS[Lv]||0)-(PTS[L]||0);
      if(d===0)deltaChip='<span class="delta-chip none">= '+evTotal()+'</span>';
      else{
        const newTot=evTotal()-(PTS[L]||0)+(PTS[Lv]||0);
        deltaChip='<span class="delta-chip" title="'+esc(t('eval.total'))+'">'
          +(d>=0?'+':'−')+Math.abs(d)+' → '+newTot+'</span>';
      }
    }
    /* 2026-11-26 (tibo): the old "Choose X" CTA at the bottom of each side card
       was removed — the WHOLE side card is already a choice (the delegated
       click handler below picks on any .ev-col[data-pos!=center]), so the
       button only wasted space. */
    return '<div class="ev-col side" data-pos="'+pos+'" data-lv="'+Lv+'">'
      +'<div class="top"><span class="lv">'+Lv+'</span>'
      +'<span style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;justify-content:flex-end">'
      +aiBadge+badgeSet+gapChip+deltaChip
      +'<span class="pts"><b>'+pts+'</b> '+t('eval.pts')+'</span></span></div>'
      +'<div class="desc">'+desc+'</div></div>';
}

/* Empty column: the level slot has no usable level (P2.8 monstre 2). */
function evEmptyCol(pos){
  return '<div class="ev-col empty" data-pos="'+pos+'"><div class="fin">'+esc(t('eval.fin'))+'</div></div>';
}

/* Native portrait (V4.1): the grid IS the level picker (each button a
   data-pick choice handled by the boot-time delegated click), the compact
   panel below shows the entered level's descriptor, and a SECOND card
   spends the freed vertical room: green → row = what this level GAINS to
   reach the level above, red ← row = what it DROPS to fall back a level.
   pos stays "left"/"right" of the entered level so the gap-chip up/down
   semantics (and any test relying on data-pos) keep working.
   Extracted from evRender (P2.8 monstre 2). */
function evPortrait(name,crit,L,centerDesc){
    const ai=(EVAL.ai[name]||{}).ai;
    const grid=CEFR_ORDER.map(Lv=>{
      const dot=(ai&&ai===Lv)?'<span class="ai-dot">'+Lv+'</span>':'';
      return '<button class="ev-lvl-btn'+(Lv===L?' on':'')+'" data-pick="'+Lv+'" data-lv="'+Lv+'" aria-pressed="'+(Lv===L)+'">'+dot
        +'<span class="lv">'+Lv+'</span><span class="pts">'+PTS[Lv]+' '+esc(t('eval.pts'))+'</span></button>';
    }).join('');
    let desc;
    if(L&&PTS[L]!=null){
      const aiBadge=(ai&&ai===L)
        ?'<span class="pd-ai">'+esc(t('eval.ai'))+' ✓ '+L+'</span>'
        :(ai?'<span class="pd-ai">'+esc(t('eval.ai'))+' : '+ai
            +'<a href="#" id="ev-ai-open" title="'+esc(t('eval.evidence'))+'">↗</a></span>':'');
      desc='<div class="pd-hdr"><span class="pd-lv">'+L+'</span>'+aiBadge
        +'<span class="pd-pts"><b>'+PTS[L]+'</b> '+esc(t('eval.pts'))+'</span></div>'
        +'<div class="pd-body">'+esc(evLevelDesc(crit,L))+'</div>';
    }else{
      desc='<div class="pd-hdr"><span class="pd-lv">—</span></div>'
        +'<div class="pd-empty">'+esc(t('eval.pdEmpty'))+'</div>';
    }
    /* the gain/loss card: only meaningful once a level is entered. Absent at
       the ends of the scale (A1 has no down-gap, C2 no up-gap).
       2026-11-27 (round 3): the row text is the SAME full synthesized phrases
       as the landscape side cards (evDiffPhrases on the TRANSLATED
       descriptors, like-with-like) — the up row = what L ADDS above the level
       below it, the down row = what L LACKS vs the level above it. The old
       short gap words (gGap) were dropped here: tibo wants the complete
       landscape wording in the portrait too. */
    let gain='';
    if(L&&PTS[L]!=null&&centerDesc){
      const idx=CEFR_ORDER.indexOf(L);
      const upLv=idx<5?CEFR_ORDER[idx+1]:null;
      const downLv=idx>0?CEFR_ORDER[idx-1]:null;
      let rows='';
      if(upLv&&(crit.levels||{})[upLv]){
        /* L vs the level above: the clauses L adds that upLv does not require.
           ALWAYS rendered (2026-11-27 round 4): when the synthesized diff is
           empty (near-identical descriptors, LCS similarity >= 0.5) the row
           falls back to the level-above's FULL descriptor instead of vanishing
           — the transition exists even when the wording is shared.
           2026-11-27 (round 5): eval.dsSame removed — the fallback now shows
           what the upper level actually asks for. */
        const up=evDiffPhrases(evLevelDesc(crit,upLv),centerDesc);
        const upTxt=up.adds.length?up.adds.join(' · '):evLevelDesc(crit,upLv);
        rows+='<div class="pg-row up"><span class="pg-arr">→</span><span class="pg-lv">'+upLv+'</span><span class="pg-txt"><b>'+esc(t('eval.gainUp'))+' '+upLv+'</b><br>'+esc(upTxt)+'</span></div>';
      }
      if(downLv&&(crit.levels||{})[downLv]){
        /* L vs the level below — round 5 (2026-11-27, tibo): the label is
           anchored on the LOWER level itself, like the landscape left card:
           "At {Lv} you settle for" + that lower level's FULL descriptor
           (what you settle for producing there). The old wording "What you
           drop to fall back to {Lv}" + the lacks-diff was anchored on L and
           told nothing about the lower level. */
        rows+='<div class="pg-row down"><span class="pg-arr">←</span><span class="pg-lv">'+downLv+'</span><span class="pg-txt"><b>'+esc(t('eval.settleFor').replace('{lv}',downLv))+'</b><br>'+esc(evLevelDesc(crit,downLv))+'</span></div>';
      }
      if(rows)gain='<div class="ev-port-gain">'+rows+'</div>';
    }
  return '<div class="ev-port-grid">'+grid+'</div>'
    +'<div class="ev-port-desc">'+desc+'</div>'+(gain||'');
}

/* AI bottom-sheet content (kept open state across re-renders).
   Extracted from evRender (P2.8 monstre 2). */
function evPaintAiPanel(name){
  const a=EVAL.ai[name]||{};
  $('#ev-ai-title').textContent=t('eval.ai')+' — '+name+(a.ai?' : '+a.ai:'');
  $('#ev-ai-just').textContent=a.justification||'—';
  $('#ev-ai-evtitle').textContent=t('eval.evidence');
  $('#ev-ai-ev').innerHTML=(a.evidence||[]).map(e=>{
    const m=String(e).match(/^\[(\d+:?:\d*)\]/);
    return '<li>“'+(m?'<span class="ts">['+m[1]+']</span> '+esc(String(e).slice(6)):esc(String(e)))+'”</li>';
  }).join('');
  evSetAiPanel(EVAL.aiOpen);
}

function evRender(){
  if(!EVAL)return;
  const name=EVAL.rows[EVAL.cur].name,L=EVAL.chosen[EVAL.cur],i=CEFR_ORDER.indexOf(L);
  $('#ev-crit-name').textContent=gName(name);
  /* 2026-11-27 (round 2): the header level pill was replaced by an inline
     swipe/keyboard hint — it moves the gesture guidance up into the title bar
     so the old bottom hint line can be dropped (vertical room recovered).
     Touch devices see the swipe hint; fine pointers the keyboard hint. */
  const evFine=window.matchMedia('(hover:hover) and (pointer:fine)').matches;
  $('#ev-hint-inline').textContent=evFine?t('eval.kbd'):t('eval.swipe');
  $('#ev-hint-inline').title=$('#ev-hint-inline').textContent;
  $('#ev-score-hdr').innerHTML=t('eval.total')+' <b>'+evTotal()+'</b>/120';
  const crit=EVAL.crits[name]||{};
  const gaps=crit.gaps||{};
  /* 2026-11-27: the entered level's TRANSLATED descriptor, shared by the
     3-col/wide side-card diff (mk) and the portrait gain/loss card — the diff
     must compare translated text with translated text (like-with-like), which
     also keeps the "adds"/"lacks" lines in the UI language on both signs. */
  const centerDesc=evLevelDesc(crit,L);
  /* mobile/3-col: [below | entered | above]. Wide desktop: the whole scale,
     one card per level, entered level in place (pos 'center' → accent ring).
     Native portrait (V4.1): one criterion + the 6 levels in a 3x2 grid +
     the entered level's descriptor below. pos stays 'left'/'right' of the
     entered level so the gap-chip up/down semantics (and any test relying on
     data-pos) keep working. */
  const mode=evMode();
  $('#eval').classList.toggle('ev-port',mode==='port');
  if(mode==='port'){
    $('#ev-cols').innerHTML=evPortrait(name,crit,L,centerDesc);
  } else {
    $('#ev-cols').innerHTML = evWide()
      ?CEFR_ORDER.map(Lv=>{
          return Lv===L?evCenterCard(Lv,'center',name,crit,gaps,L,centerDesc):evSideCard(Lv,(i<0?'right':(CEFR_ORDER.indexOf(Lv)>i?'right':'left')),name,crit,gaps,L,centerDesc);
        }).join('')
      :evSideCard(i>0?CEFR_ORDER[i-1]:null,'left',name,crit,gaps,L,centerDesc)+evCenterCard(L||'','center',name,crit,gaps,L,centerDesc)+evSideCard(i<5?CEFR_ORDER[i+1]:null,'right',name,crit,gaps,L,centerDesc);
  }
  $('#ev-chips').innerHTML=EVAL.rows.map((r,j)=>
    '<button class="ev-chip'+(j===EVAL.cur?' on':'')+'" data-evcrit="'+j+'" title="'+esc(gName(r.name))+'">'
    +'<span class="c-top"><span>'+(j+1)+'/'+EVAL.rows.length+'</span><span class="c-lvl">'
    +(EVAL.chosen[j]||'—')+'</span></span>'
    +'<span class="c-name">'+esc(gName(r.name))+'</span></button>').join('');
  _evWasMode=evMode();   /* the DOM now reflects this mode */
  evSyncAiBtn();          /* 2026-11-27 (round 2): grey the AI-report button when there's no prior AI analysis */
  /* AI bottom-sheet content (kept open state) */
  evPaintAiPanel(name);
}

function evPick(Lv){
  if(!EVAL||!Lv||PTS[Lv]==null)return;
  if(EVAL.chosen[EVAL.cur]===Lv)return;
  if(EVAL.exitPending){EVAL.exitPending=false;evExitBar(false);}  /* editing resumes */
  const old=EVAL.chosen[EVAL.cur];
  EVAL.chosen[EVAL.cur]=Lv;
  const row=EVAL.rows[EVAL.cur];
  if(row.sel){
    row.sel.value=Lv;                       /* live write-back into the report */
    attPaintReport(EVAL.card);              /* /120 recompute + /20 card repaint */
  }
  const d=(PTS[Lv]||0)-(PTS[old]||0);
  toast(t('eval.picked').replace('{lv}',Lv).replace('{diff}',(d>=0?'+':'−')+Math.abs(d))
    .replace('{total}',evTotal()));
  const hdr=$('#ev-score-hdr');hdr.classList.remove('flash');void hdr.offsetWidth;
  hdr.classList.add('flash');
  evRender();
}
function evSetCrit(j){
  if(!EVAL||j<0||j>=EVAL.rows.length)return;
  if(EVAL.exitPending){EVAL.exitPending=false;evExitBar(false);}  /* navigating = keep editing */
  EVAL.cur=j;EVAL.aiOpen=false;evSetAiPanel(false);evRender();
}
/* Are there unsaved changes this session? (current live selects vs the snapshot
   taken when the overlay was opened) */
function evDirty(){
  if(!EVAL)return false;
  return EVAL.rows.some((r,i)=>((r.sel&&r.sel.value)||'')!==EVAL.startSel[i]);
}
function evExitBar(on){
  $('#ev-exitbar').classList.toggle('show',!!on);
  evRefreshRotate();   /* portrait: exit bar up → hide the rotate hint (z-order) */
  if(on){
    $('#ev-exit-msg').textContent=t('eval.exitMsg');
    $('#ev-exit-keep').textContent=t('eval.exitKeep');
    $('#ev-exit-discard').textContent=t('eval.exitDiscard');
    $('#ev-exit-save').textContent=t('eval.exitSave');
  }
}
/* ✕ / Esc with pending changes → offer save / discard / keep editing;
   without pending changes → close immediately. */
function evRequestExit(){
  if(!EVAL)return;
  if(EVAL.exitPending){EVAL.exitPending=false;evExitBar(false);return;}  /* bar up → cancel it */
  if(evDirty()){EVAL.exitPending=true;evExitBar(true);return;}
  evalClose();
}
/* Restore the levels the report had when the overlay was opened, repaint the
   /120, and close — WITHOUT saving. */
function evDiscard(){
  if(!EVAL)return;
  EVAL.rows.forEach((r,i)=>{
    if(r.sel)r.sel.value=EVAL.startSel[i]||'';
    EVAL.chosen[i]=EVAL.startSel[i]||'';
  });
  if(EVAL.card)attPaintReport(EVAL.card);
  evalClose();
}
function evSetAiPanel(on){
  if(EVAL)EVAL.aiOpen=on;
  $('#eval-ai').classList.toggle('open',on);
}
/* save = same flow as #att-save (levels + /20 note + validate), then refresh */
async function evSave(){
  if(!EVAL)return;
  const btn=$('#ev-btn-save');
  if(btn.disabled)return;             /* save already in flight (exit bar + footer) */
  btn.disabled=true;
  const levels={};
  EVAL.rows.forEach(r=>{levels[r.name]=(r.sel&&r.sel.value)||'';});
  const n20el=EVAL.scope.querySelector('.note20-card');
  const inp=n20el?n20el.querySelector('.n20-in'):null;
  const noteVal=inp?inp.value.trim():'';
  const Ld=window.__last&&window.__last.d;
  const body={levels};
  if(noteVal!==''){
    const modal=(Ld&&Ld.attestation&&Ld.attestation.modalite)||'expression';
    body.note20={modalite:modal,classe:n20el.querySelector('.n20-classe').value,
      track:n20el.querySelector('.n20-track').value,note:parseFloat(noteVal)};
  } else body.note20=null;
  body.validate=true;
  try{
    await api('/api/analyses/'+EVAL.id,{method:'PUT',
      headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
    toast(t('eval.saved'));
    btn.disabled=false;
    const inHist=!!EVAL.scope.querySelector('#hist-report')||EVAL.scope.id==='hist-report';
    if(inHist){
      loadHistory();
      await renderHistoryDetail(Object.assign({},HIST_SEL._row,{sub:HIST_SEL._sub,aid:EVAL.id}));
      $('#hist-report').scrollIntoView({behavior:'smooth',block:'start'});
    }else{
      const a=await api('/api/analyses/'+EVAL.id);
      if(Ld)Object.assign(Ld,{id:EVAL.id,validated:true,note20:a.note20||null,
        attestation:a.attestation||null,matrix:a.matrix||Ld.matrix});
      renderReport(Ld,'#report');
    }
    evalClose();
  }catch(err){
    toast(t('rep.saveErr')+': '+(err.message||''),6000);
    btn.disabled=false;
  }
}
/* wiring — registered ONCE (survives the history flow's innerHTML round-trip) */
document.addEventListener('click',e=>{
  const eb=e.target.closest('#att-eval');
  if(eb){e.preventDefault();openEval(eb);return;}
  if(e.target.closest('#ev-close')){evRequestExit();return;}
  /* the portrait rotate-hint ✕ — same exit flow (exit bar when dirty) */
  if(e.target.closest('#ev-rot-close')){evRequestExit();return;}
  if(e.target.closest('#ev-exit-keep')){EVAL.exitPending=false;evExitBar(false);return;}
  if(e.target.closest('#ev-exit-discard')){evDiscard();return;}
  if(e.target.closest('#ev-exit-save')){evSave();return;}
  const chip=e.target.closest('.ev-chip');
  if(chip){evSetCrit(+chip.dataset.evcrit);return;}
  if(e.target.closest('#ev-btn-ai')){evSetAiPanel(true);return;}
  if(e.target.closest('#ev-ai-close')){evSetAiPanel(false);return;}
  if(e.target.closest('#ev-ai-open')){e.preventDefault();evSetAiPanel(true);return;}
  if(e.target.closest('#ev-btn-save')){evSave();return;}
  /* any element in #ev-cols carrying data-pick = a level choice: the V4.1
     native-portrait grid buttons (.ev-lvl-btn). Both write back via evPick.
     2026-11-26: the old 3-col/wide "Choose Lv" CTA (.choose-btn) was removed —
     the whole side card (.ev-col[data-pos!=center], handled just below) is the
     choice, so there is no separate CTA button anymore. */
  const pick=e.target.closest('#ev-cols [data-pick]');
  if(pick&&pick.dataset.pick){evPick(pick.dataset.pick);return;}
  const col=e.target.closest('#ev-cols .ev-col');
  if(col&&col.dataset.pos!=='center'&&col.dataset.lv)evPick(col.dataset.lv);
});
/* swipe = commit (touch): swipe left -> pick the level on the right, and vice
   versa. Registered on #ev-cols directly (the overlay itself is static). */
let evTx=null;
$('#ev-cols').addEventListener('touchstart',e=>{evTx=e.touches[0].clientX;},{passive:true});
$('#ev-cols').addEventListener('touchend',e=>{
  if(evTx==null)return;
  const dx=e.changedTouches[0].clientX-evTx;evTx=null;
  if(Math.abs(dx)<48)return;
  const i=CEFR_ORDER.indexOf(EVAL.chosen[EVAL.cur]||'');
  if(dx<0)evPick(i<5?CEFR_ORDER[i+1]:null);
  else evPick(i>0?CEFR_ORDER[i-1]:null);
},{passive:true});
/* keyboard: arrows pick neighbour levels, 1-n jump criterion, Esc closes */
document.addEventListener('keydown',e=>{
  if(!EVAL||!EVAL.open)return;
  if(e.target&&(e.target.tagName==='INPUT'||e.target.tagName==='TEXTAREA'||e.target.tagName==='SELECT'))return;
  if(e.key==='Escape'){evRequestExit();return;}
  if(e.key==='ArrowLeft'||e.key==='ArrowRight'){
    e.preventDefault();
    const i=CEFR_ORDER.indexOf(EVAL.chosen[EVAL.cur]||'');
    if(e.key==='ArrowRight')evPick(i<5?CEFR_ORDER[i+1]:null);
    else evPick(i>0?CEFR_ORDER[i-1]:null);
  } else if(/^[1-9]$/.test(e.key)){
    const j=+e.key-1;
    if(j<EVAL.rows.length)evSetCrit(j);
  }
});
/* resize + orientation: rotate overlay + re-render when the layout MODE is
   crossed while eval mode is open (3-col ↔ full scale ↔ native portrait,
   V4.1). _evWasMode = the mode the DOM was last rendered in (kept current by
   evRender itself), so this only re-renders on a genuine mode crossing — e.g.
   the phone being rotated (orientationchange fires a resize in most
   browsers, but we belt-and-suspenders via the orientationchange listener). */
function evOnViewportChange(){
  evRefreshRotate();
  if(EVAL&&EVAL.open&&evMode()!==_evWasMode)evRender();
}
window.addEventListener('resize',evOnViewportChange);
window.addEventListener('orientationchange',()=>setTimeout(evOnViewportChange,300));
