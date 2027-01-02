/* JS MAP (2026-12-03, P2.8 gen 1) — ordre réel, bannières « ═══ » par section :
   a11y focus-trap · AUTH · TOAST + run-chip ·
   MENU RADIAL (moteur home → static/ui-radial.js, gen 2) · NAV (back-button aware → static/ui-nav.js, gen 2) · DATA menu · HEALTH ·
   RUBRICS/STUDENTS loaders · STUDENTS (table + modales) · per-student STATS ·
   PURGE · RÔLE (import photos → static/ui-roster.js, gen 2) · SUJETS (listes + stats + IA classe) ·
   WIZARD + mode-field engine · LIGHTBOX + CROP · RUN ANALYSIS (SSE) ·
   REPORT (renderReport + attestation) · HISTORIQUE (→ static/ui-history.js, gen 2) · GRILLES (list + editor) ·
   MODE ÉVALUATION (#eval → static/ui-evaluator.js, gen 2) · TÂCHES (queue async) · ANNOTER (→ static/ui-annoter.js, gen 2) · BOOT (reste dans app.js) ·
   i18n (packs + applyI18n + t()/setLang) → static/ui-i18n.js (gen 2, chargé avant app.js) */
let KIND='written', RUBRICS=[], currenasgnFiles=[], currentAudio=null, currentDocAudio=null,
    currentDocPdf=null, currentInstrPdf=null,
    currentCopyPdf=null,
    currentInstrPhotos=[], currentDocPhotos=[];
let ASSIGNMENTS=[], TDB=null, HIST_SEL=null, _histDebounce=null, _histPendingStudent='', _histPendingAid=null, _histPendingAssignment='';
let asgnEditId=null, _confirmResolve=null, _detailSub=null, _detailAid=null;

/* ================================================================
   a11y Wave 1 (2026-11-23): modal focus trap.
   Every fullscreen / modal overlay must (a) move keyboard focus INTO the
   dialog when it opens and (b) keep Tab / Shift+Tab cycling within it while
   open, then restore focus to the trigger on close (WCAG 2.1.2 / 2.4.3).
   Before this, focus stayed on the page behind the overlay and Tab walked
   the background DOM (measured: 6×Tab never entered the assignment-detail
   modal).

   Open/close detection is DELEGATED to a MutationObserver on the 9 overlay
   containers — no call-site instrumentation. The two visibility mechanisms
   in this file are `.hide` (class, the .modal-overlay set) and the `hidden`
   attribute (#eval, #annot); #lvl-sheet flips its own `.show` class.
   ================================================================ */
const FOCUS_TRAP = {
  classSel: '#confirm-overlay,#assignment-detail-overlay,#assignment-edit-overlay,#job-json-overlay,#lvl-sheet,#lightbox,#student-add-overlay,#student-purge-overlay',
  attrSel:  '#eval,#annot',
  _raf: 0, _prevFocus: null,
  isOn(el){
    if(!el) return false;
    if(el.hasAttribute('hidden')) return false;
    if(el.classList.contains('hide')) return false;
    if(el.id==='lvl-sheet'||el.id==='lightbox') return el.classList.contains('show');
    const cs=getComputedStyle(el);
    return cs.display!=='none';
  },
  activeSet(){
    const out=[];
    document.querySelectorAll(this.classSel+' '+this.attrSel).forEach(el=>{ if(this.isOn(el)) out.push(el); });
    return out;
  },
  focusable(root){
    return Array.from(root.querySelectorAll('a[href],button:not([disabled]),input:not([disabled]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex="-1"])'))
      .filter(el=>el.offsetParent!==null);
  },
  top(){
    const s=this.activeSet();
    if(!s.length) return null;
    const top=s.reduce((a,b)=>{
      const za=parseInt(getComputedStyle(a).zIndex,10)||0, zb=parseInt(getComputedStyle(b).zIndex,10)||0;
      return zb>za?b:(za>zb?a:(a===document.querySelector(this.attrSel)?a:b));
    },s[0]);
    return top;
  },
  update(){
    const s=this.activeSet(), top=this.top();
    const prevTop = this._lastTop;
    if(s.length && !prevTop){ this._prevFocus=document.activeElement; }
    this._lastTop = top;
    if(!top) return;
    const f=this.focusable(top);
    const cur=document.activeElement;
    const inTop = top.contains(cur);
    if(!inTop){
      const el = f[0] || top;
      try{ el.focus({preventScroll:true}); }catch(e){}
    }
    /* restore focus to the trigger when the LAST overlay closes */
    if(!s.length && this._prevFocus && this._prevFocus!==document.body && this._prevFocus.offsetParent!==undefined){
      /* only restore if that element is still in the DOM and visible */
      if(document.contains(this._prevFocus)) { try{ this._prevFocus.focus({preventScroll:true}); }catch(e){} }
      this._prevFocus=null;
    }
  },
  _schedule(){
    if(this._raf) return;
    this._raf = requestAnimationFrame(()=>{ this._raf=0; this.update(); });
  },
};
(function initFocusTrap(){
  const obs = new MutationObserver(()=>FOCUS_TRAP._schedule());
  document.querySelectorAll(FOCUS_TRAP.classSel+' '+FOCUS_TRAP.attrSel).forEach(el=>{
    obs.observe(el, {childList:true, subtree:true, attributes:true, attributeFilter:['class','hidden','style']});
  });
  document.addEventListener('keydown', e=>{
    if(e.key!=='Tab') return;
    const top = FOCUS_TRAP.top();
    if(!top) return;
    const f = FOCUS_TRAP.focusable(top);
    if(!f.length){ e.preventDefault(); return; }
    const cur = document.activeElement;
    let i = f.indexOf(cur);
    if(e.shiftKey){
      const next = i<=0 ? f[f.length-1] : f[i-1];
      next.focus({preventScroll:true}); e.preventDefault();
    } else {
      const next = i===-1 ? f[0] : (i===f.length-1 ? f[0] : f[i+1]);
      next.focus({preventScroll:true}); e.preventDefault();
    }
  }, true);
})();


/* ---------------- multi-user auth (2026-10-13) ---------------- */
let AUTH_STATE={user:null,has_account:false};
function _authShow(el,on){el.classList.toggle('hide',!on);}
/* gate modes:
   R) no account yet -> "create account" (first account attaches the whole
      legacy dataset to the operator — backend runs the owner backfill)
   L) otherwise      -> login */
function showAuthGate(){
  const st=AUTH_STATE;
  const mode=st.user?null:(!st.has_account?'R':'L');
  if(!mode){$('#auth-gate').classList.add('hide');return;}
  _authShow($('#auth-login-form'),mode==='L');
  _authShow($('#auth-setup-form'),mode==='R');
  _authShow($('#auth-login-btn'),mode==='L');
  _authShow($('#auth-register-btn'),mode==='R');
  const hint=$('#auth-hint');
  hint.classList.remove('hide');
  hint.textContent=t('auth.hint');
  $('#auth-gate').classList.remove('hide');
}
async function authBoot(){
  /* called at boot AND after login/register/logout.
     A 401 from /api/auth/me itself is normal (no session) — api() only
     re-triggers authBoot on 401s from NON-auth paths, so no loop. */
  let me;
  try{me=await api('/api/auth/me');}
  catch(e){toast('⚠ '+e.message);return;}
  AUTH_STATE={user:me.user,has_account:!!me.has_account};
  syncUsersMenu();
  if(me.user){
    $('#user-chip-wrap').classList.remove('hide');
    $('#user-chip-name').textContent=me.user.username;
    $('#user-menu-who').textContent='👤 '+me.user.username;
    $('#auth-gate').classList.add('hide');
    return bootApp();
  }
  $('#user-chip-wrap').classList.add('hide');
  showAuthGate();
}
async function _authSubmit(mode){
  const errEl=$('#auth-err');
  errEl.style.display='none';
  try{
    if(mode==='login')
      await api('/api/auth/login',{method:'POST',body:JSON.stringify({username:$('#auth-username').value.trim(),password:$('#auth-password').value})});
    else
      await api('/api/auth/register',{method:'POST',body:JSON.stringify({username:$('#auth-setup-user').value.trim(),password:$('#auth-setup-pass').value})});
  }catch(e){errEl.textContent=e.message;errEl.style.display='block';return;}
  await authBoot();
}
function wireAuth(){
  const onEnter=e=>{if(e.key!=='Enter')return;e.preventDefault();
    _authSubmit(!$('#auth-setup-form').classList.contains('hide')?'register':'login');};
  $('#auth-username').addEventListener('keydown',onEnter);
  $('#auth-password').addEventListener('keydown',onEnter);
  $('#auth-setup-user').addEventListener('keydown',onEnter);
  $('#auth-setup-pass').addEventListener('keydown',onEnter);
  $('#auth-login-btn').addEventListener('click',()=>_authSubmit('login'));
  $('#auth-register-btn').addEventListener('click',()=>_authSubmit('register'));
  $('#user-chip').addEventListener('click',e=>{
    $('#user-menu').classList.toggle('hide');
    closeOtherHdrMenus('#user-menu');
    e.stopPropagation();});
  document.addEventListener('click',()=>$('#user-menu').classList.add('hide'));
  $('#user-menu').addEventListener('click',e=>e.stopPropagation());
  $('#user-logout').addEventListener('click',async e=>{
    e.stopPropagation();
    try{await api('/api/auth/logout',{method:'POST'});}catch(_){}
    location.reload();});
}


function toast(msg,ms=3500){const t=$('#toast');t.innerHTML=msg;t.classList.add('show');
  clearTimeout(t._t);t._t=setTimeout(()=>t.classList.remove('show'),ms);}

/* ---------------- point 9: background analysis state (decoupled from the Analyze view) ----------------
   RUNOBJ holds the live SSE run so the teacher can navigate away (History,
   Students…) while it keeps streaming: on 'done' the report is rendered into
   #report whether or not the Analyze view is visible, the header chip flips
   to the green "done in N s" state (visible from every view) and a toast
   announces completion. 'error' does the same in red. */
const RUNOBJ={active:false,t0:null,doneAt:null,el:null,elErr:false,queuePos:null,jobId:null};
/* 2026-12-11 (tibo): session override of the accordion's open step, WITHOUT
   touching the persisted 'babelgrade-wiz-step' preference (so a page reload
   restores the teacher's last step). Non-null = wizSync opens nothing (the
   whole plan collapses) so the LIVE stream #work gets the screen while the
   run is in flight; it is cleared on the run's terminal state so a NEW run
   (which re-reads the form) can re-open its step. */
let _wizForceClosed=false;
function fmtClock(sec){sec=Math.max(0,Math.round(sec));const m=Math.floor(sec/60),s=sec%60;
  return m+':'+String(s).padStart(2,'0');}
function runChipSet(){
  const wrap=$('#run-chip-wrap'),chip=$('#run-chip'),lab=$('#run-chip-label');
  if(!wrap||!chip)return;
  chip.classList.toggle('done',!RUNOBJ.active&&!!RUNOBJ.doneAt);
  chip.classList.toggle('err',RUNOBJ.elErr);
  chip.classList.toggle('hint',!!RUNOBJ.jobId);
  chip.title=RUNOBJ.jobId?t('an.runChipHint'):t('an.runChipTitle');
  chip.querySelector('span.run-chip-ico').textContent=RUNOBJ.jobId?'⇱':'';
  const el=(n)=>n<100?Math.round(n):Math.round(n/10)*10;
  // V5-C3: while our job is waiting in the queue, show its position (n°X)
  // instead of "analysis running" — the clock keeps ticking.
  const qpre=(RUNOBJ.active&&RUNOBJ.queuePos!=null)?
    '⏳ '+t('jobs.qpos').replace('{n}',RUNOBJ.queuePos)+' · ':'';
  lab.textContent=RUNOBJ.active
    ?qpre+fmtClock((Date.now()-RUNOBJ.t0)/1000)+' · '+t('an.runChip')
    :(RUNOBJ.elErr?t('an.runChipErr')
      :t('an.runChipDone').replace('{n}',el((RUNOBJ.doneAt-RUNOBJ.t0)/1000)));
}
function runChipShow(){if(!RUNOBJ.active&&!RUNOBJ.doneAt)return;
  const w=$('#run-chip-wrap');if(!w)return;
  runChipSet();
  if(RUNOBJ.active)w.classList.remove('hide');}
function runChipHide(){const w=$('#run-chip-wrap');
  if(w&&!RUNOBJ.active)w.classList.add('hide');}
function startRunClock(){
  RUNOBJ.t0=Date.now();RUNOBJ.doneAt=null;RUNOBJ.el=null;RUNOBJ.elErr=false;
  RUNOBJ.queuePos=null;RUNOBJ.jobId=null;
  RUNOBJ._tick=setInterval(()=>{
    const c=$('#work-clock');if(c)c.textContent=fmtClock((Date.now()-RUNOBJ.t0)/1000);
    runChipShow();
  },1000);
  runChipShow();
}
function finishRunClock(ok,errMsg){
  clearInterval(RUNOBJ._tick);RUNOBJ._tick=null;
  RUNOBJ.active=false;
  if(!ok)RUNOBJ.jobId=null;
  if(ok){RUNOBJ.doneAt=Date.now();runChipShow();}
  else{RUNOBJ.elErr=true;runChipShow();setTimeout(runChipHide,6000);}
  const c=$('#work-clock');
  if(c&&RUNOBJ.t0)c.textContent=fmtClock(((RUNOBJ.doneAt||Date.now())-RUNOBJ.t0)/1000);
  /* 2026-12-11 (tibo): the run ended — release the accordion collapse so a
     NEW run (which re-reads the form) can re-open its step, and the persisted
     step preference is no longer overridden. */
  if(_wizForceClosed){_wizForceClosed=false;wizSync();}
}
function goEvaluate(){
  navGo('evaluator',null,{scroll:true});
}
/* 2026-11-30 (tibo): home radial "Évaluer" sub-crown — "Sur sujet" pre-selects
   the most recent assignment in #assignment (the inline ad-hoc fields were
   removed, so the only path in is "Sur sujet" = a selected subject; a new one
   is created from the evaluator via the "Nouveau sujet" modal). By the time the
   home menu is interactive, #assignment's options are already populated
   (bootApp's loadAssignments has run), so the selection is direct;
   _evalPreselectLastAsgn is only a fallback for the rare race where the user
   reaches home before loadAssignments finishes, and is consumed by
   loadAssignments. */
let _evalPreselectLastAsgn=false;
function goEvaluateSub(mode){
  const sel=$('#assignment');
  if(mode==='subject'){
    if(sel&&sel.options.length>1){sel.value=sel.options[1].value;syncAssignmentForm();}
    else _evalPreselectLastAsgn=true;   /* consume on the next loadAssignments */
  }else if(mode==='direct'){
    /* 2026-11-30: "Directe" now means "start fresh with a new subject" — clear
       any stale selection so the dropdown shows "Nouveau sujet"; the teacher
       then creates the subject via the shared modal. (The radial entry now
       reading "Un travail" routes here; the key home.evDirect was removed
       2026-12-06 with the batch entry — the behaviour is unchanged.) */
    if(sel&&sel.value)sel.value='';
    syncAssignmentForm();
  }
  goEvaluate();
}
/* ---------------- 2026-12-06 lot D: "Évaluer ▸ Par lot" batch session -------
   The teacher files works ahead (phone, in the field) and lets BabelGrade do
   the pipeline in the background (OCR/transcription + AI analysis + student
   matching — lots A–C). Subject + class are chosen ONCE and locked for the
   whole session (the band on the sticky wizard plan + the disabled subject
   select); each work is filed WITHOUT a student (the AI links it later, the
   teacher confirms in the awaiting pool). The session survives reloads
   (sessionStorage) and ends with "Terminer le lot". */
let BATCH={assignment:null,classroom:''};
let BATCH_FILING=false;   /* 2026-12-11: a batch POST is in flight → CTA disabled */
let _batchPolls=new Map();   /* 2026-12-11: jid -> interval (one poller per filed work) */
let _batchCurrentJid=null;   /* the newest filed work — the header chip tracks IT */
function batchStopPolling(jid){
  const itv=_batchPolls.get(jid);
  if(itv){clearInterval(itv);_batchPolls.delete(jid);}
}
/* 2026-12-11 (tibo): terminal feedback for the batch flow (the batch flow does
   NOT open the SSE stream — it polls /api/jobs/{id}; the single-work flow gets
   its feedback from the stream's done/cancelled/error events + finishRunClock).
   The header chip tracks the NEWEST filed work (_batchCurrentJid); older jobs
   finish in the background and only refresh the history — they must NOT
   clobber the chip, which still shows the current work's live status.
   done (of the tracked job) -> "IA terminée en N s" toast + the chip stays
   green (⇱ to the Tâches live card) until the teacher's NEXT filing;
   error/cancelled -> red chip, auto-hidden after 6 s, like finishRunClock(false).
   loadHistory keeps the awaiting pool fresh (student_match lands on the row as
   the match job runs). */
function batchJobDone(jid,elapsedMs){
  batchStopPolling(jid);
  loadHistory();
  if(jid!==_batchCurrentJid)return;   /* an older work finished — chip keeps the current one */
  RUNOBJ.active=false;RUNOBJ.doneAt=Date.now();RUNOBJ.queuePos=null;
  RUNOBJ.jobId=jid;
  runChipShow();
  toast('<span class="ok">✓</span> '+t('an.runChipDone')
    .replace('{n}',Math.round(elapsedMs/1000)));
}
function batchJobFailed(jid){
  batchStopPolling(jid);
  loadHistory();
  if(jid!==_batchCurrentJid)return;   /* an older work failed — chip keeps the current one */
  RUNOBJ.active=false;RUNOBJ.elErr=true;RUNOBJ.jobId=null;
  runChipShow();setTimeout(runChipHide,6000);
}
function batchActive(){return !!BATCH.assignment;}
function batchRestore(){
  /* Re-hydrate the session after a reload: ASSIGNMENTS is refilled by
     loadAssignments before the evaluator is ever entered, so the lookup
     happens at RESTORE time, not at boot. */
  try{
    const raw=sessionStorage.getItem('babelgrade-batch');
    if(!raw)return;
    const s=JSON.parse(raw);
    const asg=(typeof ASSIGNMENTS!=='undefined'&&ASSIGNMENTS.length)
      ?ASSIGNMENTS.find(x=>String(x.id)===String(s.assignment)):null;
    if(asg&&s.classroom)BATCH={assignment:asg,classroom:s.classroom};
  }catch(_){}
}
function batchPersist(){try{
  sessionStorage.setItem('babelgrade-batch',JSON.stringify({
    assignment:BATCH.assignment?BATCH.assignment.id:0,classroom:BATCH.classroom}));
}catch(_){}}
function batchRender(){
  const on=batchActive();
  $('#batch-band').classList.toggle('hide',!on);
  $('#who-panel .batch-note').classList.toggle('hide',!on);
  $('#view-analyze').classList.toggle('batch-mode',on);
  const sel=$('#assignment');
  sel.disabled=on;
  if(on){
    $('#batch-band-asg').textContent=BATCH.assignment.name;
    $('#batch-band-class').textContent=BATCH.classroom;
    if(sel.value!==String(BATCH.assignment.id))sel.value=String(BATCH.assignment.id);
  }
  /* CTA: the run button says "Ajouter au lot" in batch mode (and "Evaluate
     first" is out of the batch flow — AI-first is the whole point). The
     data-i18n swap is re-applied on language change. */
  const run=$('#run');
  if(run){run.setAttribute('data-i18n',on?'an.batchRun':'an.run');
    run.textContent=t(on?'an.batchRun':'an.run');}
  batchCtaSync();
  const re=$('#run-eval');if(re)re.classList.toggle('hide',on);
  wizSync();
}
/* 2026-12-11 (tibo): IMMEDIATE filing feedback — the moment the teacher taps
   « Ajouter au lot », the CTA shows « Ajout au lot en cours… » and goes
   inactive (the POST stages the media synchronously; it can take a second or
   two with photos). Once the job is queued, the button frees up for the next
   work (the analysis runs in the background — see the header chip). */
function batchCtaSync(){
  const run=$('#run');if(!run)return;
  if(!batchActive())return;   /* single-work flow owns the label */
  run.disabled=BATCH_FILING;
  if(BATCH_FILING){
    run.setAttribute('data-i18n','an.batchFiling');
    run.textContent=t('an.batchFiling');
  }else{
    run.setAttribute('data-i18n','an.batchRun');
    run.textContent=t('an.batchRun');
  }
}
function batchClear(){
  BATCH={assignment:null,classroom:''};
  try{sessionStorage.removeItem('babelgrade-batch');}catch(_){}
  const sel=$('#assignment');if(sel)sel.disabled=false;
  batchRender();
}
function openBatchSetup(){
  const sel=$('#batch-asg');
  sel.innerHTML=`<option value="">${t('an.none')}</option>`+
    ASSIGNMENTS.map(a=>`<option value="${a.id}">${esc(a.name)}</option>`).join('');
  /* class autocomplete from the roster (distinct student classrooms) */
  const classes=[...new Set((typeof STUDENTS!=='undefined'?STUDENTS:[])
    .map(s=>s.classroom||'').filter(Boolean))].sort();
  $('#batch-classes').innerHTML=classes.map(c=>`<option value="${esc(c)}">`).join('');
  $('#batch-class').value=BATCH.classroom||'';
  $('#batch-setup-overlay').classList.remove('hide');
  $('#batch-class').focus();
}
function goEvaluateBatch(){
  batchRestore();
  if(batchActive()){batchRender();goEvaluate();return;}
  openBatchSetup();
}
$('#batch-start').addEventListener('click',()=>{
  const asgid=$('#batch-asg').value,cls=$('#batch-class').value.trim();
  if(!asgid)return toast(t('an.batchNeedSubject'));
  if(!cls)return toast(t('an.batchNeedClass'));
  const asg=ASSIGNMENTS.find(x=>String(x.id)===asgid);
  if(!asg)return toast(t('an.batchNeedSubject'));
  BATCH={assignment:asg,classroom:cls};
  batchPersist();
  $('#batch-setup-overlay').classList.add('hide');
  batchRender();
  goEvaluate();
});
$('#batch-end').addEventListener('click',batchClear);
$('#batch-setup-cancel').addEventListener('click',()=>$('#batch-setup-overlay').classList.add('hide'));
$('#batch-setup-overlay').addEventListener('click',e=>{if(e.target===e.currentTarget)e.currentTarget.classList.add('hide');});
/* Lot D — file the current work INTO THE BATCH (no student; the chained
   'match' job links it afterwards — lots A–C). POST /api/analyze/batch then
   the work media is REMISED (same clear as the student switch): the subject +
   class stay locked, only the media changes. The teacher stays put for the
   next work; the header run-chip follows the job (poll) so the analysis +
   matching keep going even if she closes the app. */
function batchRemise(){
  currenasgnFiles.length=0;
  const tf=$('#img-file');if(tf)tf.value='';
  const wt=$('#written-text');if(wt)wt.value='';
  if(currentCopyPdf){currentCopyPdf=null;const cf=$('#copypdf-file');if(cf)cf.value='';}
  if(currentAudio){currentAudio=null;const af=$('#audio-file');if(af)af.value='';refreshUploadStatuses();}
  refreshMFields();
  wizSync();
}
async function batchRun(){
  if(BATCH_FILING)return;   /* already filing — the CTA is the in-flight guard */
  const rubric=$('#rubric').value;
  if(!rubric)return _reqFlash('#what-panel','an.chooseRubric');
  if(KIND==='written'&&!$('#written-text').value.trim()&&!currenasgnFiles.length&&!currentCopyPdf)
    return _reqFlash('#work-panel','an.missingWorkWritten');
  if(KIND==='oral'&&!currentAudio)return _reqFlash('#work-panel','an.missingAudio');
  const fd=new FormData();
  fd.append('kind',KIND);fd.append('rubric_id',rubric);
  fd.append('classroom',BATCH.classroom);
  fd.append('assignment_id',String(BATCH.assignment.id));
  fd.append('language',$('#language').value||'en');
  fd.append('ui_language',$('#report-lang').value||LANG);
  fd.append('target_level',effectiveTarget()||'');
  fd.append('accommodations',$('#accommodations').value.trim());
  fd.append('written_text',$('#written-text').value);
  if(currentCopyPdf)fd.append('written_pdf',currentCopyPdf);
  if(KIND==='written')currenasgnFiles.forEach(f=>fd.append('images',f));
  if(KIND==='oral')fd.append('audio',currentAudio);
  /* 2026-12-11 (tibo): immediate "filing…" feedback the moment the button is
     tapped — the POST stages the media synchronously, so the button shows
     « Ajout au lot en cours… » and goes inactive until the job is queued. */
  BATCH_FILING=true;batchCtaSync();
  try{
    const h=await api('/api/analyze/batch',{method:'POST',body:fd});
    batchRemise();   /* the work is filed: media out, subject + class locked in */
    BATCH_FILING=false;batchCtaSync();
    /* immediate "rangé" toast + the run-chip follows the job (queue position
       from the job handle, live clock). The chip's "⇱ Tâches" affordance points
       to the live queue (the batch flow does not open the SSE stream the
       single-work flow uses for the chip). */
    toast('<span class="ok">📦</span> '+t('an.batchDone'));
    RUNOBJ.active=true;RUNOBJ.t0=Date.now();RUNOBJ.doneAt=null;RUNOBJ.elErr=false;
    RUNOBJ.jobId=h.job_id;_batchCurrentJid=h.job_id;
    /* the job handle carries its queue position (2026-12-11 backend) — the chip
       shows "⏳ n°X, waiting" right away instead of "running" for a job that
       is still queued behind other works. */
    RUNOBJ.queuePos=(h.job_status==='queued'&&h.queue_pos!=null)?h.queue_pos:null;
    runChipShow();
    const jid=h.job_id,t0=Date.now();
    _batchPolls.set(jid,setInterval(async()=>{
      let st;try{st=(await api('/api/jobs/'+jid)).status;}catch(_){return;}
      if(st==='done')batchJobDone(jid,Date.now()-t0);
      else if(st==='error'||st==='cancelled')batchJobFailed(jid);
    },1500));
  }catch(err){
    BATCH_FILING=false;batchCtaSync();
    toast(esc(err.message),6000);
  }
}
/* 2026-11-30 (tibo): the header "✍️ Evaluate" button was REMOVED — the radial
   menu (home) and the tab nav are the other ways into the evaluator. */
/* ---------------- point 10: printable attestation sheet (the clean paper) ----------------
   A dedicated administrative document rendered into #print-root (a body-level
   element, hidden on screen, the ONLY thing shown under @media print). It is
   re-painted on level edits by attPaintPrint() so the paper always matches the
   live /120. ctx = {student,classroom,task,title,when,target,validated};
   when empty the sheet still prints (the teacher fills the gaps on paper). */
function psDate(iso){const d=iso||new Date().toISOString();
  return d.slice(8,10)+'/'+d.slice(5,7)+'/'+d.slice(0,4);}
function printSheet(att, init, ctx){
  const c=ctx||{};
  const rows=(att.breakdown||[]).map(b=>`<tr>
    <td>${esc(b.criterion||'')}</td>
    <td class="lv">${esc(b.level_norm||b.level||'—')}</td>
    <td style="text-align:right"><b>${PTS[b.level_norm||b.level||'']!=null?PTS[b.level_norm||b.level||'']:'—'}</b></td>
  </tr>`).join('');
  $('#print-root').innerHTML=`
  <div class="print-sheet">
    <div class="ps-head">
      <img src="/static/logo.svg" alt="BabelGrade">
      <div><h2>${t('rep.sheetTitle')}</h2><span class="ps-app">BabelGrade</span></div>
    </div>
    <div class="ps-meta">
      <div><b>${t('rep.sheetStudent')}</b> ${esc(c.student||t('rep.sheetNone'))}</div>
      <div><b>${t('rep.sheetClass')}</b> ${esc(c.classroom||t('rep.sheetNone'))}</div>
      <div><b>${t('rep.sheetAssignment')}</b> ${esc(c.assignment||t('rep.sheetNone'))}</div>
      <div><b>${t('rep.sheetDate')}</b> ${psDate(c.when)}</div>
      <div><b>${t('rep.sheetTarget')}</b> ${c.target?esc(c.target):esc(t('rep.sheetNone'))}</div>
      ${c.validated?`<div><b>${t('rep.validated')}</b> ${psDate(c.when)}</div>`:''}
    </div>
    <div class="ps-score">
      <span class="ps-lvl att-level">${esc(init.att)}</span>
      <span class="ps-big"><span class="att-score">${init.score}</span> / ${att.score_max}</span>
      <span style="color:#64748b;font-size:13px">${esc(t('rep.attTitle'))}</span>
    </div>
    <table class="ps-table">
      <thead><tr><th scope="col">${esc(t('rep.critGrid'))}</th><th style="width:70px" scope="col">${esc(t('rep.levelEdit').replace(' (modifiable)',''))}</th><th style="width:70px;text-align:right" scope="col">${esc(t('rep.points'))}</th></tr></thead>
      <tbody>${rows}</tbody>
    </table>
    <div class="ps-foot">
      <div style="font-size:13px;color:#64748b">
        <b>${t('rep.sheetNote20')}:</b> <span class="n20mini-note" style="font-weight:700;color:#0f172a">—</span>
      </div>
      <div class="ps-sign">${esc(t('rep.sheetSig'))}</div>
    </div>
  </div>`;
}
/* context for the print sheet: live flow = the current form selections;
   history flow = the row the report was opened from (HIST_SEL._row). */
function reportPrintCtx(targetSel, d){
  if(targetSel==='#hist-report'&&HIST_SEL&&HIST_SEL._row){
    const r=HIST_SEL._row;
    return {student:r.student!=='—'?r.student:'',classroom:r.classroom||'',
      assignment:r.assignment||'',title:r.title||'',when:r.when||'',target:r.target||'',
      validated:!!(d&&d.validated)};
  }
  const sid=$('#student').value;
  const st=STUDENTS.find(x=>String(x.id)===sid)||null;
  const asgnObj=selectedAssignment();
  return {
    student:st?st.name:'',classroom:st?(st.classroom||''):'',
    assignment:asgnObj?asgnObj.name:'',title:'',
    when:new Date().toISOString(),target:effectiveTarget()||'',
    validated:!!(d&&d.validated)};
}
/* re-paint the print sheet after a level edit / save so paper == live.
   `card` = the .att-card being painted (may be a detached clone in the
   history flow — hence the explicit miniNote fallback from the caller). */
function attPaintPrint(card, miniNote){
  const pr=$('#print-root'); if(!pr.querySelector('.print-sheet'))return;
  const src=card||$('#hist-report .att-card')||$('#report .att-card'); if(!src)return;
  const modalite=src.dataset.attModal||'expression';
  const rows=[...src.querySelectorAll('.att-table tbody tr.att-main-row')].map(tr=>{
    const sel=tr.querySelector('.att-lvl');
    return {level_norm:sel?sel.value:'',criterion:critKey(tr)};
  });
  const r=attRecompute(rows,modalite);
  const sc=pr.querySelector('.att-score'); if(sc)sc.textContent=r.score;
  const lv=pr.querySelector('.att-level'); if(lv)lv.textContent=r.att;
  pr.querySelectorAll('.ps-table tbody tr').forEach((tr,i)=>{
    if(rows[i]){const [crit,lv2,pts]=tr.cells;
      if(crit)crit.textContent=gName(rows[i].criterion);
      if(lv2)lv2.textContent=rows[i].level_norm||'—';
      if(pts)pts.innerHTML='<b>'+(PTS[rows[i].level_norm]!=null?PTS[rows[i].level_norm]:'—')+'</b>';}
  });
  const inp=src.querySelector('.n20-in');
  const v=(inp?inp.value.trim():(miniNote?miniNote.textContent.trim():''));
  const mini=pr.querySelector('.n20mini-note');
  if(mini)mini.textContent=(v===''||v==='—'||isNaN(parseFloat(v)))?'—':v;
}

async function api(path,opt={}){
  /* the backend expects application/json for JSON bodies — set the header by
     default (FormData requests carry their own content-type via opt.headers,
     and a string body without a caller header is JSON: api()'s only string-body
     callers pass JSON.stringify). */
  const headers=Object.assign({},opt.headers||{});
  if(headers['Content-Type']==null&&headers['content-type']==null&&typeof opt.body==='string')
    headers['Content-Type']='application/json';
  const r=await fetch(path,{...opt,headers});
  if(!r.ok){let msg;try{msg=(await r.json()).detail}catch(e){msg=r.statusText}
    /* multi-user (2026-10-13): a 401 on a NON-auth path = session gone
       (logged out elsewhere, 30-day expiry, or a cookie cleared). Re-check
       /api/auth/me and re-show the login gate. The /api/auth/* endpoints
       are excluded: login legitimately 401s with "invalid credentials" and
       that error must surface inline in the gate, not trigger a re-gate loop. */
    if(r.status===401&&path.indexOf('/api/auth/')!==0)authBoot();
    const err=new Error(msg||('HTTP '+r.status));
    err.status=r.status;  // 2026-12-05: status for the DB restore 409 path
    throw err;}
  return r.json();
}

function levelClass(l){
  /* point 7: map each CEFR level to its own colour class so the pills are
     visually distinct (B1 ≠ B2, C1 ≠ C2). Legacy/combined tokens (B2+, B1/B2,
     bare A/B/C, '?') resolve to the closest canonical level via normalizeCefrUI. */
  const n=normalizeCefrUI(l);
  if(n)return n;                       // A1..C2 → .level.A1 … .level.C2
  l=(l||'').replace(/[+\-]/g,'');
  if(/^A\d?/.test(l))return 'A2';
  if(/^B\d?/.test(l))return 'B2';
  if(/^C\d?/.test(l))return 'C1';
  return 'other';
}
function levelPill(l){return `<span class="level ${levelClass(l)}">${esc(l||'?')}</span>`;}
function fmtTs(sec){const m=Math.floor(sec/60),s=Math.round(sec%60);return String(m).padStart(2,'0')+':'+String(s).padStart(2,'0');}
/* attestation: official point scale + deterministic recompute */
const PTS={A1:1,A2:3,B1:5,B2:10,C1:20,C2:30};
const CEFR_ORDER=['A1','A2','B1','B2','C1','C2'];
const ATT_THRESH={comprehension:{A1:3,A2:9,B1:15,B2:30,C1:60,C2:90},
                  expression:{A1:4,A2:12,B1:20,B2:40,C1:80,C2:120}};
/* official /20 note bands are REFERENCE ONLY — never used to assign a level
   (project rule: bandes /20 = référence, jamais source de la note). Loaded
   into window.__NB for the comparison panel; see loadConvTable/note20Card. */
async function loadNoteBands(modalite){
  window.__NB=window.__NB||{};
  /* 'seconde' shares the 'premiere' band tables (server-side resolution);
     loading it explicitly keeps window.__NB keyed per the SELECTED classe so
     the suggestion panel works without a server round-trip. */
  for(const classe of ['seconde','premiere','terminale'])for(const track of ['LVA','LVB']){
    const key=modalite+'|'+classe+'|'+track;
    if(window.__NB[key])continue;
    try{window.__NB[key]=await api(`/api/note-bands?modalite=${modalite}&classe=${classe}&track=${track}`);}catch(e){}
  }
}
/* Official /20 note -> attestation level (teacher rule 2026-12-28): the note
   is compared against each band's official /20 range (b.n20), NOT against
   the /120 band bounds — the two scales do not align 1:1 (e.g. comp première
   LVA: /120 band 15-20 = /20 17-19, so a typed 15/20 sits in /120 band 13-14
   -> A2). Notes may carry halves (5.5) — round to the nearest integer,
   then match against the inclusive [lo, hi] /20 range. */
function note20BandLevel(nb,note){
  if(!nb||!(nb.bands||[]).length||note==null||isNaN(note))return null;
  const v=Math.round(+note);
  for(const b of nb.bands){
    const r=b.n20;
    if(!r)continue;
    if(v>=r[0]&&v<=r[r.length-1])return {level:b.label,b};
  }
  return {level:'?',b:nb.bands[nb.bands.length-1]};
}
function attRecompute(breakdown,modalite){
  const th=(ATT_THRESH[modalite]||ATT_THRESH.expression);
  const order=[...CEFR_ORDER];
  let score=0,unmapped=[];
  (breakdown||[]).forEach(b=>{
    const lv=(b.level_norm||b.level||'').trim();
    const ptsOverride=b.adjusted_points!=null?b.adjusted_points:PTS[lv];
    if(ptsOverride!=null) score+=ptsOverride; else unmapped.push(b.criterion||'?');
  });
  let att='—';
  if(unmapped.length===0) for(const L of order.reverse()) if(score>=th[L]){att=L;break;}
  return {score,att,unmapped};
}
/* Validate adjusted points against the level bounds (Tibo's rule 2026-12-20):
   points must be >= current level points AND < next level points.
   Returns array of {criterion, message} objects (empty = all valid).
   The criterion key lets the caller map errors back to the right input row. */
function attValidatePoints(rows){
  const errors=[];
  (rows||[]).forEach(b=>{
    if(b.adjusted_points==null) return;   // no adjustment, skip
    const lv=(b.level_norm||b.level||'').trim();
    if(!lv||PTS[lv]==null) return;        // no valid level, skip
    const curPts=PTS[lv];
    const idx=CEFR_ORDER.indexOf(lv);
    const nextLv=idx>=0&&idx+1<CEFR_ORDER.length?CEFR_ORDER[idx+1]:null;
    const nextPts=nextLv?PTS[nextLv]:null;
    const critName=gName(b.criterion);
    if(b.adjusted_points<curPts){
      errors.push({criterion:b.criterion,message:t('rep.ptsMin')
        .replace('{crit}',critName)
        .replace('{min}',curPts)
        .replace('{lv}',lv)});
    }
    if(nextPts!=null&&b.adjusted_points>=nextPts){
      errors.push({criterion:b.criterion,message:t('rep.ptsMax')
        .replace('{crit}',critName)
        .replace('{max}',nextPts)
        .replace('{lv}',nextLv)});
    }
  });
  return errors;
}
/* Re-paint an attestation report card from the LIVE DOM (robust to the history
   flow's innerHTML re-serialisation, which detaches any per-element listeners).
   Recomputes score + attested level from the current .att-lvl selects, then
   paints the /20 reference card (official band table + visé + thresholds +
   the reference-only comparison vs the app's level). */
async function attPaintReport(root){
  if(!root)return;
  // Accept either the report container (#report / #hist-report) or the card itself
  if(root.classList&&root.classList.contains('att-card'))root=root.parentElement||document;
  const preCard=root.querySelector('.att-card');
  if(!preCard)return;
  const modalite=preCard.dataset.attModal||'expression';
  await loadNoteBands(modalite);
  // RE-QUERY after the await: the history flow re-serializes #hist-report via
  // innerHTML synchronously right after renderReport() returns, so any node
  // captured before the await may be a detached clone.
  const card=root.querySelector('.att-card');
  if(!card)return;
  // 1) score + level + unmapped from the live level selects AND point inputs
  // (point 5: only .att-main-row rows hold a .att-lvl; the inline
  //  .att-detail-row evidence rows are filtered out)
  const rows=[...card.querySelectorAll('.att-table tbody tr.att-main-row')].map(tr=>{
    const sel=tr.querySelector('.att-lvl'),ptsIn=tr.querySelector('.att-pts-in'),
          pill=tr.querySelector('.att-lvl-pill'),
          ptsPill=tr.querySelector('.att-pts-pill'),
          ptsDisplay=tr.querySelector('.att-pts-display');
    const lv=sel?sel.value:'';
    // Auto-sync: if the input is empty or flagged auto, follow the level points.
    // (The level-change reset itself happens in the 'change' listener below,
    // which knows definitively that the LEVEL moved.)
    const defaultPts=PTS[lv]!=null?PTS[lv]:'';
    if(ptsIn&&(ptsIn.value===''||ptsIn.dataset.autoPts==='1')){
      ptsIn.value=defaultPts;ptsIn.dataset.autoPts='1';
    }
    // P2 mobile: the tappable pill mirrors the select (hidden on mobile),
    // so any edit — select, sheet, eval mode — keeps both in sync.
    if(pill)pill.innerHTML=(lv?levelPill(lv):'<span class="muted">—</span>')+'<span class="lv-tap">✎</span>';
    // Tibo's request (2026-12-20): sync the points pastille with the input value
    if(ptsDisplay&&ptsIn){
      ptsDisplay.textContent=ptsIn.value!==''?ptsIn.value:'—';
    }
    const adjPts=(ptsIn&&ptsIn.value!=='')?parseInt(ptsIn.value):null;
    return {level_norm:lv,criterion:critKey(tr),adjusted_points:adjPts,tr:tr};
  });
  /* Validate adjusted points BEFORE recomputing score (Tibo's rule 2026-12-20):
     show inline errors if points are outside the allowed range for each level.
     Tibo's preference (2026-12-20): only show warnings for OUT-OF-RANGE points,
     not for unrated criteria (unmapped). Unrated criteria are normal during
     the evaluation process — they shouldn't trigger an error warning.
     Tibo's request (2026-12-20): add .out-of-range class to invalid inputs. */
  const pointErrors=attValidatePoints(rows);
  const ptsWarnEl=card.querySelector('.att-pts-warn');
  if(ptsWarnEl){
    if(pointErrors.length){
      ptsWarnEl.style.display='';
      ptsWarnEl.innerHTML=pointErrors.map(e=>esc(e.message)).join('<br>');
    } else {
      ptsWarnEl.style.display='none';
    }
  }
  // Apply .out-of-range class to inputs with errors
  rows.forEach(b=>{
    const ptsIn=b.tr?b.tr.querySelector('.att-pts-in'):null;
    if(!ptsIn)return;
    const hasError=pointErrors.some(err=>err.criterion===b.criterion);
    if(hasError){
      ptsIn.classList.add('out-of-range');
    } else {
      ptsIn.classList.remove('out-of-range');
    }
  });
  const r=attRecompute(rows,modalite);
  const scoreEl=card.querySelector('.att-score');
  const lvlEl=card.querySelector('.att-level');
  const warnEl=card.querySelector('.att-unmapped');
  if(scoreEl)scoreEl.textContent=r.score;
  if(lvlEl)lvlEl.innerHTML=levelPill(r.att);
  /* point 4: the sticky essentials band mirrors the /20 note live */
  const miniNote=card.querySelector('.n20mini-note');
  if(miniNote){
    const miniInp=card.querySelector('.n20-in');
    const v=miniInp?miniInp.value.trim():'';
    miniNote.textContent=(v===''||isNaN(parseFloat(v)))?'—':v;
  }
  /* Tibo's preference (2026-12-20): hide the unmapped warning entirely.
     Unrated criteria are expected during evaluation — only out-of-range
     points should trigger a visible warning (handled by .att-pts-warn above). */
  if(warnEl){
    warnEl.style.display='none';
  }
  /* point 10: keep the printable sheet in sync with the live level edits */
  attPaintPrint(card, miniNote);
  // 1b) dual-mode IA column + banner recap: re-derive ✓ / ≠ and the
  // confirmed/diverges chips from the LIVE .att-lvl values above. Done BEFORE
  // the /20 block because that block has early returns (bands not loaded yet)
  // that must not skip the AI paint. paintAiCell/paintAiRecap take the
  // CONTAINER (root), not the card — they locate the .att-card/.ai-recap inside.
  paintAiCell(root);
  paintAiRecap(root,rootD(root));
  // 2) /20 reference card (bands table + visé + thresholds + comparison)
  const n20=card.querySelector('.note20-card');
  if(!n20)return;
  const cls=n20.querySelector('.n20-classe'),trk=n20.querySelector('.n20-track'),
        inp=n20.querySelector('.n20-in'),out=n20.querySelector('.n20-res'),
        meta=n20.querySelector('.n20-meta'),bb=n20.querySelector('.n20-bands');
  if(!cls||!trk||!inp)return;
  const key=`${modalite}|${cls.value}|${trk.value}`;
  const nb=(window.__NB&&window.__NB[key])||null;
  if(!nb){if(meta)meta.innerHTML='';if(bb)bb.innerHTML='';if(out)out.innerHTML='';return;}
  const fmt=b=>`${b.from}${b.to!=null?`–${b.to}`:'+'}`;
  const note=inp.value===''?null:Math.round(parseFloat(inp.value));
  if(meta)meta.innerHTML=`<span class="pill" style="background:#e0f2fe;color:#0369a1"><b>${esc(nb.vise||'—')}</b> ${t('rub.convVise')}</span>
    <span class="muted" style="margin-left:8px">${t('rub.convThr')} : ${esc(nb.thresholds||'')}</span>`;
  const cells=(nb.bands||[]).map(b=>{
    /* 2026-12-28: the typed /20 note highlights the band whose OFFICIAL /20
       range (b.n20) contains it — the /120 bounds do not map 1:1 to /20. */
    const r=b.n20;
    const on=note!=null&&r&&note>=r[0]&&note<=r[r.length-1];
    const lbl=b.label?esc(b.label):'—';
    const star=b.verified?'':'*';
    return `<span class="n20-chip${on?' on':''}" title="${fmt(b)} ${esc(t('rub.convPts'))}"><span class="rng">${fmt(b)}</span><b class="lvl">${lbl}${star}</b></span>`;
  }).join('');
  if(bb)bb.innerHTML=`<div class="n20-chips"><span class="muted" style="font-size:11.5px;margin:0 0 4px">${t('rub.convPts')}</span><div class="n20-chips-row">${cells}</div></div>`;
  /* official /20 note suggestion (B.O. conversion table) — driven by the /120
     SCORE, independent of the note field. Same rule as the backend
     suggest_note20(): each /120 band carries its official /20 range (band.n20,
     the fixed 8-column grid 0·1-4·5-7·8-10·11-13·14-16·17-19·20 of tibo's
     B.O. tables) and the single note interpolates the score's position within
     its band onto that range. Placed BEFORE the note-field block
     below (which returns early when the field is empty) so the suggestion
     shows even when the teacher hasn't typed a note yet. The Apply button is
     the only write path: the note field is NEVER auto-filled (Tibo's rule). */
  n20PaintSug(n20, r.score, modalite);
  if(!out)return;
  const raw=inp.value===''?null:parseFloat(inp.value);
  if(raw==null||isNaN(raw)){out.innerHTML='';return;}
  const band=note20BandLevel(nb,raw);
  if(!band){out.innerHTML='';return;}
  const norm=s=>((s||'').replace(/[+\-]/g,''));
  const appLv=norm(r.att),bLv=norm(band.level);
  let badge='';
  if(bLv==='?'||appLv==='—')badge='';
  else if(bLv===appLv)badge=`<span class="pill" style="background:var(--acc-soft);color:var(--acc)">${t('rep.match')}</span>`;
  else badge=`<span class="pill" style="background:var(--warn-bg,#fff3cd);color:var(--warn-fg,#856404)">${t('rep.mismatch')}</span>`;
  const star=band.b&&band.b.verified===false?'*':'';
  out.innerHTML=`${t('rep.noteLevel')} ${levelPill(band.level+star)} ${badge}
    <span class="muted"> ${t('rep.vsNote')} ${levelPill(r.att)}</span>`;
}
/* feat-note-suggest (2026-12-21): which of the two "Note sur 20" selectors
   is preselected — the persisted per-submission choice (d.note20) wins when
   set; otherwise the subject's official grid (d.note20_inherited from the
   report payload); otherwise '' (default first option). */
function note20Sel(d, key, val){
  const own=d.note20&&d.note20[key];
  const inh=d.note20_inherited&&d.note20_inherited[key];
  const eff=(own||inh||'');
  return eff===val?'selected':'';
}
/* Official /20 note suggestion panel (.n20-sug). Recomputed from the live
   official bands already loaded in window.__NB (loadNoteBands). */
function n20PaintSug(n20, score, modalite){
  const sugEl=n20.querySelector('.n20-sug');
  const cls=n20.querySelector('.n20-classe'),trk=n20.querySelector('.n20-track');
  if(!sugEl||!cls||!trk)return;
  score=Math.round(+score||0);
  if(score<=0){sugEl.innerHTML='';return;}
  const nb=(window.__NB&&window.__NB[`${modalite}|${cls.value}|${trk.value}`])||null;
  if(!nb){sugEl.innerHTML='';return;}
  let band=null;
  for(const b of (nb.bands||[])){
    const lo=b.from!=null?b.from:0, hi=b.to;
    if(score>=lo&&(hi==null||score<=hi)){band=b;break;}
  }
  if(!band){sugEl.innerHTML='';return;}
  const lvl=band.label?esc(band.label):'—';
  const star=band.verified===false?'*':'';
  /* Official /20 range of the band (tibo's B.O. tables, 2026-12-28) — the
     reference plage, e.g. comp première LVA 15-20 -> 17-19/20. */
  const r=(band.n20&&band.n20.length)?band.n20:null;
  const rangeTxt=r?((r[0]===r[r.length-1])?`${r[0]}/20`:`${r[0]}–${r[r.length-1]}/20`):'';
  /* Single indicative note = SAME rule as the backend suggest_note20():
     the score's position inside its /120 band mapped onto the band's official
     /20 range (interpolated, clamped, rounded). Open-ended band -> its /20
     range's top. The Apply button is the only write path: the note field is
     NEVER auto-filled (Tibo's rule). */
  let note;
  if(r){
    if(band.to==null||band.to===band.from){note=r[r.length-1];}
    else{
      const frac=Math.min(1,Math.max(0,(score-(band.from||0))/(band.to-(band.from||0))));
      note=Math.round(r[0]+frac*(r[r.length-1]-r[0]));
    }
  }else{note=Math.min(score,20);} /* no /20 range on this band: legacy cap */
  sugEl.innerHTML=`<div class="n20-sug-row">
    <span class="n20-sug-lbl">${esc(t('rep.noteSugTitle'))}</span>
    <span class="n20-sug-note">${note}/20</span>
    <span class="n20-sug-range">${esc(t('rep.noteSugRange'))} ${rangeTxt} · ${lvl}${star} ${esc(t('rep.noteSugLevel'))}</span>
    <button type="button" class="btn n20-sug-apply">${esc(t('rep.noteSugApply'))} ${note}/20</button>
  </div>`;
  const btn=sugEl.querySelector('.n20-sug-apply');
  if(btn)btn.addEventListener('click',()=>{
    const inp=n20.querySelector('.n20-in');
    if(inp){inp.value=note;attPaintReport(n20.closest('.att-card')||n20);}
  });
}

/* ---------------- horizontal-scroll affordance (tables + nav) ---------------- */
var _scrollAffordEls=null;
function _initAffordEls(){
  /* 2026-10-14 P0.3: .lvl-carousel (NIVEAU CIBLE carousels, evaluator +
     "Nouveau sujet") joined the affordance set — 8 level buttons often
     overflow 390px with no hint that they scroll horizontally. */
  _scrollAffordEls=[].slice.call(document.querySelectorAll('.tbl-wrap, #nav, .lvl-carousel'));
  _scrollAffordEls.forEach(function(el){
    el.addEventListener('scroll',function(){requestAnimationFrame(refreshTblWraps);},{passive:true});
  });
}
function _hasMore(el){
  return el.scrollWidth>el.clientWidth+1 && el.scrollLeft+el.clientWidth<el.scrollWidth-1;
}
function refreshTblWraps(){
  if(!_scrollAffordEls)_initAffordEls();
  _scrollAffordEls.forEach(function(el){
    if(_hasMore(el)){
      el.style.boxShadow='inset -20px 0 16px -12px rgba(15,23,42,.45)';
      el.classList.add('can-scroll');
    }else{
      el.style.boxShadow='';
      el.classList.remove('can-scroll');
    }
  });
}
function initTblWraps(){
  _initAffordEls();
  refreshTblWraps();
  window.addEventListener('resize',refreshTblWraps);
  new MutationObserver(refreshTblWraps).observe(document.body,{childList:true,subtree:true,characterData:true});
  /* P1.1 wizard scroll-spy: highlight the active step chip while the form scrolls */
  let _wizRaf=null;
  window.addEventListener('scroll',()=>{
    if(_wizRaf)return;
    _wizRaf=requestAnimationFrame(()=>{_wizRaf=null;wizSync();});
  },{passive:true});
  window.addEventListener('resize',wizSync);
}

/* ---------------- ⚙ Data menu ---------------- */
const menuData=$('#menu-data');
$('#menu-data-btn').addEventListener('click',e=>{
  e.stopPropagation();
  menuData.classList.toggle('hide');
  closeOtherHdrMenus('#menu-data');
});
document.addEventListener('click',e=>{
  if(!e.target.closest('.menu')){menuData.classList.add('hide');menuLang.classList.add('hide');}
});
menuData.addEventListener('click',async e=>{
  const act=e.target.dataset.act;if(!act)return;
  menuData.classList.add('hide');
  if(act==='ai'){openAiSettings();return;}
  if(act==='export'){window.open('/api/students/csv','_blank');return;}
  if(act==='import'){$('#menu-import-file').click();return;}
  if(act==='purge'){openStudentPurge();return;}
  if(act==='db'){openDbPanel();return;}
  if(act==='users'){openUsersPanel();return;}
  if(act==='data'){openDataPanel();return;}
  if(act==='reset'||act==='wipe'){
    const wipe=act==='wipe';
    const msg=wipe?t('menu.confirmWipe'):t('menu.confirmReset');
    if(!confirm(msg))return;
    const word=prompt('Type RESET to confirm:','');
    if((word||'').trim()!=='RESET')return;
    try{
      const r=await api('/api/admin/reset-database',{method:'POST',
        headers:{'Content-Type':'application/json'},
        body:JSON.stringify({confirm:'RESET',wipe_files:wipe})});
      toast('✓ '+t('db.reset')+' — '+r.rubrics_reseded+' '+t('db.reseeded')+(wipe?' · '+r.files_removed+' '+t('db.files'):''));
      loadStudents();loadHistory();loadRubricList();loadAssignments();
    }catch(err){toast('Reset failed: '+err.message,5000);}
  }
});
$('#menu-import-file').onchange=async()=>{
  const f=$('#menu-import-file').files[0];$('#menu-import-file').value='';if(!f)return;
  const fd=new FormData();fd.append('file',f);
  try{
    const r=await api('/api/students/csv',{method:'POST',body:fd});
    loadStudents();
    toast(`Import: ${r.created} / ${r.updated}`+(r.skipped.length?`, ${r.skipped.length} skipped`:''),5000);
  }catch(err){toast('Import failed: '+err.message,5000);}
};

/* ---------------- My data (export / import personal backup, 2026-12-12) -------
   A personal backup tool available to EVERY account (not just admin): download
   a portable zip of this account's data, or restore a previously-downloaded one.
   The server does all the scoping + id remap; the UI just shuttles the file. */
function openDataPanel(){$('#data-overlay').classList.remove('hide');}
function closeDataPanel(){$('#data-overlay').classList.add('hide');}
$('#data-cancel').onclick=closeDataPanel;
$('#data-overlay').addEventListener('click',e=>{if(e.target===$('#data-overlay'))closeDataPanel();});
/* export = same-origin GET → the browser downloads the zip directly. */
$('#data-export-btn').onclick=()=>{window.open('/api/data/export','_blank');};
/* import = pick the zip first (enables the button), then POST it. */
$('#data-import-pick').onclick=()=>$('#data-import-file').click();
$('#data-import-file').onchange=()=>{
  const f=$('#data-import-file').files[0];
  $('#data-import-go').disabled=!f;
  $('#data-import-fname').textContent=f?f.name:'';
};
$('#data-import-go').onclick=async()=>{
  const f=$('#data-import-file').files[0];if(!f)return;
  const fd=new FormData();fd.append('file',f);
  const go=$('#data-import-go');const lbl=go.textContent;
  go.disabled=true;go.textContent=t('an.working');
  try{
    const r=await api('/api/data/import',{method:'POST',body:fd});
    const c=r.counts||{};
    $('#data-import-fname').textContent='';$('#data-import-file').value='';
    loadStudents();loadAssignments();loadHistory();
    toast('✓ '+t('data.ok')+`: ${c.students||0} ${t('nav.students').toLowerCase()}, `+
      `${c.assignments||0} ${t('nav.assignments').toLowerCase()}, ${c.submissions||0} `+
      `${t('nav.history').toLowerCase()} · ${r.media_copied||0} ${t('db.files').toLowerCase()}`,6000);
    closeDataPanel();
  }catch(err){
    const msg=err.status===409?t('data.already'):
      (err.status&&err.status<500)?err.message:(t('data.err')+': '+(err.message||''));
    toast(msg,6000);
  }finally{go.disabled=false;go.textContent=lbl;}
};

/* ---------------- health ---------------- */
/* V3-D4 (2026-11-24): the Whisper pill is only MEANINGFUL for oral work.
   For a written task it read like the app was transcribing something —
   .muted dims it (the health() poll keeps the model name + dot intact, it
   only toggles this class). Called from the Mode toggle + at boot. */
function syncWhisperPill(){
  const b=$('#badge-stt');if(!b)return;
  b.classList.toggle('muted',typeof KIND!=='undefined'&&KIND!=='oral');
}
/* M4 (V4, 2026-11-24): the header height is VIEW-DEPENDENT (mobile home 59px,
   mobile nav views 86px after the flex-wrap reflow; desktop detail 103px when
   the report's meta row shows). A hardcoded sticky `top` under the header is
   therefore wrong in at least one view. `syncHdrH` publishes the measured
   header height as `--hdr-h` on :root so mobile sticky offsets (the .att-ess
   essentials band) can follow it live — updated on boot, after every nav
   (home trims the header), on resize/orientation, and via a ResizeObserver on
   the header itself (covers font-load shifts + detail-meta row appear). */
function syncHdrH(){
  const h=document.querySelector('header');if(!h)return;
  document.documentElement.style.setProperty('--hdr-h',Math.round(h.getBoundingClientRect().height)+'px');
}

async function health(){
  try{const h=await api('/api/health');
    const llm=h.llm,b1=$('#badge-llm'),b2=$('#badge-stt');
    if(llm.ok){b1.innerHTML='<span class="dot"></span>LLM '+(llm.model||'');}
    else{b1.className='badge err';b1.innerHTML='<span class="dot"></span>LLM down';}
    b2.innerHTML='<span class="dot"></span>Whisper '+h.whisper.model;
  }catch(e){['#badge-llm','#badge-stt'].forEach(s=>{$(s).className='badge err';$(s).textContent='offline';});}
}

/* ---------------- rubrics / students loaders ---------------- */
async function loadRubrics(){
  RUBRICS=await api('/api/rubrics');
  const sel=$('#rubric');
  const cur=sel.value;
  /* a rubric fits the current channel if its mode equals it OR its modes list
     contains it (the official comprehension grid is mode=written but applies
     to both written and oral). */
  const fits=r=>r.mode===KIND||(r.modes||[]).includes(KIND);
  sel.innerHTML=RUBRICS.filter(fits).map(r=>
    `<option value="${esc(r.id)}">${esc(gGrid(r.name))}</option>`).join('')
    ||'<option value="">'+t('rub.noneMode')+'</option>';
  if([...sel.options].some(o=>o.value===cur&&cur))sel.value=cur;
  syncRubricSuggestion();
}
let STUDENTS=[];
async function loadStudents(){
  STUDENTS=await api('/api/students');
  const sel=$('#student');const cur=sel.value;
  sel.innerHTML=`<option value="">${t('an.none')}</option>`+STUDENTS.map(s=>
    `<option value="${s.id}">${esc(s.name)}${s.classroom?' · '+esc(s.classroom):''}</option>`).join('');
  if(STUDENTS.some(s=>String(s.id)===cur))sel.value=cur;
  renderStudentsTable();
}
function renderStudentsTable(){
  /* list filter: name + classroom substring (case-insensitive, AND), on the
     cached full list. 2026-11-30 (tibo): classroom filter added. */
  const fn=($('#st-filter-name')&&$('#st-filter-name').value||'').trim().toLowerCase();
  const fc=($('#st-filter-classroom')&&$('#st-filter-classroom').value||'').trim().toLowerCase();
  const rows=STUDENTS.filter(s=>
    (!fn||(s.name||'').toLowerCase().includes(fn))&&
    (!fc||(s.classroom||'').toLowerCase().includes(fc)));
  $('#students tbody').innerHTML=rows.map(s=>
    `<tr><td>${esc(s.name)}
       <button class="btn ghost" data-editname="${s.id}" data-name="${esc(s.name)}" style="padding:2px 8px;margin-left:6px">✎</button></td>
     <td><span data-editclass="${s.id}" data-class="${esc(s.classroom||'')}"
        style="cursor:pointer;text-decoration:underline dotted" title="Click to edit">${esc(s.classroom||'—')}</span></td>
     <td>${s.submissions}</td>
     <td class="muted">${esc((s.created_at||'').slice(0,10))}</td>
     <td><button class="btn ghost" data-viewsub="${s.id}" style="padding:4px 10px" title="${t('st.history')}">📋</button>
         <button class="btn ghost" data-ststats="${s.id}" style="padding:4px 10px" title="${t('st.statsTitle')}">📈</button>
         <button class="btn danger" data-dels="${s.id}" data-sub="${s.submissions}" data-name="${esc(s.name)}" style="padding:4px 10px">✕</button></td></tr>`).join('')
    ||`<tr><td colspan="5" class="muted">${STUDENTS.length?t('st.emptyFiltered'):''}</td></tr>`;
  /* mobile: stacked cards (1 student = 1 card), same data-* contract as the
     rows so the delegated click handler works on both — mirrors #hist-cards */
  $('#st-cards').innerHTML=rows.map(s=>`
    <div class="hcard">
      <div class="hcard-top">
        <b>${esc(s.name)}</b>
        <button class="btn ghost" data-editname="${s.id}" data-name="${esc(s.name)}" style="padding:4px 10px" title="${esc(t('st.name'))}">✎</button>
      </div>
      <div class="hcard-meta">
        <span data-editclass="${s.id}" data-class="${esc(s.classroom||'')}"
          style="cursor:pointer;text-decoration:underline dotted" title="Click to edit">${esc(s.classroom||'—')}</span>
        · ${s.submissions} ${esc(t('st.subs').toLowerCase())}
        <span class="muted"> · ${esc((s.created_at||'').slice(0,10))}</span>
      </div>
      <div class="hcard-acts">
        <button class="btn ghost sm" data-viewsub="${s.id}" title="${esc(t('st.history'))}" aria-label="${esc(t('st.history'))}">📋</button>
        <button class="btn ghost sm" data-ststats="${s.id}" title="${esc(t('st.statsTitle'))}" aria-label="${esc(t('st.statsTitle'))}">📈</button>
        <button class="btn danger sm" data-dels="${s.id}" data-sub="${s.submissions}" data-name="${esc(s.name)}" title="${esc(t('conf.delete'))}" aria-label="${esc(t('conf.delete'))}">✕</button>
      </div>
    </div>`).join('')
    ||`<div class="muted">${STUDENTS.length?t('st.emptyFiltered'):''}</div>`;
  _ftlPaint('st');   /* repaint the 🔍 active-filter count after any re-render */
}
/* students name+classroom filter wiring (debounced re-render of the cached
   list; the two fields AND together, 2026-11-30 tibo) */
let _stFDebounce=null;
const _stRerender=()=>{clearTimeout(_stFDebounce);_stFDebounce=setTimeout(renderStudentsTable,350);};
$('#st-filter-name').addEventListener('input',_stRerender);
$('#st-filter-classroom').addEventListener('input',_stRerender);
$('#st-filter-clear').onclick=()=>{$('#st-filter-name').value='';$('#st-filter-classroom').value='';renderStudentsTable();};
/* delegated on the whole view (not just the table) so the mobile stacked
   cards in #st-cards share the same data-* handlers — same move as the
   assignments view did for #asg-cards */
$('#view-students').addEventListener('click',async e=>{
  const viewId=e.target.dataset.viewsub;
  if(viewId){
    _histPendingStudent=viewId;
    $('#hist-classroom').value='';
    _closeHistDetail();                 /* land on the list, not a stale detail */
    $('#nav button[data-view="history"]').click();   // switches view + loads filtered history
    return;
  }
  const stStatId=e.target.dataset.ststats;
  if(stStatId){navGo('ststats',stStatId);return;}
  const delId=e.target.dataset.dels;
  if(delId){
    const b=e.target;
    const ok=await confirmDialog({
      title:`Delete “${b.dataset.name}”?`,
      msg:`This permanently removes the student record. ${b.dataset.sub} linked submission(s).`,
      okLabel:b.dataset.sub>0?t('conf.delete'):t('conf.delete')});
    if(!ok)return;
    await api(`/api/students/${delId}?cascade=${confirmCascade()? 'true':'false'}`,{method:'DELETE'});
    loadStudents();loadHistory();toast('✓');return;
  }
  const cId=e.target.dataset.editclass;
  if(cId){
    const cell=e.target;
    if(cell.tagName==='INPUT')return;
    const inp=document.createElement('input');
    inp.value=cell.dataset.class||'';inp.style.width='140px';
    cell.textContent='';cell.appendChild(inp);inp.focus();inp.select();
    const save=async()=>{
      const v=inp.value.trim();
      if(v!==(cell.dataset.class||'')){
        await api('/api/students/'+cId,{method:'PUT',headers:{'Content-Type':'application/json'},
          body:JSON.stringify({classroom:v})});
      }
      loadStudents();
    };
    inp.onblur=save;
    inp.onkeydown=ev=>{if(ev.key==='Enter')inp.blur();if(ev.key==='Escape'){inp.onblur=null;loadStudents();}};
    return;
  }
  const nId=e.target.dataset.editname;
  if(nId){
    const cur=prompt('Edit student name:',e.target.dataset.name||'');
    if(cur===null)return;
    const v=cur.trim();if(!v)return;
    await api('/api/students/'+nId,{method:'PUT',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({name:v})});
    loadStudents();
  }
});
/* 2026-11-30 (tibo): "Add" is now a modal (like the assignment editor) — the
   inline #s-add-form was replaced by #student-add-overlay. */
function openStudentAdd(){$('#student-add-overlay').classList.remove('hide');$('#s-name').value='';$('#s-classroom').value='';$('#s-name').focus();}
function closeStudentAdd(){$('#student-add-overlay').classList.add('hide');}
$('#s-add-tgl').onclick=openStudentAdd;
$('#sadd-cancel').onclick=closeStudentAdd;
$('#student-add-overlay').addEventListener('click',e=>{if(e.target===e.currentTarget)closeStudentAdd();});
document.addEventListener('keydown',e=>{
  if(e.key==='Escape'&&!$('#student-add-overlay').classList.contains('hide'))closeStudentAdd();});
$('#s-add').onclick=async()=>{
  const n=$('#s-name').value.trim();if(!n)return;
  const cl=$('#s-classroom').value.trim();
  await api('/api/students',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({name:n,classroom:cl})});
  closeStudentAdd();loadStudents();
};

/* 2026-11-30 (tibo): purge moved out of the Students toolbar into the Data
   menu — it now opens this modal (the flow is unchanged). */
function openStudentPurge(){$('#student-purge-overlay').classList.remove('hide');$('#s-purge').value='';$('#s-purge-preview-result').classList.add('hide');$('#s-purge').focus();}
function closeStudentPurge(){$('#student-purge-overlay').classList.add('hide');}
$('#spurge-cancel').onclick=closeStudentPurge;
$('#student-purge-overlay').addEventListener('click',e=>{if(e.target===e.currentTarget)closeStudentPurge();});
document.addEventListener('keydown',e=>{
  if(e.key==='Escape'&&!$('#student-purge-overlay').classList.contains('hide'))closeStudentPurge();});

/* ---------------- Accounts (admin account management, 2026-12-12) ---------
   Three overlays off the Data menu (admin-only; the menu item itself is
   hidden for the 'user' role): #users-overlay (list + per-account actions),
   #user-new-overlay (create), #user-del-overlay (delete: wipe vs orphan).
   The admin surface mirrors the backend guards: a 'user' role gets 403 on
   every /api/users* route, the last admin cannot be demoted/deleted, and no
   account may delete itself. */
function _usersFmtSince(iso){
  const d=(iso||'').slice(0,10);return d?t('users.since')+' '+d:'';
}
/* Hide the "Accounts" menu item unless the logged-in role is admin. Runs on
   every authBoot (login / register / logout / reload) so a demoted admin
   loses the entry immediately without a page refresh. */
function syncUsersMenu(){
  const it=$('#menu-users-item');if(!it)return;
  const admin=AUTH_STATE.user&&(AUTH_STATE.user.role||'user')==='admin';
  it.style.display=admin?'':'none';
}
function openUsersPanel(){
  $('#users-overlay').classList.remove('hide');
  $('#users-list').innerHTML='<div class="muted" style="font-size:13px">…</div>';
  usersLoad();
}
function closeUsersPanel(){$('#users-overlay').classList.add('hide');}
async function usersLoad(){
  const box=$('#users-list');
  try{
    const r=await api('/api/users');
    const meId=r.me, users=r.users||[];
    box.innerHTML='<div class="muted" style="font-size:12px;margin-bottom:6px">'+
      esc(t('users.count').replace('{n}',users.length))+'</div>'+
      users.map(u=>{
        const isMe=u.id===meId, isAdmin=(u.role||'user')==='admin';
        const rolePill=isAdmin
          ?'<span class="pill" style="margin-left:6px">'+t('users.roleAdmin')+'</span>'
          :'<span class="pill muted" style="margin-left:6px">'+t('users.roleUser')+'</span>';
        const you=isMe?' <span class="muted" style="font-size:12px">'+t('users.you')+'</span>':'';
        const lastAdmin=isAdmin&&users.filter(x=>(x.role||'user')==='admin').length===1
          ?' <span class="muted" style="font-size:12px">'+t('users.lastAdmin')+'</span>':'';
        /* a non-self admin can act on this row; a 'user' self has no actions
           (the route 403s) and a self-admin cannot demote/delete itself. */
        const canAct=!isMe;
        const actions=canAct
          ?'<button class="btn ghost sm" data-usr-role="'+u.id+'" data-cur="'+(u.role||'user')+'" style="padding:2px 8px" title="">✎</button>'
          +'<button class="btn ghost sm" data-usr-pw="'+u.id+'" data-nm="'+esc(u.username)+'" style="padding:2px 8px" title="">🔑</button>'
          +'<button class="btn danger sm" data-usr-del="'+u.id+'" data-nm="'+esc(u.username)+'" style="padding:2px 8px">✕</button>'
          :'';
        return '<div style="display:flex;align-items:center;gap:6px;padding:6px 0;border-bottom:1px solid var(--line);flex-wrap:wrap">'
          +'<span style="font-weight:600">'+esc(u.username)+'</span>'+rolePill+you+lastAdmin
          +'<span class="muted" style="font-size:12px">'+_usersFmtSince(u.created_at)+'</span>'
          +'<span style="margin-left:auto;display:flex;gap:4px">'+actions+'</span></div>';
      }).join('');
  }catch(err){
    box.innerHTML='<div style="color:#dc2626;font-size:13px">'+esc(t('users.errGeneric'))+' — '+esc(err.message)+'</div>';
  }
}
function openUserNew(){$('#user-new-overlay').classList.remove('hide');$('#user-new-login').focus();}
function closeUserNew(){$('#user-new-overlay').classList.add('hide');$('#user-new-login').value='';$('#user-new-password').value='';$('#user-new-role').value='user';}
function openUserDel(id,nm){$('#user-del-overlay').classList.remove('hide');
  $('#user-del-overlay').dataset.id=id;$('#user-del-overlay').dataset.nm=nm;
  $('#user-del-who').textContent=nm;
  const rw=document.querySelector('input[name="user-del-mode"][value="wipe"]');if(rw)rw.checked=true;
}
function closeUserDel(){$('#user-del-overlay').classList.add('hide');}

$('#users-cancel').onclick=closeUsersPanel;
$('#users-new-btn').onclick=openUserNew;
$('#users-overlay').addEventListener('click',e=>{if(e.target===$('#users-overlay'))closeUsersPanel();});
$('#user-new-cancel').onclick=closeUserNew;
$('#user-del-cancel').onclick=closeUserDel;
$('#user-new-overlay').addEventListener('click',e=>{if(e.target===$('#user-new-overlay'))closeUserNew();});
$('#user-del-overlay').addEventListener('click',e=>{if(e.target===$('#user-del-overlay'))closeUserDel();});
document.addEventListener('keydown',e=>{
  if(e.key!=='Escape')return;
  if(!$('#users-overlay').classList.contains('hide'))closeUsersPanel();
  if(!$('#user-new-overlay').classList.contains('hide'))closeUserNew();
  if(!$('#user-del-overlay').classList.contains('hide'))closeUserDel();});

async function _usersCreate(){
  const nm=$('#user-new-login').value.trim(), pw=$('#user-new-password').value,
        role=$('#user-new-role').value;
  if(nm.length<3||pw.length<8){toast(t('users.errWeak'),4000);return;}
  try{
    const r=await api('/api/users',{method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({username:nm,password:pw,role})});
    toast(t('users.okCreated').replace('{n}',esc(nm)));
    closeUserNew();usersLoad();
  }catch(err){
    if(err.status===409)toast(t('users.errTaken'),4000);
    else if(err.status===422)toast(t('users.errWeak'),4000);
    else toast(t('users.errGeneric')+': '+err.message,5000);
  }
}
$('#user-new-go').onclick=_usersCreate;
$('#user-new-password').addEventListener('keydown',e=>{if(e.key==='Enter')_usersCreate();});

async function _usersSetRole(id,cur){
  const next=cur==='admin'?'user':'admin';
  try{
    const r=await api('/api/users/'+id+'/role',{method:'POST',
      headers:{'Content-Type':'application/json'},body:JSON.stringify({role:next})});
    const nm=r.username||('account #'+id);
    toast(t('users.okRole').replace('{n}',esc(nm)).replace('{r}',next==='admin'?t('users.roleAdmin'):t('users.roleUser')));
    usersLoad();
  }catch(err){
    if(err.status===409)toast(t('users.errLast'),4000);
    else toast(t('users.errGeneric')+': '+err.message,5000);
  }
}
async function _usersResetPw(id,nm){
  const pw=prompt(t('users.password')+': '+nm,'');
  if(pw==null)return;
  if(pw.length<8){toast(t('users.errWeak'),4000);return;}
  try{
    await api('/api/users/'+id+'/password',{method:'POST',
      headers:{'Content-Type':'application/json'},body:JSON.stringify({password:pw})});
    toast(t('users.okPw').replace('{n}',esc(nm)));
  }catch(err){toast(t('users.errGeneric')+': '+err.message,5000);}
}
async function _usersDelete(id,nm){
  const rd=document.querySelector('input[name="user-del-mode"]:checked');
  const mode=(rd&&rd.value)||'wipe';
  try{
    await api('/api/users/'+id+'?data='+mode,{method:'DELETE'});
    toast(t('users.okDel').replace('{n}',esc(nm)));
    closeUserDel();usersLoad();
  }catch(err){
    if(err.status===409)toast(t('users.errSelf'),4000);
    else toast(t('users.errGeneric')+': '+err.message,5000);
  }
}
$('#user-del-go').onclick=()=>_usersDelete(+$('#user-del-overlay').dataset.id,$('#user-del-overlay').dataset.nm);
/* delegated click on the per-account action buttons in the list */
$('#users-list').addEventListener('click',e=>{
  const el=e.target.closest('[data-usr-role],[data-usr-pw],[data-usr-del]');
  if(!el)return;
  if(el.dataset.usrRole!==undefined)_usersSetRole(+el.dataset.usrRole,el.dataset.cur);
  else if(el.dataset.usrPw!==undefined)_usersResetPw(+el.dataset.usrPw,el.dataset.nm);
  else if(el.dataset.usrDel!==undefined)openUserDel(el.dataset.usrDel,el.dataset.nm);
});

/* ---------------- Database integrity panel (plan-migrations lot 2) ----
   Opened from the Data menu. Read-only view of schema version, migration
   registry, snapshots; a "Verify" button runs the full 6-check report;
   a per-snapshot "Restore" button (type-RESTORE-confirmed). */
function closeDbPanel(){$('#db-overlay').classList.add('hide');}
function dbBackendLabel(b){
  /* 'sqlite' -> 'SQLite' ; 'postgresql 16.3' -> 'PostgreSQL 16' */
  if(!b)return '—';
  const m=b.match(/^(\w+)\s*(\d+)?/);
  if(!m)return b;
  const raw=m[1].toLowerCase();
  const name= raw==='sqlite' ? 'SQLite'
           : raw==='postgresql' ? 'PostgreSQL'
           : m[1].replace(/^./,(c)=>c.toUpperCase());
  return m[2]?name+' '+m[2]:name;
}
function dbSnapKindLabel(k){return k==='pre-restore'?t('db.kindPre'):t('db.kindSnapshot');}
function dbFmtTs(iso){
  try{const d=new Date(iso);return d.toLocaleString();}catch(_){return iso||'';}
}
async function dbLoadStatus(){
  const box=$('#db-overlay');
  try{
    const s=await api('/api/admin/db/status');
    $('#db-backend').textContent=dbBackendLabel(s.backend);
    $('#db-schema-ver').textContent=s.schema_version;
    const ap=(s.migrations&&s.migrations.applied)||[];
    $('#db-mig-applied').textContent=ap.length;
    $('#db-mig-expected').textContent=s.schema_version;
    $('#db-mig-state').textContent=s.migrations&&s.migrations.complete?'· '+t('db.complete'):('· '+t('db.pending'));
    const snaps=s.snapshots.list||[];
    $('#db-snap-count').textContent=snaps.length;
    $('#db-snap-skipped').classList.toggle('hide',!s.snapshot_skipped);
    const list=$('#db-snap-list');list.innerHTML='';
    if(!snaps.length){list.innerHTML='<div class="muted" style="font-size:13px">'+t('db.noSnapshots')+'</div>';}
    else for(const sn of snaps){
      const row=document.createElement('div');
      row.style.cssText='display:flex;align-items:center;gap:10px;font-size:13px;padding:6px 0;border-bottom:1px solid var(--line)';
      row.innerHTML='<div style="flex:1;min-width:0"><div style="font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">'+esc(sn.name)+'</div>'
        +'<div class="muted">'+dbSnapKindLabel(sn.kind)+(sn.version!=null?' · '+t('db.version')+' v'+sn.version:'')
        +' · '+t('db.size')+' '+sn.size_mb+' Mo · '+t('db.when')+' '+dbFmtTs(sn.ts)+'</div></div>'
        +(sn.kind==='snapshot'?'<button class="btn sm" data-snap="'+esc(sn.name)+'" data-i18n="db.restore">Restore</button>':'');
      list.appendChild(row);
    }
    list.querySelectorAll('[data-snap]').forEach(b=>b.addEventListener('click',()=>dbRestore(b.dataset.snap)));
  }catch(err){
    $('#db-snap-list').innerHTML='<div style="font-size:13px;color:#b91c1c">status: '+esc(err.message)+'</div>';
  }
}
async function dbRunVerify(){
  const res=$('#db-verify-result'),st=$('#db-verify-state');
  res.classList.add('hide');st.textContent='…';
  try{
    const r=await api('/api/admin/db/verify');
    st.textContent=r.ok?t('db.verifyOk'):('✕');
    let html='';
    (r.blocking||[]).forEach(m=>{html+='<div style="font-size:13px;color:#b91c1c">✕ '+esc(m)+'</div>';});
    (r.warnings||[]).forEach(m=>{html+='<div style="font-size:13px;color:#b45309">⚠ '+esc(m)+'</div>';});
    if(r.ok&&!(r.blocking||[]).length&&!(r.warnings||[]).length)
      html='<div style="font-size:13px;color:#15803d">✓ '+t('db.verifyOk')+'</div>';
    res.innerHTML=html;res.classList.remove('hide');
  }catch(err){st.textContent='err';res.innerHTML='<div style="font-size:13px;color:#b91c1c">'+esc(err.message)+'</div>';res.classList.remove('hide');}
}
async function dbRestore(name){
  if(!confirm(t('db.restoreConfirm')))return;
  try{
    const r=await api('/api/admin/db/restore',{method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({name:name,confirm:'RESTORE'})});
    let msg=t('db.restoreDone');
    if(r.migrations_reapplied&&r.migrations_reapplied.length)
      msg+=' · '+r.migrations_reapplied.length+' '+t('db.migrations').toLowerCase();
    toast('✓ '+msg,5000);
    await dbLoadStatus();
  }catch(err){
    // 409 = the D4.2 no-downgrade refusal (a snapshot newer than this image)
    if(err.status===409)toast(t('db.restoreFuture'),6000);
    else toast('✕ '+esc(err.message),6000);
  }
}
function openDbPanel(){
  $('#db-overlay').classList.remove('hide');
  $('#db-verify-result').classList.add('hide');
  $('#db-verify-state').textContent='';
  dbLoadStatus();
}
$('#db-cancel').onclick=closeDbPanel;
$('#db-verify-btn').onclick=dbRunVerify;
$('#db-overlay').addEventListener('click',e=>{if(e.target===$('#db-overlay'))closeDbPanel();});
document.addEventListener('keydown',e=>{
  if(e.key==='Escape'&&!$('#db-overlay').classList.contains('hide'))closeDbPanel();});


/* ---- per-student level evolution ("Stats" time chart, 2026-10-12) ----
   Opened from the 📈 button on a Students row. Fetches
   /api/students/{id}/stats and draws (1) a global time chart and
   (2) one chart per evaluation type: comprehension vs expression,
   written vs oral. All levels are CEFR A1..C2, so each chart shows the
   sequence of levels over time, with a level-pill per data point. */
const STSTATS_ORDER={comprehension:0,expression:1,untyped:2};
const STSTATS_KIND_ORDER={oral:0,written:1,unknown:2};
function ststatSkillLabel(sk){return t('skill.'+sk);}
/* P0.4: single source for the written/oral labels everywhere (history table,
   mobile hcard meta, student stats) — was raw "written"/"oral" in FR mode. */
function kindLabel(kind){
  return kind==='oral'?t('mode.oral'):kind==='written'?t('mode.written'):t('st.kindUnknown');}
function ststatKindLabel(kind){return kindLabel(kind);}
function ststatMeanLabel(points){
  const pts=points.map(p=>p.points).sort((a,b)=>a-b);
  if(!pts.length)return null;
  const n=pts.length,mid=Math.floor(n/2);
  const med=n%2?pts[mid]:(pts[mid-1]+pts[mid])/2;
  const mean=pts.reduce((s,v)=>s+v,0)/n;
  return Math.round(med*100)/100+' · '+Math.round(mean*100)/100;}
function ststatChart(points,opts={}){
  /* One time-series chart: x = evaluation index (chronological) with the
     evaluation DATE labelled under each point, y = level row
     (A1..C2 bottom-up). A vertical dashed line per evaluation; the
     polyline connects the centres of consecutive points (level changes
     visible as jumps). Dates rotate 45° when there are many points. */
  const pts=points||[];
  if(!pts.length)return `<div class="muted" style="padding:14px;text-align:center">${esc(t('stat.noData2'))}</div>`;
  const LVL_DOWN=['A1','A2','B1','B2','C1','C2'];   // bottom -> top
  const COL={A1:'#16a34a',A2:'#0d9488',B1:'#0ea5e9',B2:'#2563eb',C1:'#7c3aed',C2:'#4c1d95'};
  const ROWH=30,LBL=26,PAD=6,   /* LBL = left gutter holding the A1..C2 labels */
       COLW=Math.max(72,Math.min(120,Math.floor(720/Math.max(pts.length,1))));  /* natural width/point */
  const ROTATE=pts.length>5, BOTTOM=ROTATE?42:20;  /* bottom gutter for DD/MM dates */
  const PLOT=6*ROWH;                                /* plot area: y in [PAD, PAD+PLOT] */
  const W=LBL+PAD+pts.length*COLW, H=PAD+PLOT+BOTTOM;
  const x=i=>LBL+i*COLW+COLW/2;
  const y=lv=>PAD+PLOT-ROWH*(LVL_DOWN.indexOf(lv)+0.5);
  let grid='';
  LVL_DOWN.forEach((lv,ri)=>{
    const yy=PAD+PLOT-ROWH*ri;
    grid+=`<line x1="${LBL}" y1="${yy}" x2="${W-PAD}" y2="${yy}" stroke="var(--line)" stroke-width="1"/>`;
    grid+=`<text x="${LBL-6}" y="${yy+ROWH/2+3}" text-anchor="end" font-size="10" font-weight="700" fill="${COL[lv]}">${lv}</text>`;});
  pts.forEach((p,i)=>{
    grid+=`<line x1="${x(i)}" y1="${PAD}" x2="${x(i)}" y2="${PAD+PLOT}" stroke="var(--line)" stroke-width="1" stroke-dasharray="2 3" opacity=".55"/>`;});
  const polyl=pts.map((p,i)=>`${x(i)},${y(p.level)}`).join(' ');
  const dots=pts.map((p,i)=>
    `<circle cx="${x(i)}" cy="${y(p.level)}" r="4" fill="${COL[p.level]}" stroke="#fff" stroke-width="1.5"/>`).join('');
  /* type code (L/R/S/W) ABOVE each point — p.code from the backend;
     above (not beside) so the letter never crosses the connecting line */
  const codes=pts.map((p,i)=>p.code
    ?`<text x="${x(i)}" y="${y(p.level)-9}" text-anchor="middle" font-size="9.5" font-weight="700" fill="var(--muted)">${p.code}</text>`
    :'').join('');
  /* DD/MM date labels under each point (rotated 45° when crowded) */
  const fmtD=p=>(p.date&&p.date.length>=10)?p.date.slice(8,10)+'/'+p.date.slice(5,7):'';
  const dlabels=pts.map((p,i)=>{
    const d=fmtD(p);if(!d)return'';
    const ty=H-4;
    return ROTATE
      ?`<text x="${x(i)}" y="${ty}" text-anchor="end" font-size="9.5" fill="var(--muted)" transform="rotate(-45 ${x(i)} ${ty})">${d}</text>`
      :`<text x="${x(i)}" y="${ty}" text-anchor="middle" font-size="10" fill="var(--muted)">${d}</text>`;
  }).join('');
  const titles=pts.map((p,i)=>
    `<title>${p.code?'['+p.code+'] ':''}${esc(p.date)} — ${esc(p.title||'')}</title>
     <circle cx="${x(i)}" cy="${y(p.level)}" r="6" fill="transparent" style="cursor:help"/>`).join('');
  return `<svg class="stchart" viewBox="0 0 ${W} ${H}" style="max-width:${W}px" role="img">
    ${grid}
    <polyline points="${polyl}" fill="none" stroke="var(--ink)" stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round" opacity=".75"/>
    ${dots}
    ${codes}
    ${dlabels}
    ${titles}
  </svg>`;
}
/* Legend under a chart: the L/R/S/W type codes actually present in its points */
function ststatTypeLegend(points){
  const present={};
  (points||[]).forEach(p=>{if(p.code)present[p.code]=1;});
  const ORDER=['L','R','S','W'];
  const items=ORDER.filter(c=>present[c]).map(c=>
    `<span class="stlg-item"><b class="stlg-code">${c}</b>${esc(t('st.code'+c))}</span>`);
  if(!items.length)return'';
  return `<div class="stchart-legend">${items.join('')}</div>`;
}
function ststatChartCard(title,points,extra=''){
  const mean=ststatMeanLabel(points);
  return `<div class="stchart-card">
    <div class="stchart-title">${esc(title)}
      ${points.length?`<span class="pill muted">${points.length} ${esc(t('st.chartPts'))}</span>`:''}
      ${mean?`<span class="pill muted" title="${esc(t('st.chartPtsTip'))}">μ/med ${mean}</span>`:''}
      ${extra}
    </div>
    ${ststatChart(points)}
    ${ststatTypeLegend(points)}
  </div>`;
}
/* The last fetched stats payload, so applyI18n can re-render the open view
   in the new language without refetching. */
let STSTATS_DATA=null, STSTATS_SID=null;
function renderStudentStats(d){
  const st=d.student||{};
  $('#ststats-name').textContent=st.name||('Student #'+(st.id!=null?st.id:STSTATS_SID));
  const pills=$('#ststats-pills');
  const lvls=Object.entries(d.levels||{}).filter(([k,v])=>v>0);
  pills.innerHTML=
    `<span class="pill" title="${esc(t('st.pillEval'))}">${esc(d.evaluations)} / ${esc(d.total_submissions)}</span>`
    +lvls.map(([lv,n])=>`<span class="level ${lv}" style="margin-left:4px">${lv} ${n}</span>`).join('');
  if((st.classroom||'')){$('#ststats-classroom').textContent=st.classroom;$('#ststats-classroom').classList.remove('hide');}
  else $('#ststats-classroom').classList.add('hide');
  /* global time chart */
  let html=`<h3 style="margin:14px 0 4px">${esc(t('st.chartGlobal'))}</h3>`
    +ststatChartCard(t('stat.global'),d.points||[]);
  /* per evaluation type: comprehension / expression × oral / written */
  const types=Object.keys(d.by_type||{});
  if(!types.length||types.length===1&&types[0]==='untyped'){
    html+=`<p class="muted" style="margin:14px 0 4px">${esc(t('st.chartTypesEmpty'))}</p>`;
  }else{
    html+=`<h3 style="margin:18px 0 4px">${esc(t('st.chartTypes'))}</h3>`;
    html+=`<div class="stchart-grid">`;
    types.sort((a,b)=>(STSTATS_ORDER[a]??9)-(STSTATS_ORDER[b]??9));
    types.forEach(sk=>{
      const kinds=d.by_type[sk];
      const klist=Object.keys(kinds).sort((a,b)=>(STSTATS_KIND_ORDER[a]??9)-(STSTATS_KIND_ORDER[b]??9));
      const all=[];klist.forEach(k=>all.push(...(kinds[k]||[])));
      const label=sk==='untyped'?t('st.kindUnknown')
        :ststatSkillLabel(sk)+' — '+klist.map(ststatKindLabel).join(' / ');
      html+=ststatChartCard(label,all,
        sk==='untyped'?'':`<span class="pill" style="background:${sk==='comprehension'?'#eff6ff':'#f5f3ff'};color:${sk==='comprehension'?'#2563eb':'#7c3aed'};border-color:${sk==='comprehension'?'#bfdbfe':'#ddd6fe'}">${esc(ststatSkillLabel(sk))}</span>`);
    });
    html+=`</div>`;
  }
  $('#ststats-body').innerHTML=html;
  refreshTblWraps();
}
async function openStudentStats(sid){
  const s=(STUDENTS||[]).find(x=>String(x.id)===String(sid));
  $$('.wrap > section').forEach(v=>v.classList.add('hide'));
  $$('#nav button').forEach(x=>x.classList.toggle('on',x.dataset.view==='students'));
  $('#view-ststats').classList.remove('hide');
  $('#ststats-name').textContent=s?esc(s.name):('Student #'+sid);
  const cl=$('#ststats-classroom');
  if(s&&s.classroom){cl.textContent=s.classroom;cl.classList.remove('hide');}
  else cl.classList.add('hide');
  STSTATS_SID=sid;STSTATS_DATA=null;
  const body=$('#ststats-body');
  body.innerHTML=`<div class="muted">${esc(t('stat.loading'))}…</div>`;
  refreshTblWraps();window.scrollTo({top:0});
  let d;
  try{d=await api('/api/students/'+sid+'/stats');}
  catch(err){body.innerHTML=`<div class="warn">${esc(err.message)}</div>`;return;}
  STSTATS_DATA=d;
  renderStudentStats(d);
}
/* stats is a pushed screen (#students/7): close it = replace the stack top
   with the students list (one browser back then goes before the stats visit). */
function closeStudentStats(){
  $$('.wrap > section').forEach(v=>v.classList.add('hide'));
  $('#view-students').classList.remove('hide');
  $$('#nav button').forEach(x=>x.classList.toggle('on',x.dataset.view==='students'));
  refreshTblWraps();window.scrollTo({top:0});
  const top=NAV_HISTORY[NAV_HISTORY.length-1];
  if(top&&top.view==='ststats'){
    NAV_HISTORY[NAV_HISTORY.length-1]={view:'students',sub:null};
    
    history.replaceState(null,'','#students');
  }
}
$('#ststats-back').addEventListener('click',closeStudentStats);
document.addEventListener('keydown',e=>{
  /* Esc goes back to the Students list — but only when the view is open and
     no modal is above it (modals own their own Esc handlers). */
  if(e.key==='Escape'&&!$('#view-ststats').classList.contains('hide')
     &&$('#confirm-overlay').classList.contains('hide')
     &&$('#assignment-detail-overlay').classList.contains('hide')
     &&$('#assignment-edit-overlay').classList.contains('hide'))
    $('#ststats-back').click();
});

/* ---- purge by classroom prefix ---- */
function purgePreviewUrl(){
  return `/api/students/purge?prefix=${encodeURIComponent($('#s-purge').value.trim())}`;}
function purgeGoUrl(){
  return `/api/students?prefix=${encodeURIComponent($('#s-purge').value.trim())}`;}
async function purgePreview(){
  const p=$('#s-purge').value.trim();if(!p)return;
  const box=$('#s-purge-preview-result');
  const d=await api(purgePreviewUrl());
  box.classList.remove('hide');
  if(!d.would_delete){box.innerHTML='<div class="muted">'+t('purge.none')+'</div>';return;}
  box.innerHTML=`<div style="margin-bottom:6px"><b>${d.would_delete}</b> ${t('purge.students')}${t('purge.conj')}
    <b>${d.would_unlink_submissions}</b> ${t('purge.sums')}
    ${t('purge.fate')}</div>
    <details><summary class="muted">${t('purge.show')}</summary><div style="margin-top:6px">${
      d.matches.map(m=>`<div>${esc(m.name)} — ${esc(m.classroom||'—')}
        <span class="muted">(${m.submissions} ${t('purge.subs')})</span></div>`).join('')}</div></details>`;
}
$('#s-purge-preview').onclick=purgePreview;
$('#s-purge-go').onclick=async()=>{
  const p=$('#s-purge').value.trim();if(!p)return;
  const d=await api(purgePreviewUrl());
  if(!d.would_delete)return;
  const ok=await confirmDialog({
    title:`Purge ${d.would_delete} “${p}”?`,
    msg:`Classrooms: ${d.matches.map(m=>esc(m.classroom||'—')).join(', ')}\n`+
        `${d.would_unlink_submissions} linked submission(s) involved. This cannot be undone.`,
    okLabel:t('st.purgeBtn')});
  if(!ok)return;
  const cascade=confirmCascade();
  const r=await api(purgeGoUrl()+(cascade?'&cascade=true':''),{method:'DELETE'});
  $('#s-purge-preview-result').classList.add('hide');
  closeStudentPurge();
  loadStudents();loadHistory();
};


/* ---------------- assignments ---------------- */
async function loadAssignments(){
  ASSIGNMENTS=await api('/api/assignments');
  const cur=$('#assignment').value;
  $('#assignment').innerHTML=`<option value="">${t('an.newSubject')}</option>`+ASSIGNMENTS.map(x=>
    `<option value="${x.id}">${esc(x.name)}${x.target_level?' · '+esc(x.target_level):''}</option>`).join('');
  if(ASSIGNMENTS.some(x=>String(x.id)===cur))$('#assignment').value=cur;
  renderAssignmentInherited();
  renderAssignmentsTable();
  _ftlPaint('asg');
  /* 2026-12-06 lot D: re-hydrate a batch session that survived a reload —
     ASSIGNMENTS is fresh here, so the stored id resolves to an object and
     the lock (band + disabled select + green step-2 without student) is
     re-applied. A no-op outside a batch session. */
  if(typeof batchRestore==='function'){batchRestore();batchRender();}
}
/* P3.1 (2026-10-15): resource labels as i18n keys (+counts) — localized at
   render time. Was: hard-coded EN abbreviations ("instr", "4 instr ph.", …)
   cryptic for a teacher. count>0 → the badge shows "label N". */
function resOf(t){
  const out=[];
  const push=(k,count)=>out.push({k, count:count||0});
  if(t.instruction)push('td.instr');
  if(t.instruction_pdf_name)push('td.pdf');
  if((t.instruction_photo_names||[]).length)push('td.ph',t.instruction_photo_names.length);
  if(t.document_text)push('td.doc');
  if(t.document_pdf_name)push('td.pdf');
  if((t.document_pdf_page_names||[]).length)push('td.pages',t.document_pdf_page_names.length);
  if((t.document_photo_names||[]).length)push('td.ph',t.document_photo_names.length);
  if(t.document_audio_name)push('td.audio');
  if(t.eval_notes||t.eval_notes_pdf_name)push('td.eval');
  return out;
}
/* P3.1: render the resource list as tooltip-bearing badges (Sujets table,
   inherited-assignment card, detail modal). Empty → the td.noMedia muted label.
   V3-D5 (2026-11-24): the badges were inconsistent ("photos 1" = a count,
   "Consigne" = a bare category) — now every badge = icon + text, uniform
   ("📷 2 photo(s)", "✏️ Consigne", "📄 PDF"). */
const RES_ICON={'td.instr':'✏️','td.pdf':'📄','td.ph':'📷','td.pages':'📄','td.doc':'📚','td.audio':'🎧','td.eval':'📋'};
function resBadges(items){
  if(!items||!items.length)return `<span class="muted">${t('td.noMedia')}</span>`;
  return items.map(r=>{
    const lbl=r.count?`${r.count} ${t(r.k)}`:t(r.k);
    const full=`${RES_ICON[r.k]||'•'} ${lbl}`;
    return `<span class="res-badge" title="${esc(full)}">${esc(full)}</span>`;
  }).join(' ');
}
/* 2026-11-30 (tibo): block 1 no longer has an ad-hoc/Direct variant — the
   dropdown is ALWAYS visible; value="" = "Nouveau sujet" (a new subject is
   created through the shared "Nouveau sujet" modal, on save it becomes the
   selected one), a real value = on-subject mode. The only remaining mode-
   dependent rendering is the inherited target-level line. */
function renderAssignmentInherited(){
  syncLevelUI();
}
/* target level: inherit from assignment vs override per student */
function assignmentLevel(){const t=selectedAssignment();return t?t.target_level||'':'';}
function selectedAssignment(){const sel=$('#assignment').value;return sel?ASSIGNMENTS.find(x=>String(x.id)===sel):null;}
function syncLevelUI(){
  const hasAssignment=!!selectedAssignment();
  $('#lvl-radios').style.display=hasAssignment?'':'none';
  $('#lvl-plain').style.display=hasAssignment?'none':'';
  if(hasAssignment){
    /* dynamic line (2026-11-25 v2): "Niveau cible B1 (hérité du sujet)" by
       default; when the specific-target checkbox is on, the pill shows the
       EFFECTIVE level ("Niveau cible B2 (spécifique)") — tibo's wording: the
       line always reflects what will actually be sent to the model. The label
       is NOT a data-i18n target — syncLevelUI() owns the pill + tail,
       applyI18n() re-points #lvl-inherit-title / #lvl-inherit-tail in place. */
    const eff=$('#lvl-override').checked?$('#target-override').value:assignmentLevel();
    const lab=$('#lvl-inherit-lab'), tail=$('#lvl-inherit-tail');
    if(lab){
      lab.textContent='';
      lab.append(Object.assign(document.createElement('span'),{id:'lvl-inherit-title',textContent:t('an.targetLevel')}));
      const pill=document.createElement('span');
      pill.id='lvl-inherit-val';
      if(eff){pill.className='level '+levelClass(eff);pill.textContent=eff;}
      else{pill.className='muted';pill.textContent=t('an.noTarget');}
      lab.append(pill);
      if(tail){tail.textContent=$('#lvl-override').checked?t('an.lvlSpecificTail'):t('an.lvlInheritedTail');lab.append(tail);}
    }
    $('#target-override').disabled=!$('#lvl-override').checked;
    $('#lvl-override-carousel').style.pointerEvents=$('#lvl-override').checked?'':'none';
    $('#lvl-override-carousel').style.opacity=$('#lvl-override').checked?'':.45;
  }else{
    $('#target-override').disabled=true;
    $('#lvl-override-carousel').style.pointerEvents='none';
    $('#lvl-override-carousel').style.opacity=.45;
  }
  if(typeof syncLvlCarousels==='function')syncLvlCarousels();
  updateLvlDiff();
}
function updateLvlDiff(){
  const diff=$('#lvl-diff');diff.textContent='';
  if(!$('#lvl-override').checked)return;
  const ov=$('#target-override').value, tl=assignmentLevel();
  if(ov&&tl&&ov!==tl)diff.textContent='▲ '+t('an.overrideDiff');
  else if(ov&&tl)diff.textContent='= '+tl;
}
/* 2026-10-11: CEFR level carousel (A1→C2). Each instance binds to a hidden
   select value source; clicking a pill sets the select value (so
   effectiveTarget() + i18n keep reading the select unchanged). "Aucun" clears. */
const LVL_CAROUSEL={};
function buildLvlCarousel(hostSel,selectSel,onChange){
  const host=$(hostSel),sel=$(selectSel);
  if(!host||!sel||LVL_CAROUSEL[hostSel])return;
  host.innerHTML='';
  const noTarget=document.createElement('button');noTarget.type='button';
  noTarget.dataset.lvl='';noTarget.textContent=t('an.noTarget');
  host.appendChild(noTarget);
  ['A1','A2','B1','B2','C1','C2'].forEach(Lv=>{
    const b=document.createElement('button');b.type='button';b.dataset.lvl=Lv;
    b.textContent=Lv;b.title=Lv;host.appendChild(b);
  });
  host.addEventListener('click',e=>{
    const b=e.target.closest('button[data-lvl]');if(!b)return;
    sel.value=b.dataset.lvl;syncLvlCarousels();
    if(onChange)onChange();
  });
  LVL_CAROUSEL[hostSel]={host,sel,onChange};
}
function syncLvlCarousels(){
  Object.values(LVL_CAROUSEL).forEach(c=>{
    c.host.querySelectorAll('button[data-lvl]').forEach(b=>
      b.classList.toggle('on',b.dataset.lvl===c.sel.value));
  });
}
/* 2026-10-11: single-select toggle-pill row (exercise type / channel) for the
   "Nouveau sujet" editor. State lives in ASG_TYPEVAL (plain module vars — the
   editor no longer has DOM selects for these fields). */
const ASG_TYPEVAL={skill:'',kind:'',note_track:'',note_classe:''};
const ASG_TYPE_PILLS={};
function buildTypePills(hostSel,field,values){
  const host=$(hostSel);
  if(!host||ASG_TYPE_PILLS[field])return;
  host.innerHTML='';
  values.forEach(v=>{
    const b=document.createElement('button');b.type='button';b.dataset.pv=v||'';
    b.textContent=v?t(labelForType(v)):'—';
    b.title=b.textContent;
    host.appendChild(b);
  });
  host.addEventListener('click',e=>{
    const b=e.target.closest('button[data-pv]');if(!b)return;
    ASG_TYPEVAL[field]=b.dataset.pv;paintTypePills();
  });
  ASG_TYPE_PILLS[field]={host,field,values};
}
function labelForType(v){
  if(v==='comprehension')return 'skill.comprehension';
  if(v==='expression')return 'skill.expression';
  if(v==='written')return 'mode.written';
  if(v==='oral')return 'mode.oral';
  if(v==='LVA'||v==='LVB')return v;           /* official track codes: as-is */
  if(v==='seconde')return 'rub.clsSeconde';
  if(v==='premiere')return 'rub.clsPremiere';
  if(v==='terminale')return 'rub.clsTerminale';
  return 'an.noTarget';
}
function paintTypePills(){
  Object.values(ASG_TYPE_PILLS).forEach(x=>{
    x.host.querySelectorAll('button[data-pv]').forEach(b=>
      b.classList.toggle('on',b.dataset.pv===ASG_TYPEVAL[x.field]));
  });
}
/* instantiate the two evaluator carousels (plain + override) */
buildLvlCarousel('#lvl-plain-carousel','#target-level',null);
buildLvlCarousel('#lvl-override-carousel','#target-override',syncLevelUI);
/* "Nouveau sujet" editor: target-level carousel + type/channel pill rows */
buildLvlCarousel('#asg-target-carousel','#asg-target',null);
buildTypePills('#asg-skill-pills','skill',['','comprehension','expression']);
buildTypePills('#asg-kind-pills','kind',['','written','oral']);
/* feat-note-suggest (2026-12-21): the subject's official /20 note-suggestion
   grid (LVA/LVB × Première/Terminale) — seeds the report's "Note sur 20"
   selectors, inherited like target_level. */
buildTypePills('#asg-note-track-pills','note_track',['','LVA','LVB']);
buildTypePills('#asg-note-classe-pills','note_classe',['','seconde','premiere','terminale']);
function effectiveTarget(){
  if(!selectedAssignment())return $('#target-level').value;
  return $('#lvl-override').checked?$('#target-override').value:($('#assignment').value&&selectedAssignment()?assignmentLevel():'');
}
function syncAssignmentForm(){
  renderAssignmentInherited();
  syncLevelUI();
  /* the subject's channel drives the assessment channel: picking a written
     subject switches card 3 to "written" (and rebuilds the rubric options);
     an ad-hoc subject (no channel) leaves the teacher's channel as-is. */
  const tk=selectedAssignment();
  const kind=tk?asgnKindOf(tk):null;
  if(kind&&kind!==KIND){
    const btn=$(`#mode-seg button[data-kind="${kind}"]`);
    if(btn)btn.click();      /* click path: toggles panels + reloads rubrics */
    /* 2026-12-09: the channel switch reloads the rubric options ASYNC
       (loadRubrics) — without this the suggested grid of the new subject
       type would never be re-pointed (loadRubrics restores the previous
       selection instead). Re-sync the suggestion + plan badges when the
       options land. */
    loadRubrics().then(syncAssignmentForm);
  }else{
    syncRubricSuggestion();  /* same channel: just re-point the suggestion */
  }
}
$('#assignment').addEventListener('change',syncAssignmentForm);
/* 2026-11-30 (tibo): picking the "Nouveau sujet" option (value="") — or the
   ＋ button next to the dropdown — opens the shared subject-creation modal
   (same as Préparer > Sujets); on save the new subject is selected and we
   stay on this page (the modal's #asg-add create path does exactly that). */
$('#assignment').addEventListener('change',function(){
  if(!this.value)openAssignmentEditor(null);
});
$('#assignment-new-btn').addEventListener('click',()=>openAssignmentEditor(null));
/* 2026-11-25 v2: the override is a CHECKBOX (can be unchecked); the inherited
   line is plain information. Checking/unchecking must re-run syncLevelUI —
   it is what enables/dims the override carousel (opacity + pointer-events +
   select disabled) and rewrites the dynamic tail "(spécifique)". */
$('#lvl-override').addEventListener('change',()=>{$('#target-override').disabled=!$('#lvl-override').checked;syncLevelUI();});
$('#target-override').addEventListener('change',updateLvlDiff);

/* assignment exercise type (2026-10-10): skill (comprehension|expression) +
   channel (written|oral). Stored columns since the "type d'exercice" feature;
   legacy subjects fall back to the name convention "… (oral)"/"… (written)"
   for the channel (the old asgnKindOf behavior). */
function asgnSkillOf(x){
  if(x&&x.skill)return x.skill;
  const s=(x&&x.name||'').toLowerCase();
  if(s.includes('compr'))return 'comprehension';
  if(s.includes('express')||s.includes('production'))return 'expression';
  return null;
}
function asgnKindOf(x){
  if(x&&x.kind)return x.kind;
  const s=(x&&x.name||'').toLowerCase();
  if(/\(oral/.test(s))return 'oral';
  if(/\(written/.test(s))return 'written';
  if(/\bwritten\b/.test(s))return 'written';
  if(/\boral\b/.test(s))return 'oral';
  return null;
}
/* feat-note-suggest (2026-12-21): the subject's /20 note-suggestion grid pill
   (LVA/LVB × Première/Terminale) — shown in the assignments list next to the
   exercise type, or a muted dash when the subject has no grid yet. */
function asgnGridPill(x){
  const trk=x&&x.note_track, cls=x&&x.note_classe;
  if(!trk&&!cls)return '<span class="muted">—</span>';
  return `<span class="pill skill" title="${esc(t('assignments.noteGridNote'))}">${trk?esc(trk):'·'}${cls?(' · '+esc(t(cls==='seconde'?'rub.clsSeconde':cls==='premiere'?'rub.clsPremiere':'rub.clsTerminale'))):''}</span>`;
}
/* the best-matching rubric for a subject's type: official attestation grid for
   comprehension/expression × written/oral, else the first rubric of the right
   channel (or null). */
function suggestedRubricFor(tk){
  if(!tk||!RUBRICS.length)return null;
  const skill=asgnSkillOf(tk), kind=asgnKindOf(tk);
  if(!kind)return null;
  const fits=r=>r.mode===kind||(r.modes||[]).includes(kind);
  if(skill==='comprehension'){
    const hit=RUBRICS.find(r=>fits(r)&&r.modalite==='comprehension');
    if(hit)return hit;
  }
  if(skill==='expression'){
    const hit=RUBRICS.find(r=>fits(r)&&r.modalite==='expression');
    if(hit)return hit;
  }
  return RUBRICS.find(fits)||null;
}
/* hint line under the rubric select (card 4): which subject type the rubric
   matches, and the suggestion when the selection doesn't fit. */
function rubricHint(tk){
  if(!tk||!tk.skill&&!asgnKindOf(tk))return null;
  const skill=asgnSkillOf(tk), kind=asgnKindOf(tk);
  const lbl=(skill?esc(t('skill.'+skill)):'—')+' · '+(kind?esc(t('mode.'+kind)):'—');
  const cur=$('#rubric').value;
  const sug=suggestedRubricFor(tk);
  let tail='';
  if(sug&&cur&&cur!==sug.id)tail=` — ${esc(t('an.rubricSuggest'))} : ${esc(gGrid(sug.name))}`;
  else if(sug&&cur===sug.id)tail=' ✓';
  return lbl+tail;
}
/* auto-select the suggested rubric when the subject's TYPE makes the current
   pick wrong (or when nothing is selected yet). A subject with an explicit
   skill (comprehension/expression) always re-points to its matching official
   grid on selection — the teacher can still change the rubric afterwards, the
   choice is only re-synced on subject selection / channel change. */
function syncRubricSuggestion(){
  const h=$('#rubric-hint');if(!h)return;
  const tk=selectedAssignment();
  const txt=rubricHint(tk);
  if(txt){h.textContent=txt;h.classList.remove('hide');}
  else{h.textContent='';h.classList.add('hide');}
  if(!tk)return;
  const sel=$('#rubric');
  const sug=suggestedRubricFor(tk);
  if(!sug)return;
  const cur=sel.value;
  if(!cur){sel.value=sug.id;return;}
  const skill=asgnSkillOf(tk);
  if(!skill)return;                     /* legacy subject: keep the teacher's pick */
  const curR=RUBRICS.find(r=>r.id===cur);
  if(curR&&curR.modalite===skill)return;/* current grid already matches the type */
  sel.value=sug.id;                     /* wrong modality: re-point to the matching grid */
}
/* assignments view table + actions (details / use / edit / delete) */
function renderAssignmentsTable(){
  /* list filters: name (substring, case-insensitive) + type (écrit/oral, from
     the name) + target level — combinable (AND); the full cache stays in
     ASSIGNMENTS so the evaluator's #assignment select keeps every assignment. */
  const fn=($('#asg-filter-name').value||'').trim().toLowerCase();
  const ft=($('#asg-filter-type').value||'').trim();
  const fl=($('#asg-filter-level').value||'').trim();
  const rows=ASSIGNMENTS.filter(x=>
    (!fn||(x.name||'').toLowerCase().includes(fn))&&
    (!ft||asgnKindOf(x)===ft)&&
    (!fl||(x.target_level||'')===fl));
  /* rebuild the Type filter options when the set of kinds changes
     (the channel now comes from the stored column, with the name convention
      as a legacy fallback) */
  const tpSel=$('#asg-filter-type'), curTp=tpSel.value;
  const tpSet=[...new Set(ASSIGNMENTS.map(x=>asgnKindOf(x)).filter(Boolean))].sort();
  if(tpSel.dataset.sig!==tpSet.join('|')){
    tpSel.dataset.sig=tpSet.join('|');
    tpSel.innerHTML=`<option value="">${t('asgn.all')}</option>`+tpSet.map(k=>
      `<option value="${k}">${t('mode.'+k)}</option>`).join('');
    if(tpSet.includes(curTp))tpSel.value=curTp;
  }
  /* rebuild the Level filter options when the set changes (preserve current) */
  const lvSel=$('#asg-filter-level'), curLv=lvSel.value;
  const lvSet=[...new Set(ASSIGNMENTS.map(x=>x.target_level).filter(Boolean))].sort();
  if(lvSel.dataset.sig!==lvSet.join('|')){
    lvSel.dataset.sig=lvSet.join('|');
    lvSel.innerHTML=`<option value="">${t('asgn.all')}</option>`+lvSet.map(l=>`<option value="${l}">${l}</option>`).join('');
    if(lvSet.includes(curLv))lvSel.value=curLv;
  }
  $('#assignments tbody').innerHTML=rows.map(x=>{
    const res=resBadges(resOf(x));
    const sk=asgnSkillOf(x), kd=asgnKindOf(x);
    const typeCell=(sk||kd)
      ?`<span class="pill skill k-${kd||'unknown'}">${sk?esc(t('skill.'+sk))+' · ':''}${kd?esc(t('mode.'+kd)):'—'}</span>`
      :'<span class="muted">—</span>';
    const grid=asgnGridPill(x);
    return `<tr>
      <td><b>${esc(x.name)}</b>${x.description?` <span class="muted">— ${esc(x.description)}</span>`:''}</td>
      <td>${x.target_level?levelPill(x.target_level):'<span class="muted">—</span>'}</td>
      <td style="white-space:nowrap">${typeCell}</td>
      <td style="white-space:nowrap">${grid}</td>
      <td style="max-width:260px">${res}</td>
      <td>${x.submission_count>0
        ?`<button class="btn ghost sm subslink" data-assignsubs="${x.id}" title="${esc(t('asgn.subsTitle'))}">${x.submission_count}</button>`
        :'<span class="muted">0</span>'}</td>
      <td class="muted" style="white-space:nowrap">${esc((x.created_at||'').slice(0,10))}</td>
      <td class="asg-actions">${x.submission_count>2?`<button class="btn ghost sm" data-assignstats="${x.id}" title="${esc(t('asgn.stats'))}" aria-label="${esc(t('asgn.stats'))}">📊</button>`:''}
          <button class="btn ghost sm" data-assignview="${x.id}" title="${esc(t('asgn.details'))}" aria-label="${esc(t('asgn.details'))}">👁</button>
          <button class="btn ghost sm" data-assignuse="${x.id}" title="${esc(t('asgn.use'))}" aria-label="${esc(t('asgn.use'))}">▶</button>
          <button class="btn ghost sm" data-assignedit="${x.id}" title="${esc(t('asgn.edit'))}" aria-label="${esc(t('asgn.edit'))}">✎</button>
          <button class="btn danger sm" data-assigndel="${x.id}" data-name="${esc(x.name)}" title="${esc(t('asgn.del'))}" aria-label="${esc(t('asgn.del'))}">✕</button></td></tr>`;
  }).join('')||`<tr><td colspan="8" class="muted">${ASSIGNMENTS.length?t('asgn.emptyFiltered'):t('assignments.empty')}</td></tr>`;
  /* mobile: stacked cards (1 assignment = 1 card), same data-* contract as the
     rows so the delegated click handler works on both — mirrors #hist-cards */
  $('#asg-cards').innerHTML=rows.map(x=>{
    const res=resBadges(resOf(x));
    const sk=asgnSkillOf(x), kd=asgnKindOf(x);
    const typeCell=(sk||kd)
      ?`<span class="pill skill k-${kd||'unknown'}">${sk?esc(t('skill.'+sk))+' · ':''}${kd?esc(t('mode.'+kd)):'—'}</span>`
      :'<span class="muted">—</span>';
    return `
    <div class="hcard">
      <div class="hcard-top">
        <b>${esc(x.name)}</b>
        ${x.target_level?levelPill(x.target_level):'<span class="muted">—</span>'}
      </div>
      <div class="hcard-meta">
        ${typeCell}
        ${x.submission_count>0
          ?` · <button class="btn ghost sm subslink" data-assignsubs="${x.id}" style="min-width:auto;padding:2px 8px">${x.submission_count} ${esc(t('asgn.subs').toLowerCase())}</button>`
          :` · <span class="muted">0 ${esc(t('asgn.subs').toLowerCase())}</span>`}
        <span class="muted"> · ${esc((x.created_at||'').slice(0,10))}</span>
      </div>
      <div class="hcard-sub">${res}</div>
      <div class="hcard-acts">${x.submission_count>2?`<button class="btn ghost sm" data-assignstats="${x.id}" title="${esc(t('asgn.stats'))}" aria-label="${esc(t('asgn.stats'))}">📊</button>`:''}
        <button class="btn ghost sm" data-assignview="${x.id}" title="${esc(t('asgn.details'))}" aria-label="${esc(t('asgn.details'))}">👁</button>
        <button class="btn ghost sm" data-assignuse="${x.id}" title="${esc(t('asgn.use'))}" aria-label="${esc(t('asgn.use'))}">▶</button>
        <button class="btn ghost sm" data-assignedit="${x.id}" title="${esc(t('asgn.edit'))}" aria-label="${esc(t('asgn.edit'))}">✎</button>
        <button class="btn danger sm" data-assigndel="${x.id}" data-name="${esc(x.name)}" title="${esc(t('asgn.del'))}" aria-label="${esc(t('asgn.del'))}">✕</button></div>
    </div>`;
  }).join('')||`<div class="card muted">${ASSIGNMENTS.length?t('asgn.emptyFiltered'):t('assignments.empty')}</div>`;
  _ftlPaint('asg');   /* repaint the 🔍 active-filter count after any re-render */
}
/* list filter wiring (debounced re-render; the cache is NOT refetched) */
let _asgFDebounce=null;
$('#asg-filter-name').addEventListener('input',()=>{clearTimeout(_asgFDebounce);_asgFDebounce=setTimeout(renderAssignmentsTable,350);});
$('#asg-filter-type').addEventListener('change',renderAssignmentsTable);
$('#asg-filter-level').addEventListener('change',renderAssignmentsTable);
$('#asg-filter-clear').onclick=()=>{$('#asg-filter-name').value='';$('#asg-filter-type').value='';$('#asg-filter-level').value='';renderAssignmentsTable();};
/* 2026-10-15: filter rows are collapsed by default on every viewport (tibo
   mobile-ergo ask). Each view carries a 🔍 pill; the badge counts ACTIVE
   filters, so a narrowed list is never hidden behind a closed row. The
   count is repainted from the two render paths (renderAssignmentsTable /
   loadHistory) that every filter change funnels through. */
function _ftlPaint(view){
  const fields=view==='asg'
    ?[$('#asg-filter-name'),$('#asg-filter-type'),$('#asg-filter-level')]
    :view==='st'
    ?[$('#st-filter-name'),$('#st-filter-classroom')]
    :[$('#hist-title'),$('#hist-classroom'),$('#hist-student'),$('#hist-assignment'),$('#hist-unmatched')];
  /* 2026-12-06 lot E: #hist-unmatched is a checkbox — "active" when checked,
     not when .value is non-empty. */
  const active=f=>f.type==='checkbox'?!!f.checked:((f.value||'').trim()!=='');
  const c=fields.filter(active).length;
  const n=$('#'+view+'-ftl-n');n.textContent=c;
  n.classList.toggle('hide',!c);
  const tgl=$('#'+view+'-filter-tgl');
  tgl.classList.toggle('off',c===0);
  tgl.setAttribute('aria-expanded',String(!$('#'+view+'-filters').classList.contains('hide')));
  _fchipsPaint(view);   /* 2026-11-29: keep the removable chips in sync too */
}
/* 2026-11-29: removable active-filter chips. One tag per ACTIVE filter
   ("Label: value ✕"), visible even when the filter row is closed. A click
   on a chip clears JUST that filter (the field is reset + the list re-renders).
   The assignment filter is now one of the hist chips (the old
   #hist-assignment-chip next to the title was removed). Select values show
   the option text (so a student/assignment id renders as the name); text
   filters show the raw value (truncated). */
function _fchipsPaint(view){
  const spec=view==='asg'
    ?{box:$('#asg-chips'),fields:[
        {id:'#asg-filter-name',key:'asgn.name'},
        {id:'#asg-filter-type',key:'asgn.type'},
        {id:'#asg-filter-level',key:'asgn.level'}]}
    :view==='st'
    ?{box:$('#st-chips'),fields:[
        {id:'#st-filter-name',key:'st.name'},
        {id:'#st-filter-classroom',key:'st.classroom'}]}
    :{box:$('#hist-chips'),fields:[
        {id:'#hist-title',key:'h.title'},
        {id:'#hist-classroom',key:'hist.classroom'},
        {id:'#hist-student',key:'hist.student'},
        {id:'#hist-assignment',key:'hist.assignment'},
        {id:'#hist-unmatched',key:'hist.matchNone',chk:1}]};
  const items=spec.fields.map(f=>{
    const el=$(f.id);if(!el)return null;
    const on=f.chk?!!el.checked:((el.value||'').trim()!=='');
    if(!on)return null;
    const disp=f.chk?t(f.key):((el.tagName==='SELECT')
      ?((el.options[el.selectedIndex]&&el.options[el.selectedIndex].text)||el.value)
      :el.value);
    /* 2026-12-06 lot E: the checkbox filter renders as a bare tag ("Sans élève ✕")
       — no "Label:" prefix, the value IS the label. */
    const lbl=f.chk?'':`<span class="fchip-l">${esc(t(f.key))}:</span> `;
    return `<button class="fchip" data-fchip="${f.id}" data-fchip-chk="${f.chk?1:''}" `
      +`title="${esc(t('fchip.clear').replace('{k}',t(f.key)))}" `
      +`aria-label="${esc(t('fchip.clear').replace('{k}',t(f.key)))}">`
      +lbl+`<span class="fchip-v">${esc(disp)}</span> `
      +`<span class="fchip-x" aria-hidden="true">✕</span></button>`;
  }).filter(Boolean);
  spec.box.classList.toggle('hide',!items.length);
  spec.box.innerHTML=items.join('');
}
/* one delegated click handler per chip bar: find the .fchip, reset THAT field,
   re-render the list. No event dispatch (avoids double re-render through the
   existing input/change listeners). */
function _fchipClear(boxSel,view){
  $(boxSel).addEventListener('click',e=>{
    const chip=e.target.closest('.fchip');
    if(!chip)return;
    const id=chip.dataset.fchip, el=$(id);
    if(!el)return;
    /* 2026-12-06 lot E: the awaiting-matching chip is a checkbox — uncheck it,
       not el.value. */
    if(chip.dataset.fchipChk)el.checked=false;else el.value='';
    if(view==='asg')renderAssignmentsTable();
    else if(view==='st')renderStudentsTable();
    else loadHistory();
  });
}
_fchipClear('#asg-chips','asg');
_fchipClear('#st-chips','st');
_fchipClear('#hist-chips','hist');
_ftlPaint('asg');_ftlPaint('st');_ftlPaint('hist');
$('#asg-filter-tgl').onclick=()=>{$('#asg-filters').classList.toggle('hide');_ftlPaint('asg');};
$('#st-filter-tgl').onclick=()=>{$('#st-filters').classList.toggle('hide');_ftlPaint('st');};
$('#hist-filter-tgl').onclick=()=>{$('#hist-filters').classList.toggle('hide');_ftlPaint('hist');};
/* point 11: Submissions count → Evaluations filtered to that assignment.
   Deep-link via _histPendingAssignment so loadHistory() keeps the selection
   when it rebuilds the #hist-assignment options. */
function goEvaluateAssignments(id){
  _histPendingAssignment=String(id);
  _closeHistDetail();                 /* land on the list, not a stale detail */
  $('#nav button[data-view="history"]').click();   /* switches view + loads history */
}
$('#view-assignments').addEventListener('click',async e=>{
  /* point 11 (2026-10-10): click the Submissions count → Evaluations view
     pre-filtered to this assignment's productions */
  const subs=e.target.dataset.assignsubs;
  if(subs){goEvaluateAssignments(subs);return;}
  /* 2026-10-11: 📊 stats → details modal with the statistics view open */
  const stats=e.target.dataset.assignstats;
  if(stats){
    openAssignmentDetail(stats);
    setTimeout(()=>$('#asgd-statsbtn').click(),0);
    return;
  }
  const use=e.target.dataset.assignuse;
  if(use){
    $('#assignment').value=use;syncAssignmentForm();
    goEvaluate();
    toast('✓ '+t('td.use'));
    return;
  }
  const det=e.target.dataset.assignview;
  if(det){openAssignmentDetail(det);return;}
  const edit=e.target.dataset.assignedit;
  if(edit){
    openAssignmentEditor(edit);
    return;
  }
  const del=e.target.dataset.assigndel;
  if(del){
    const x=ASSIGNMENTS.find(z=>String(z.id)===String(del));
    const msg=x.submission_count?t('assignments.delConfirmLinked').replace('{name}',esc(x.name)).replace('{n}',x.submission_count):t('assignments.delConfirm').replace('{name}',esc(x.name));
    if(!confirm(msg))return;
    try{
      const r=await api('/api/assignments/'+del,{method:'DELETE'});
      if($('#assignment').value===del){$('#assignment').value='';syncAssignmentForm();}
      loadAssignments();loadHistory();
      if(r.files_removed)toast('✓ '+r.files_removed+' file(s) removed');
    }catch(err){toast('Delete failed: '+err.message,5000);}
  }
});

/* assignment details modal */
function openAssignmentDetail(id){
  TDB=ASSIGNMENTS.find(x=>String(x.id)===String(id));
  if(!TDB)return;
  renderAssignmentDetail(TDB);
  $('#assignment-detail-overlay').classList.remove('hide');
}
function renderAssignmentDetail(x){
  $('#asgd-name').textContent=x.name;
  $('#asgd-level').innerHTML=x.target_level?levelPill(x.target_level):'';
  const sk=asgnSkillOf(x), kd=asgnKindOf(x);
  $('#asgd-level').innerHTML+= (sk||kd)
    ?` <span class="pill skill k-${kd||'unknown'}">${sk?esc(t('skill.'+sk))+' · ':''}${kd?esc(t('mode.'+kd)):'—'}</span>`:'';
  $('#asgd-res').innerHTML=resBadges(resOf(x));
  let body='';
  if(x.instruction)body+=`<div class="m-row"><b>${t('td.instr')}</b><pre>${esc(x.instruction)}</pre></div>`;
  if(x.document_text)body+=`<div class="m-row"><b>${t('td.doc')}</b><pre>${esc(x.document_text)}</pre></div>`;
  if(x.eval_notes)body+=`<div class="m-row"><b>${t('td.eval')}</b><pre>${esc(x.eval_notes)}</pre></div>`;
  /* doc-extract-cache (2026-12-21): source-document reading status + the
     text|photos view switch. Only rendered when the subject actually
     carries extractable image material (doc photos / instruction photos /
     scanned-PDF pages). */
  const _hasDocImgs=(x.document_photo_names&&x.document_photo_names.length)
    ||(x.instruction_photo_names&&x.instruction_photo_names.length)
    ||(x.document_pdf_page_names&&x.document_pdf_page_names.length);
  if(_hasDocImgs){
    body+=`<div class="m-row" id="asgd-docx" style="border-top:1px solid var(--line);padding-top:10px">
      <b>📖 ${esc(t('td.docx'))}</b>
      <div class="muted" style="font-size:.85em;margin:4px 0">${esc(t('td.docxHint'))}</div>
      <div id="asgd-docx-state" class="muted">…</div>
      <div style="margin:8px 0;display:flex;gap:8px;align-items:center;flex-wrap:wrap">
        <button class="btn sm ghost" id="asgd-docx-re">↻ ${esc(t('td.docxRe'))}</button>
      <button class="btn sm ghost" id="asgd-docx-toggle">▸ ${esc(t('td.docxShow'))}</button>
      </div>
      <div id="asgd-docx-text" class="hide" style="max-height:220px;overflow:auto;border:1px solid var(--line);border-radius:6px;padding:8px;background:var(--panel);white-space:pre-wrap;font-size:.85em"></div>
    </div>`;
  }
  const media=[];
  const isAudio=p=>p.endsWith('.mp3')||p.endsWith('.ogg')||p.endsWith('.wav')||p.endsWith('.m4a')||p.endsWith('.aac')||p.endsWith('.flac');
  const isPdf=p=>p.endsWith('.pdf');
  const mediaItem=p=>{
    if(isAudio(p))return `<a class="res" href="/api/files/${p}" target="_blank" rel="noopener">🎧 ${esc(p)}</a>`;
    if(isPdf(p))return `<a class="res" href="/api/files/${p}" target="_blank" rel="noopener">📄 ${esc(t('td.pdf'))} · ${esc(p)}</a>`;
    return `<a href="/api/files/${p}" target="_blank" rel="noopener"><img src="/api/files/${p}" style="width:110px;height:84px;object-fit:cover;border:1px solid var(--line);border-radius:6px;display:block"></a>`;
  };
  if(x.instruction_pdf_name)media.push(x.instruction_pdf_name);
  if(x.document_pdf_name)media.push(x.document_pdf_name);
  (x.document_pdf_page_names||[]).forEach(p=>media.push(p));
  (x.instruction_photo_names||[]).forEach(p=>media.push(p));
  (x.document_photo_names||[]).forEach(p=>media.push(p));
  if(x.eval_notes_pdf_name)media.push(x.eval_notes_pdf_name);
  (x.eval_notes_pdf_page_names||[]).forEach(p=>media.push(p));
  (x.eval_notes_photo_names||[]).forEach(p=>media.push(p));
  if(x.document_audio_name)media.push(x.document_audio_name);
  if(media.length)body+=`<div class="m-row"><b>Files</b><div style="display:flex;flex-wrap:wrap;gap:8px">${
    media.map(mediaItem).join('')}</div></div>`;
  $('#asgd-body').innerHTML=body||'<div class="muted">—</div>';
  $('#asgd-use').onclick=()=>{
    $('#assignment').value=String(x.id);syncAssignmentForm();
    closeAssignmentDetail();
    goEvaluate();
    toast('✓ '+t('td.use'));
  };
  const sbtn=$('#asgd-statsbtn');
  const showStats=()=>{
    $('#asgd-body').classList.add('hide');
    const st=$('#asgd-stats');st.classList.remove('hide');
    if(st.dataset.for!==String(x.id)){st.dataset.for=String(x.id);st.innerHTML='';}
    renderAssignmentStats(x.id);
    sbtn.classList.toggle('on',true);
  };
  const hideStats=()=>{
    $('#asgd-stats').classList.add('hide');
    $('#asgd-stats').dataset.for='';
    $('#asgd-body').classList.remove('hide');
    sbtn.classList.remove('on');
  };
  sbtn.onclick=()=>{$('#asgd-stats').classList.contains('hide')?showStats():hideStats();};
  $('#asgd-edit').onclick=()=>openAssignmentEditor(x.id);
  /* doc-extract-cache: wire the source-document reading block (status
     poll + text|photos toggle + re-extract). No-op when the subject has
     no image material (the block was not rendered). */
  const docxWrap=$('#asgd-docx');
  if(docxWrap)asgnDocxWire(x);
}
/* ---------------- doc-extract-cache block (2026-12-21) ----------------
   Source-document reading: ONE LLM pass caches the document text; every
   evaluation reads the cache. This block shows the cache state, the
   extracted-text preview toggle and the re-extract button.
   Phase 2 lot B (2026-12-22): the text|photos view switch is GONE — the
   per-piece "re-read the original" toggle in the subject editor replaced
   it (the doc-view-mode endpoint was removed server-side with it).
   Polls the read-only status endpoint while an extraction is
   queued/running; re-renders the state when it lands. */
let _docxPoll=null,_docxPollFor='',_docxOpen=false;
/* Bug 3 (2026-12-23, Test2 "non traité"): the source-document cache is
   normally FORM 2 (per-piece `cache.pieces`, the Phase-2 rewrite) but a
   legacy subject can carry a FORM 1 single `cache.text`. This assembles the
   human-readable transcription from EITHER shape (form 2 joins the pieces'
   text in source order; form 1 folds the stored instruction, mirroring
   pieces.piece_text()). Empty when nothing is cached. */
function docxCacheText(cache){
  if(!cache||typeof cache!=='object')return '';
  if(cache.form===2){
    const pc=cache.pieces||{};
    const ids=(Array.isArray(cache.sources)&&cache.sources.length)
      ?cache.sources:Object.keys(pc);
    return ids.map(id=>{
      const e=pc[id];
      return (e&&typeof e==='object')?String(e.text||'').trim():'';
    }).filter(Boolean).join('\n\n');
  }
  const txt=String(cache.text||'').trim();
  const inst=String(cache.instruction||'').trim();
  /* form-1 fold (Phase 1): the whole-document `text` had the instruction
     stripped; re-prefix it when the stored instruction was separate. */
  return (inst&&txt&&txt.indexOf(inst)===-1)?inst+'\n\n'+txt:(txt||inst);
}
/* feat-doc-segments (2026-12-24): the AI's per-role split of a
   source-document piece (cache.form===2, pieces[pid].segments =
   [{role,text}]). Rendered as tinted cards — 📚 document (blue) / ✏️
   consigne (amber) / 📋 repères (violet) — so the teacher sees exactly
   which part of the extracted text is routed to which prompt block.
   Pieces WITHOUT segments (single-role, legacy cache, or the split failed
   validation) render one neutral full-text card. Returns null when the
   cache carries no form-2 pieces at all (the caller falls back to the
   plain full-text block, the pre-segments look). */
const DX_SEG_ICON={document:'📚',instruction:'✏️',eval_notes:'📋'};
function docxSegmentsHtml(cache){
  if(!cache||typeof cache!=='object'||cache.form!==2)return null;
  const pc=cache.pieces||{};
  const ids=(Array.isArray(cache.sources)&&cache.sources.length)
    ?cache.sources:Object.keys(pc);
  let any=false;
  const cards=[];
  for(const id of ids){
    const e=pc[id];
    if(!e||typeof e!=='object')continue;
    const segs=Array.isArray(e.segments)
      ?e.segments.filter(s=>s&&s.role&&String(s.text||'').trim()):[];
    if(!segs.length){
      const txt=String(e.text||'').trim();
      if(txt)cards.push(`<div class="docx-seg"><span class="docx-seg-tag">${esc(t('td.docxShow'))}</span><pre>${esc(txt)}</pre></div>`);
      continue;
    }
    any=true;
    for(const s of segs){
      cards.push(`<div class="docx-seg" data-role="${esc(s.role)}"><span class="docx-seg-tag">${DX_SEG_ICON[s.role]||''} ${esc(t(AL_ROLE_KEY[s.role]||'')||esc(s.role))}</span><pre>${esc(String(s.text||'').trim())}</pre></div>`);
    }
  }
  if(!any)return null;
  return `<div class="docx-segs"><div class="muted" style="font-size:.85em">${esc(t('td.docxSegments'))}</div>${cards.join('')}</div>`;
}
function asgnDocxWire(x){
  const asgnId=String(x.id);
  const stateEl=$('#asgd-docx-state'),txtEl=$('#asgd-docx-text');
  const togBtn=$('#asgd-docx-toggle');
  /* fix-doc-extract-questions (2026-12-22): the extracted-text preview starts
     collapsed every time the subject modal opens; the ▸/▾ toggle flips it. */
  _docxOpen=false;
  const paintToggle=()=>{
    if(!togBtn)return;
    togBtn.textContent=(_docxOpen?'▾ ':'▸ ')+esc(t('td.docxShow'));
    /* feat-doc-segments: the content is innerHTML (tinted role cards) when
       the extraction split a piece — test the node content, not the text. */
    if(_docxOpen&&(txtEl.innerHTML||'').trim())txtEl.classList.remove('hide');
    else txtEl.classList.add('hide');
  };
  if(togBtn)togBtn.onclick=()=>{_docxOpen=!_docxOpen;paintToggle();};
  const paint=async()=>{
    let st;
    try{st=await api('/api/assignments/'+asgnId+'/doc-extract');}
    catch(e){stateEl.textContent='…';return;}
    const cache=st.cache||null;
    const running=st.running_job||null;
    const ctext=docxCacheText(cache);  /* form 1 OR form 2 (Bug 3) */
    let line='';
    if(running)line=t('td.docxRunning');
    else if(ctext)line=t('td.docxReady');
    else line=t('td.docxNone');
    stateEl.textContent=line;
    stateEl.style.color=running?'var(--warn,#d97706)':'inherit';
    if(cache&&(cache.warnings||[]).length)
      stateEl.textContent+=' '+esc(t('td.docxWarn'))+esc(cache.warnings.join(' · '));
    if(ctext){
      /* feat-doc-segments: when the extraction split a multi-role piece,
         show the TINTED role segments (what goes into which prompt block);
         otherwise the plain full transcription, as before. */
      const segHtml=docxSegmentsHtml(cache);
      if(segHtml)txtEl.innerHTML=segHtml;
      else txtEl.textContent=ctext;
    }
    /* fix-doc-extract-questions (2026-12-22): the extracted-text preview
       starts collapsed — see the toggle wiring above (a poll re-paint must
       not close a preview the teacher opened). */
    paintToggle();
    if(running){
      /* poll every 4 s until the extraction job leaves the queue */
      if(_docxPoll)clearInterval(_docxPoll);
      _docxPollFor=asgnId;
      _docxPoll=setInterval(async()=>{
        if(_docxPollFor!==asgnId){asgnDocxStopPoll();return;}
        try{
          const s2=await api('/api/assignments/'+asgnId+'/doc-extract');
          if(!s2.running_job)asgnDocxStopPoll();
        }catch(e){}
        paint();
      },4000);
    }
  };
  $('#asgd-docx-re').onclick=async()=>{
    const b=$('#asgd-docx-re');b.disabled=true;
    try{
      await api('/api/assignments/'+asgnId+'/doc-extract',{method:'POST'});
      toast('↻ '+t('td.docxRe'));
      paint();
    }catch(e){toast('✕ '+e.message,5000);}
    finally{b.disabled=false;}
  };
  paint();
}
function asgnDocxStopPoll(){if(_docxPoll){clearInterval(_docxPoll);_docxPoll=null;_docxPollFor='';}}
/* ---------------- assignment stats (2026-10-11) ----------------
   GET /api/assignments/{id}/stats → per-class tables: one row per criterion
   + a highlighted global row. Each row carries the level distribution as a
   gaussian bar (one band per CEFR level, height = share of evaluated
   students, μ tick = the mean point value on the /120 scale) and the
   mean / median / sigma on that point scale. A criterion without any
   evaluated level shows its count in the unlevelled (grey) band only. */
const STAT_LVLS=['A1','A2','B1','B2','C1','C2'];
const LVL_COLORS={A1:'#0ea5e9',A2:'#22c55e',B1:'#eab308',B2:'#f97316',C1:'#8b5cf6',C2:'#ef4444'};
function gaussBar(counts,mean=null){
  /* counts: {A1..C2: n, '': n} — '' = unlevelled. The x-axis is the 6 CEFR
     levels (equal slots); bar height = share of the evaluated students. The
     μ tick places the mean POINT value (0..30 scale, /120 ÷ 4) on the track. */
  const nEval=STAT_LVLS.reduce((s,lv)=>s+(counts[lv]||0),0);
  const nTot=nEval+(counts['']||0);
  if(!nEval)return`<span class="gauss-empty" title="${esc(t('stat.noLevels'))}">—</span>`;
  const total=nTot||1;
  const bands=STAT_LVLS.map(lv=>{
    const c=counts[lv]||0;
    const h=Math.round(84*(c/total));
    return`<div class="g-band" style="position:relative"><div class="g-fill"
      style="position:absolute;left:0;right:0;bottom:0;height:${h}px;background:${LVL_COLORS[lv]};opacity:${c?0.9:0.15}"
      title="${lv} · ${c}/${nTot}"></div></div>`;
  }).join('');
  let mu='';
  if(mean!=null){
    const p=Math.max(0,Math.min(100,100*mean/30)); /* 0..30 points → 0..100% */
    mu=`<div class="g-mu" style="left:${p}%"></div>`;
  }
  const legend=STAT_LVLS.filter(lv=>counts[lv]).map(lv=>
    `<span style="color:${LVL_COLORS[lv]};font-weight:700">${lv}</span><span>${counts[lv]}</span>`).join(' · ');
  return`<div class="gauss-wrap"><div class="gauss">${bands}${mu}</div>
    <div class="gauss-legend">${legend}${counts['']?` · <span>${esc(t('stat.unlevelled'))} ${counts['']}</span>`:''}</div></div>`;
}
function momCell(st,label){
  if(!st||!st.n)return'<span class="muted">—</span>';
  const m=(st.mean??0).toFixed(1),md=(st.median??0).toFixed(1),s=(st.sigma??0).toFixed(1);
  return`${label?esc(label):''}<span class="mom" title="${esc(t('stat.momTip'))}">μ ${m} · M ${md} · σ ${s}</span>`;
}
function renderAssignmentStats(id){
  const box=$('#asgd-stats');
  box.innerHTML=`<div class="muted">${esc(t('stat.loading'))}…</div>`;
  api('/api/assignments/'+id+'/stats').then(st=>{
    const rubNames=(st.rubrics||[]).map(r=>gGrid(r.name)).join(' · ');
    let html=`<div class="stat-head">
      <span class="pill">${esc(t('stat.pill')).replace('{n}',st.evaluations)}</span>
      ${rubNames?`<span class="muted" style="font-size:12.5px">${esc(t('stat.rubrics'))}: ${esc(rubNames)}</span>`:''}
    </div>`;
    if((st.rubrics||[]).length>1){
      html+=`<div class="stat-rubric-warn"><span class="pill muted">⚠</span>
        <span>${esc(t('stat.mixedRubrics'))}</span></div>`;
    }
    if(!st.by_class.length){
      html+=`<div class="muted">${esc(t('stat.noData')).replace('{n}',st.evaluations_requested)}</div>`;
      box.innerHTML=html;statAiAppend(id,st.evaluations||0);return;
    }
    st.by_class.forEach(cl=>{
      const critNames=Object.keys(cl.criterion||{});
      let rows='';
      critNames.forEach(cn=>{
        const d=cl.criterion[cn];
        rows+=`<tr><td title="${esc(cn)}">${esc(gName(cn))}</td><td style="min-width:170px">${gaussBar(d,d.mean)}</td>
          <td>${momCell(d)}</td></tr>`;
      });
      const ov=cl.overall||{};
      rows+=`<tr class="stat-row-overall"><td>${esc(t('stat.global'))}</td>
        <td style="min-width:170px">${gaussBar(ov,ov.mean)}</td><td>${momCell(ov)}</td></tr>`;
      html+=`<div class="stat-class">
        <h4>${esc(cl.classroom)} <span class="pill muted">${esc(t('stat.students')).replace('{n}',cl.students.length)}</span></h4>
        <div class="stat-students">${esc(cl.students.join(', '))}</div>
        <div class="tbl-wrap"><table class="stat-table"><caption>${esc(t('stat.criterion'))}</caption><thead><tr>
          <th scope="col">${esc(t('stat.criterion'))}</th><th style="text-align:left;min-width:170px" scope="col">${esc(t('stat.distribution'))}</th>
          <th style="white-space:nowrap" scope="col">${esc(t('stat.moments'))}</th></tr></thead>
          <tbody>${rows}</tbody></table></div></div>`;
    });
    box.innerHTML=html;
    statAiAppend(id,st.evaluations||0);
  }).catch(e=>{
    box.innerHTML=`<div class="muted">⚠ ${esc(e.message)}</div>`;
  });
}
/* ---------------- AI class insight on Stats (2026-10-13) ----------------
   "Avis IA" card at the top of the assignment Stats section:
   POST /api/assignments/{id}/stats-ai → job handle → live SSE
   /api/jobs/{id}/events → done → the saved insight is re-fetched (single
   source of truth: jobs.result_json). The card lives inside #asgd-stats
   (re-rendered fresh every time the Stats section is shown), so its buttons
   get direct listeners after each paint. */
const STATAI={run:null,jobId:null,ctrl:null,nEval:0};
function statAiIdleHtml(id,nEval){
  const off=nEval<=0;
  return `<div class="stat-ai-card">
    <div class="stat-ai-head"><h3>🧠 ${esc(t('stat.ai.title'))}</h3></div>
    <p class="muted" style="font-size:13px;margin:0 0 10px">${esc(t('stat.ai.hint'))}</p>
    <div class="stat-ai-btnrow"><button class="btn sm" id="stat-ai-run" ${off?'disabled':''}>${esc(off?t('stat.ai.none'):t('stat.ai.run'))}</button></div>
  </div>`;
}
function statAiRunningHtml(){
  return `<div class="stat-ai-card">
    <div class="stat-ai-head"><h3>🧠 ${esc(t('stat.ai.title'))}</h3>
      <span class="pill muted">${esc(t('stat.ai.running'))}</span></div>
    <div class="ai-runbox" id="stat-ai-runbox"></div>
    <div class="stat-ai-btnrow"><button class="btn ghost sm" id="stat-ai-cancel">✕ ${esc(t('stat.ai.cancel'))}</button></div>
  </div>`;
}
function statAiDoneHtml(payload,job){
  const p=payload||{};
  const d=p.data||{};
  const pill=d.class_level_pill&&/^[A-C][12]$/.test(d.class_level_pill)?levelPill(d.class_level_pill):'';
  let meta='';
  if(job&&job.finished_at){
    meta=`<div class="stat-ai-meta">${esc(t('stat.ai.at'))} · ${esc(new Date(job.finished_at).toLocaleString())}${job.elapsed_s!=null?' · '+fmtClock(job.elapsed_s):''}</div>`;
  }
  let warns='';
  (p.warnings||[]).forEach(w=>warns+=`<div class="stat-ai-warn">⚠ ${esc(w)}</div>`);
  let body='';
  if(d.class_level)body+=`<div class="stat-ai-sec"><span class="lbl">${esc(t('stat.ai.classLevel'))}</span><p>${esc(d.class_level)}</p></div>`;
  if(d.heterogeneity)body+=`<div class="stat-ai-sec"><span class="lbl">${esc(t('stat.ai.heterogeneity'))}</span><p>${esc(d.heterogeneity)}</p></div>`;
  if((d.what_worked||[]).length)body+=`<div class="stat-ai-sec"><span class="lbl">${esc(t('stat.ai.worked'))}</span><ul class="stat-ai-ul">${d.what_worked.map(x=>`<li>${esc(x)}</li>`).join('')}</ul></div>`;
  if((d.what_caused_problems||[]).length)body+=`<div class="stat-ai-sec"><span class="lbl">${esc(t('stat.ai.problems'))}</span><ul class="stat-ai-ul">${d.what_caused_problems.map(x=>`<li>${esc(x)}</li>`).join('')}</ul></div>`;
  if((d.recommendations||[]).length)body+=`<div class="stat-ai-sec"><span class="lbl">${esc(t('stat.ai.recommendations'))}</span><ul class="stat-ai-ul">${d.recommendations.map(x=>`<li>${esc(x)}</li>`).join('')}</ul></div>`;
  if(d.notes)body+=`<div class="stat-ai-sec"><span class="lbl">${esc(t('stat.ai.notes'))}</span><p class="muted" style="font-size:12.5px">${esc(d.notes)}</p></div>`;
  if(!body&&p.raw)body=`<div class="stat-ai-raw">${esc(p.raw)}</div>`;
  return `<div class="stat-ai-card">
    <div class="stat-ai-head"><h3>🧠 ${esc(t('stat.ai.title'))}</h3>${pill}
      <span style="margin-left:auto;display:flex;gap:6px">
        <button class="btn ghost sm" id="stat-ai-rerun" title="${esc(t('stat.ai.rerunHint'))}">↻ ${esc(t('stat.ai.rerun'))}</button>
        <button class="btn ghost sm" id="stat-ai-del" title="${esc(t('stat.ai.del'))}">🗑</button>
      </span></div>
    ${meta}${warns}${body}
  </div>`;
}
function statAiWire(id){
  const card=$('#asgd-stats .stat-ai-card');if(!card)return;
  const run=card.querySelector('#stat-ai-run');
  if(run)run.onclick=()=>statAiRun(id);
  const rr=card.querySelector('#stat-ai-rerun');
  if(rr)rr.onclick=()=>statAiRun(id);
  const dl=card.querySelector('#stat-ai-del');
  if(dl)dl.onclick=async()=>{
    if(!confirm(t('stat.ai.delConfirm')))return;
    try{await api('/api/assignments/'+id+'/stats-ai',{method:'DELETE'});}
    catch(e){toast('⚠ '+e.message);return;}
    statAiRender(id,'idle');
  };
  const cx=card.querySelector('#stat-ai-cancel');
  if(cx)cx.onclick=()=>{if(STATAI.jobId!=null)api('/api/jobs/'+STATAI.jobId+'/cancel',{method:'POST'}).catch(()=>{});};
}
function statAiRender(id,kind,extra){
  /* Replace the card (create it when absent) in one of its 3 states:
     idle / running / done. kind='done' needs extra={payload,job}. */
  const box=$('#asgd-stats');
  if(!box)return;
  const old=box.querySelector('.stat-ai-card');
  if(old)old.remove();
  if(kind==='running')box.insertAdjacentHTML('afterbegin',statAiRunningHtml());
  else if(kind==='done')box.insertAdjacentHTML('afterbegin',
    statAiDoneHtml((extra||{}).payload,(extra||{}).job));
  else box.insertAdjacentHTML('afterbegin',statAiIdleHtml(id,STATAI.nEval));
  statAiWire(id);
}
function statAiAppend(id,nEval){
  const box=$('#asgd-stats');
  if(!box||box.querySelector('.stat-ai-card'))return;
  STATAI.nEval=nEval;
  if(STATAI.run===id){
    // a run is in progress for this assignment: show the running card, the
    // original SSE stream keeps writing into #stat-ai-runbox.
    statAiRender(id,'running');
    return;
  }
  api('/api/assignments/'+id+'/stats-ai').then(r=>{
    if(STATAI.run===id)return;
    statAiRender(id,'done',{payload:r.result,job:r});
  }).catch(()=>{
    if(STATAI.run===id)return;
    statAiRender(id,'idle');
  });
}
function statAiRun(id){
  if(STATAI.run!=null)return;
  STATAI.run=id;STATAI.jobId=null;
  statAiRender(id,'running');
  api('/api/assignments/'+id+'/stats-ai',{method:'POST',body:JSON.stringify({ui_language:LANG})})
    .then(handle=>{STATAI.jobId=handle.job_id;statAiFollow(id,handle.job_id);})
    .catch(e=>{
      STATAI.run=null;
      statAiRender(id,'idle');
      toast('⚠ '+e.message);
    });
}
function statAiFollow(id,jobId){
  const ctrl=new AbortController();STATAI.ctrl=ctrl;
  fetch(`/api/jobs/${jobId}/events`,{signal:ctrl.signal})
    .then(res=>res.body.getReader())
    .then(reader=>{
      const dec=new TextDecoder();let buf='';
      return (function step(){reader.read().then(({value,done:dn})=>{
        if(dn)return;
        buf+=dec.decode(value,{stream:true});
        let i;
        while((i=buf.indexOf('\n\n'))>=0){
          const chunk=buf.slice(0,i);buf=buf.slice(i+2);
          const lines=chunk.split('\n');
          const ev=lines.find(l=>l.startsWith('event:'))?.slice(6).trim()||'message';
          const data=lines.filter(l=>l.startsWith('data:')).map(l=>l.slice(5)).join('\n');
          let d;try{d=JSON.parse(data)}catch(e){continue}
          if(ev==='token'){
            const rb=$('#stat-ai-runbox');
            if(rb){rb.textContent+=d.t;rb.scrollTop=rb.scrollHeight;}
          }
          else if(ev==='done'||ev==='cancelled'||ev==='error'){
            STATAI.run=null;STATAI.jobId=null;STATAI.ctrl=null;
            const stillHere=$('#asgd-stats')&&$('#asgd-stats').dataset.for===String(id);
            if(ev==='done'&&stillHere){
              // re-fetch the SAVED insight (jobs.result_json) — single source
              // of truth, and it carries finished_at/elapsed.
              api('/api/assignments/'+id+'/stats-ai')
                .then(r=>statAiRender(id,'done',{payload:r.result,job:r}))
                .catch(()=>statAiRender(id,'idle'));
            }else if(stillHere){
              if(ev==='error')toast('⚠ '+(d.error||t('stat.ai.runFailed')));
              if(ev==='cancelled')toast(t('stat.ai.cancelled'));
              statAiRender(id,'idle');
            }
            return;
          }
        }
        step();}).catch(e=>{
          if(e.name!=='AbortError'){
            const rb=$('#stat-ai-runbox');
            if(rb)rb.textContent='✕ '+e.message;
          }
        });})();
    })
    .catch(e=>{if(e.name!=='AbortError'){
      STATAI.run=null;statAiRender(id,'idle');
    }});
}
function closeAssignmentDetail(){asgnDocxStopPoll();$('#assignment-detail-overlay').classList.add('hide');TDB=null;}
/* assignment editor modal (create / edit) — shared by "New task", the ✎ row button
   and the "Edit" button inside the details modal */
function openAssignmentEditor(id){
  const ov=$('#assignment-edit-overlay');
  if(id!=null){
    const x=ASSIGNMENTS.find(z=>String(z.id)===String(id));
    if(!x)return;
    asgnEditId=x.id;
    $('#asg-name').value=x.name||'';
    $('#asg-target').value=x.target_level||'';
    ASG_TYPEVAL.skill=x.skill||'';
    ASG_TYPEVAL.kind=x.kind||'';
    ASG_TYPEVAL.note_track=x.note_track||'';
    ASG_TYPEVAL.note_classe=x.note_classe||'';
    /* Phase 2.5 lots: pre-fill the lots editor from the subject's lots (or
       the derived fallback), paint the lot cards with the stored
       thumbnails (Bug 4), and let the extractor's suggested roles pre-fill
       any lot the teacher left untagged. The lot typed text owns the block
       text end-to-end (the legacy base columns are round-tripped through
       the derived lots at read time, so nothing is lost on the first
       lots save). */
    asgnLotsFromAssignment(x);
    asgnLotsRepaint();
    asgnLotsApplySuggestions(x.id);
    $('#asg-edit-note').classList.remove('hide');
    $('#asg-add').textContent=t('assignments.editBtn');
    $('#asg-edit-title').textContent=t('assignments.editTitle');
  }else{
    asgnEditId=null;
    $('#asg-name').value='';$('#asg-target').value='';
    ASG_TYPEVAL.skill='';ASG_TYPEVAL.kind='';
    ASG_TYPEVAL.note_track='';ASG_TYPEVAL.note_classe='';
    asgnLotsReset();
    asgnLotsRepaint();
    $('#asg-edit-note').classList.add('hide');
    $('#asg-add').textContent=t('assignments.addBtn');
    $('#asg-edit-title').textContent=t('assignments.add');
  }
  syncLvlCarousels();paintTypePills();
  if(TDB){closeAssignmentDetail();}
  ov.classList.remove('hide');
  $('#asg-name').focus();$('#asg-name').select();
}
function closeAssignmentEditor(){$('#assignment-edit-overlay').classList.add('hide');}
$('#asg-new').onclick=()=>openAssignmentEditor(null);
$('#asg-cancel').onclick=closeAssignmentEditor;
$('#assignment-edit-overlay').addEventListener('click',e=>{if(e.target===e.currentTarget)closeAssignmentEditor();});
document.addEventListener('keydown',e=>{
  if(e.key==='Escape'&&!$('#assignment-edit-overlay').classList.contains('hide'))closeAssignmentEditor();});
$('#asgd-close').onclick=closeAssignmentDetail;
$('#assignment-detail-overlay').addEventListener('click',e=>{if(e.target===e.currentTarget)closeAssignmentDetail();});
document.addEventListener('keydown',e=>{
  if(e.key==='Escape'&&!$('#assignment-detail-overlay').classList.contains('hide'))closeAssignmentDetail();});

/* 2026-11-30 (tibo): the Direct/ad-hoc subject creation was REMOVED — creating
   a subject now ALWAYS goes through the shared "Nouveau sujet" modal (the
   evaluator's "Nouveau sujet" dropdown option + the ＋ button, and Préparer >
   Sujets). The modal's #asg-add create path posts the subject, reloads the
   list, selects it in #assignment and calls goEvaluate() — i.e. it lands
   exactly where the old auto-create used to. */

/* ---------------- Phase 2.5 "documents" editor (2026-12-23 lot B, 2026-12-25
   rework feat-assignment-docs) -------------------------------------------
   ONE material zone replaces the three file mfields + the pieces annotation
   section. The teacher's mental model is DOCUMENTS ("I add a document, I
   pick its format, I tag what it is"). Internally the state still uses the
   word "lot" (the backend model / lots_json are untouched) — but each lot is
   now a SINGLE document of exactly ONE format:

     - photo  → an ORDERED batch of page photos (the only multi-file format)
     - pdf    → one PDF file
     - audio  → one audio file
     - text   → typed text, no file

   A document is tagged with its roles (document / instruction / eval_notes),
   optionally with "re-read the original". The teacher may add several
   documents. The backend keeps the classic flat per-file piece list (the
   prompt / cache / media pipeline is untouched — lots_to_pieces flattens
   below the editor).

   State: ASGN_LOTS — an ordered list of documents:
     {id, format, roles:[], re_read, auto_classified, text, files:[...]}
   A file entry:
     {kind, _u, stored:true, name, ref}        a stored file (edit mode)
     {kind, _u, stored:false, file:File}       a pending upload
   Stored files render as thumbnails from /api/files/<name> (Bug 4);
   pending ones from object URLs. On save the client ships the NEW files
   under the fixed multipart parts grouped by the lot's PRIMARY role, the
   keep_*_photos lists (stored names to keep, in the desired order — the
   server APPENDS the new ones instead of replacing) and the `lots`
   annotation, which the backend materialises into lots_json + the synced
   pieces_json. File refs are the deterministic positional ids (dph0 /
   iph0 / dpdf / dau / …) so the doc_extract material fingerprint + the
   form-2 per-piece cache stay stable across cosmetic saves.
   ------------------------------------------------------------------------ */
const _ALOT_FORMATS=['photo','pdf','audio','text'];
let ASGN_LOTS=[];       // editor document state (see the header above)
let _AL_SEQ=0;          // client lot-id counter (continues the stored ids)
let _ALOT_PICK=-1;      // the lot index the shared file inputs target
let _ALOT_PICK_KIND=''; // 'photo' | 'pdf' | 'audio' (the input just clicked)
const _ALOT_URLS=new Map();  // pending-photo _u -> object URL (reused across repaints)
function _alotUid(){return 'u'+Date.now().toString(36)+Math.floor(Math.random()*1e9).toString(36);}
/* resolve a document's format for display: its stored/derived format, or
   derive from content (first file's kind; text-only / empty → 'text').
   Pre-documents data (legacy rows) carries no explicit format, so this keeps
   the UI consistent whether or not it was saved via the documents UI. */
function asgnLotFormat(lot){
  const f=(lot.format||'').toLowerCase();
  if(_ALOT_FORMATS.includes(f))return f;
  for(const fl of lot.files||[]){if(_ALOT_FORMATS.includes(fl.kind))return fl.kind;}
  return 'text';
}
/* the lot's primary role: first of [document, instruction, eval_notes] in
   roles (untagged material is filed as document — matches the backend). */
function asgnLotsPrimary(roles){
  for(const r of ['document','instruction','eval_notes'])if((roles||[]).includes(r))return r;
  return 'document';
}
const AL_ROLE_KEY={document:'asg.roleDoc',instruction:'asg.roleInstr',eval_notes:'asg.roleEval'};
/* the lot's ticked roles as a readable list (document first, then
   instruction, then eval notes) — the card head label shows ALL of them,
   not only the primary one (the primary role is what a NEW file is filed
   under; the label is the list of what the teacher ticked). */
function asgnLotRoleList(lot){
  return ['document','instruction','eval_notes']
    .filter(r=>(lot.roles||[]).includes(r))
    .map(r=>t(AL_ROLE_KEY[r])).join(' + ');
}
/* fresh editor state (the "Nouveau sujet" path). */
function asgnLotsReset(){
  ASGN_LOTS=[];_AL_SEQ=1;_ALOT_PICK=-1;
  for(const [u,url] of _ALOT_URLS){URL.revokeObjectURL(url);_ALOT_URLS.delete(u);}
}
/* pre-fill the lots from the subject row (edit mode). x.lots is always
   present on the GET row (stored lots_json, or DERIVED from pieces/legacy
   columns when the subject was never saved via the lots UI). */
function asgnLotsFromAssignment(x){
  ASGN_LOTS=(x.lots||[]).map(lot=>({
    id:lot.id||('l'+(ASGN_LOTS.length+1)),
    format:(typeof lot.format==='string'&&lot.format)?lot.format:'',
    roles:JSON.parse(JSON.stringify(lot.roles||[])),
    re_read:!!lot.re_read,auto_classified:!!lot.auto_classified,
    text:(typeof lot.text==='string')?lot.text:'',
    files:(lot.files||[]).map(f=>({kind:f.kind,_u:_alotUid(),stored:true,
                                   name:f.name||'',ref:f.ref||''}))
  }));
  _AL_SEQ=Math.max(1,...ASGN_LOTS.map(l=>{
    const m=/^l(\d+)$/.exec(l.id);return m?+m[1]:0;
  }))+1;
  for(const [u,url] of _ALOT_URLS){URL.revokeObjectURL(url);_ALOT_URLS.delete(u);}
  /* legacy round-trip: when the subject was never saved via the lots UI
     (no lots_json) its lots are DERIVED with empty text while the typed
     material lives in the block columns — seed the first lot of each role
     with the column text so the teacher sees it (and keeps it). The save
     merge dedupes, so re-saving unchanged text is a no-op. */
  if(!x.lots_json){
    const base={document:x.document_text||'',instruction:x.instruction||'',
                eval_notes:x.eval_notes||''};
    ['document','instruction','eval_notes'].forEach(r=>{
      if(!base[r])return;
      const lot=ASGN_LOTS.find(l=>asgnLotsPrimary(l.roles)===r);
      if(lot)lot.text=(lot.text?lot.text+'\n\n':'')+base[r];
    });
  }
}
/* repaint the lot cards (safe no-op when the editor DOM is not built). */
function asgnLotsRepaint(){
  const alive=new Set(ASGN_LOTS.flatMap(l=>l.files.map(f=>f._u)));
  for(const [u,url] of _ALOT_URLS){
    if(!alive.has(u)){URL.revokeObjectURL(url);_ALOT_URLS.delete(u);}
  }
  asgnLotsRender();
}
function _alotThumbUrl(f){
  if(f.stored)return '/api/files/'+encodeURIComponent(f.name);
  let u=_ALOT_URLS.get(f._u);
  if(!u){u=URL.createObjectURL(f.file);_ALOT_URLS.set(f._u,u);}
  return u;
}
/* the lightbox source for a lot's PENDING photos (the ones just dropped,
   not yet uploaded). The lightbox ROTATES / CROPS these before submit —
   that is the orientation authority (the backend only bakes the camera's
   EXIF tag at upload; it never re-rotates the pixels). It operates on the
   raw File objects; setFiles writes the edited File back onto the lot entry
   (and drops the cached object URL so the thumbnail re-encodes the new
   file + shows the ↻ / ✂ badge). Stored photos (server files) are NOT
   lightbox-editable here — re-add + edit to change them, which matches the
   pre-lots behaviour (only the pending selection was lightbox-able). */
function asgnLotLbSrc(lot){
  const pend=()=>lot.files.map((f,i)=>(!f.stored&&f.kind==='photo')?i:-1)
    .filter(i=>i>=0);
  return {
    getFiles:()=>{const m=pend();return m.map(i=>lot.files[i].file);},
    setFiles:a=>{
      const m=pend();
      a.forEach((f,k)=>{
        const li=m[k];if(li<0)return;
        const e=lot.files[li];
        if(e.file!==f){
          const old=_ALOT_URLS.get(e._u);
          if(old)URL.revokeObjectURL(old);
          _ALOT_URLS.delete(e._u);   /* next render re-encodes the new file */
          e.file=f;
        }
      });
      asgnLotsRepaint();
    },
  };
}
function asgnLotsRender(){
  const host=$('#asg-lots');if(!host)return;
  if(!ASGN_LOTS.length){
    host.innerHTML=`<div class="alot-none muted">${esc(t('asg.lotEmpty'))}</div>`;
    return;
  }
  host.innerHTML=ASGN_LOTS.map(asgnLotCard).join('');
}
function asgnLotCard(lot,li){
  const fmt=asgnLotFormat(lot);
  const isText=fmt==='text';
  /* one document = ONE content (tibo's spec): the photo/PDF/audio formats
     carry the file field ONLY, the text format carries the typed-text block
     ONLY — never both. */
  const fmtFiles=lot.files.filter(f=>f.kind===fmt);
  const hasContent=isText?((lot.text||'').trim().length>0):fmtFiles.length>0;
  const hasRoles=lot.roles.length>0;
  const fmtIcon=({photo:'📷',pdf:'📄',audio:'🎧',text:'✍️'})[fmt];
  /* FORMAT PICKER — one document, one format. The icons are self-explanatory
     (tibo: no label needed on the pick buttons). photo = the multi-file
     format (ordered batch); pdf / audio = single file; text = no file. */
  const fmtPick=_ALOT_FORMATS.map(f=>
    `<button class="al-fmt${f===fmt?' on':''}" data-act="fmt" data-fmt="${f}"
      title="${esc(t(({photo:'asg.fmtPhoto',pdf:'asg.fmtPdf',
      audio:'asg.fmtAudio',text:'asg.fmtText'})[f]))}">${({
      photo:'📷',pdf:'📄',audio:'🎧',text:'✍️'})[f]}</button>`).join('');
  const textPreview=(lot.text||'').trim();
  const head=[
    `<span class="al-icon">${fmtIcon}</span>`,
    hasContent
      ?(isText
        ?`<span class="al-count" title="${esc(textPreview)}">`
          +esc(textPreview.length>60?textPreview.slice(0,60)+'…':textPreview)+`</span>`
        :`<span class="al-count" title="${esc(fmtFiles.map(f=>f.name||f.file.name).join(', '))}">`
          +esc(fmtFiles.map(f=>f.name||f.file.name)[0]||'')
          +(fmtFiles.length>1?` +${fmtFiles.length-1}`:'')
          +`</span>`)
      :`<span class="al-count muted">${esc(t('asg.docNoContent'))}</span>`,
    hasRoles?`<span class="al-primary" title="${esc(asgnLotRoleList(lot))}">${esc(t('asg.lotPrimary'))} ${esc(asgnLotRoleList(lot))}</span>`:'',
    lot.auto_classified&&hasRoles
      ?`<span class="al-badge" title="${esc(t('asg.autoclass'))}">${esc(t('asg.autoclass'))}</span>`:'',
    `<span class="al-norole warn">${esc(t('asg.noRoleWarn'))}</span>`,
    `<button class="btn ghost sm al-del" data-act="del-lot" title="${esc(t('asg.lotRemove'))}">✕</button>`
  ];
  /* file area, per the chosen format (ONLY for the file formats):
     - photo  : a dashed CLICKABLE drop-zone (the evaluator's copy-photo
       pattern: click the box → picker, ordered thumbnails below)
     - pdf    : a dashed clickable drop-zone + a single-file chip (×)
     - audio  : a dashed clickable drop-zone + a single-file chip (×)
     Clicking the drop-zone adds (photos: appended in order / pdf+audio:
     replaces). No separate add button — the zone IS the affordance. */
  const pendIdx=lot.files.filter(f=>!f.stored&&f.kind==='photo');
  const thumbs=lot.files.filter(f=>f.kind==='photo').map(f=>{
    const idx=lot.files.indexOf(f);
    const name=f.stored?f.name:f.file.name;
    const pending=!f.stored;
    const lb=pending?pendIdx.indexOf(f):-1;
    return `<div class="al-thumb" title="${esc(name)}">
      <img src="${_alotThumbUrl(f)}" alt="${idx+1}"${pending?` data-lb="${lb}"`:''}>
      <span class="al-idx">${idx+1}</span>
      ${(f.file&&f.file._rot)?`<span class="rot-badge" title="${esc(t('an.lbRot90'))}">↻</span>`:''}
      ${(f.file&&f.file._crop)?`<span class="crop-badge" title="${esc(t('an.lbCrop'))}">✂</span>`:''}
      <button data-act="del-file" data-fi="${idx}" title="${esc(t('asg.lotFileRemove'))}">×</button>
      <button class="mv" data-act="prev-file" data-fi="${idx}" title="${esc(t('an.phPrev'))}" ${idx===0?'disabled':''}>‹</button>
      <button class="mv" data-act="next-file" data-fi="${idx}" title="${esc(t('an.phNext'))}" ${idx===lot.files.length-1?'disabled':''}>›</button></div>`;
  }).join('');
  const singleFile=lot.files.find(f=>f.kind===fmt);
  const chip=singleFile?`<div class="al-file" title="${esc(singleFile.stored?singleFile.name:singleFile.file.name)}">
    ${fmt==='pdf'?'📄':'🎧'} ${esc(singleFile.stored?singleFile.name:singleFile.file.name)}
    <button data-act="del-file" data-fi="${lot.files.indexOf(singleFile)}" title="${esc(t('asg.lotFileRemove'))}">×</button></div>`:'';
  let body='';
  if(fmt==='photo'){
    body=`<div class="al-drop" data-act="add-photo">
      <b>📷 ${esc(t('asg.lotDrop'))}</b></div>`
      +(thumbs?`<div class="al-thumbs">${thumbs}</div>`:'');
  }else if(fmt==='pdf'||fmt==='audio'){
    body=`<div class="al-drop" data-act="add-${fmt}">
      <b>${fmt==='pdf'?'📄':'🎧'} ${esc(t(fmt==='pdf'?'asg.fmtPdf':'asg.fmtAudio'))}</b></div>`
      +chip;
  }
  const rr=fmt!=='text'
    ?`<label class="al-rr" title="${esc(t('asg.rereadHint'))}"><input type="checkbox" data-rr ${lot.re_read?'checked':''}> ${esc(t('asg.reread'))}</label>`
    :'';
  const tags=['document','instruction','eval_notes'].map(r=>
    `<label class="al-role"><input type="checkbox" data-role="${r}" ${lot.roles.includes(r)?'checked':''}> ${esc(t(AL_ROLE_KEY[r]))}</label>`
  ).join('')
    +rr;
  /* typed-text block: ONLY for the text format (the other formats carry a
     file, never both). Legacy lots that kept a typed text under a file
     format still ship their text on save (state-only, not re-displayed). */
  const textBlk=isText
    ?`<div class="al-text">
      <textarea data-act="text" rows="3" placeholder="${esc(t('asg.lotText'))}">${esc(lot.text)}</textarea>
      <div class="muted al-hint">${esc(t('asg.lotTextHint'))}</div>
    </div>`
    :'';
  return `<div class="alot${(!hasRoles&&hasContent)?' alot-empty':''}" data-alot="${li}">
    <div class="al-head">${head.join('')}</div>
    <div class="al-fmts">${fmtPick}</div>
    ${isText?'':`<div class="al-files">${body}</div>`}
    <div class="al-tags">${tags}</div>
    ${textBlk}</div>`;
}
/* add a blank document — PHOTO is the default format (tibo: photo copies
   are the common case; the teacher can switch to pdf / audio / text on the
   card). */
function asgnLotsAddLot(){
  ASGN_LOTS.push({id:'l'+_AL_SEQ++,format:'photo',roles:[],re_read:false,
                  auto_classified:false,text:'',files:[]});
  asgnLotsRepaint();
}
/* Phase 2 auto-classification: when the teacher opens a subject whose lots
   are still UNTAGGED and the doc_extract job left a suggested-roles report,
   pre-fill the lot's role checkboxes + flag it "classified by the AI"
   (advisory — the teacher can untick; the badge stays until they touch it).
   suggested_roles is keyed by the flat piece ref (dph0 / iph0 / …); each lot
   file carries that ref, so the lot inherits the union of its files' roles.
   Fetched lazily from the status endpoint (the job's result is not part of
   the assignment row). */
async function asgnLotsApplySuggestions(asgnId){
  let st;
  try{st=await api('/api/assignments/'+asgnId+'/doc-extract');}
  catch(e){return;}
  const sr=st.suggested_roles||{};
  const refLot={};
  ASGN_LOTS.forEach(l=>l.files.forEach(f=>{if(f.ref)refLot[f.ref]=l;}));
  let changed=false;
  Object.keys(sr).forEach(pid=>{
    const lot=refLot[pid];
    if(!lot||lot.roles.length)return;  /* teacher already routed it */
    const add=(sr[pid]||[]).filter(r=>!lot.roles.includes(r));
    if(!add.length)return;
    lot.roles=lot.roles.concat(add);
    lot.auto_classified=true;
    changed=true;
  });
  if(changed)asgnLotsRepaint();
}
/* build the save payload from the editor state:
   - NEW files under the fixed parts, grouped by the lot's PRIMARY role;
   - keep_*_photos = the STORED photo names the editor still shows, in the
     desired order (the server appends the new uploads; a keep list alone
     reorders / trims the stored column);
   - the `lots` annotation (grouping + roles + re_read + auto_classified +
     text + positional file refs) the backend materialises into lots_json +
     pieces_json. On update an explicit [] clears the annotation. */
function asgnLotsSavePayload(editingId){
  /* WHERE A FILE LIVES:
     - a STORED file stays in its original column (the keep_*_photos lists
       only reorder / trim within a column — a stored photo cannot move to
       another block). Its positional ref is derived from the ORIGINAL ref
       the row gave it (dph0 / iph0 / dpdf / dau / …). The lot's role tags
       still re-route it in the prompt (the flat piece's roles = the lot's
       roles), so untagging/re-tagging a lot keeps working.
     - a NEW file is filed in the lot's PRIMARY role (the one checkbox the
       teacher thinks of when dropping a batch).
     The server's effective column = kept (keep-list order) + new uploads,
     so the positional refs assign the stored files first (editor order =
     keep-list order), then the fresh ones — dph0..dphN line up. */
  const plan={document:{stored:[],fresh:[],pdf:null,audio:null},
              instruction:{stored:[],fresh:[],pdf:null},
              eval_notes:{stored:[],fresh:[],pdf:null}};
  const COL_OF_REF={dph:'document',iph:'instruction',eph:'eval_notes',
                    dpdf:'document',ipdf:'instruction',epdf:'eval_notes',
                    dau:'document'};
  const refCol=ref=>{for(const p in COL_OF_REF){if(ref.startsWith(p))return COL_OF_REF[p];}return null;};
  let dupPdf=false,audioDropped=false;
  const rm={rm_doc_pdf:false,rm_doc_audio:false,rm_instr_pdf:false,rm_eval_pdf:false};
  ASGN_LOTS.forEach(lot=>{
    const pr=asgnLotsPrimary(lot.roles);
    const fmt=asgnLotFormat(lot);
    lot.files.forEach(f=>{
      if(f.kind!==fmt)return;   /* only the chosen format's files ship —
                                   files of a previous format (legacy
                                   mixed-content lots) stay orphaned and are
                                   not re-sent under the new format */
      if(f.stored){
        const c=refCol(f.ref);
        if(!c)return;                       /* foreign ref — do not ship */
        if(f.kind==='photo'){plan[c].stored.push(f);}
        else if(f.kind==='pdf'){plan[c].pdf=f;}
        else if(f.kind==='audio'){plan.document.audio=f;}
      }else if(f.kind==='photo'){
        plan[pr].fresh.push(f);
      }else if(f.kind==='pdf'){
        if(plan[pr].pdf)dupPdf=true;        /* one PDF per block — keep first */
        else plan[pr].pdf=f;
      }else if(f.kind==='audio'){
        /* the audio column is document-only (it is transcribed into the
           document text): route it to the document block; a single slot,
           so a second audio (or one filed under another block) is dropped
           with a warning. */
        if(pr==='document'&&!plan.document.audio){plan.document.audio=f;}
        else audioDropped=true;
      }
    });
  });
  /* positional refs: stored (editor order = keep-list order) then fresh. */
  const PREFIX={document:'dph',instruction:'iph',eval_notes:'eph'};
  const PDFREF={document:'dpdf',instruction:'ipdf',eval_notes:'epdf'};
  const refs={};const usedRefs=new Set();
  ['document','instruction','eval_notes'].forEach(r=>{
    let i=0;
    plan[r].stored.forEach(f=>{refs[f._u]=PREFIX[r]+(i++);usedRefs.add(refs[f._u]);});
    plan[r].fresh.forEach(f=>{refs[f._u]=PREFIX[r]+(i++);usedRefs.add(refs[f._u]);});
    if(plan[r].pdf){refs[plan[r].pdf._u]=PDFREF[r];usedRefs.add(PDFREF[r]);}
  });
  if(plan.document.audio){refs[plan.document.audio._u]='dau';usedRefs.add('dau');}
  /* a stored pdf/audio that no longer has a ref was dropped by the editor
     (or replaced by a new upload of the same block) -> ship its rm_* flag
     so the server removes the orphaned file. Photos need no rm flag: a
     stored photo absent from the keep list is trimmed by the server. */
  const row=(editingId!=null)
    ?ASSIGNMENTS.find(z=>String(z.id)===String(editingId)):null;
  if(row){
    if(row.document_pdf_name&&!usedRefs.has('dpdf'))rm.rm_doc_pdf=true;
    if(row.instruction_pdf_name&&!usedRefs.has('ipdf'))rm.rm_instr_pdf=true;
    if(row.eval_notes_pdf_name&&!usedRefs.has('epdf'))rm.rm_eval_pdf=true;
    if(row.document_audio_name&&!usedRefs.has('dau'))rm.rm_doc_audio=true;
  }
  const lotsAnn=ASGN_LOTS.map(lot=>({
    id:lot.id,format:asgnLotFormat(lot),roles:lot.roles.slice(),
    re_read:!!lot.re_read,
    auto_classified:!!lot.auto_classified,text:lot.text||'',
    files:lot.files.filter(f=>refs[f._u]).map(f=>({ref:refs[f._u]}))
  }));
  const parts={
    doc_photos:plan.document.fresh.map(f=>f.file),
    instruction_photos:plan.instruction.fresh.map(f=>f.file),
    eval_notes_photos:plan.eval_notes.fresh.map(f=>f.file),
    doc_pdf:plan.document.pdf&&!plan.document.pdf.stored?plan.document.pdf.file:null,
    instruction_pdf:plan.instruction.pdf&&!plan.instruction.pdf.stored?plan.instruction.pdf.file:null,
    eval_notes_pdf:plan.eval_notes.pdf&&!plan.eval_notes.pdf.stored?plan.eval_notes.pdf.file:null,
    doc_audio:plan.document.audio&&!plan.document.audio.stored?plan.document.audio.file:null,
    keep_doc_photos:JSON.stringify(plan.document.stored.map(f=>f.name)),
    keep_instr_photos:JSON.stringify(plan.instruction.stored.map(f=>f.name)),
    keep_eval_photos:JSON.stringify(plan.eval_notes.stored.map(f=>f.name)),
    rm};
  if(dupPdf)toast(t('asg.lotPdfDup'),4000);
  if(audioDropped)toast(t('asg.lotAudioDoc'),4000);
  return {lotsAnn,parts};
}
/* one-time wiring of the lots zone: delegated click / change / input on
   #asg-lots-wrap + the shared file inputs + the "add lot" button. */
(function asgnLotsWire(){
  const wrap=$('#asg-lots-wrap');if(!wrap)return;
  /* the shared file inputs are created here (hidden) so the card buttons
     never need per-lot DOM ids. */
  const inpP=document.createElement('input');inpP.type='file';
  inpP.accept='image/*';inpP.multiple=true;inpP.className='hide';
  const inpF=document.createElement('input');inpF.type='file';
  inpF.accept='application/pdf,.pdf';inpF.className='hide';
  const inpA=document.createElement('input');inpA.type='file';
  inpA.accept='audio/*,video/mp4';inpA.className='hide';
  wrap.appendChild(inpP);wrap.appendChild(inpF);wrap.appendChild(inpA);
  /* drag & drop onto a document's drop-zone (delegated — the cards are
     re-rendered on every paint, so per-element handlers would be lost).
     Mirrors the evaluator's copy-photo dropzone: .over highlight on hover,
     files appended for photos / replaced for pdf + audio. */
  wrap.addEventListener('dragover',e=>{
    const drop=e.target.closest('.al-drop');
    if(!drop)return;
    e.preventDefault();drop.classList.add('over');
  });
  wrap.addEventListener('dragleave',e=>{
    const drop=e.target.closest('.al-drop');
    if(drop)drop.classList.remove('over');
  });
  wrap.addEventListener('drop',e=>{
    const drop=e.target.closest('.al-drop');
    if(!drop)return;
    e.preventDefault();drop.classList.remove('over');
    const card=drop.closest('.alot');if(!card)return;
    const lot=ASGN_LOTS[+card.dataset.alot];if(!lot)return;
    const fmt=asgnLotFormat(lot);
    const files=[...e.dataTransfer.files];
    if(fmt==='photo'){
      const imgs=files.filter(f=>
        /^(image\/(png|jpe?g|webp|gif|bmp|tiff?|heic))$/i.test(f.type));
      if(!imgs.length)return;
      imgs.forEach(f=>lot.files.push({kind:'photo',_u:_alotUid(),stored:false,file:f}));
    }else if(fmt==='pdf'){
      const pdf=files.find(f=>f.type==='application/pdf'||/\.pdf$/i.test(f.name));
      if(!pdf)return;
      lot.files=lot.files.filter(f=>f.kind!=='pdf');
      lot.files.push({kind:'pdf',_u:_alotUid(),stored:false,file:pdf});
    }else if(fmt==='audio'){
      const aud=files.find(f=>/^(audio|video)\/.*/.test(f.type));
      if(!aud)return;
      lot.files=lot.files.filter(f=>f.kind!=='audio');
      lot.files.push({kind:'audio',_u:_alotUid(),stored:false,file:aud});
    }else return;
    asgnLotsRepaint();
  });
  wrap.addEventListener('click',e=>{
    /* click on a PENDING photo's image → the lightbox (rotate / crop before
       submit; the ×/‹/› buttons are <button>s, never the <img>, so they
       keep their own handlers). */
    const lbImg=e.target.closest('.al-thumb img[data-lb]');
    if(lbImg){
      const card=e.target.closest('.alot');if(!card)return;
      const lot=ASGN_LOTS[+card.dataset.alot];
      if(lot)lbOpen(asgnLotLbSrc(lot),+lbImg.dataset.lb);
      return;
    }
    const card=e.target.closest('.alot');if(!card)return;
    const li=+card.dataset.alot;const lot=ASGN_LOTS[li];if(!lot)return;
    const b=e.target.closest('[data-act]');if(!b||b.disabled)return;
    const fi=b.dataset.fi!=null?+b.dataset.fi:null;
    switch(b.dataset.act){
      case 'del-lot':ASGN_LOTS.splice(li,1);asgnLotsRepaint();break;
      case 'del-file':lot.files.splice(fi,1);asgnLotsRepaint();break;
      case 'prev-file':{
        const a=lot.files.splice(fi,1);
        lot.files.splice(fi-1,0,a[0]);asgnLotsRepaint();break;}
      case 'next-file':{
        const a=lot.files.splice(fi,1);
        lot.files.splice(fi+1,0,a[0]);asgnLotsRepaint();break;}
      case 'fmt':{
        /* FORMAT SWITCH — one document, one format. The files of the
           previous format are DROPPED (the document is now of the new
           format; the typed text + roles + re-read are kept). Switching
           to a file format starts with an empty file area. */
        const nf=b.dataset.fmt;
        if(nf&&nf!==asgnLotFormat(lot)&&_ALOT_FORMATS.includes(nf)){
          lot.format=nf;
          lot.files=[];
          asgnLotsRepaint();   /* repaint revokes the dead object URLs */
        }
        break;}
      case 'add-photo':_ALOT_PICK=li;_ALOT_PICK_KIND='photo';inpP.click();break;
      case 'add-pdf':_ALOT_PICK=li;_ALOT_PICK_KIND='pdf';inpF.click();break;
      case 'add-audio':_ALOT_PICK=li;_ALOT_PICK_KIND='audio';inpA.click();break;
    }
  });
  wrap.addEventListener('change',e=>{
    const card=e.target.closest('.alot');if(!card)return;
    const lot=ASGN_LOTS[+card.dataset.alot];if(!lot)return;
    if(e.target.dataset.role){
      lot.roles=[...card.querySelectorAll('[data-role]:checked')]
        .map(c=>c.dataset.role);
      lot.auto_classified=false;
      asgnLotsRepaint();
    }else if(e.target.hasAttribute('data-rr')){
      lot.re_read=e.target.checked;
      asgnLotsRepaint();
    }
  });
  wrap.addEventListener('input',e=>{
    if(e.target.dataset.act!=='text')return;
    const card=e.target.closest('.alot');if(!card)return;
    const lot=ASGN_LOTS[+card.dataset.alot];
    if(lot)lot.text=e.target.value;   /* state only — no repaint per keystroke */
  });
  const onPick=(inp,kind)=>{
    inp.onchange=()=>{
      const lot=ASGN_LOTS[_ALOT_PICK];
      if(!lot){inp.value='';return;}
      let files=[...inp.files];
      if(kind==='photo')files=files.filter(f=>
        /^(image\/(png|jpe?g|webp|gif|bmp|tiff?|heic))$/i.test(f.type));
      else if(kind==='pdf')files=files.filter(f=>
        f.type==='application/pdf'||/\.pdf$/i.test(f.name));
      else files=files.filter(f=>/^(audio|video)\//.test(f.type));
      if(!files.length){inp.value='';return;}
      if(kind!=='photo'){
        /* one pdf / one audio per lot: a new one REPLACES the existing one */
        lot.files=lot.files.filter(f=>f.kind!==kind);
        files=files.slice(0,1);
      }
      files.forEach(f=>lot.files.push({kind,_u:_alotUid(),stored:false,file:f}));
      inp.value='';
      asgnLotsRepaint();
    };
  };
  onPick(inpP,'photo');onPick(inpF,'pdf');onPick(inpA,'audio');
  const addBtn=$('#asg-lots-add');
  if(addBtn)addBtn.addEventListener('click',asgnLotsAddLot);
})();

$('#asg-add').onclick=async()=>{
  const nm=$('#asg-name').value.trim();
  if(!nm)return;
  const editingId=asgnEditId;
  const fields={name:nm,description:'',
    target_level:$('#asg-target').value||'',
    skill:ASG_TYPEVAL.skill||'',
    kind:ASG_TYPEVAL.kind||'',
    note_track:ASG_TYPEVAL.note_track||'',
    note_classe:ASG_TYPEVAL.note_classe||'',
    /* the block text is owned by the lots (the old three textareas are gone);
       the lot typed texts are merged into the columns server-side. */
    instruction:'',doc_text:'',eval_notes:''};
  const {lotsAnn,parts}=asgnLotsSavePayload(editingId);
  const appendParts=fd=>{
    if(parts.doc_pdf)fd.append('doc_pdf',parts.doc_pdf);
    parts.doc_photos.forEach(f=>fd.append('doc_photos',f));
    if(parts.doc_audio)fd.append('doc_audio',parts.doc_audio);
    if(parts.instruction_pdf)fd.append('instruction_pdf',parts.instruction_pdf);
    parts.instruction_photos.forEach(f=>fd.append('instruction_photos',f));
    if(parts.eval_notes_pdf)fd.append('eval_notes_pdf',parts.eval_notes_pdf);
    parts.eval_notes_photos.forEach(f=>fd.append('eval_notes_photos',f));
  };
  try{
    if(asgnEditId){
      const fd=new FormData();
      Object.entries(fields).forEach(([k,v])=>fd.append(k,v));
      appendParts(fd);
      /* Phase 2.5 lots: keep_*_photos (the stored photos still shown, in
         the desired order — the server APPENDS the new uploads), the lots
         annotation (materialised into lots_json + the synced pieces_json),
         and rm_* for the stored pdf/audio no longer referenced. */
      fd.append('keep_doc_photos',parts.keep_doc_photos);
      fd.append('keep_instr_photos',parts.keep_instr_photos);
      fd.append('keep_eval_photos',parts.keep_eval_photos);
      if(parts.rm.rm_doc_pdf)fd.append('rm_doc_pdf','true');
      if(parts.rm.rm_doc_audio)fd.append('rm_doc_audio','true');
      if(parts.rm.rm_instr_pdf)fd.append('rm_instr_pdf','true');
      if(parts.rm.rm_eval_pdf)fd.append('rm_eval_pdf','true');
      fd.append('lots',JSON.stringify(lotsAnn));
      await api('/api/assignments/'+asgnEditId,{method:'PUT',body:fd});
      asgnEditId=null;$('#asg-add').textContent=t('assignments.addBtn');
      asgnLotsReset();
      $('#asg-name').value='';$('#asg-target').value='';
      ASG_TYPEVAL.skill='';ASG_TYPEVAL.kind='';
      ASG_TYPEVAL.note_track='';ASG_TYPEVAL.note_classe='';
      $('#asg-edit-note').classList.add('hide');
      toast('✓');
    }else{
      const fd=new FormData();
      Object.entries(fields).forEach(([k,v])=>fd.append(k,v));
      appendParts(fd);
      /* Phase 2.5 lots: ship the lots annotation (the backend materialises
         it against this save's file columns). */
      fd.append('lots',JSON.stringify(lotsAnn));
      const x=await api('/api/assignments',{method:'POST',body:fd});
      asgnLotsReset();
      $('#asg-name').value='';$('#asg-target').value='';
      ASG_TYPEVAL.skill='';ASG_TYPEVAL.kind='';
      ASG_TYPEVAL.note_track='';ASG_TYPEVAL.note_classe='';
      /* await the list refresh BEFORE pointing #assignment at the new row:
         loadAssignments rebuilds the select's options, so setting .value on
         the stale (pre-create) option set silently no-ops. */
      await loadAssignments();loadHistory();closeAssignmentEditor();
      /* new assignment -> straight into the evaluator with it selected */
      $('#assignment').value=String(x.id);syncAssignmentForm();
      goEvaluate();
      return;
    }
    /* await the list refresh BEFORE closing: openAssignmentEditor reads the
       in-memory ASSIGNMENTS array, so a re-open of the editor right after an
       edit-save would otherwise pre-fill from the STALE row (e.g. the photo
       column before this save's keep-append landed). */
    await loadAssignments();loadHistory();closeAssignmentEditor();
    /* the evaluator may still have the edited assignment selected: re-sync it
       so a changed channel/type re-points the rubric + card 3 panel. */
    if(editingId&&$('#assignment').value===String(editingId))syncAssignmentForm();
  }catch(err){toast('Save failed: '+err.message,5000);}
};


/* ---------------- 2026-11-28 evaluator accordion (replaces P1.1 stepper) ----------------
   The 4 steps ARE the form: one step is open at a time, the others show
   their label only (the global plan stays visible at all times). Progression
   is FORCED 1→4: the active step is remembered in localStorage
   ('babelgrade-wiz-step'), the open panel reopens on re-entry.
   2026-11-28 (round 4, tibo): NO auto-advance / auto-close — filling a step
   NEVER closes it; ONLY the Next / Previous buttons and the chevron toggle
   open or close a section, and a filled (.done) section stays freely
   re-openable (the round-2 auto-advance bounced the teacher out of a step
   the instant it became filled: one typed char closed the whole section,
   selecting a subject kicked out of step 1, and re-clicking a .done header
   bounced to the next step). No panel is ever removed from the DOM — the
   P0.5 run guards, the required-field flashes and the a11y label
   associations keep working on every panel; _reqFlash() re-opens the panel
   it flashes. States: .done = filled (✓) · .cur = active step · .open =
   expanded. */
const WIZ_PANELS=['#what-panel','#who-panel','#work-panel'];
/* 2026-11-28 round 2 (mobile feedback): the open step may now be 0 (every
   panel closed — the chevron is a true toggle), step 1 counts as filled
   when the ad-hoc subject title is entered (Direct mode), and the CTA band
   below the accordion stays hidden (.cta-waiting) until all 4 steps are
   filled. The persisted open step is the ONLY source of truth for which
   panel is open — wizSync no longer force-reopens it (that was the chevron
   bug: every scroll/resize tick re-opened the persisted step). */
function wizStep(){const n=parseInt(localStorage.getItem('babelgrade-wiz-step'),10);
  return(n>=0&&n<=3)?n:1;}   /* 2026-12-09: 3 steps (was 4) — old "4" clamps */
function wizSaveStep(n){try{localStorage.setItem('babelgrade-wiz-step',String(n));}catch(_){}}
function wizFilled(){
  /* Filled = an input that actually feeds the analysis (3 steps since
     2026-12-09):
     1 a subject selected ("Nouveau sujet" = empty = NOT filled) AND a
       rubric picked — the grid lives in step 1 now ("Sujet et grille") ·
     2 a student OR a target level the teacher EXPLICITLY set. The level
       auto-INHERITED from a subject does NOT count on its own — 2026-12-05
       (tibo): picking a subject that carries a target level marked this step
       green with no student selected, which looked stuck/wrong (it only became
       visible on refresh because mobile Safari/Chrome restore the subject
       select on reload, re-applying the inherited level). The inherited level
       is still shown in the "Niveau cible … (hérité du sujet)" pill; it just
       no longer flips the .done badge / CTA gate by itself. ·
     3 work (text/photo or audio). */
  const student=$('#student').value!=='';
  const explicitLevel=
    ($('#assignment').value===''&&$('#target-level').value!=='')    /* no subject: the plain "target level" carousel was set */
    ||($('#lvl-override').checked&&$('#target-override').value!==''); /* subject: a specific (override) level was chosen */
  return[
    /* step 1 = subject + rubric ("Sujet et grille", 2026-12-09) */
    $('#assignment').value!==''&&!!$('#rubric').value,
    /* 2026-12-06 lot D: in a batch session the student is deliberately
       UNKNOWN (the AI links it afterwards) — step 2 is "filled" without a
       student. Outside batch mode the old rule stands: an explicit student
       or an explicit target level. The INHERITED level never counts. */
    (typeof batchActive==='function'&&batchActive())||student||explicitLevel,
    KIND==='oral'?!!currentAudio:($('#written-text').value.trim()!==''||currenasgnFiles.length>0||!!currentCopyPdf),
  ];
}
function wizOpen(n,scroll){
  if(n<0)n=0;if(n>3)n=3;   /* n=0 = every panel closed */
  /* 2026-12-11 (tibo): an explicit step open/click lifts the run collapse —
     otherwise the next repaint (scroll/resize tick) would re-collapse it and
     the teacher could never open a step to edit during a run. */
  if(_wizForceClosed&&n!==0){_wizForceClosed=false;}
  wizSaveStep(n);
  const p=n?$(WIZ_PANELS[n-1]):null;
  /* scroll-margin-top (CSS) clears the sticky header + sticky .wz-steps, so
     block:'start' lands the panel just under the plan. */
  if(p&&scroll)p.scrollIntoView({behavior:'smooth',block:'start'});
  wizSync();
}
function wizSync(){
  if(!$('#view-analyze')||$('#view-analyze').classList.contains('hide'))return;
  /* display-only: open/cur + badges + hints + the CTA band. */
  const n=_wizForceClosed?0:wizStep();
  const filled=wizFilled();
  $$('.acc-item').forEach((it,i)=>{
    const on=(i+1)===n;
    it.classList.toggle('open',on);
    it.classList.toggle('cur',on);
    it.classList.toggle('done',filled[i]);
    const hd=it.querySelector('.acc-hd');if(hd)hd.setAttribute('aria-expanded',on?'true':'false');
    const hint=it.querySelector('[data-wz-hint]');
    if(hint)hint.textContent=on?t('wz.of').replace('{a}',String(i+1)).replace('{b}','3'):'';
  });
  /* the CTA band is only useful once the 4 steps are filled — hidden while
     not (.cta-waiting). The run guards stay authoritative either way.
     2026-12-06 (tibo mobile): inside a batch session the band must NEVER hide
     — after each filing the media is remised, step 3 goes unfilled, and the
     "Ajouter au lot" CTA would vanish mid-batch (on mobile, where it is the
     only reachable copy of the button, the teacher is stuck: "l'interface ne
     me permet plus de cliquer"). The work guard still rejects an empty
     filing (an.missingWorkWritten flash); the band just stays put. */
  const inBatch=(typeof batchActive==='function'&&batchActive());
  const bar=$('#view-analyze .card.an-actions');
  if(bar)bar.classList.toggle('cta-waiting',!inBatch&&!filled.every(Boolean));
}
/* 2026-12-05 (tibo): wizInit is called on EVERY evaluator re-entry
   (_evaluatorEnter → ui-nav.js), but it MUST attach its listeners only ONCE.
   The old code re-added a new delegated click handler + 2 input listeners +
   a MutationObserver on #view-analyze on each re-entry; anonymous arrows are
   never deduped by addEventListener, so after one round-trip through the
   radial menu (home → Évaluer > Sur sujet) TWO identical click handlers fired
   per tap: the chevron toggle ran open→close and no accordion step would open
   again (the persisted wiz-step state looked "stuck"). The handlers are
   delegated on #view-analyze and survive every view swap / mode-field
   re-render, so attach them once (guarded by the module-level _WIZ_WIRED flag);
   re-entries just re-run wizSync() to repaint the .done/.cur/.open states. */
let _WIZ_WIRED=false;
function wizInit(){
  /* accordion headers: click is a TOGGLE (2026-11-28 round 2) — clicking the
     open step closes it (n=0); clicking a closed step opens it. The header
     listeners are delegated, so they survive mode-field re-renders. */
  if(!_WIZ_WIRED){_WIZ_WIRED=true;
  $('#view-analyze').addEventListener('click',e=>{
    const hd=e.target.closest('.acc-hd');
    if(!hd||!hd.dataset.wzHd)return;
    const want=+hd.dataset.wzHd;
    const target=(wizStep()===want)?0:want;   /* toggle */
    wizOpen(target,false);
    if(target){
      const f=hd.closest('.acc-item').querySelector('input,select,textarea');
      if(f)setTimeout(()=>f.focus({preventScroll:true}),180);
    }
  });
  /* "Next step" buttons: step 2 requires a student before advancing;
     step 3 requires the work to be present. The P0.5 run guards stay
     authoritative — these checks are just earlier feedback.
     "Previous" buttons (M1) go back unconditionally — the way down is
     always open. */
  $('#what-panel .wz-next').onclick=()=>wizOpen(2,true);
  $('#who-panel .wz-next').onclick=()=>{
    /* 2026-12-06 lot D: in a batch session the student is deliberately
       unknown — step 2 advances without one. */
    if($('#student').value===''&&!(typeof batchActive==='function'&&batchActive())){
      const c=$('#who-panel');c.classList.remove('req-flash');void c.offsetWidth;c.classList.add('req-flash');
      toast(t('an.student'));return;
    }
    wizOpen(3,true);
  };
  /* 2026-12-09: step 3 is the LAST step ("Sujet et grille" absorbed the rubric
     step) — its "Next step" button was removed from the HTML, so no handler.
     The CTA band below the plan is the end of the journey. */
  $$('.wz-prev').forEach(b=>b.onclick=()=>wizOpen(+b.dataset.wzPrev,true));
  /* 2026-11-28 (round 4, tibo): the input/change/MutationObserver only
     REPAINT the .done badges + the CTA band — they NEVER open or close a
     section. (The round-2 auto-advance lived here: it advanced N→N+1 when
     step N became filled, but _wzPrevFilled was never refreshed so the
     guard was a no-op — the open step closed on every input tick.) */
  let _wizRaf2=null;
  const _wizDeb=()=>{
    if(_wizRaf2)return;_wizRaf2=requestAnimationFrame(()=>{_wizRaf2=null;wizSync();});
  };
  $('#view-analyze').addEventListener('change',_wizDeb);
  $('#view-analyze').addEventListener('input',_wizDeb);
  new MutationObserver(_wizDeb).observe($('#view-analyze'),{subtree:true,childList:true,characterData:true});
  }   /* end if(!_WIZ_WIRED) */
  wizSync();
}
/* ---------------- mode toggle & file drops ---------------- */
$('#mode-seg').addEventListener('click',e=>{
  const b=e.target.closest('button');if(!b)return;KIND=b.dataset.kind;
  $$('#mode-seg button').forEach(x=>x.classList.toggle('on',x===b));
  $('#written-panel').classList.toggle('hide',KIND!=='written');
  $('#oral-panel').classList.toggle('hide',KIND!=='oral');
  loadRubrics();
  syncWhisperPill();   /* V3-D4: the Whisper pill is contextual to the channel */
  wizSync();           /* V3-D3: "work" filled-state depends on the channel */
});

/* ===== 2026-10-11 UX: mode-field engine (📷 Photo / 📄 PDF / ✏️ Texte / 🎧 Audio) =====
   A field = label + inline icon controller + one active input panel. Clicking an
   icon opens its panel and collapses the others. State lives in caller-provided
   accessors (File[] / text), so the run / save-as / run-eval handlers that read the
   ORIGINAL input ids keep working. Photo is the default active mode. The engine
   serves both the ad-hoc evaluator fields and the "Nouveau sujet" editor fields. */
const MCFG={
  photo:{icon:'📷',label:'mode.photo'},
  pdf:{icon:'📄',label:'mode.pdf'},
  text:{icon:'✏️',label:'mode.text'},
  audio:{icon:'🎧',label:'mode.audio'},
};
let MSTATE={};   // fieldId -> {mode, cfg, host, panels}
let M_REPAINT=null;   // optional fn: re-render labels after a language switch

function mAutoMode(cfg){
  // default photo; honour an already-present PDF/Audio/photo so a field the
  // teacher previously used reopens on its active content
  const modes=cfg.modes||['photo','pdf','text'];
  if(modes.includes('pdf')&&cfg.getPDF&&cfg.getPDF())return 'pdf';
  if(modes.includes('audio')&&cfg.getAudio&&cfg.getAudio())return 'audio';
  if(modes.includes('photo')&&cfg.getPhotos&&cfg.getPhotos()&&cfg.getPhotos().length)return 'photo';
  return modes.includes('photo')?'photo':modes[0];
}
function mPhotoPanel(host,cfg,render){
  const drop=document.createElement('div');drop.className='mphotos';
  const curN=cfg.curCount?cfg.curCount():0;
  drop.innerHTML=`<b>${esc(t(cfg.photoLabel))}</b>`
    +(curN?`<span class="fstat-t">✓ ${esc(curN)} ${esc(t('st.photosN'))}</span> `:'')
    +`<span class="muted">${esc(t('an.readDirect'))} · ${esc(t('an.orBrowse'))}</span>`;
  const thumbs=document.createElement('div');thumbs.className='mthumbs';
  const stat=document.createElement('div');stat.className='mstat fstat';
  const inp=document.createElement('input');inp.type='file';inp.id=cfg.photoInput;
  inp.className='hide';inp.accept='image/*';inp.multiple=true;
  /* M2 history (V4 2026-11-24 → rev 2026-11-25): capture="environment" on this
     input made iOS open the camera DIRECTLY (gallery unreachable); the 1st
     fix added two explicit buttons — 📸 camera / 🖼 gallery — which tibo then
     deemed redundant: the native picker already offers BOTH (iOS: "Prendre
     une photo" / "Choisir dans la Photothèque"; Android Chrome: system
     picker with an "Appareil photo" entry). FINAL = one plain multiple
     picker, no capture, no buttons, same on phone and desktop. */
  host.appendChild(drop);host.appendChild(thumbs);host.appendChild(stat);host.appendChild(inp);
  function files(){return (cfg.getPhotos&&cfg.getPhotos())||[];}
  function movePhoto(from,to){
    const a=files().slice();
    if(from<0||from>=a.length||to<0||to>=a.length)return;
    const [f]=a.splice(from,1);a.splice(to,0,f);
    if(cfg.setPhotos)cfg.setPhotos(a);renderThumbs();
  }
  function renderThumbs(){
    const arr=files();
    thumbs.innerHTML='';
    arr.forEach((f,i)=>{
      const wrap=document.createElement('div');wrap.className='mthumb';
      wrap.draggable=true;
      /* _rot: photo rotated in the lightbox (1..3 = ×90° cw) — the badge
         makes it VISIBLE that the stored file differs from the original. */
      wrap.innerHTML=`<img src="${URL.createObjectURL(f)}" alt="${i+1}"><span>${i+1}</span>`
        +((f._rot)?`<span class="rot-badge" title="${esc(t('an.lbRot90'))}">↻</span>`:'')
        +((f._crop)?`<span class="crop-badge" title="${esc(t('an.lbCrop'))}">✂</span>`:'')
        +`<button title="${esc(t('st.removePhoto'))}" aria-label="${esc(t('a11y.removePhoto'))}" data-mdel="${i}">×</button>
        <button class="mv" title="${esc(t('an.phPrev'))}" aria-label="${esc(t('an.phPrev'))}" data-mprev="${i}" ${i===0?'disabled':''}>‹</button>
        <button class="mv" title="${esc(t('an.phNext'))}" aria-label="${esc(t('an.phNext'))}" data-mnext="${i}" ${i===arr.length-1?'disabled':''}>›</button>`;
      thumbs.appendChild(wrap);
    });
    /* click on the THUMBNAIL IMAGE → lightbox at that position (the ×/‹/›
       buttons have their own handlers and stopPropagation). onChanged
       re-renders the thumb list when the lightbox MUTATES the store
       (rotate-90°), so the ↻ badge + rotated preview show up at once. */
    arr.forEach((f,i)=>{
      const im=thumbs.querySelector('.mthumb:nth-child('+(i+1)+') img');
      if(!im)return;
      im.style.cursor='zoom-in';
      im.onclick=()=>lbOpen({getFiles:files,
        setFiles:a=>{if(cfg.setPhotos)cfg.setPhotos(a);renderThumbs();}},i);
    });
    thumbs.querySelectorAll('button[data-mdel]').forEach(b=>b.onclick=e=>{
      e.stopPropagation();const a=files().slice();a.splice(+b.dataset.mdel,1);
      if(cfg.setPhotos)cfg.setPhotos(a);renderThumbs();
      if(!a.length&&cfg.onClear)cfg.onClear('photo');});
    thumbs.querySelectorAll('button[data-mprev]').forEach(b=>b.onclick=e=>{
      e.stopPropagation();movePhoto(+b.dataset.mprev,+b.dataset.mprev-1);});
    thumbs.querySelectorAll('button[data-mnext]').forEach(b=>b.onclick=e=>{
      e.stopPropagation();movePhoto(+b.dataset.mnext,+b.dataset.mnext+1);});
    /* drag & drop reordering (desktop; the ‹ › buttons cover mobile).
       The dragged element is the one carrying .mdrag at drop time; both
       indices are read from the live children order (stable: no re-render
       happens mid-drag, since reorder only fires on drop). */
    thumbs.querySelectorAll('.mthumb').forEach(w=>{
      w.addEventListener('dragstart',e=>{
        w.classList.add('mdrag');
        e.dataTransfer.effectAllowed='move';
        try{e.dataTransfer.setData('text/plain','');}catch(_){}
      });
      w.addEventListener('dragend',()=>{w.classList.remove('mdrag');
        thumbs.querySelectorAll('.mover').forEach(x=>x.classList.remove('mover'));});
      w.addEventListener('dragover',e=>{e.preventDefault();e.dataTransfer.dropEffect='move';
        w.classList.add('mover');});
      w.addEventListener('dragleave',()=>w.classList.remove('mover'));
      w.addEventListener('drop',e=>{
        e.preventDefault();e.stopPropagation();w.classList.remove('mover');
        const dragEl=thumbs.querySelector('.mdrag');
        if(!dragEl||dragEl===w)return;
        const kids=[...thumbs.children];
        const fi=kids.indexOf(dragEl),ti=kids.indexOf(w);
        if(fi<0||ti<0)return;
        movePhoto(fi,ti);
      });
    });
    paintFstat(stat,arr.length?`${arr.length} ${t('st.photosN')}`:'',
      ()=>{if(cfg.setPhotos)cfg.setPhotos([]);renderThumbs();if(cfg.onClear)cfg.onClear('photo');});
  }
  drop.onclick=()=>inp.click();
  drop.ondragover=e=>{e.preventDefault();drop.classList.add('over')};
  drop.ondragleave=()=>drop.classList.remove('over');
  /* dropping NEW files on the dropzone vs REORDERING existing thumbs:
     dragover on .mphotos only fires for external files (thumbs live OUTSIDE
     the dropzone div), so the two never collide. */
  drop.ondrop=e=>{e.preventDefault();drop.classList.remove('over');mAddPhotos(cfg,e.dataTransfer.files,renderThumbs);};
  inp.onchange=e=>{mAddPhotos(cfg,e.target.files,renderThumbs);inp.value='';};
  renderThumbs();
}
function mAddPhotos(cfg,fileList,render){
  let arr=naturalFiles(fileList).filter(f=>/^(image\/(png|jpe?g|webp|gif|bmp|tiff?|heic))$/i.test(f.type));
  if(!arr.length)return toast(t('st.photosImages'));
  const cur=(cfg.getPhotos&&cfg.getPhotos())||[];
  /* (2026-11-25) SELECTION IS INSTANT: thumbs appear immediately, no
     blocking call. The backend bakes the camera's EXIF Orientation tag into
     the pixels at SUBMIT time (deterministic — same as what the phone/browser
     display). The deterministic deskew was removed 2026-12-13 (it oscillated
     on real copies and re-rotated upright photos): the lightbox ↻/✂ IS the
     orientation authority — rotate/crop wrong photos here before submitting. */
  if(cfg.setPhotos)cfg.setPhotos(cur.concat(arr));render();
}
function mSinglePanel(host,cfg,mode,render){
  const accept=mode==='pdf'?'application/pdf,.pdf':'audio/*,video/mp4';
  const cur=cfg.curName?cfg.curName():'';
  const drop=document.createElement('div');drop.className='msingle';
  drop.innerHTML=`<b>${esc(t(cfg[mode+'Label']))}</b>`
    +(cur?`<span class="fstat-t">✓ ${esc(cur)}</span> `:'<span class="muted">'+esc(mode==='pdf'?'pdf ≤ 25 MB':'max 100 MB')+'</span> · ')
    +`<span class="muted">${esc(t('an.orBrowse'))}</span>`;
  const stat=document.createElement('div');stat.className='mstat fstat';
  const inp=document.createElement('input');inp.type='file';inp.id=cfg[mode+'Input'];
  inp.className='hide';inp.accept=accept;
  host.appendChild(drop);host.appendChild(stat);host.appendChild(inp);
  /* cfg accessor keys are camelCase with the mode at the end
     (getPDF/setPDF, getAudio/setAudio) — mSinglePanel only handles pdf/audio. */
  const get=()=>(mode==='pdf'?(cfg.getPDF?cfg.getPDF():null):(cfg.getAudio?cfg.getAudio():null));
  const set=v=>{if(mode==='pdf'){if(cfg.setPDF)cfg.setPDF(v);}else{if(cfg.setAudio)cfg.setAudio(v);}};
  function renderStat(){
    const f=get();
    paintFstat(stat,f?`${f.name} (${(f.size/1e6).toFixed(1)} MB)`:'',
      ()=>{set(null);if(inp)inp.value='';if(cfg.onClear)cfg.onClear(mode);renderStat();});
  }
  drop.onclick=()=>inp.click();
  drop.ondragover=e=>{e.preventDefault();drop.classList.add('over')};
  drop.ondragleave=()=>drop.classList.remove('over');
  drop.ondrop=e=>{e.preventDefault();drop.classList.remove('over');
    const f=e.dataTransfer.files[0];if(f){set(f);renderStat();}};
  inp.onchange=e=>{const f=e.target.files[0];if(f){set(f);renderStat();}inp.value='';};
  renderStat();
}
/* ================= photo lightbox (2026-11-25) =================
   Opened by clicking a mode-panel thumbnail. Full-size preview with
   prev / next / rotate-90° / crop. SELECTION ITSELF IS INSTANT (no blocking
   call) — the user ROTATES / CROPS A WRONG PHOTO MANUALLY here; that is the
   orientation authority (the backend deterministic deskew was removed
   2026-12-13: it oscillated on real grid / red-margin copies and re-rotated
   already-upright photos sideways — see references/photo-orientation.md).
   The backend only bakes the camera's EXIF Orientation tag into the pixels
   at submit (deterministic, no guessing).
   Each stored File carries `_rot` (0..3, ×90° clockwise applied) and
   `_raw` (the original pixels): every rotation re-renders from the
   ORIGINAL pixels with the total angle, so repeated rotations never
   accumulate JPEG re-encode loss. */
let LB={src:null,idx:0};
/* Lightbox CROP state (2026-11-30): `on` = crop mode open; x0/y0/x1/y1 are the
   selection as FRACTIONS of the rendered image (0..1), so a window resize
   keeps the frame anchored to the same region. The crop is applied to the
   CURRENT file `f` (which already bakes any rotation), and the cropped
   result becomes the new `_raw` base for further edits (same as rotation). */
let LBC={on:false,x0:0.1,y0:0.1,x1:0.9,y1:0.9};
function lbOpen(src,idx){
  if(!src||!src.getFiles)return;
  LB={src,idx:idx||0};
  $('#lightbox').classList.add('show');
  lbPaint();
}
function lbClose(){lbCropCancel();$('#lightbox').classList.remove('show');LB={src:null,idx:0};}
function lbFiles(){return LB.src&&LB.src.getFiles?LB.src.getFiles():[];}
function lbPaint(){
  const arr=lbFiles();
  if(!arr.length){lbClose();return;}
  if(LB.idx<0||LB.idx>=arr.length)LB.idx=0;
  const f=arr[LB.idx];
  const im=$('#lb-img');
  const old=im.getAttribute('src');
  if(old&&old.startsWith('blob:'))URL.revokeObjectURL(old);
  im.src=URL.createObjectURL(f);
  im.alt=f.name||String(LB.idx+1);
  $('#lb-count').textContent=(LB.idx+1)+' / '+arr.length;
  const prev=$('#lb-prev'),next=$('#lb-next');
  if(prev)prev.disabled=arr.length<=1;
  if(next)next.disabled=arr.length<=1;
  prev&&(prev.style.visibility=arr.length<=1?'hidden':'');
  next&&(next.style.visibility=arr.length<=1?'hidden':'');
  /* navigating to another photo resets crop mode (the selection is per-photo). */
  if(LBC.on)lbCropCancel(false);
  lbCropPaint();
}
/* Paint the crop overlay to match LBC.x0..y1 (fractions of #lb-img's rendered
   box). No-op unless crop mode is on. The 4 masks fill the regions OUTSIDE the
   frame; the frame + its 9 handles sit at the selection. */
function lbCropPaint(){
  const layer=$('#lb-croplay');if(!layer)return;
  if(!LBC.on){layer.classList.remove('show');return;}
  layer.classList.add('show');
  const x0=LBC.x0,y0=LBC.y0,x1=LBC.x1,y1=LBC.y1;
  const frame=$('#lb-crop-frame');
  frame.style.cssText=`left:${x0*100}%;top:${y0*100}%;width:${(x1-x0)*100}%;height:${(y1-y0)*100}%`;
  const m=(sel,l,t,r,b)=>{const el=$(sel);el.style.cssText=`left:${l}%;top:${t}%;width:${r}%;height:${b}%`;};
  m('.lb-m-top','0','0','100',y0*100);
  m('.lb-m-bot','0',y1*100,'100',(1-y1)*100);
  m('.lb-m-left','0',y0,x0*100,(y1-y0)*100);
  m('.lb-m-right',x1*100,y0,(1-x1)*100,(y1-y0)*100);
}
/* Rotate the File at the current position +90° (clockwise) on a canvas and
   replace it in the store — the rotated file is what gets uploaded and
   shown in the thumbnail afterwards. Re-renders from f._raw (original
   pixels) with the total angle: 4 clicks = 360° = back to the original
   pixels without 4 re-encode generations. */
function lbRot90(){
  const arr=lbFiles();if(!arr.length||!LB.src.setFiles)return;
  const f=arr[LB.idx];
  const raw=f._raw||f;
  const total=((f._rot||0)+1)%4;
  if(total===0){   // 4th click = 360° → restore the ORIGINAL file as-is
    const a=arr.slice();a[LB.idx]=raw;
    LB.src.setFiles(a);lbPaint();return;
  }
  const img=new Image();
  const url=URL.createObjectURL(raw);
  img.onload=()=>{
    const swap=total%2===1;   // 90°/270° swap the dimensions
    const c=document.createElement('canvas');
    c.width=swap?img.height:img.width;
    c.height=swap?img.width:img.height;
    const ctx=c.getContext('2d');
    ctx.translate(c.width/2,c.height/2);
    ctx.rotate(total*Math.PI/2);   // positive = clockwise in canvas coords
    ctx.drawImage(img,-img.width/2,-img.height/2);
    URL.revokeObjectURL(url);
    c.toBlob(b=>{
      if(!b){lbPaint();return;}
      const nf=new File([b],f.name,{type:b.type||f.type,lastModified:Date.now()});
      nf._rot=total;nf._raw=raw;
      const a=arr.slice();a[LB.idx]=nf;
      LB.src.setFiles(a);
      lbPaint();
    },f.type&&f.type==='image/png'?'image/png':'image/jpeg',0.92);
  };
  img.onerror=()=>{URL.revokeObjectURL(url);};
  img.src=url;
}
/* ================= lightbox CROP (2026-11-30, tibo) =================
   The ✂ button opens a selection frame over the current photo. "Auto"
   jumps the frame onto the INK bounding box (the useful text region) so
   the teacher mostly just confirms; ✓ then re-encodes the File to that
   region, which is what gets uploaded — a lighter file the backend OCRs
   faster and Annoter / reports display more cleanly. The crop composes
   with rotation: a crop becomes the new `_raw` base (like a rotation
   bakes pixels), so further rotation re-renders the CROPPED pixels. */
let LBdrag=null,LBresize=null;
function lbCropToggle(){if(LBC.on)lbCropCancel();else lbCropStart();}
function lbCropStart(){
  LBC.on=true;
  /* first time on this photo: default to a centred 60% frame. */
  if(LBC.x1-LBC.x0<0.15||LBC.y1-LBC.y0<0.15)LBC={on:true,x0:0.2,y0:0.2,x1:0.8,y1:0.8};
  lbCropPaint();lbCropButtons(true);
}
function lbCropCancel(){LBC.on=false;lbCropPaint();lbCropButtons(false);}
function lbCropButtons(crop){
  ['#lb-crop-auto','#lb-crop-apply','#lb-crop-cancel','#lb-crop-hint'].forEach(sel=>{
    const el=$(sel);if(el)el.classList.toggle('hide',!crop);});
  const t=$('#lb-cropbtn');if(t)t.classList.toggle('on',crop);
}
function lbCropAuto(){
  const f=lbFiles()[LB.idx];if(!f)return;
  const img=new Image();const url=URL.createObjectURL(f);
  img.onload=()=>{
    /* downscale for speed: the ink bbox is resolution-independent. */
    const maxSide=420,sc=Math.min(1,maxSide/Math.max(img.width,img.height));
    const sw=Math.max(2,Math.round(img.width*sc)),sh=Math.max(2,Math.round(img.height*sc));
    const c=document.createElement('canvas');c.width=sw;c.height=sh;
    const ctx=c.getContext('2d');ctx.drawImage(img,0,0,sw,sh);
    let data;try{data=ctx.getImageData(0,0,sw,sh).data;}catch(err){URL.revokeObjectURL(url);return;}
    const TH=135; // gray level darker than this = ink
    let minX=sw,minY=sh,maxX=-1,maxY=-1;
    for(let y=0;y<sh;y++)for(let x=0;x<sw;x++){
      const i=(y*sw+x)*4;
      const g=0.299*data[i]+0.587*data[i+1]+0.114*data[i+2];
      if(g<TH){if(x<minX)minX=x;if(x>maxX)maxX=x;if(y<minY)minY=y;if(y>maxY)maxY=y;}
    }
    URL.revokeObjectURL(url);
    if(maxX<0){lbCropPaint();return;}            // no ink: keep current frame
    const pad=Math.round(0.02*Math.max(sw,sh));
    minX=Math.max(0,minX-pad);minY=Math.max(0,minY-pad);
    maxX=Math.min(sw-1,maxX+pad);maxY=Math.min(sh-1,maxY+pad);
    LBC.x0=minX/sw;LBC.y0=minY/sh;LBC.x1=(maxX+1)/sw;LBC.y1=(maxY+1)/sh;
    lbCropPaint();
  };
  img.onerror=()=>{URL.revokeObjectURL(url);};
  img.src=url;
}
function lbCropApply(){
  const arr=lbFiles();if(!arr.length||!LB.src.setFiles)return;
  const f=arr[LB.idx];
  const img=new Image();const url=URL.createObjectURL(f);
  img.onload=()=>{
    const W=img.width,H=img.height;
    let sx=Math.round(LBC.x0*W),sy=Math.round(LBC.y0*H);
    let cw=Math.round((LBC.x1-LBC.x0)*W),ch=Math.round((LBC.y1-LBC.y0)*H);
    sx=Math.max(0,sx);sy=Math.max(0,sy);
    cw=Math.min(cw,W-sx);ch=Math.min(ch,H-sy);
    if(cw<8||ch<8){URL.revokeObjectURL(url);lbCropPaint();return;}
    const c=document.createElement('canvas');c.width=cw;c.height=ch;
    c.getContext('2d').drawImage(img,sx,sy,cw,ch,0,0,cw,ch);
    URL.revokeObjectURL(url);
    c.toBlob(b=>{
      if(!b){lbCropPaint();return;}
      const nf=new File([b],f.name,{type:b.type||f.type,lastModified:Date.now()});
      /* the cropped file becomes the new base: further rotation re-renders
         the cropped pixels, not the original uncropped ones. */
      nf._raw=nf;nf._rot=0;nf._crop=true;
      const a=arr.slice();a[LB.idx]=nf;
      LB.src.setFiles(a);
      /* re-paint the LIGHTBOX from the store: lbPaint() re-loads #lb-img with
         the CROPPED file (not lbCropCancel, which only hides the frame and
         would keep showing the stale full-size blob) and cancels crop mode. */
      lbPaint();
    },f.type&&f.type==='image/png'?'image/png':'image/jpeg',0.92);
  };
  img.onerror=()=>{URL.revokeObjectURL(url);};
  img.src=url;
}
function lbCropStartDrag(e){
  if(e.target.classList.contains('lb-ch'))return;  // handles handle themselves
  const el=e.currentTarget;
  el.setPointerCapture(e.pointerId);   // capture: move/up/cancel land on this element even off-box
  LBdrag={sx:e.clientX,sy:e.clientY,x0:LBC.x0,y0:LBC.y0,w:LBC.x1-LBC.x0,h:LBC.y1-LBC.y0,el:el,pid:e.pointerId};
  el.addEventListener('pointermove',lbCropDrag);
  el.addEventListener('pointerup',lbCropDragEnd,{once:true});
  el.addEventListener('pointercancel',lbCropDragEnd,{once:true});
  e.preventDefault();e.stopPropagation();
}
function lbCropDrag(e){
  if(!LBdrag)return;
  const r=$('#lb-img').getBoundingClientRect();if(!r.width)return;
  const dx=(e.clientX-LBdrag.sx)/r.width,dy=(e.clientY-LBdrag.sy)/r.height;
  let x0=LBdrag.x0+dx,y0=LBdrag.y0+dy;
  if(x0<0)x0=0;if(x0>1-LBdrag.w)x0=1-LBdrag.w;
  if(y0<0)y0=0;if(y0>1-LBdrag.h)y0=1-LBdrag.h;
  LBC.x0=x0;LBC.y0=y0;LBC.x1=x0+LBdrag.w;LBC.y1=y0+LBdrag.h;
  lbCropPaint();
}
function lbCropDragEnd(e){
  const el=LBdrag&&LBdrag.el;
  if(el){el.removeEventListener('pointermove',lbCropDrag);
    try{el.releasePointerCapture(e.pointerId);}catch(_){}}
  LBdrag=null;
}
function lbCropStartResize(e){
  if(e.target.classList.contains('lb-ch')===false)return;
  const el=e.currentTarget;
  el.setPointerCapture(e.pointerId);
  LBresize={ch:e.target.dataset.ch,x0:LBC.x0,y0:LBC.y0,x1:LBC.x1,y1:LBC.y1,el:el,pid:e.pointerId};
  el.addEventListener('pointermove',lbCropResize);
  el.addEventListener('pointerup',lbCropResizeEnd,{once:true});
  el.addEventListener('pointercancel',lbCropResizeEnd,{once:true});
  e.preventDefault();e.stopPropagation();
}
function lbCropResize(e){
  if(!LBresize)return;
  const r=$('#lb-img').getBoundingClientRect();if(!r.width)return;
  const fx=Math.max(0,Math.min(1,(e.clientX-r.left)/r.width));
  const fy=Math.max(0,Math.min(1,(e.clientY-r.top)/r.height));
  const ch=LBresize.ch;let x0=LBresize.x0,y0=LBresize.y0,x1=LBresize.x1,y1=LBresize.y1;
  if(ch.includes('w'))x0=fx;
  if(ch.includes('e'))x1=fx;
  if(ch.includes('n'))y0=fy;
  if(ch.includes('s'))y1=fy;
  const MIN=0.02;
  if(x1-x0<MIN){if(ch.includes('w'))x0=x1-MIN;else x1=x0+MIN;}
  if(y1-y0<MIN){if(ch.includes('n'))y0=y1-MIN;else y1=y0+MIN;}
  if(x0<0)x0=0;if(x1>1)x1=1;if(y0<0)y0=0;if(y1>1)y1=1;
  LBC.x0=x0;LBC.y0=y0;LBC.x1=x1;LBC.y1=y1;
  lbCropPaint();
}
function lbCropResizeEnd(e){
  const el=LBresize&&LBresize.el;
  if(el){el.removeEventListener('pointermove',lbCropResize);
    try{el.releasePointerCapture(e.pointerId);}catch(_){}}
  LBresize=null;
}
(function initLightbox(){
  const ov=$('#lightbox');
  const close=()=>lbClose();
  $('#lb-close').addEventListener('click',e=>{e.stopPropagation();close();});
  $('#lb-prev').addEventListener('click',e=>{e.stopPropagation();
    const n=lbFiles().length;LB.idx=(LB.idx-1+n)%n;lbPaint();});
  $('#lb-next').addEventListener('click',e=>{e.stopPropagation();
    const n=lbFiles().length;LB.idx=(LB.idx+1)%n;lbPaint();});
  $('#lb-rot').addEventListener('click',e=>{e.stopPropagation();lbRot90();});
  $('#lb-cropbtn').addEventListener('click',e=>{e.stopPropagation();lbCropToggle();});
  $('#lb-crop-auto').addEventListener('click',e=>{e.stopPropagation();lbCropAuto();});
  $('#lb-crop-apply').addEventListener('click',e=>{e.stopPropagation();lbCropApply();});
  $('#lb-crop-cancel').addEventListener('click',e=>{e.stopPropagation();lbCropCancel();});
  const frame=$('#lb-crop-frame');
  frame.addEventListener('pointerdown',lbCropStartDrag);
  $$('#lb-croplay .lb-ch').forEach(h=>h.addEventListener('pointerdown',lbCropStartResize));
  ov.addEventListener('click',e=>{if(e.target===ov)close();});   // backdrop
  document.addEventListener('keydown',e=>{
    if(!ov.classList.contains('show'))return;
    if(e.key==='Escape'){e.preventDefault();if(LBC.on)lbCropCancel();else close();}
    else if(!LBC.on){ // arrow nav only in view mode (crop mode is pointer-driven)
      if(e.key==='ArrowLeft'){const n=lbFiles().length;if(n>1){LB.idx=(LB.idx-1+n)%n;lbPaint();}}
      else if(e.key==='ArrowRight'){const n=lbFiles().length;if(n>1){LB.idx=(LB.idx+1)%n;lbPaint();}}
    }
  });
})();
function mTextPanel(host,cfg){
  const old=$('#'+cfg.textId);
  let ta;
  if(old&&old.parentNode===host){ta=old;}
  else{
    ta=document.createElement('textarea');ta.id=cfg.textId;ta.rows=cfg.rows||4;
    ta.style.cssText='width:100%;box-sizing:border-box';
    if(cfg.phKey)ta.dataset.i18nPh=cfg.phKey;
    /* (2026-10-11 fix) apply the placeholder NOW: the static applyI18n()
       [data-i18n-ph] pass only ran at boot, before these engine-created
       textareas existed — without this they stayed placeholder-less until a
       full language switch. */
    if(cfg.phKey)ta.placeholder=t(cfg.phKey);
    ta.value=(cfg._lastText!=null)?cfg._lastText:'';
    host.appendChild(ta);
  }
  if(cfg.onText)ta.addEventListener('input',()=>cfg.onText(ta.value));
}
function mBuildPanels(st){
  const {cfg,host,panels}=st;
  const modes=cfg.modes||['photo','pdf','text'];
  modes.forEach(md=>{
    const p=$('#mpanel-'+cfg.id+'-'+md)||$(panels[md]);
    if(!p)return;
    p.innerHTML='';
    if(md==='text')mTextPanel(p,cfg);
    else if(md==='photo')mPhotoPanel(p,cfg,()=>{});
    else mSinglePanel(p,cfg,md,()=>{});
  });
}
function setMMode(id,mode){
  const st=MSTATE[id];if(!st||!st.panels[mode])return;
  st.mode=mode;
  Object.entries(st.panels).forEach(([md,p])=>p.classList.toggle('hide',md!==mode));
  $$('#mctrl-'+id+' button').forEach(b=>b.classList.toggle('on',b.dataset.mmode===mode));
  st.host.dataset.mactive=mode;
}
function renderMField(host,cfg){
  /* preserve the text value across re-renders (language switch, editor
     re-open) — host.innerHTML below wipes the current panel DOM. */
  const prev=cfg.textId?$('#'+cfg.textId):null;
  if(prev)cfg._lastText=prev.value;
  host.innerHTML='';host.dataset.mfield=cfg.id;
  const row=document.createElement('div');row.className='mrow';
  const lab=document.createElement('label');lab.textContent=t(cfg.labelKey);
  /* 2026-11-23 a11y (Wave 1): associate the label with the engine-created text
     textarea so the field has an accessible name (was an unlabelled label). */
  if(cfg.textId)lab.setAttribute('for',cfg.textId);
  const ctrl=document.createElement('div');ctrl.className='mode-ctrl';ctrl.id='mctrl-'+cfg.id;
  const modes=cfg.modes||['photo','pdf','text'];
  modes.forEach(md=>{
    const b=document.createElement('button');b.type='button';b.dataset.mmode=md;
    b.title=t(MCFG[md].label);
    b.innerHTML=`${MCFG[md].icon}<span>${esc(t(MCFG[md].label))}</span>`;
    ctrl.appendChild(b);
  });
  row.appendChild(lab);row.appendChild(ctrl);host.appendChild(row);
  const panels={};
  modes.forEach(md=>{
    const p=document.createElement('div');p.className='mode-panel hide';
    p.id='mpanel-'+cfg.id+'-'+md;host.appendChild(p);panels[md]=p;
  });
  MSTATE[cfg.id]={mode:null,cfg,host,panels};
  mBuildPanels(MSTATE[cfg.id]);
  setMMode(cfg.id, mAutoMode(cfg));
}
document.addEventListener('click',e=>{
  const b=e.target.closest('.mode-ctrl button[data-mmode]');
  if(b){const id=b.parentElement.id.replace('mctrl-','');setMMode(id,b.dataset.mmode);}
});
/* 2026-11-30 (tibo): the ad-hoc evaluator instruction/doc fields (block 1)
   were REMOVED — a subject's instruction + document now live ONLY on the
   subject itself (created/edited through the "Nouveau sujet" modal). What
   remains in the evaluator is the card-3 STUDENT WORK copy field, which still
   uses the shared mode-field engine (photo / pdf / text; photo default). The
   current* state vars are kept — the run / run-eval handlers read them. */
  function renderAdhocMFields(){
   /* card 3 written-work: photo / pdf / text (like the "Nouveau sujet" editor) */
   renderMField($('#mfield-copy'),{
     id:'copy',labelKey:'an.copyWork',modes:['photo','pdf','text'],
     textId:'written-text',phKey:'ph.written',
     photoInput:'img-file',photoLabel:'an.copyPhotos',
     getPhotos:()=>currenasgnFiles,setPhotos:a=>currenasgnFiles=a,
     pdfInput:'copypdf-file',pdfLabel:'an.copyPdf',
     getPDF:()=>currentCopyPdf,setPDF:f=>currentCopyPdf=f,
   });
   /* 2026-12-09 (tibo): the step-4 "evaluation instructions" field was REMOVED
      — it was dead when a subject was selected (the backend always resolves
      the eval notes from the subject row), and a subject is now required.
      The subject's own eval notes (text/PDF) live in the subject editor and
      are shown in the report's context card. */
  }
/* "Nouveau sujet" editor fields (assignment-edit modal). Same engine, same
   state store (asgnFiles) + rm flags as the old fileboxes: a new file
   REPLACES the stored one, × REMOVE marks rm_<slot> (edit mode only). */
/* multi-page photo upload (written copies) — card 3 "student work" is now a
   mode-field engine panel (2026-11-23): the photo dropzone + thumbs + status
   are built by mPhotoPanel against the shared `currenasgnFiles` global, so the
   old inline #drop-image / #img-file / #img-thumbs wiring is gone. naturalFiles
   stays — the engine's mAddPhotos still sorts/validates through it. */
function naturalFiles(list){
  const a=[...list];
  a.sort((x,y)=>x.name.localeCompare(y.name,undefined,{numeric:true,sensitivity:'base'}));
  return a;
}
/* student-side single audio (card 3) — inline wiring: the legacy wireDrop()
   helper was removed with the old ad-hoc panels (2026-10-11). */
(function(){
  const d=$('#drop-audio'),f=$('#audio-file'),nm=$('#audio-name');
  const setFile=fn=>{
    if(!fn){currentAudio=null;paintFstat(nm,'');return;}
    currentAudio=fn;
    paintFstat(nm,`${fn.name} (${(fn.size/1e6).toFixed(1)} MB)`,
      ()=>{currentAudio=null;f.value='';paintFstat(nm,'');});
  };
  d.onclick=()=>f.click();
  d.ondragover=e=>{e.preventDefault();d.classList.add('over')};
  d.ondragleave=()=>d.classList.remove('over');
  d.ondrop=e=>{e.preventDefault();d.classList.remove('over');
    if(e.dataTransfer.files[0])setFile(e.dataTransfer.files[0])};
  f.onchange=()=>setFile(f.files[0]);
})();
/* (2026-11-21 bug fix) switching the student must CLEAR the previous student's
   work (copy photos / pasted text / oral audio) — that state lives in module
   globals (currenasgnFiles / currentAudio + the #written-text / #img-file
   inputs) which nothing else resets, so the previous student's photo was left
   "selected" for the next one. The task-level context (assignment card 1 +
   target + rubric) is deliberately untouched. */
$('#student').addEventListener('change',function(){
  /* 2026-11-28 (round 4, tibo): picking a student no longer force-jumps to
     step 3 — that was another input-driven close. ONLY Next/Back/chevron
     move the open section. The work-clear below still runs. */
  currenasgnFiles.length=0;
  const tf=$('#img-file');if(tf)tf.value='';
  const wt=$('#written-text');if(wt)wt.value='';
  if(currentCopyPdf){
    currentCopyPdf=null;
    const cf=$('#copypdf-file');if(cf)cf.value='';
  }
  if(currentAudio){
    currentAudio=null;
    const af=$('#audio-file');if(af)af.value='';
    refreshUploadStatuses();
  }
  /* the copy-photo panel (mode-field engine) re-renders its thumbnails from
     currenasgnFiles; repaint it so the cleared state shows immediately. */
  refreshMFields();
});

/* Re-render the mode fields (called at boot + after a language switch so
   the icon labels + placeholders re-translate in place). The ad-hoc
   evaluator fields (card 1) and the "Nouveau sujet" editor fields are
   independent fields — both can be rendered at once, so call BOTH. */
function refreshMFields(){
  if(typeof renderAdhocMFields==='function')renderAdhocMFields();
}



/* P0.5: required-field UX — when the teacher clicks Analyze / Evaluate first
   with a missing mandatory input, flash the responsible card red and tell
   them exactly what to add (i18n, not the old hard-coded English toast). */
function _reqFlash(cardSel, msgKey){
  const card=$(cardSel);
  /* 2026-11-28 accordion: re-open the flashed panel first — the run guards
     stay authoritative, and a guard on a collapsed panel must be visible. */
  const _wzi=WIZ_PANELS.indexOf(cardSel);
  if(_wzi>=0&&$('.acc-item.open')&&+$('.acc-item.open').dataset.step!==_wzi+1)wizOpen(_wzi+1,false);
  if(card){
    card.classList.remove('req-flash');
    void card.offsetWidth;   /* restart the CSS animation if re-flashed */
    card.classList.add('req-flash');
    card.scrollIntoView({behavior:'smooth',block:'center'});
  }
  if(msgKey)toast(t(msgKey));
}
/* ---------------- run analysis (SSE stream) ---------------- */
$('#run').onclick=async()=>{
  const rubric=$('#rubric').value;
  if(!rubric)return _reqFlash('#what-panel','an.chooseRubric');
  /* 2026-11-30 (tibo): the ad-hoc/Direct variant was REMOVED — a subject is now
     REQUIRED (the instruction + document come from the subject row). If none is
     selected, flash step 1 and ask the teacher to create/pick one. */
  if(!selectedAssignment())return _reqFlash('#what-panel','an.pickSubject');
  /* 2026-12-06 lot D: inside a batch session the work is filed WITHOUT a
     student (POST /api/analyze/batch, then remisé for the next work) — the
     normal /api/analyze/stream flow below only runs outside batch mode. */
  if(typeof batchActive==='function'&&batchActive())return batchRun();
  const fd=new FormData();
  fd.append('kind',KIND);fd.append('rubric_id',rubric);
  fd.append('student_id',$('#student').value||'0');
  fd.append('assignment_id',$('#assignment').value||'0');
  fd.append('language',$('#language').value||'en');
  fd.append('ui_language',$('#report-lang').value||LANG);
  fd.append('target_level',effectiveTarget()||'');
  fd.append('accommodations',$('#accommodations').value.trim());
  fd.append('written_text',$('#written-text').value);
  /* 2026-11-30: the ad-hoc instruction/doc fields were removed — the task
     context is read by the backend from the selected subject row. */
  fd.append('instruction','');
  fd.append('doc_text','');
  if(currentDocAudio)fd.append('doc_audio',currentDocAudio);
  if(currentDocPdf)fd.append('doc_pdf',currentDocPdf);
  if(currentInstrPdf)fd.append('instruction_pdf',currentInstrPdf);
  if(currentCopyPdf)fd.append('written_pdf',currentCopyPdf);
  /* 2026-12-09: the inline eval_notes fields were removed — when a subject is
     selected (required) the backend resolves the eval notes from the subject
     row. The API still accepts the fields; they just stay empty. */
  currentInstrPhotos.forEach(f=>fd.append('instruction_photos',f));
  currentDocPhotos.forEach(f=>fd.append('doc_photos',f));
  if(KIND==='written')currenasgnFiles.forEach(f=>fd.append('images',f));
  if(KIND==='oral'){
    if(!currentAudio){wizOpen(3,false);return _reqFlash('#work-panel','an.missingAudio');}
    fd.append('audio',currentAudio);
  }
  if(KIND==='written'&&!$('#written-text').value.trim()&&!currenasgnFiles.length&&!currentCopyPdf)
    return _reqFlash('#work-panel','an.missingWorkWritten');
  /* point 9: the run is DECOUPLED from the view — #run stays enabled, the
     teacher may navigate away; the SSE keeps streaming in the background. */
  /* 2026-12-11 (tibo): the run IS the priority now — collapse the accordion
     (every step, including step 3) so the LIVE stream #work takes the screen
     instead of the form the teacher already filled. Session-only override,
     the persisted step preference survives a reload; cleared on terminal. */
  _wizForceClosed=true;wizSync();
  RUNOBJ.active=true;
  $('#work').classList.remove('hide');$('#report').innerHTML='';
  /* round 4: a fresh run clears the old report → the sticky accordion plan +
     mobile CTA band come back while the teacher fills/reads the new one. */
  $('#view-analyze').classList.remove('report-open');
  startRunClock();
  const box=$('#stream');box.textContent='';
  box.parentElement.scrollIntoView({behavior:'smooth',block:'center'});
  let t0=null,raw='',elapsed=null,ok=false,cancelled=false,report=null;
  try{
    const res=await fetch('/api/analyze/stream',{method:'POST',body:fd});
    if(!res.ok){throw new Error((await res.json()).detail||'request failed');}
    const reader=res.body.getReader(),dec=new TextDecoder();
    let buf='';
    while(true){
      const {value,done}=await reader.read();if(done)break;
      buf+=dec.decode(value,{stream:true});
      let i;
      while((i=buf.indexOf('\n\n'))>=0){
        const chunk=buf.slice(0,i);buf=buf.slice(i+2);
        const lines=chunk.split('\n');
        const ev=lines.find(l=>l.startsWith('event:'))?.slice(6).trim()||'message';
        const data=lines.filter(l=>l.startsWith('data:')).map(l=>l.slice(5)).join('\n');
        let d;try{d=JSON.parse(data)}catch(e){continue}
        if(ev==='meta'){t0=Date.now();
          /* V5-C3: while our job is queued behind others, the meta carries
             its live queue position -> the chip shows "n°X, waiting". The
             position is only meaningful while status==='queued'; clear it
             once the job starts running (or on any terminal state). */
          if(d.status==='queued'&&d.queue_pos!=null)RUNOBJ.queuePos=d.queue_pos;
          else if(d.status!=='queued')RUNOBJ.queuePos=null;
          runChipShow();}
        else if(ev==='phase'){box.textContent=d.phase?t('jobs.phase.'+d.phase)||d.phase:'';}
        else if(ev==='token'){raw+=d.t;box.textContent=raw;box.scrollTop=box.scrollHeight;}
        else if(ev==='result'){report=d;}
        else if(ev==='done'){
          elapsed=((Date.now()-(t0||RUNOBJ.t0||Date.now()))/1000).toFixed(0);
          if(report){renderReport(report);showAssignmentContextCard();}
          $('#work').classList.add('hide');ok=true;
          finishRunClock(true);
        }
        else if(ev==='cancelled'){cancelled=true;}
        else if(ev==='error'){throw new Error(d.error);}
        else if(ev==='ping'){/* heartbeat */}
      }
    }
  }catch(e){
    $('#work').classList.add('hide');
    finishRunClock(false,e.message);
    toast('Analysis failed: '+e.message,6000);
  }
  if(cancelled){
    $('#work').classList.add('hide');finishRunClock(false,'');
    toast(t('jobs.cancelledToast'),5000);loadHistory();
  }
  if(ok){
    const lvl=window.__last&&window.__last.P?window.__last.P.overall_level:'';
    const vs=window.__last&&window.__last.P&&window.__last.P.versus_target
      &&window.__last.P.versus_target!=='n/a'?' · vs target '+window.__last.P.versus_target:'';
    toast(`<span class="ok">✓</span> Analysis done in ${elapsed}s${lvl?' — '+esc(lvl):''}${vs}`,5000);
    if(!$('#view-analyze').classList.contains('hide'))
      $('#report').scrollIntoView({behavior:'smooth',block:'start'});
    loadHistory();
  }
};
/* point 9: header chip → back to the Analyze view; work-card back button.
   2026-12-11 (tibo): when the chip tracks a JOB (batch filing — the batch flow
   does not open the SSE stream, so there is no live analysis view to return
   to), it points to the Tâches view with that job's LIVE FOLLOW CARD instead:
   the teacher sees the queue position / phase / live LLM stream. The
   single-work flow keeps the "back to the analysis" behaviour. */
$('#run-chip').addEventListener('click',()=>{
  if(RUNOBJ.jobId){
    navGo('jobs',null);
    followJob(RUNOBJ.jobId);
    requestAnimationFrame(()=>{$('#job-follow').scrollIntoView(
      {behavior:'smooth',block:'start'});});
  }
  else{
    goEvaluate();
    /* 2026-12-11 (tibo): single-work run — the chip must land on the LIVE
       analysis stream (#work, the text being written), NOT at the top of
       the form; only when the run already finished, land on the report. */
    requestAnimationFrame(()=>{
      const w=$('#work');
      if(w&&!w.classList.contains('hide'))
        w.scrollIntoView({behavior:'smooth',block:'start'});
      else{
        const r=$('#report');
        if(r&&r.children.length)
          r.scrollIntoView({behavior:'smooth',block:'start'});
      }
    });
  }
});
$('#work-back').addEventListener('click',()=>{$('#nav').querySelector('button[data-view="history"]').click();});

/* ---------------- report rendering ---------------- */
/* 2026-12-09 (tibo): the inline eval-notes field was removed from the
   evaluator (the subject is required, the backend resolves the eval notes
   from the subject row). The subject's OWN eval notes (text + PDF) are now
   shown in the context card (showAssignmentContextCard) — the old separate
   "Evaluation instructions used" card is gone. */

function showAssignmentContextCard(){
  const R=$('#report');if(!R)return;
  const instr=($('#instruction')?$('#instruction').value.trim():'');
  const doctext=($('#doc-text')?$('#doc-text').value.trim():'');
  const asgnObj=selectedAssignment();
  const acc=($('#accommodations')?$('#accommodations').value.trim():'');
  if(!instr&&!doctext&&!currentDocAudio&&!currentDocPdf&&!currentInstrPdf
     &&!currentInstrPhotos.length&&!currentDocPhotos.length&&!asgnObj&&!acc)return;
  let card=`<div class="card"><h2>${esc(t('rep.ctxUsed'))}</h2>`;
  if(asgnObj)
    card+=`<div style="margin-bottom:10px"><span class="pill soft">📋 ${esc(asgnObj.name)}</span>
      ${asgnObj.target_level?`<span class="pill">${t('an.assignmentTarget')}: ${levelPill(asgnObj.target_level)}</span>`:''}
      <span class="muted">${t('an.savedMedia')}</span></div>`;
  /* 2026-12-09: the subject's OWN eval notes (text / PDF) are shown here now —
     the old inline evaluator field was dead (subject is required). */
  if(asgnObj&&asgnObj.eval_notes)
    card+=`<div style="margin-bottom:8px"><b>${esc(t('td.eval'))}</b><pre style="white-space:pre-wrap;font-size:14px;margin:4px 0 0">${esc(asgnObj.eval_notes)}</pre></div>`;
  if(asgnObj&&asgnObj.eval_notes_pdf_name)
    card+=`<div style="margin-bottom:8px"><b>${esc(t('td.eval'))} — PDF</b> <span class="muted">${esc(asgnObj.eval_notes_pdf_name)}</span></div>`;
  if(instr)card+=`<div style="margin-bottom:10px"><b>${t('hist.instruction')}</b><pre style="white-space:pre-wrap;font-size:14px;margin:4px 0 0">${esc(instr)}</pre></div>`;
  if(doctext)card+=`<div style="margin-bottom:8px"><b>${t('hist.doc')}</b> <span class="muted">(text)</span><details style="margin-top:4px"><summary style="cursor:pointer;color:var(--acc)">${t('hist.showDoc')} (${doctext.length})</summary><pre style="white-space:pre-wrap;font-size:14px;margin:6px 0 0">${esc(doctext)}</pre></details></div>`;
  if(currentDocAudio)card+=`<div style="margin-bottom:8px"><b>${t('hist.doc')} — audio</b> <span class="muted">${esc(currentDocAudio.name)} · ${t('an.transcribed')}</span></div>`;
  if(currentDocPdf)card+=`<div style="margin-bottom:8px"><b>${t('hist.doc')} — PDF</b> <span class="muted">${esc(currentDocPdf.name)}</span></div>`;
  if(currentInstrPdf)card+=`<div style="margin-bottom:8px"><b>${t('hist.instruction')} — PDF</b> <span class="muted">${esc(currentInstrPdf.name)}</span></div>`;
  const ph=(arr)=>arr.length?`<div style="display:flex;flex-wrap:wrap;gap:6px;margin-top:4px">${arr.map((f,i)=>`<img src="${URL.createObjectURL(f)}" style="width:90px;height:70px;object-fit:cover;border:1px solid var(--line);border-radius:6px;display:block"><span style="font-size:10px;color:var(--muted)">${i+1}</span>`).join('')}</div>`:'';
  if(currentInstrPhotos.length)card+=`<div style="margin-bottom:8px"><b>${t('hist.instrPhotos')}</b> <span class="muted">${t('hist.readBy')}</span>${ph(currentInstrPhotos)}</div>`;
  if(currentDocPhotos.length)card+=`<div style="margin-bottom:8px"><b>${t('hist.docPhotos')}</b> <span class="muted">${t('hist.readBy')}</span>${ph(currentDocPhotos)}</div>`;
  if(acc)card+=`<div style="margin-top:8px"><b>⚖️ ${esc(t('rep.accom'))}</b><pre style="white-space:pre-wrap;font-size:14px;margin:4px 0 0">${esc(acc)}</pre></div>`;
  card+=`</div>`;
  R.insertAdjacentHTML('afterbegin',card);
}


/* --- Copy-text card (2026-11-21) ---------------------------------------
   What the AI actually read, shown in every written report: the OCR
   transcription of the page photos (when ready), the pasted text, or a
   live "OCR in progress" state that auto-refreshes when the auto-OCR job
   (enqueued by the backend right after the analysis) lands. Collapsed by
   default so the report stays lean. `ct` = d.copy_text from the report
   payload: {mode:'ocr'|'text'|'running'|'none', text?, job_id?}. */
function ctTextOfOcr(ocr){
  const lines=[];
  (ocr.pages||[]).forEach(pg=>(pg.lines||[]).forEach(ln=>{
    if((ln.text||'').trim())lines.push(ln.text);}));
  return lines.join('\n').trim();
}
/* Copy header (2026-12-13): the metadata written at the top of the copy
   (student / class / exercise type / date), extracted by a text LLM pass at
   OCR time and carried on the OCR blob. Rendered as a distinct labelled
   block above the transcription so the teacher sees the copy's own
   metadata instead of one big block of words. `ocr` = the .ocr endpoint's
   payload (or d.copy_text.header when available — same shape). */
function ctHeaderHtml(ocr,ct){
  const hdr=(ct&&ct.header)||ocr.header;
  if(!hdr||!Object.keys(hdr).length)return'';
  const row=(k,v,label)=>v?`<div class="hdr-row"><span class="hdr-k">${esc(t(label))}</span><span class="hdr-v">${esc(v)}</span></div>`:'';
  const ex=hdr.exercise_type?'<div class="hdr-row"><span class="hdr-k">'+esc(t('rep.headerExercise'))+'</span><span class="hdr-v"><span class="pill">'+esc(hdr.exercise_type==='comprehension_ecrite'?t('rep.ex.ec'):hdr.exercise_type==='comprehension_orale'?t('rep.ex.oc'):hdr.exercise_type==='expression_ecrite'?t('rep.ex.ee'):t('rep.ex.oe'))+'</span></span></div>':'';
  return `<div class="copytext-header">
    <div class="hdr-title">${esc(t('rep.header'))}</div>
    ${row('student_name',hdr.student_name,'rep.headerStudent')}
    ${row('class_name',hdr.class_name,'rep.headerClass')}
    ${ex}
    ${row('teacher_name',hdr.teacher_name,'rep.headerTeacher')}
    ${row('date',hdr.date,'rep.headerDate')}
    ${row('title',hdr.title,'rep.headerTitle')}
    <div class="hdr-hint muted">${esc(t('rep.headerHint'))}</div>
  </div>`;
}
/* The transcription text with the header lines visually marked apart:
   lines listed in ct.header_lines are rendered as .ct-hdr lines (tinted,
   with a small "header" tag) so the copy's metadata stands out even inside
   the raw transcription. Plain text is preserved exactly (copyable, and
   the Annoter word picker is unaffected — it reads ocr_json, not this). */
function ctTextHtml(ct){
  const lines=(ct.text||'').split('\n');
  const hdrIdx=new Set();
  (ct.header_lines||[]).forEach(hl=>{
    // header_lines are GLOBAL indices over the same flattened line list
    if(typeof hl==='number'&&hl>=0&&hl<lines.length)hdrIdx.add(hl);
  });
  if(!hdrIdx.size)return esc(ct.text||'');
  return lines.map((ln,i)=>{
    const s=esc(ln);
    return hdrIdx.has(i)?`<div class="ct-line ct-hdr"><span class="hdr-tag">${esc(t('rep.headerLine'))}</span> ${s}</div>`
                       :`<div class="ct-line">${s}</div>`;
  }).join('');
}
/* Build the copy-text card payload from an ocr blob (the .ocr endpoint's
   `ocr` field, or d.copy_text): text + header + global header line indices.
   Shared by the live report (copyTextPoll) and the history flow
   (histCopyTextOf in ui-history.js) — app.js loads after, but these are
   only CALLED at runtime, long after boot. */
function ctOcrPayload(ocr){
  if(!ocr||!ocr.pages)return null;
  const text=ctTextOfOcr(ocr);
  const header=(ocr.header&&typeof ocr.header==='object')?ocr.header:null;
  const lines=text.split('\n');
  const header_lines=header
    ?(header.header_lines||[]).filter(k=>typeof k==='number'&&k>=0&&k<lines.length)
    :[];
  return {mode:'ocr',text:text||null,header:header,
          header_lines:header_lines};
}
function copyTextCardHtml(ct,sid){
  if(!sid||!ct)return'';
  const open=(ct.mode==='running'||ct.mode==='none');
  let body='';
  if(ct.mode==='ocr'||ct.mode==='text'){
    const src=ct.mode==='ocr'?t('rep.copyTextOcr'):t('rep.copyTextPasted');
    const hdr=(ct.mode==='ocr')?ctHeaderHtml({header:ct.header},ct):'';
    const bodyTxt=ct.mode==='ocr'?ctTextHtml(ct):`<div class="copytext-box">${esc(ct.text||'')}</div>`;
    return `<div class="card copytext-card" data-cts="${sid}" data-ct="${ct.mode}">
      <details>
        <summary>${t('rep.copyText')} <span class="pill">${src}</span></summary>
        <div style="margin-top:8px">${hdr}${bodyTxt}</div>
      </details>
    </div>`;
  }
  if(ct.mode==='running'){
    body=`<div style="margin:8px 0"><p class="muted" style="margin:0">${t('rep.copyTextRunning')}</p>
      <span class="pill">🔍 ${t('annot.ocrRunning')}</span></div>`;
  } else {
    body=`<div style="margin:8px 0"><p class="muted" style="margin:0">${t('annot.noOcr')}</p>
      <button class="btn" data-ct-run="1">${t('rep.copyTextBtn')}</button></div>`;
  }
  return `<div class="card copytext-card" data-cts="${sid}" data-ct="${ct.mode}">
    <details ${open?'open':''}>
      <summary>${t('rep.copyText')} ${ct.mode==='running'?'<span class="pill">⏳</span>':''}</summary>
      ${body}
    </details>
  </div>`;
}
/* Poll the submission's OCR while the auto-OCR job is in flight; re-render
   the card IN PLACE when it lands. Guarded by document.contains so a
   re-rendered report's old card stops the timer. */
function copyTextPoll(card){
  if(!card||card._ctTimer)return;
  const sid=card.dataset.cts;
  card._ctTimer=setInterval(async()=>{
    if(!document.contains(card)){clearInterval(card._ctTimer);card._ctTimer=null;return;}
    try{
      const r=await api(`/api/submissions/${sid}.ocr`);
      if(r.ocr&&r.ocr.pages){
        clearInterval(card._ctTimer);card._ctTimer=null;
        const host=card.parentElement;
        card.outerHTML=copyTextCardHtml(ctOcrPayload(r.ocr),sid);
      }
    }catch(e){/* transient — keep polling */}
  },8000);
}
/* document-level delegation: the history flow re-serializes #hist-report
   via innerHTML (per-element listeners would detach). */
document.addEventListener('click',async function copyTextRunOcr(e){
  const b=e.target.closest('[data-ct-run]');
  if(!b)return;
  const host=b.closest('.copytext-card');if(!host)return;
  const sid=host.dataset.cts;b.disabled=true;
  try{
    const h=await api(`/api/submissions/${sid}/ocr`,{method:'POST'});
    const p=host.parentElement;
    host.outerHTML=copyTextCardHtml({mode:'running',job_id:h.job_id},sid);
    const nc=p&&p.querySelector?p.querySelector(`.copytext-card[data-cts="${sid}"]`):null;
    if(nc)copyTextPoll(nc);
  }catch(err){toast(t('annot.ocrErr')+' '+(err.message||''),6000);b.disabled=false;}
});


/* ── REPORT RENDERERS (P2.8 audit task 10 — "monstres" split) ─────────────
   renderReport was a 243-line monolith: unstructured fallback + every
   report card (exec / attestation / fluency / transcript /
   strengths+areas / matrix / feedback / actions). Now one named renderer
   per card + a thin composer that keeps the post-render DOM wiring.
   Rendered HTML is byte-identical to the pre-split function (verified
   with the old-vs-new innerHTML diff harness). */

  /* point 5: shared evidence-quote renderer (timestamp prefix highlighted).
     The matrix table and the attestation inline expansion both use it. */
function repQuote(e){
    const m=String(e||'').match(/^\[(\d+:?\d*)\]/);
    return m?`<li><span class="ts">[${m[1]}</span> ${esc(String(e).slice(6))}</li>`
            :`<li>"${esc(e)}"</li>`;
}

/* Unstructured report: no parsed matrix — raw LLM text + warnings
   + the OCR copy card (submission-level data, independent of the LLM grid). */
function renderReportUnstructured(d,P,R){
    /* The written-copy transcription (OCR / pasted text) is still worth
       showing even when the analysis produced no structured matrix — it is
       submission-level data, independent of the LLM grid. The Annoter
       button too (it only needs the submission's photos + OCR). */
    R.innerHTML=`<div class="card"><h2>${t('rep.unstructured')}</h2>
      ${d.warnings?.map(w=>`<div class="warn">${esc(w)}</div>`).join('')||''}
      <pre style="white-space:pre-wrap;font-size:14px">${esc(d.raw||'')}</pre>
      ${d.id?`<div class="actions" style="margin-top:10px"><button class="btn" data-annot-open="1">✏️ ${t('annot.btn')}</button> <button class="btn ghost" data-rerun="${d.id}" title="${esc(t('rep.newAnalysisHint'))}">↻ ${t('rep.newAnalysis')}</button></div>`
            :`<div class="actions"><button class="btn ghost" data-rerun="${d.id||''}">↻ ${t('rep.newAnalysis')}</button></div>`}</div>
      ${copyTextCardHtml(d.copy_text,d.submission_id)}`;
    if(d.copy_text&&d.copy_text.mode==='running'){
      const c=R.querySelector(`.copytext-card[data-cts="${d.submission_id}"]`);
      if(c)copyTextPoll(c);
    }
    window.__last={d,P};   /* keep history re-serialisation's poller restart working */
}

  /* point 4: the exec summary card is hidden when it has nothing to say —
     empty summary + no warnings + no overall level + no timing. */
function renderExecCard(d,P){
  const execContent=!!(P.executive_summary||'')||(d.warnings||[]).length>0||!!P.overall_level||d.elapsed_s!=null;
  return execContent?`
  <div class="card" id="report-top">
    <div style="display:flex;align-items:center;gap:12px;flex-wrap:wrap">
      <h2 style="margin:0">${t('rep.exec')}</h2>
      ${levelPill(P.overall_level)}
      ${(P.versus_target&&P.versus_target!=='n/a')
        ? `<span class="vt ${P.versus_target}" title="${esc(t('tip.vsTarget'))}">${t('rep.vsTarget')}: ${esc(P.versus_target)}</span>`:''}
      ${(P.confidence&&P.confidence!=='n/a')
        ? `<span class="pill">${t('rep.conf')}: ${esc(P.confidence)}</span>`:''}
      ${(d.report_lang&&d.report_lang!==LANG)
        ? `<span class="pill" title="${esc(t('rep.translateHint'))}">${t('rep.translatedIn').replace('{lang}',(LANG_FLAG[d.report_lang]||'')+ ' '+esc(t('lang.'+d.report_lang)||d.report_lang))}</span>`:''}
      ${d.elapsed_s!=null?`<span class="pill">${t('rep.modelTime')} ${d.elapsed_s}s</span>`:''}
    </div>
    ${(P.executive_summary||'')?`<p style="margin-top:10px">${esc(P.executive_summary)}</p>`:''}
    ${(d.warnings||[]).map(w=>`<div class="warn">${esc(w)}</div>`).join('')}
  </div>` : '';
}

function renderAttCard(d,P){
  const att=d.attestation;
    const init=attRecompute(att.breakdown,att.modalite);
    /* P1.2: the IA column only exists when an AI opinion actually ran
       (ai_data present). No opinion → 3-column table, no column of "–". */
    const hasAi=!!d.ai_data;
    const COLSPAN=hasAi?4:3;
    const thNote = att.modalite==='comprehension'
      ? 'A1≥3, A2≥9, B1≥15, B2≥30, C1≥60, C2≥90'
      : 'A1≥4, A2≥12, B1≥20, B2≥40, C1≥80, C2=120';
    /* point 4: /20 reference card is collapsible, closed by default —
       opened only when a note is already stored (re-open from history). */
    const n20open=(d.note20&&d.note20.note!=null)?' open':'';
    /* point 5: the per-criterion AI justification + verbatim evidence (from the
       Proof Matrix) is folded inline under each att row instead of a separate
       matrix table. Clicking the criterion name toggles it. The justification
       lives in P.rubric_mapping for an AI-first analysis, or in d.ai_data
       (the AI opinion) for the teacher-first "evaluate first → AI" flow —
       fall back per field so neither source is missed. */
    const attRowDetail=(b)=>{
      const findM=(src)=>((src&&src.rubric_mapping)||[]).find(x=>x.criterion===b.criterion);
      const e=findM(P)||{};
      const eAi=findM(d.ai_data)||{};
      const j=(e.justification||'')||(eAi.justification||'');
      const ev=(e.evidence&&e.evidence.length)?e.evidence:(eAi.evidence||[]);
      if(!j.trim()&&!ev.length)return {html:'',expandable:false};
      return {expandable:true,html:`<tr class="att-detail-row"><td colspan="${COLSPAN}">
        <span class="muted" style="font-size:11.5px;display:block;margin-bottom:4px" title="${esc(t('tip.just'))}">${t('rep.just')}${eAi.justification?' · '+esc(t('ai.last')):''}</span>
        ${j?`<div style="font-size:13px;margin-bottom:${ev.length?'8px':'0'}">${esc(j)}</div>`:''}
        ${ev.length?`<div class="quotes"><ul>${ev.map(repQuote).join('')}</ul></div>`:''}
      </td></tr>`};
    };
  return `
  <div class="card att-card" style="border-left:4px solid var(--acc)" data-att-modal="${esc(att.modalite||'expression')}">
    <div class="att-ess">
      <h2 style="margin:0;font-size:15px" title="${esc(t('tip.att'))}">${t('rep.attTitle')}</h2>
      <span class="att-level" title="${esc(t('tip.result'))}">${levelPill(init.att)}</span>
      <span class="muted" style="font-size:12.5px" title="${esc(t('tip.modalite'))}">${t('rep.rec')}</span>
      <span style="margin-left:auto"><span class="att-score">${init.score}</span><span style="font-size:13px;color:var(--muted)" title="${esc(t('tip.points'))}"> / ${att.score_max}</span></span>
      ${(d.note20&&d.note20.note!=null)?`<span class="n20mini" title="${esc(t('tip.note20'))}">${t('rep.note20Mini')} <b class="n20mini-note">${d.note20.note}</b></span>`:''}
    </div>
    <div class="tbl-wrap" style="margin:0 0 8px"><table class="att-table">
      <thead><tr><th title="${esc(t('tip.critGrid'))}" scope="col">${t('rep.critGrid')}</th><th style="width:18%" scope="col">${t('rep.levelEdit')}</th>${hasAi?`<th style="width:14%" title="${esc(t('tip.aiCol'))}" scope="col">${t('ai.col')}</th>`:''}<th style="width:8%" title="${esc(t('tip.points'))}" scope="col">${t('rep.points')}</th></tr></thead>
      <tbody>${(att.breakdown||[]).map(b=>{
        const sel = (b.level_norm||b.level||'');
        const det=attRowDetail(b);
        /* Tibo's rule (2026-12-20): the point input shows the stored
           adjusted_points when the teacher had overridden the score,
           otherwise the official level points. dataset.autoPts marks the
           value as level-driven so a later level change resets it.
           Tibo's request (2026-12-20): field hidden by default (pastille),
           shown on click/tap. */
        const hasAdj=(b.adjusted_points!=null);
        const ptsVal=hasAdj?b.adjusted_points:(PTS[sel]!=null?PTS[sel]:'');
        return `
        <tr class="att-main-row" data-crit="${esc(b.criterion)}">
          <td class="${det.expandable?'att-crit-cell':''}">${esc(gName(b.criterion))}</td>
          <td class="lvl-cell"><select class="att-lvl">
            <option value="">—</option>
            ${['A1','A2','B1','B2','C1','C2'].map(Lv=>
              `<option value="${Lv}" ${sel===Lv?'selected':''}>${Lv}</option>`).join('')}
          </select>
          <button type="button" class="att-lvl-pill" data-lv-pick="1" aria-label="${esc(t('rep.levelEdit'))}">${sel?levelPill(sel):'<span class="muted">—</span>'}<span class="lv-tap">✎</span></button></td>
          ${hasAi?'<td class="ai-cell"></td>':''}
          <td class="att-pts-cell">
            <button type="button" class="att-pts-pill" data-pts-pick="1" aria-label="${esc(t('tip.points'))}">
              <span class="att-pts-display">${ptsVal!==''?ptsVal:'—'}</span>
              <span class="pts-tap">✎</span>
            </button>
            <input type="number" class="att-pts-in" min="1" max="${att.score_max}" value="${ptsVal}" data-auto-pts="${hasAdj?'0':'1'}" title="${esc(t('tip.points'))}">
            <span class="muted" style="font-size:12px"> / ${att.score_max}</span>
          </td></tr>
        ${det.html}`;}).join('')}
      </tbody>
    </table></div>
    <div class="warn att-pts-warn" style="display:none"></div>
    <div class="warn att-unmapped" style="display:none"></div>
    <p class="muted" style="margin:0 0 8px;font-size:12.5px">${t('rep.thresholds')} ${esc(att.modalite)}) : ${thNote}</p>
    <details class="note20-fold"${n20open}>
      <summary><span>${t('rep.note20Title')}</span></summary>
      <div class="card note20-card" style="background:transparent">
      <div class="row" style="gap:14px;flex-wrap:wrap;align-items:center">
        <label style="font-size:13px">${t('rub.convClass')}
          <select class="n20-classe"><option value="seconde" ${note20Sel(d,'classe','seconde')}>Seconde</option><option value="premiere" ${note20Sel(d,'classe','premiere')}>Première</option><option value="terminale" ${note20Sel(d,'classe','terminale')}>Terminale</option></select></label>
        <label style="font-size:13px">${t('rub.convTrack')}
          <select class="n20-track"><option value="LVA" ${note20Sel(d,'track','LVA')}>LVA</option><option value="LVB" ${note20Sel(d,'track','LVB')}>LVB</option></select></label>
        <label style="font-size:14px;font-weight:600">${t('rep.note20')}
          <input class="n20-in" type="number" min="0" max="45" step="0.5" placeholder="0–20" value="${(d.note20&&d.note20.note!=null?d.note20.note:'')}" style="width:96px;font-size:16px;font-weight:700;padding:6px 8px"></label>
        <div class="n20-res" style="font-size:14px"></div>
      </div>
      <div class="n20-sug" style="margin-top:10px"></div>
      <div class="n20-meta" style="font-size:12.5px;margin:10px 0 4px"></div>
      <div class="n20-bands" style="margin:6px 0 0"></div>
      <p class="muted" style="margin:8px 0 0;font-size:12px">${t('rep.noteHint')}</p>
      </div>
    </details>
    <p class="muted" style="margin-top:8px">${t('rep.recalc')}${att.score_max} ${t('rep.recalcTail')}</p>
    ${d.id
      ? `<button class="btn" id="att-save" style="margin-top:10px">${d.validated?t('rep.saveAgain'):t('rep.saveAtt')}</button>`
      : ''}
    ${(d.id && d.rubric_id)?`<button class="btn" id="att-eval" style="margin-top:10px;margin-left:10px">${d.validated?t('eval.btnAgain'):t('eval.btn')}</button>`:''}
  </div>`;

}

function renderFluencyCard(d){
  const fl=d.fluency;
  return fl?`<div class="card"><h2>${t('rep.fluency')} <span class="pill">${t('rep.fluencyPill')}</span></h2>
    <div class="kv">
      <div class="box"><b>${fl.wpm}</b><span>${t('rep.wpm')}</span></div>
      <div class="box"><b>${fl.word_count}</b><span>${t('rep.words')}</span></div>
      <div class="box"><b>${fl.notable_pause_count}/${fl.pause_count_total}</b><span>${t('rep.pauses')}</span></div>
      <div class="box"><b>${fl.longest_pause_s}s</b><span>${t('rep.longest')}</span></div>
      <div class="box"><b>${fl.hesitation_count}</b><span>${t('rep.hesit')}</span></div>
    </div>
    ${fl.hesitation_examples?.length?`<p class="muted">${t('rep.examples')} ${fl.hesitation_examples.map(esc).join(' · ')}</p>`:''}
    <p class="muted">${esc(fl.note)}</p>
  </div>` : '';
}

function renderTranscriptCard(d){
  return d.transcript?`<div class="card"><details open>
  <summary>${t('rep.transcript')} <span class="pill">${esc(d.transcript.language||'')}</span> <span class="pill">${fmtTs(d.transcript.duration_s||0)}</span></summary>
  <div class="transcript" style="margin-top:8px">${(d.transcript.segments||[]).map(s=>
    `<div class="line"><span class="ts">[${fmtTs(s.start)} → ${fmtTs(s.end)}]</span>${esc(s.text)}</div>`).join('')}</div>
  </details></div>` : '';
}

  /* point 11: the strong-points / areas row only renders when at least one
     side has content — an empty card with "None recorded." reads like a bug.
     The feedback card is hidden when the model produced nothing; the
     actions (copy/print/download) live in their own card so the print
     button (point 10) stays reachable even without feedback.
     (NOTE: kept OUTSIDE the big R.innerHTML template literal below — a
     block comment INSIDE a backtick string is rendered as visible text, not
     a comment, which is what leaked "None recorded." into every report.) */
function renderStrengthsAreasRow(P){
  const sp=(P.strong_points||[]).map(s=>`
    <li><b>${esc(s.type||'')}</b> ${levelPill(s.level)} ${esc(s.note||'')}
    <div class="quotes"><ul><li>"${esc(s.quote||'')}"</li></ul></div></li>`).join('');
  const ai=(P.areas_for_improvement||[]).map(a=>`
    <li><b>${esc(a.domain||'')}</b> — ${esc(a.pattern||'')}
    <div class="quotes"><ul>${(a.evidence||[]).map(repQuote).join('')}</ul></div></li>`).join('');
  return sp||ai?`<div class="row">
    ${sp?`<div class="card" style="flex:1"><h3 style="margin-top:0">${t('rep.strong')}</h3><ul class="quotes">${sp}</ul></div>`:''}
    ${ai?`<div class="card" style="flex:1"><h3 style="margin-top:0">${t('rep.areas')}</h3><ul class="quotes">${ai}</ul></div>`:''}
  </div>` : '';
}

function renderMatrixCard(P){
  const rm=(P.rubric_mapping||[]).map(m=>`
    <tr><td><b>${esc(gName(m.criterion||''))}</b></td>
      <td>${levelPill(m.suggested_level)}</td>
      <td>${esc(m.justification||'')}
      <div class="quotes"><ul>${(m.evidence||[]).map(repQuote).join('')}</ul></div></td></tr>`).join('');
  return `  <div class="card"><h2>${t('rep.matrix')}</h2>
    <table><thead><tr><th style="width:22%" scope="col">${t('rep.criterion')}</th><th style="width:12%" scope="col">${t('rep.suggested')}</th><th scope="col">${t('rep.just')}</th></tr></thead>
    <tbody>${rm}</tbody></table>
    <p class="muted" style="margin-top:8px">${t('rep.recNote')}</p>
  </div>`;
}

function renderFeedbackCard(fb){
  return (fb.key_success||fb.target_area||fb.comment)?`<div class="card"><div class="feedback">
    <h4>${t('rep.feedback')}</h4>
    ${fb.key_success?`<p><b>${t('rep.keySuccess')}</b> ${esc(fb.key_success)}</p>`:''}
    ${fb.target_area?`<p><b>${t('rep.targetArea')}</b> ${esc(fb.target_area)}</p>`:''}
    ${fb.comment?`<p style="margin:${(fb.key_success||fb.target_area)?'12px 0 0':'0'}"><b>${t('rep.comment')}</b> ${esc(fb.comment)}</p>`:''}
  </div></div>` : '';
}

function renderActionsCard(d){
  return `<div class="card actions-card">
  <div class="actions">
    ${d.id?`<button class="btn" data-annot-open="1">✏️ ${t('annot.btn')}</button>`:''}
    ${d.id?`<button class="btn" data-fr-open="${d.id}">📄 ${t('rep.frBtn')}</button>`:''}
    <button class="btn" id="copy-fb">${t('rep.copy')}</button>
    <button class="btn ghost" onclick="window.print()">${t('rep.print')}</button>
    <button class="btn ghost" onclick="downloadReport()">${t('rep.download')}</button>
    ${d.id?`<button class="btn ghost" data-translate="${d.id}" title="${esc(t('rep.translateHint'))}">${t('rep.translate')}</button>`:''}
  </div></div>`;
}

function renderReport(d, targetSel='#report'){
  const P=d.data,R=$(targetSel);
  d.id=d.id||d.analysis_id;   // SSE done payload carries analysis_id
  /* 2026-11-28 round 4: a LIVE report in the form view un-sticks the
     accordion plan + mobile CTA band (see #view-analyze.report-open CSS).
     History/job-follow reports don't touch the form view. */
  if(targetSel==='#report')$('#view-analyze').classList.add('report-open');
  /* per-root data; the job-follow card's render is throwaway (it must NOT
     clobber LIVE_D, which the real Analyze view re-renders from) */
  if(targetSel==='#hist-report')HIST_D=d;
  else if(targetSel!=='#job-follow-report')LIVE_D=d;
  if(!d.parsed||!P){renderReportUnstructured(d,P,R);return;}
  const fb=P.student_feedback||{};
  const att=d.attestation;
  R.innerHTML=`
  ${renderExecCard(d,P)}
  ${att?renderAttCard(d,P):''}
  ${(d.id && d.rubric_id)?`<div class="ai-banner-card" data-aid="${d.id}"></div>`:''}
  ${renderFluencyCard(d)}
  ${renderTranscriptCard(d)}
  ${copyTextCardHtml(d.copy_text,d.submission_id)}
  ${renderStrengthsAreasRow(P)}
  ${!att?renderMatrixCard(P):''}
  ${renderFeedbackCard(fb)}
  ${renderActionsCard(d)}`;
  window.__last={d,P};
  /* copy-text card: start the auto-refresh poller when the auto-OCR job is
     still in flight (the card renders in the "running" state). */
  if(d.copy_text&&d.copy_text.mode==='running'){
    const c=R.querySelector(`.copytext-card[data-cts="${d.submission_id}"]`);
    if(c)copyTextPoll(c);
  }
  $('#copy-fb').onclick=()=>{navigator.clipboard.writeText(fb.comment||'').then(()=>toast('Copied'));};
  // Live recalc of score + attestation on level edit is delegated to the
  // document-level handler `attRecalcDelegated` (registered once at boot, below)
  // — the same robustness pattern as the save button, because the history flow
  // re-serializes #hist-report via innerHTML which would detach per-element
  // listeners.
  // Official /20 note card: REFERENCE ONLY (never assigns the level — project
  // rule). Its inputs are wired by the document-level `attNote20Delegated`
  // handler below; the template pre-fills the saved value via value/selected.
  // Initial paint of the attestation card (score, levels, /20 reference card).
  // Input listeners (.att-lvl change, .n20-* input/change) are attached ONCE at
  // boot as document-level delegations (attReportDelegated, just below), so
  // they survive the history flow's innerHTML re-serialisation.
  if(att)attPaintReport(R);
  // Dual-mode: AI opinion banner (mode picker / last opinion + recap) and the
  // per-criterion IA column inside the attestation table.
  paintAiBanner(R,d);
  paintAiCell(R,d);
  /* point 10: the printable attestation sheet (print-only, in #print-root).
     Built from the attestation data + the student/task/target context of the
     flow that rendered this report. Re-painted on level edits by attPaintPrint. */
  if(att){
    const ctx=reportPrintCtx(targetSel,d);
    printSheet(att, attRecompute((att.breakdown||[]),att.modalite||'expression'), ctx);
  }
  // Teacher's counter-proposal button. Its handler is a SINGLE delegated
  // listener on document (registered once at boot, just below) because the
  // history flow re-serializes #hist-report via innerHTML AFTER
  // renderReport() — which would detach any listener attached to the button.
  // Delegation survives the innerHTML round-trip; state comes from
  // window.__last (id) + the live DOM.
}
// Registered ONCE (idempotent): works for the live #report and the history
// #hist-report clone alike. On save: PUT /api/analyses/{id} (levels + /20
// note + validate=true), then RE-FETCH from the server and re-render, so the
// validated pill + prefilled note come from the persisted state (single
// source of truth), and the history list badges refresh.
document.addEventListener('click', async function attSaveDelegated(e){
  const btn=e.target.closest('#att-save');
  if(!btn) return;
  e.preventDefault();
  const L=window.__last;
  const id=(L&&L.d&&L.d.id)||((HIST_SEL||{})._aid);
  if(!id){ toast(t('rep.saveErr')); return; }
  const card=btn.closest('.att-card');
  const levels={};
  const points={};
  card.querySelectorAll('tr.att-main-row').forEach(tr=>{
    const sel=tr.querySelector('.att-lvl');
    const ptsIn=tr.querySelector('.att-pts-in');
    if(sel) levels[critKey(tr)]=sel.value;
    /* Tibo's rule (2026-12-20): send null for criteria whose point input is
       empty (level-driven) so the server clears any previously stored
       adjusted_points. Only send an int when the teacher actually typed a
       value. */
    if(ptsIn){
      const v=ptsIn.value.trim();
      if(v!==''){
        const n=parseInt(v);
        if(!isNaN(n)) points[critKey(tr)]=n;
      } else {
        points[critKey(tr)]=null;   // explicit reset to official level points
      }
    }
  });
  const scope=(btn.closest('#hist-report')||btn.closest('#report')||document);
  const n20el=scope.querySelector('.note20-card');
  const inp=n20el?n20el.querySelector('.n20-in'):null;
  const noteVal=inp?inp.value.trim():'';
  const body={levels};
  if(Object.keys(points).length>0) body.points=points;
  if(noteVal!==''){
    body.note20={modalite:(L.d.attestation||{}).modalite||'expression',
      classe:n20el.querySelector('.n20-classe').value,
      track:n20el.querySelector('.n20-track').value,
      note:parseFloat(noteVal)};
  } else body.note20=null;
  body.validate=true;
  btn.disabled=true;
  try{
    await api('/api/analyses/'+id,{method:'PUT',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify(body)});
    toast(t('rep.saveToast'));
    const inHist=!!btn.closest('#hist-report');
    if(inHist){
      // renderHistoryDetail re-fetches from the server and re-renders the whole
      // report with the persisted validated state + prefilled /20 note.
      loadHistory();                       // refresh the ✓ / 13/20 badges on the list
      await renderHistoryDetail(Object.assign({},HIST_SEL._row,{sub:HIST_SEL._sub,aid:id}));
      $('#hist-report').scrollIntoView({behavior:'smooth',block:'start'});
    }else{
      const a=await api('/api/analyses/'+id);
      L.d=Object.assign({},L.d,{id,validated:true,note20:a.note20||null,
        attestation:a.attestation||null,matrix:a.matrix||L.d.matrix,
        data:a.matrix||L.d.data,ai_data:a.ai_matrix||L.d.ai_data,
        aiMode:a.ai_mode||L.d.aiMode,aiAt:a.ai_at||L.d.aiAt});
      renderReport(L.d,'#report');
    }
  }catch(err){
    toast(t('rep.saveErr')+': '+(err.message||''),6000);
    btn.disabled=false;
  }
},false);
/* Delegated wiring for the attestation card inputs — registered ONCE so the
   history flow's innerHTML re-serialisation can't detach them. On any level
   edit or /20-class/track/note change, repaint the whole attestation card
   (score + level + /20 reference table + comparison) from the live DOM.
   Tibo's rule (2026-12-20): when the teacher changes a criterion LEVEL, the
   per-criterion score resets to the OFFICIAL points of the new level — a
   manual point adjustment never survives a level change. */
document.addEventListener('change', function(e){
  const lvl=e.target.closest&&e.target.closest('.att-lvl');
  if(lvl){
    const tr=lvl.closest('tr');
    const ptsIn=tr?tr.querySelector('.att-pts-in'):null;
    if(ptsIn){
      const newLv=lvl.value;
      const official=PTS[newLv]!=null?PTS[newLv]:'';
      ptsIn.value=official;
      ptsIn.dataset.autoPts='1';   // back to level-driven
    }
    const card=lvl.closest('.att-card'); if(card)attPaintReport(card); return;
  }
  if(e.target.closest&&e.target.closest('.note20-card')){
    const card=e.target.closest('.att-card'); if(card)attPaintReport(card);
  }
},false);
/* point 5: clicking an att criterion name toggles its inline
   justification/evidence row. Document-level delegation so the
   history flow's innerHTML re-serialisation can't detach it. */
document.addEventListener('click', function(e){
  const cell=e.target.closest&&e.target.closest('.att-table .att-crit-cell');
  if(!cell)return;
  const row=cell.closest('tr');
  row&&row.classList.toggle('open');
},false);
document.addEventListener('input', function(e){
  if(e.target.classList&&e.target.classList.contains('att-pts-in')){
    e.target.dataset.autoPts='0';   // user edited, don't auto-sync
    const card=e.target.closest('.att-card'); if(card)attPaintReport(card);
    return;
  }
  if(e.target.classList&&e.target.classList.contains('n20-in')){
    const card=e.target.closest('.att-card'); if(card)attPaintReport(card);
  }
},false);
/* Tibo's request (2026-12-20): when the points input loses focus (blur),
   hide it again and show the pastille. Also handle Enter key to blur. */
document.addEventListener('focusout', function(e){
  if(e.target.classList&&e.target.classList.contains('att-pts-in')){
    const cell=e.target.closest('.att-pts-cell');
    const pill=cell?cell.querySelector('.att-pts-pill'):null;
    if(pill&&e.target.value!==''){
      // Only hide if there's a value; if empty, keep input visible for editing
      pill.style.display='inline-flex';
      e.target.style.display='none';
    }
  }
},false);
document.addEventListener('keydown', function(e){
  if(e.target.classList&&e.target.classList.contains('att-pts-in')&&e.key==='Enter'){
    e.target.blur();
  }
},false);
/* P2 mobile inline level editing — bottom sheet. Tapping a .att-lvl-pill in
   the attestation table (report or history detail) opens #lvl-sheet with the
   A1..C2 buttons for that criterion; picking one writes the value into the
   row's real .att-lvl select and fires 'change', so the existing attPaintReport
   delegation recomputes the score / attested level / IA column. The sheet's
   state (open row) is LVL_SHEET; all wiring is document-level delegation so
   the history flow's innerHTML re-serialisation can't detach it. */
let LVL_SHEET=null;   /* {row: <tr>, sel: <select>} while open, else null */
function lsTitleFor(row){return (row&&row.cells&&row.cells[0])?gName(critKey(row)):'';}
function lsRender(){
  if(!LVL_SHEET)return;
  const cur=LVL_SHEET.sel.value;
  $('#ls-title').textContent=lsTitleFor(LVL_SHEET.row);
  const btn=(Lv,clear=false)=>clear?
    `<button type="button" class="lvl-sheet-btn clear${Lv?'' :''}" data-lsv="">${t('lvl.clear')}</button>`:
    `<button type="button" class="lvl-sheet-btn${cur===Lv?' on':''}" data-lsv="${Lv}">
       <span class="ls-lv level ${levelClass(Lv)}">${Lv}</span>
       <span class="ls-pts">${PTS[Lv]!=null?PTS[Lv]:'—'} pt</span></button>`;
  $('#ls-grid').innerHTML=CEFR_ORDER.map(Lv=>btn(Lv)).join('')+(cur?btn('',true):'');
}
function lsOpen(row){
  if(!row)return;
  const sel=row.querySelector('.att-lvl');
  if(!sel)return;
  LVL_SHEET={row:row,sel:sel};
  lsRender();
  $('#lvl-sheet').classList.add('show');
}
function lsClose(){
  LVL_SHEET=null;
  const s=$('#lvl-sheet'); s.classList.remove('show');
}
document.addEventListener('click', function(e){
  const pick=e.target.closest&&e.target.closest('.att-lvl-pill');
  if(pick){
    e.preventDefault();
    lsOpen(pick.closest('tr'));
    return;
  }
  /* Tibo's request (2026-12-20): points field hidden by default (pastille),
     shown on click/tap. Click the pastille → reveal the real input + focus it. */
  const ptsPick=e.target.closest&&e.target.closest('.att-pts-pill');
  if(ptsPick){
    e.preventDefault();
    const cell=ptsPick.closest('.att-pts-cell');
    const inp=cell?cell.querySelector('.att-pts-in'):null;
    if(inp){
      ptsPick.style.display='none';
      inp.style.display='inline-block';
      inp.focus();
      inp.select();
    }
    return;
  }
  const b=e.target.closest&&e.target.closest('#ls-grid .lvl-sheet-btn');
  if(b&&LVL_SHEET){
    LVL_SHEET.sel.value=b.dataset.lsv||'';
    LVL_SHEET.sel.dispatchEvent(new Event('change',{bubbles:true}));
    lsClose();
    return;
  }
  if(e.target.closest&&e.target.closest('#ls-close')){lsClose();}
},false);
document.addEventListener('keydown',e=>{
  if(!LVL_SHEET||e.key!=='Escape')return;
  e.stopPropagation();           /* don't let Esc close the history detail too */
  lsClose();
},true);
/* ---------------- dual-mode: AI opinion banner + run-ai (SSE) ---------------- */
/* The AI opinion lives in d.ai_data (from analyses.ai_matrix_json) + d.aiMode.
   LAST OPINION WINS — run-ai overwrites the previous one (backend contract).
   paintAiBanner/paintAiCell take the report's d explicitly so the history flow
   (which does NOT update window.__last) gets correct data too. */
const AIOP={running:false,cancel:false,pendingRerun:false};
let LIVE_D=null,HIST_D=null;   // last report data per root (#report / #hist-report)
function rootD(root){
  const inHist=root&&root.closest?root.closest('#hist-report'):!!(root&&root.querySelector&&root.querySelector('#hist-report'));
  return inHist?HIST_D:LIVE_D;
}
function aiCellFor(critName,lv,d){
  const e=((d&&d.ai_data||{}).rubric_mapping||[]).find(x=>x.criterion===critName);
  const aiL=e?e.suggested_level:'';
  if(!aiL)return '<span class="muted" style="font-size:12px">—</span>';
  if(!lv)return `<span class="ai-pill">${esc(aiL)}</span>`;
  if(aiL===lv)return `<span class="ai-pill">${esc(aiL)}</span> <span class="ai-chip ok">✓</span>`;
  return `<span class="ai-pill">${esc(aiL)}</span> <span class="ai-chip diff">≠</span>`;
}
function paintAiCell(root,d){
  d=d||rootD(root);
  root=root||document;
  root.querySelectorAll('.att-card').forEach(card=>{
    card.querySelectorAll('.att-table tbody tr').forEach(tr=>{
      const cell=tr.querySelector('.ai-cell');
      const sel=tr.querySelector('.att-lvl');
      if(cell&&sel)cell.innerHTML=aiCellFor(critKey(tr),sel.value,d);
    });
  });
}
function paintAiRecap(root,d){
  root.querySelectorAll('.ai-recap').forEach(strip=>{
    if(!d||!d.ai_data)return;
    const aiRows=(d.ai_data||{}).rubric_mapping||[];
    // Prefer the LIVE teacher levels from the DOM (the report's .att-lvl
    // selects) so the recap recomputes when the teacher edits a level;
    // fall back to the stored matrix levels when no table is in the DOM.
    // (point 5: only .att-main-row carry a select — skip the inline
    //  .att-detail-row evidence rows)
    const rows=[...root.querySelectorAll('.att-table tbody tr.att-main-row')];
    let ok=0,diff=0,empty=0;
    if(rows.length){
      rows.forEach(tr=>{
        const crit=critKey(tr);
        const tl=(tr.querySelector('.att-lvl')||{}).value||'';
        const a=(aiRows.find(x=>x.criterion===crit)||{}).suggested_level||'';
        if(!tl)empty++;
        else if(a===tl)ok++;
        else diff++;
      });
    }else{
      ((d.data||{}).rubric_mapping||[]).forEach(e=>{
        const tl=e.suggested_level||'';
        const a=(aiRows.find(x=>x.criterion===e.criterion)||{}).suggested_level||'';
        if(!tl)empty++;
        else if(a===tl)ok++;
        else diff++;
      });
    }
    const chips=[
      empty?`<span class="ai-chip none">${empty} ${esc(t('ai.unfilled'))}</span>`:'',
      ok?`<span class="ai-chip ok">${ok} ${esc(t('ai.confirm'))}</span>`:'',
      diff?`<span class="ai-chip diff">${diff} ${esc(t('ai.diff'))}</span>`:''
    ].join('');
    strip.innerHTML=`<span class="muted" style="font-size:13px" title="${esc(t('tip.aiCol'))}">${esc(t('ai.vsLevels'))}</span>${chips}
      ${d.aiAt?`<span class="meta">${t('ai.last')} ${new Date(d.aiAt).toLocaleTimeString('fr-FR',{hour:'2-digit',minute:'2-digit'})}</span>`:''}`;
  });
}
function paintAiBanner(root,d,runningMode){
  d=d||rootD(root);
  root=root||document;
  const banner=root.querySelector('.ai-banner-card');
  if(!banner||!banner.dataset.aid)return;
  const id=+banner.dataset.aid;
  const aiMode=(runningMode!=null?runningMode:(d&&d.aiMode))||null;
  const aiAt=(d&&d.aiAt)||null;
  const hasOp=!!(d&&d.ai_data);
  const showPicker=AIOP.pendingRerun||!hasOp;
  const modeSel=(AIOP.pendingRerun||(runningMode!=null))?aiMode||'blind':'blind';
  const modeTxt=m=>m==='aware'?esc(t('ai.aware')):esc(t('ai.blind'));
  if(AIOP.running){
    banner.innerHTML=`<h3>🤖 ${esc(t('ai.running'))} <span class="ai-pill">${modeTxt(aiMode)}</span></h3>
      <p class="ai-seg-hint">${aiMode==='aware'?esc(t('ai.awareHint')):esc(t('ai.blindHint'))}</p>
      <div class="ai-runbox"></div>
      <button class="btn ghost ai-wide" id="ai-cancel" style="margin-top:10px">✕</button>`;
    return;
  }
  if(showPicker){
    banner.innerHTML=`<h3>✨ ${esc(t('ai.banner'))}</h3>
      <p>${AIOP.pendingRerun?esc(t('ai.rerunHint')):(hasOp?esc(t('ai.bannerAiFirst')):esc(t('ai.bannerAfter')))}</p>
      <div class="ai-seg">
        <button data-mode="blind" class="${modeSel==='blind'?'on':''}">🤖 ${esc(t('ai.blind'))}</button>
        <button data-mode="aware" class="${modeSel==='aware'?'on':''}">👀 ${esc(t('ai.aware'))}</button>
      </div>
      <p class="ai-seg-hint">${modeSel==='aware'?esc(t('ai.awareHint')):esc(t('ai.blindHint'))}</p>
      <button class="btn ai ai-wide" id="ai-run">${AIOP.pendingRerun?'↻ ':''}${esc(t('ai.run'))}</button>`;
    return;
  }
  const fb=((d&&d.ai_data||{}).student_feedback)||{};
  banner.innerHTML=`<h3 title="${esc(t('tip.aiCol'))}">🤖 ${esc(t('ai.received'))} <span class="ai-pill">${modeTxt(aiMode)}</span>
    ${aiAt?`<span class="muted" style="font-weight:400;font-size:12.5px">${t('ai.last')} ${new Date(aiAt).toLocaleTimeString('fr-FR',{hour:'2-digit',minute:'2-digit'})}</span>`:''}</h3>
    <div class="ai-recap"></div>
    <div class="feedback" style="margin-bottom:10px">
      <p><b>${esc(t('rep.keySuccess'))}</b> ${esc(fb.key_success||'')}</p>
      <p><b>${esc(t('rep.targetArea'))}</b> ${esc(fb.target_area||'')}</p>
      <p style="margin:0"><b>${esc(t('rep.comment'))}</b> ${esc(fb.comment||'')}</p>
    </div>
    <button class="btn ghost-warn ai-wide" id="ai-rerun">${esc(t('ai.rerun'))}</button>`;
  // (NO direct .onclick here: the document-level delegated handler below owns
  // #ai-rerun. A direct handler would fire first, re-render the banner to the
  // picker state, and detach the clicked button — the delegated handler would
  // then see a null .closest('.ai-banner-card') and crash on .parentElement.)
  paintAiRecap(root,d);
}
function startRunAi(id,inHist){
  inHist=inHist==='hist';   // callers pass 'hist'|'live' (string!)
  if(AIOP.running)return;
  const bannerRoot=inHist?document.querySelector('#hist-report'):document.querySelector('#report')||document;
  const banner=bannerRoot.querySelector('.ai-banner-card');
  const modeBtn=banner?banner.querySelector('.ai-seg button.on'):null;
  const mode=modeBtn?modeBtn.dataset.mode:'blind';
  const ctrl=new AbortController();
  let jobId=null;
  const cancelOp=()=>{
    try{ctrl.abort();}catch(e){}
    if(jobId!=null)api(`/api/jobs/${jobId}/cancel`,{method:'POST'}).catch(()=>{});
  };
  AIOP.running=true;AIOP.cancel=false;AIOP.abort={abort:cancelOp};
  const dNow=rootD(bannerRoot)||{};
  paintAiBanner(bannerRoot,dNow,mode);
  const runBox=bannerRoot.querySelector('.ai-banner-card .ai-runbox');
  const push=ln=>{if(runBox){const d2=document.createElement('div');d2.textContent=ln;runBox.appendChild(d2);runBox.scrollTop=runBox.scrollHeight;}};
  push('> '+t('an.working'));
  /* The run-ai POST now returns a JOB HANDLE (JSON) — the LLM work happens in
     the background worker. Follow the job's live events (meta → phase* →
     token* → result → done|cancelled|error) until the terminal event. */
  const res=fetch('/api/analyses/'+id+'/run-ai',{method:'POST',signal:ctrl.signal,
      headers:{'Content-Type':'application/json'},body:JSON.stringify({mode,ui_language:LANG})})
    .then(r=>{if(!r.ok)return r.json().then(j=>{throw new Error((j.detail||'request failed')+'')});return r;})
    .then(r=>r.json())
    .then(handle=>{
      jobId=handle.job_id;
      return fetch(`/api/jobs/${jobId}/events`,{signal:ctrl.signal})
        .then(sr=>{
          const reader=sr.body.getReader(),dec=new TextDecoder();let buf='';
          return new Promise((resolve,reject)=>{
            let result=null,terminal=null;
            (function step(){reader.read().then(({value,done:dn})=>{
              if(dn){terminal?resolve(terminal):reject(new Error('stream ended without a result'));return;}
              buf+=dec.decode(value,{stream:true});
              let i;
              while((i=buf.indexOf('\n\n'))>=0){
                const chunk=buf.slice(0,i);buf=buf.slice(i+2);
                const lines=chunk.split('\n');
                const ev=lines.find(l=>l.startsWith('event:'))?.slice(6).trim()||'message';
                const data=lines.filter(l=>l.startsWith('data:')).map(l=>l.slice(5)).join('\n');
                let x;try{x=JSON.parse(data)}catch(e){continue}
                if(ev==='phase'&&x.phase)push('· '+(t('jobs.phase.'+x.phase)||x.phase));
                else if(ev==='token')push(x.t);
                else if(ev==='result')result=x;
                else if(ev==='done')terminal={result};
                else if(ev==='cancelled')terminal={cancelled:true};
                else if(ev==='error')reject(new Error(x.error||'AI analysis failed'));
                else if(ev==='ping'){/* heartbeat */}
              }
              step();}).catch(e=>{ctrl.signal.aborted?reject(new Error('cancelled')):reject(e);});})();
          });
        });
    });
  res.then(out=>{
    AIOP.running=false;AIOP.cancel=false;AIOP.pendingRerun=false;
    if(out.cancelled){
      if(inHist)renderHistoryDetail(Object.assign({},(HIST_SEL||{})._row||{},{sub:HIST_SEL?HIST_SEL._sub:null,aid:id}));
      else if(LIVE_D)renderReport(LIVE_D,'#report');
      return;
    }
    const rep=out.result||{};
    if(inHist){
      loadHistory();
      renderHistoryDetail(Object.assign({},(HIST_SEL||{})._row||{},{sub:HIST_SEL?HIST_SEL._sub:null,aid:id}));
      $('#hist-report').scrollIntoView({behavior:'smooth',block:'start'});
    }else{
      /* the report's d gains the fresh AI opinion (last opinion wins); the
         report itself (attestation table, feedback) is re-rendered from the
         server's report payload so it carries rubric/attestation too. */
      const base=LIVE_D||(window.__last&&window.__last.d)||{};
      LIVE_D=Object.assign({},base,{ai_data:rep.ai_data||null,aiMode:rep.aiMode||mode,
        aiAt:rep.aiAt||new Date().toISOString(),
        copy_text:rep.copy_text||base.copy_text||null,
        rubric_id:rep.rubric_id||base.rubric_id||null,
        rubric_name:rep.rubric_name||base.rubric_name||null});
      window.__last={d:LIVE_D,P:LIVE_D.data};
      renderReport(LIVE_D,'#report');
      $('#report').scrollIntoView({behavior:'smooth',block:'start'});
    }
    toast('✓ '+t('ai.received'),5000);loadHistory();
  }).catch(err=>{
    AIOP.running=false;AIOP.cancel=false;
    if(err.message==='cancelled'){toast('✕',2000);}
    else toast(t('ai.runFailed')+': '+(err.message||''),6000);
    if(inHist)renderHistoryDetail(Object.assign({},(HIST_SEL||{})._row||{},{sub:HIST_SEL?HIST_SEL._sub:null,aid:id}));
    else if(LIVE_D)renderReport(LIVE_D,'#report');
  });
}
/* Delegated wiring for the AI banner — registered ONCE at boot because the
   history flow re-serializes #hist-report via innerHTML AFTER paintAiBanner,
   which would detach any per-element listener (same robustness rule as
   #att-save). Mode toggle + run + rerun + cancel all land here. */
document.addEventListener('click',function(e){
  if(e.target.closest('#ai-cancel')){
    if(AIOP.running&&AIOP.abort)AIOP.abort.abort();
    return;
  }
  const seg=e.target.closest('.ai-banner-card .ai-seg button');
  if(seg){
    const b=seg.closest('.ai-banner-card');
    b.querySelectorAll('.ai-seg button').forEach(x=>x.classList.toggle('on',x===seg));
    const h=b.querySelector('.ai-seg-hint');
    if(h)h.textContent=seg.dataset.mode==='aware'?t('ai.awareHint'):t('ai.blindHint');
    return;
  }
  const run=e.target.closest('#ai-run');
  if(run){
    const b=run.closest('.ai-banner-card');
    startRunAi(+b.dataset.aid,b.closest('#hist-report')?'hist':'live');
    return;
  }
  const rr=e.target.closest('#ai-rerun');
  if(rr){
    const b=rr.closest('.ai-banner-card');
    AIOP.pendingRerun=true;
    paintAiBanner(b.parentElement||document,null,null);
  }
},false);

/* ---------------- report translation modal (2026-12-29, feat-eval-language)
   The report's prose is re-written in another language by a background job;
   the CEFR levels / /120 score / verbatim quotes / validation are enforced
   back deterministically server-side, so translating never moves the grade.
   Option labels are built with t() inline (dynamic DOM — applyI18n does not
   re-paint generated nodes). The trigger button survives the history
   re-serialisation because its handler is a document-level delegation. */
const TR={aid:null,lang:null,inHist:false};
TR.open=function(root,d){
  d=d||rootD(root);
  TR.aid=(d&&d.id)||null;
  TR.inHist=!!(root&&root.closest&&root.closest('#hist-report'));
  if(!TR.aid)return;
  const box=$('#tr-langs');
  const sel=d&&d.report_lang?d.report_lang:LANG;
  box.innerHTML='';
  LANGS.forEach(l=>{
    if(d&&d.report_lang&&l===d.report_lang)return;   // source language: nothing to translate
    const on=l===sel;
    box.insertAdjacentHTML('beforeend',
      `<label style="display:flex;align-items:center;gap:9px;padding:8px 10px;border:1px solid var(--line);border-radius:10px;margin-bottom:8px;cursor:pointer">
        <input type="radio" name="tr-lang" value="${l}" ${on?'checked':''} style="width:auto">
        <span>${LANG_FLAG[l]||''} ${esc(t('lang.'+l)||l)}</span>
        ${l===LANG?`<span class="pill" style="margin-left:auto">${esc(t('lang.label'))}</span>`:''}
      </label>`);
  });
  TR.lang=sel;
  $('#tr-go').disabled=!box.querySelector('input:checked');
  $('#translate-overlay').classList.remove('hide');
};
document.addEventListener('change',function(e){
  const r=e.target.closest('#translate-overlay input[name="tr-lang"]');
  if(!r)return;
  TR.lang=r.value;
  $('#tr-go').disabled=false;
},false);
document.addEventListener('click',async function(e){
  const ov=e.target.closest('#translate-overlay');
  if(ov&&e.target===ov){ov.classList.add('hide');return;}
  if(e.target.closest('#tr-cancel')){$('#translate-overlay').classList.add('hide');return;}
  const btn=e.target.closest('[data-translate]');
  if(btn&&btn.dataset.translate){
    const root=btn.closest('#hist-report')||btn.closest('#report')||document;
    TR.open(root,rootD(root));
    return;
  }
  const go=e.target.closest('#tr-go');
  if(go){
    if(!TR.aid||!TR.lang)return;
    const aid=TR.aid,lang=TR.lang,inHist=TR.inHist;
    go.disabled=true;
    try{
      const handle=await api(`/api/analyses/${aid}/translate-report`,{method:'POST',
        headers:{'Content-Type':'application/json'},
        body:JSON.stringify({ui_language:lang})});
      $('#translate-overlay').classList.add('hide');
      navGo('jobs');                      /* live progress card renders there */
      followJob(handle.job_id,{onDone:(ok,report)=>{
        if(inHist){
          navGo('history',aid);           /* back to the detail (reconciler keeps it open) */
          if(HIST_SEL&&String(HIST_SEL._aid)===String(aid))
            renderHistoryDetail(Object.assign({},HIST_SEL._row||{},{sub:HIST_SEL._sub,aid}));
        }else if(report){
          LIVE_D=report;
          window.__last={d:LIVE_D,P:LIVE_D.data};
          renderReport(LIVE_D,'#report');
        }
        loadHistory();
        if(ok)toast('✓ '+t('rep.translatedIn').replace('{lang}',t('lang.'+lang)||lang),5000);
        else toast(t('rep.translateFailed'),6000);
      }});
    }catch(err){
      toast(t('rep.translateFailed')+': '+(err.message||''),6000);
      go.disabled=false;
    }
  }
},false);

/* ═════ 2026-12-30 (feat/feedback-report-pdf): student FEEDBACK REPORT ═══
   One modal (#fr-overlay), painted by FR.open from GET
   /api/analyses/{id}/feedback-report:
     * executive summary + feedback : editable <textarea>
     * strong points + areas        : bullet lists (add / delete rows,
                                      contenteditable lines — plain WYSIWYG)
     * per-criterion grid           : READ-ONLY table (the validated
                                      attestation, re-derived server-side)
     * lang selector                : PDF labels follow the report lang
   Buttons: 💾 Enregistrer (PUT, then re-GET), 📄 PDF (new tab on the
   .pdf route, owner cookie rides along), ↺ Réinitialiser (DELETE → prefill).
   The button lives in renderActionsCard (data-fr-open) on the report +
   history detail; delegation on document (the history flow re-serialises
   #hist-report via innerHTML → per-element listeners would die). */
const FR={aid:null};
function frGridTable(rep){
  const g=rep.grid;
  if(!g||!g.rows||!g.rows.length)return '';
  const rows=g.rows.map(r=>`<tr><td>${esc(gName(r.criterion||''))}</td>
    <td>${r.level?levelPill(r.level):'<span class="muted">—</span>'}</td>
    <td>${r.points!=null?r.points:'—'}<span class="muted"> / ${esc(g.score_max)}</span></td></tr>`).join('');
  return `<table class="att-table fr-grid-table"><thead><tr>
    <th scope="col">${esc(t('rep.frCrit'))}</th><th style="width:16%" scope="col">${esc(t('rep.frLevel'))}</th>
    <th style="width:14%" scope="col">${esc(t('rep.frPoints'))}</th></tr></thead><tbody>${rows}</tbody></table>`;
}
function frBullets(name,items){
  const rows=(items||[]).map((s,i)=>`<div class="fr-bullet"><span class="fr-bullet-tag">•</span>
    <span class="fr-bullet-text" contenteditable="true" data-fr-bullet="1" data-idx="${i}">${esc(s)}</span>
    <button type="button" class="fr-bullet-del btn sm ghost" data-fr-del="${i}" title="${esc(t('rep.frDel'))}">✕</button></div>`).join('');
  return `<div class="fr-bullet-list" data-fr-list="${name}">${rows}</div>
    <button type="button" class="btn sm ghost" style="margin-top:6px" data-fr-add="${name}">＋ ${esc(t('rep.frAdd'))}</button>`;
}
FR.open=async function(aid){
  FR.aid=aid;
  const body=$('#fr-body');
  body.innerHTML=`<p class="muted" style="margin:4px 0 0">${esc(t('rep.frLoading'))}</p>`;
  $('#fr-overlay').classList.remove('hide');
  let rep;
  try{rep=await api(`/api/analyses/${aid}/feedback-report`);}
  catch(err){toast(err.message||t('rep.frErr'));FR.close();return;}
  const ctx=rep.context||{};
  const ctxBits=[ctx.student,ctx.classroom,ctx.assignment,
    ctx.date?ctx.date:null].filter(Boolean);
  body.innerHTML=`
  ${ctxBits.length?`<p class="muted fr-ctx" style="margin:2px 0 10px">${esc(ctxBits.join(' · '))}</p>`:''}
  <label style="font-size:13px;display:block;margin-bottom:4px">${esc(t('rep.frExec'))}</label>
  <textarea id="fr-exec" rows="4" style="width:100%;font-size:14px">${esc(rep.executive_summary||'')}</textarea>
  <div style="margin:12px 0">${frGridTable(rep)}</div>
  <label style="font-size:13px;display:block;margin-bottom:4px">${esc(t('rep.frFeedback'))}</label>
  <textarea id="fr-feedback" rows="4" style="width:100%;font-size:14px">${esc(rep.feedback||'')}</textarea>
  <div style="display:flex;gap:12px;flex-wrap:wrap;margin-top:12px">
    <div style="flex:1;min-width:260px"><h4 style="margin:0 0 6px">${esc(t('rep.frStrong'))}</h4>${frBullets('strong_points',rep.strong_points)}</div>
    <div style="flex:1;min-width:260px"><h4 style="margin:0 0 6px">${esc(t('rep.frAreas'))}</h4>${frBullets('areas_for_improvement',rep.areas_for_improvement)}</div>
  </div>
  <div style="margin-top:12px;font-size:13px">
    <label style="display:flex;align-items:center;gap:6px">${esc(t('rep.frLang'))}
      <select id="fr-lang">${LANGS.map(l=>`<option value="${l}" ${l===(rep.lang||'fr')?'selected':''}>${LANG_FLAG[l]||''} ${esc(t('lang.'+l)||l)}</option>`).join('')}</select>
    </label>
  </div>
  <p class="fr-err muted hide" style="font-size:13px;margin:8px 0 0"></p>
  <div style="margin-top:14px;display:flex;justify-content:flex-end;gap:8px;flex-wrap:wrap">
    <button class="btn ghost" id="fr-reset" title="${esc(t('rep.frResetTip'))}">${esc(t('rep.frReset'))}</button>
    <button class="btn" id="fr-pdf">📄 ${esc(t('rep.frPdf'))}</button>
    <button class="btn" id="fr-save">${esc(t('rep.frSave'))}</button>
  </div>`;
};
FR.close=()=>{$('#fr-overlay').classList.add('hide');FR.aid=null;};
FR.collect=function(){
  const grab=(sel)=>[...document.querySelectorAll(sel)]
    .map(el=>el.textContent.trim()).filter(Boolean);
  return {executive_summary:($('#fr-exec')||{}).value||'',
    feedback:($('#fr-feedback')||{}).value||'',
    strong_points:grab('[data-fr-list="strong_points"] .fr-bullet-text'),
    areas_for_improvement:grab('[data-fr-list="areas_for_improvement"] .fr-bullet-text'),
    lang:($('#fr-lang')||{}).value||'fr'};
};
document.addEventListener('click',function frDelegated(e){
  const open=e.target.closest('[data-fr-open]');
  if(open){FR.open(open.dataset.frOpen);return;}
  if(!$('#fr-overlay').closest(':not(.hide)')&&!e.target.closest('#fr-overlay'))return;
  const ov=e.target.closest('#fr-overlay');
  if(ov&&e.target===ov){FR.close();return;}
  if(e.target.closest('#fr-cancel')){FR.close();return;}
  const add=e.target.closest('[data-fr-add]');
  if(add){
    const list=add.previousElementSibling;
    const idx=list.children.length;
    const row=document.createElement('div');row.className='fr-bullet';
    row.innerHTML=`<span class="fr-bullet-tag">•</span>
      <span class="fr-bullet-text" contenteditable="true" data-fr-bullet="1"></span>
      <button type="button" class="fr-bullet-del btn sm ghost" data-fr-del="${idx}" title="${esc(t('rep.frDel'))}">✕</button>`;
    list.appendChild(row);row.querySelector('.fr-bullet-text').focus();return;
  }
  const del=e.target.closest('[data-fr-del]');
  if(del&&del.parentElement){del.parentElement.remove();return;}
  if(e.target.closest('#fr-save')){
    (async()=>{
      const btn=$('#fr-save');btn.disabled=true;
      const err=$('#fr-overlay .fr-err');err.classList.add('hide');
      try{
        await api(`/api/analyses/${FR.aid}/feedback-report`,{method:'PUT',
          body:JSON.stringify(FR.collect())});
        toast('✓ '+t('rep.frSaved'));FR.close();
      }catch(e2){err.textContent=e2.message||t('rep.frErr');err.classList.remove('hide');}
      btn.disabled=false;
    })();return;
  }
  if(e.target.closest('#fr-reset')){
    (async()=>{
      try{
        const res=await api(`/api/analyses/${FR.aid}/feedback-report`,{method:'DELETE'});
        if(res.cleared)toast(t('rep.frResetDone'));
        FR.open(FR.aid);
      }catch(e2){toast(e2.message||t('rep.frErr'));}
    })();return;
  }
  if(e.target.closest('#fr-pdf')){
    window.open(`/api/analyses/${FR.aid}/feedback-report.pdf`,'_blank','noopener');return;
  }
},false);

/* Evaluate first: create the skeleton evaluation (no LLM), then open the report.
   The report's AI banner is where the teacher optionally runs the AI after. */
$('#run-eval').onclick=async()=>{
  /* 2026-12-06 lot D: "Evaluate first" is out of the batch flow (AI-first,
     the teacher confirms matching later). The button is hidden in batch
     mode; this guard covers any stray activation (keyboard, deep link). */
  if(typeof batchActive==='function'&&batchActive())return;
  const rubric=$('#rubric').value;
  if(!rubric)return _reqFlash('#what-panel','an.chooseRubric');
  /* 2026-11-30 (tibo): a subject is now REQUIRED (same as #run). */
  if(!selectedAssignment())return _reqFlash('#what-panel','an.pickSubject');
  if(KIND==='written'&&!$('#written-text').value.trim()&&!currenasgnFiles.length&&!currentCopyPdf)
    return _reqFlash('#work-panel','an.missingWorkWritten');
  if(KIND==='oral'&&!currentAudio)return _reqFlash('#work-panel','an.missingAudio');
  const fd=new FormData();
  fd.append('kind',KIND);fd.append('rubric_id',rubric);
  fd.append('student_id',$('#student').value||'0');
  fd.append('assignment_id',$('#assignment').value||'0');
  fd.append('language',$('#language').value||'en');
  fd.append('ui_language',$('#report-lang').value||LANG);
  fd.append('target_level',effectiveTarget()||'');
  fd.append('accommodations',$('#accommodations').value.trim());
  fd.append('written_text',$('#written-text').value);
  /* 2026-11-30: the ad-hoc instruction/doc fields were removed — the task
     context is read by the backend from the selected subject row. */
  fd.append('instruction','');
  fd.append('doc_text','');
  if(currentDocAudio)fd.append('doc_audio',currentDocAudio);
  if(currentDocPdf)fd.append('doc_pdf',currentDocPdf);
  if(currentInstrPdf)fd.append('instruction_pdf',currentInstrPdf);
  if(currentCopyPdf)fd.append('written_pdf',currentCopyPdf);
  /* 2026-12-09: inline eval_notes fields removed (subject is required — the
     backend resolves them from the subject row). */
  currentInstrPhotos.forEach(f=>fd.append('instruction_photos',f));
  currentDocPhotos.forEach(f=>fd.append('doc_photos',f));
  if(KIND==='written')currenasgnFiles.forEach(f=>fd.append('images',f));
  if(KIND==='oral')fd.append('audio',currentAudio);
  $('#run-eval').disabled=true;$('#work').classList.remove('hide');$('#report').innerHTML='';
  /* 2026-12-11 (tibo): same as #run — collapse the accordion during the run
     so the live card #work takes the screen. Cleared on terminal state. */
  _wizForceClosed=true;wizSync();
  /* round 4: a fresh run clears the old report → the sticky accordion plan +
     mobile CTA band come back. */
  $('#view-analyze').classList.remove('report-open');
  startRunClock();
  const box=$('#stream');box.textContent='';
  try{
    const handle=await api('/api/evaluate',{method:'POST',body:fd});
    /* the evaluate job is processed in the background queue — follow its
       live events until it's done (transcription can take a while for oral) */
    const res=await fetch(`/api/jobs/${handle.job_id}/events`);
    const reader=res.body.getReader(),dec=new TextDecoder();let buf='',report=null;
    while(true){
      const {value,done}=await reader.read();if(done)break;
      buf+=dec.decode(value,{stream:true});
      let i;
      while((i=buf.indexOf('\n\n'))>=0){
        const chunk=buf.slice(0,i);buf=buf.slice(i+2);
        const lines=chunk.split('\n');
        const ev=lines.find(l=>l.startsWith('event:'))?.slice(6).trim()||'message';
        const data=lines.filter(l=>l.startsWith('data:')).map(l=>l.slice(5)).join('\n');
        let d;try{d=JSON.parse(data)}catch(e){continue}
        if(ev==='meta'){
          /* V5-C3: same run-chip queue position as the analyze stream. */
          if(d.status==='queued'&&d.queue_pos!=null)RUNOBJ.queuePos=d.queue_pos;
          else if(d.status!=='queued')RUNOBJ.queuePos=null;
          runChipShow();
        }
        else if(ev==='phase'){box.textContent=d.phase?t('jobs.phase.'+d.phase)||d.phase:'';}
        else if(ev==='result'){report=d;}
        else if(ev==='done'){
          if(report){
            renderReport(report);showAssignmentContextCard();
            toast(t('ai.evalReady'),5000);
            $('#report').scrollIntoView({behavior:'smooth',block:'start'});
          }
          /* the handler `return`s on success, so re-enable HERE — otherwise
             the button at the bottom stays disabled forever after a run. */
          $('#run-eval').disabled=false;
          $('#work').classList.add('hide');finishRunClock(true);loadHistory();
          return;
        }
        else if(ev==='cancelled'){$('#work').classList.add('hide');finishRunClock(false,'');
          $('#run-eval').disabled=false;
          toast(t('jobs.cancelledToast'),5000);loadHistory();return;}
        else if(ev==='error')throw new Error(d.error);
      }
    }
  }catch(e){
    $('#work').classList.add('hide');
    finishRunClock(false,e.message);
    toast('Evaluate failed: '+e.message,6000);
  }
  $('#run-eval').disabled=false;
};
function downloadReport(){
  const {d,P}=window.__last||{d:null,P:null};if(!P)return;
  const blob=new Blob([JSON.stringify({report:P,fluency:d.fluency,transcript:d.transcript,raw:d.raw},null,2)],
    {type:'application/json'});
  const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download='elt-analysis.json';a.click();
}



/* ---------------- rubric list & editor ---------------- */
let RUBRICS_CACHE=null;
const CEFR_LVLS=['C2','C1','B2','B1','A2','A1'];
/* split "C2: .... C1: .... B2: ...." into {C2:"..", C1:"..", ...} */
/* official grids list levels C2→A1; keep the LAST occurrence of each level so
   a level name quoted inside an earlier descriptor can't steal the slot */
function rubParseLevels(desc){
  const txt=String(desc||'');
  const tags=[...txt.matchAll(/(C2|C1|B2|B1|A2|A1)\s*:/g)];
  const out={};
  for(let i=0;i<tags.length;i++){
    const start=tags[i].index+tags[i][0].length;
    const end=i+1<tags.length?tags[i+1].index:txt.length;
    out[tags[i][1]]=txt.slice(start,end).trim().replace(/\.\s*$/,'');
  }
  return out;
}
/* official matrix: criteria rows × 6 CEFR columns, each cell = descriptor + points */
function rubDetailHTML(r){
  const pts=(r.point_scale)||{A1:1,A2:3,B1:5,B2:10,C1:20,C2:30};
  const rows=(r.criteria||[]).map(c=>{
    /* display the translated descriptor (gDesc falls back to the original for
       custom grids / FR) — the translated text keeps the "C2: … C1: …" level
       tags, so rubParseLevels splits it exactly the same way. */
    const lv=rubParseLevels(gDesc(c.description||''));
    const cells=CEFR_LVLS.map(L=>{
      const txt=lv[L];
      return `<td class="rub-det-cell"><b class="rub-det-pts">${pts[L]!=null?pts[L]:''}</b>${txt?`<div>${esc(txt)}</div>`:`<div class="muted">—</div>`}</td>`;
    }).join('');
    return `<tr><th class="rub-det-crit">${esc(gName(c.name))}</th>${cells}</tr>`;
  }).join('');
  const scale=CEFR_LVLS.map(L=>`<span class="pill" style="background:var(--acc-soft);color:var(--acc);font-weight:700">${L}=${pts[L]!=null?pts[L]:0}</span>`).join(' ');
  const hasDesc=(r.criteria||[]).some(c=>Object.keys(rubParseLevels(c.description||'')).length);
  /* official /20 conversion panel — attestation rubrics only */
  let conv='';
  if(r.attestation){
    const modalite=r.modalite||'expression';
    conv=`
    <div class="card conv-card" style="margin-top:10px;border-left:4px solid #0ea5e9">
      <h3 style="margin-top:0">${t('rub.conv')}</h3>
      <div class="row" style="gap:14px;flex-wrap:wrap;margin-bottom:10px">
        <label>${t('rub.convClass')}
          <select id="conv-classe"><option value="premiere">Première</option><option value="terminale">Terminale</option></select>
        </label>
        <label>${t('rub.convTrack')}
          <select id="conv-track"><option value="LVA">LVA</option><option value="LVB">LVB</option></select>
        </label>
        <div class="pill" style="flex:0 0 auto;align-self:center"><b id="conv-vise"></b> ${t('rub.convVise')}</div>
      </div>
      <p class="muted" style="margin:0 0 8px"><b>${t('rub.convThr')}</b> : <span id="conv-thr"></span></p>
      <div id="conv-tables"></div>
      <p class="muted" style="margin:8px 0 0;font-size:12px">${t('rub.convRef')}</p>
    </div>`;
  }
  return `
  <div class="card" style="margin-top:10px">
    <h3 style="margin-top:0">${esc(gGrid(r.name))} — ${t('rub.detail')}</h3>
    <p class="muted" style="margin:0 0 8px">${t('rub.scale')} ${scale}</p>
    ${hasDesc?`<div class="tbl-wrap"><table class="rub-det">
      <thead><tr><th style="min-width:150px" scope="col">${t('rep.critGrid')}</th>${CEFR_LVLS.map(L=>`<th style="min-width:170px" scope="col">${L} <span class="rub-det-pts">${pts[L]!=null?pts[L]:''} ${t('rub.points').toLowerCase()}</span></th>`).join('')}</tr></thead>
      <tbody>${rows}</tbody></table></div>`
    :`<p class="muted">${t('rub.noLevels')}</p>`}
  </div>${conv}`;
}
/* fetch + render the official conversion table for (modalite, classe, track) */
async function loadConvTable(modalite){
  const cs=$('#conv-classe'),ts=$('#conv-track'),box=$('#conv-tables');
  if(!cs||!box)return;
  const classe=cs.value,track=ts.value;
  try{
    const d=await api(`/api/note-bands?modalite=${modalite}&classe=${classe}&track=${track}`);
    const vise=$('#conv-vise');if(vise)vise.textContent=d.vise||'';
    const thr=$('#conv-thr');if(thr)thr.textContent=d.thresholds||'';
    const fmt=b=>`${b.from}${b.to!=null?`–${b.to}`:'+'} pts`;
    const row=bands=>bands.map(b=>{
      const lbl=b.label?esc(b.label):'—';
      const star=b.verified?'':' *';
      return `<td class="conv-bd">${fmt(b)}<div class="conv-lvl">${lbl}${star}</div></td>`;
    }).join('');
    box.innerHTML=`<div class="tbl-wrap"><table class="conv-tab">
      <thead><tr><th scope="col">${t('rub.convPts')}</th>${row(d.bands)}</tr></thead>
    </table></div>
    <p class="muted" style="font-size:11.5px;margin:5px 0 0">${t('rub.convNote20')} — ${t('rub.convNote20Body')}</p>
    <p class="muted" style="font-size:12px;margin:6px 0 0">${t('rub.convAst')}</p>`;
  }catch(e){ box.innerHTML='<p class="muted">—</p>'; }
}
async function loadRubricList(){
  RUBRICS_CACHE=await api('/api/rubrics');
  renderRubricList(RUBRICS_CACHE);
}
function renderRubricList(list){
  if(list)RUBRICS_CACHE=list; else list=RUBRICS_CACHE||[];
  const open=$('#rub-editor')&&!$('#rub-editor').classList.contains('hide');
  const cur=$('#r-id')?$('#r-id').value.trim():'';
  /* list filter: name substring (case-insensitive) on the DISPLAYED (translated)
     name, so the teacher searches what they see (FR → canonical name, others →
     translation; custom rubrics fall through to their own name). */
  const fn=($('#rub-filter-name')&&$('#rub-filter-name').value||'').trim().toLowerCase();
  const shown=(list||[]).filter(r=>!fn||(gGrid(r.name)||'').toLowerCase().includes(fn));
  $('#rubric-list').innerHTML=(shown||[]).map(r=>`
    <div class="rub-row${open&&cur&&cur===r.id?' sel':''}" data-rubrow="${esc(r.id)}" style="display:flex;align-items:center;gap:10px;padding:8px 6px;margin:0 -6px;border-radius:8px;border-bottom:1px solid var(--line)">
      <span class="pill" style="flex:0 0 70px;text-align:center">${kindLabel(r.mode)}</span>
      <b style="flex:1">${esc(gGrid(r.name))} ${r.is_preset?`<span class="pill">${t('rub.preset')}</span>`:`<span class="pill">${t('rub.custom')}</span>`} ${r.attestation?`<span class="pill" style="background:#eff6ff;color:#2563eb;font-weight:700">attestation /120</span>`:''}</b>
      <button class="btn ghost" data-rdetail="${esc(r.id)}" style="padding:4px 10px">${t('rub.detail')}</button>
      <button class="btn ghost" data-edit="${esc(r.id)}" style="padding:4px 12px">${t('rub.edit')}</button>
      ${r.is_preset?'':`<button class="btn danger" data-rdel="${esc(r.id)}" style="padding:4px 12px">✕</button>`}
    </div>`).join('')||`<div class="muted" style="padding:10px 6px">${(list||[]).length?t('rub.emptyFiltered'):''}</div>`;
  /* editor is closed by default — only list rows show; it reopens on Edit / + New */
  _rubEditorState(open);
}
/* rubrics name-filter wiring (debounced re-render of the cached list) */
let _rubFDebounce=null;
$('#rub-filter-name').addEventListener('input',()=>{clearTimeout(_rubFDebounce);_rubFDebounce=setTimeout(()=>renderRubricList(),350);});
$('#rub-filter-clear').onclick=()=>{$('#rub-filter-name').value='';renderRubricList();};
/* open/close the rubric editor block (hidden by default) */
function _rubOpen(on){
  const ed=$('#rub-editor');if(!ed)return;
  ed.classList.toggle('hide',!on);
  if(on){_rubEditorState(true,true);ed.scrollIntoView({behavior:'smooth',block:'start'});}
  else _rubEditorState(false);
  renderRubricList();
}
/* close without applying: clear the form fields + untint everything */
function _rubClose(){
  $('#r-id').value='';$('#r-name').value='';$('#r-mode').value='written';
  $('#r-crits').innerHTML='';
  _rubOpen(false);
}
/* keep the "editing" tint on the editor (row highlight is managed by the caller / renderRubricList) */
function _rubEditorState(on,flash){
  const ed=$('#rub-editor');if(!ed)return;
  ed.classList.toggle('editing',on);
  if(on&&flash){ed.classList.remove('flash');void ed.offsetWidth;ed.classList.add('flash');
    setTimeout(()=>ed.classList.remove('flash'),1200);}
}
$('#r-new').onclick=()=>{
  $('#r-id').value='';$('#r-name').value='';$('#r-mode').value='written';
  $('#r-crits').innerHTML=critRow();
  _rubOpen(true);
  $('#r-id').focus();
};
$('#r-cancel').onclick=_rubClose;
/* conversion-table selectors live in the (re-rendered) detail panel — delegate */
$('#rub-detail').addEventListener('change',e=>{
  if(e.target&&e.target.closest&&(e.target.closest('#conv-classe')||e.target.closest('#conv-track'))){
    loadConvTable(RUB_DETAIL_MODALITE||'expression');
  }
});
let RUB_DETAIL_OPEN=null; /* rubric id whose official detail panel is open */
let RUB_DETAIL_MODALITE=null; /* modalite of the open detail (for the conv table) */
function renderRubricDetail(){
  const box=$('#rub-detail');if(!box)return;
  if(!RUB_DETAIL_OPEN||!(RUBRICS_CACHE||[]).some(r=>r.id===RUB_DETAIL_OPEN)){box.innerHTML='';RUB_DETAIL_MODALITE=null;return;}
  const r=(RUBRICS_CACHE||[]).find(r=>r.id===RUB_DETAIL_OPEN);
  RUB_DETAIL_MODALITE=r.modalite||(String(r.id||'').includes('comp')?'comprehension':'expression');
  box.innerHTML=rubDetailHTML(r);
  loadConvTable(RUB_DETAIL_MODALITE);
}
$('#rubric-list').addEventListener('click',async e=>{
  const del=e.target.dataset.rdel;
  if(del){if(confirm(t('rub.delCustom'))){
      if(RUB_DETAIL_OPEN===del){RUB_DETAIL_OPEN=null;$('#rub-detail').innerHTML='';}
      await api('/api/rubrics/'+del,{method:'DELETE'});
      if($('#r-id').value.trim()===del)_rubClose(); else loadRubricList();}return;}
  const det=e.target.dataset.rdetail;
  if(det){RUB_DETAIL_OPEN=RUB_DETAIL_OPEN===det?null:det;renderRubricDetail();
    if(RUB_DETAIL_OPEN){const d=$('#rub-detail');d.scrollIntoView({behavior:'smooth',block:'start'});}return;}
  const id=e.target.dataset.edit;if(!id)return;
  const r=await api('/api/rubrics/'+id);
  $('#r-id').value=r.id;$('#r-name').value=r.name;$('#r-mode').value=r.mode;
  $('#r-crits').innerHTML=r.criteria.map(c=>critRow(c.name,c.description)).join('');
  /* make the switch to the editor obvious — highlight row + editor, scroll down */
  $$('#rubric-list .rub-row.sel').forEach(x=>x.classList.remove('sel'));
  const row=$('#rubric-list .rub-row[data-rubrow="'+CSS.escape(id)+'"]');
  if(row)row.classList.add('sel');
  _rubOpen(true);
});
function critRow(name='',desc=''){return `
  <div class="crit">
    <input type="text" class="crit-name" placeholder="${t('rub.critName')}" value="${esc(name)}">
    <textarea class="crit-desc" placeholder="${t('rub.critDesc')}">${esc(desc)}</textarea>
    <button class="btn danger" onclick="this.parentElement.remove()" style="padding:6px 10px">✕</button>
  </div>`;}
$('#r-add').onclick=()=>$('#r-crits').insertAdjacentHTML('beforeend',critRow());
$('#r-save').onclick=async()=>{
  const id=$('#r-id').value.trim()||('custom-'+Date.now().toString(36));
  const name=$('#r-name').value.trim()||'Untitled rubric';
  const mode=$('#r-mode').value;
  const criteria=$$('#r-crits .crit').map(c=>({name:c.querySelector('.crit-name').value.trim(),
    description:c.querySelector('.crit-desc').value.trim()})).filter(c=>c.name);
  if(!criteria.length)return;
  await api('/api/rubrics',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({id,name,mode,criteria,is_preset:false})});
  loadRubricList();loadRubrics();
  _rubClose();
};
$('#r-del').onclick=async()=>{
  const id=$('#r-id').value.trim();if(!id)return;
  if(!confirm(t('rub.delConfirm')))return;
  await api('/api/rubrics/'+id,{method:'DELETE'});
  loadRubricList();loadRubrics();
  _rubClose();
};


/* ---------------- jobs (async processing queue) ---------------- */
const JOBS={list:[],counts:null,filter:'',poll:null,
            followId:null,followCtrl:null,followT0:null,followTick:null};
function jobStatusPill(st,pos){const cls={done:'ok',running:'',error:'err',queued:'',cancelled:''}[st]||'';
  // V5-C3: queued jobs show their live position in the queue ("n°2").
  const qp=(st==='queued'&&pos)?`<span style="margin-left:5px;font-size:11px;font-weight:700;color:var(--muted)" title="${esc(t('jobs.qpos').replace('{n}',pos))}">n°${pos}</span>`:'';
  return `<span class="pill ${cls}" style="${st==='done'?'background:var(--ok);color:#fff':st==='error'?'background:#dc2626;color:#fff':''}">${esc(t('jobs.st.'+st)||st)}${qp}</span>`;}
function jobDur(j){
  if(j.status==='done'||j.status==='cancelled'||j.status==='error')
    return j.elapsed_s!=null?fmtClock(j.elapsed_s):(j.started_at&&j.finished_at?
      fmtClock((new Date(j.finished_at)-new Date(j.started_at))/1000):'—');
  if(j.status==='running'&&j.started_at)
    return fmtClock((Date.now()-new Date(j.started_at).getTime())/1000);
  return '—';}
function jobWhen(iso){
  if(!iso)return '—';
  const d=new Date(iso);
  if(isNaN(d))return iso.slice(5,16).replace('T',' ');
  // local time (DB stores UTC)
  return d.toLocaleDateString('fr-FR',{day:'2-digit',month:'2-digit'})+' '+
    d.toLocaleTimeString('fr-FR',{hour:'2-digit',minute:'2-digit',hour12:false});}
async function loadJobs(){
  try{
    const r=await api('/api/jobs?limit=100');
    JOBS.list=r.jobs;JOBS.counts=r.counts;
    $('#jobs-max-workers').value=String(r.max_workers||1);
    renderJobs();
  }catch(e){}
}

/* ---------------- AI settings modal (2026-12-28) ----------------
   The two LLM selectors that used to live in the Jobs view now live in
   this modal (menu ⚙ Paramètres → "AI settings"): server + model
   (db.settings, same APIs as before) plus the profile file itself —
   create/edit/delete profiles including their "options" pairs (extra
   OpenAI-compatible request fields, the 2026-12-28 per-profile options
   feature). No restart: the worker re-reads the file on every LLM call. */
const AI_SETTINGS={env:false,active:null,servers:[]};
function openAiSettings(){
  $('#ai-overlay').classList.remove('hide');
  aiLoad();
  asrLoad();
}
function closeAiSettings(){
  $('#ai-overlay').classList.add('hide');
  if(!$('#ai-prof-overlay').classList.contains('hide'))closeAiProf();
}

/* ---------------- ASR engine switch (2027-01-02) ----------------
   The oral-transcription worker: Whisper (local, the historical default)
   or a remote TinyASR service. Same contract as the LLM-server selector
   (db.settings, the /api/jobs/asr endpoints, applies to the NEXT job). */
const ASR_SETTINGS={env:false,active:null,engines:[]};
/* The URL field + probe button only make sense for the remote API service;
   whisper local runs in-process (no URL, no connection to probe). */
function asrToggleServiceUI(service){
  $('#asr-service-controls').style.display=service?'':'none';
  $('#asr-probe-col').style.display=service?'':'none';
}
async function asrLoad(){
  let data;
  try{data=await api('/api/jobs/asr');}catch(e){return;}
  const engines=data.engines||[];
  const active=data.default||{};
  ASR_SETTINGS.env=data.env_overridden===true;
  ASR_SETTINGS.active=active;
  ASR_SETTINGS.engines=engines;
  const sel=$('#asr-engine');
  sel.innerHTML='';
  engines.forEach(e=>{
    const o=document.createElement('option');
    o.value=e.id;
    o.textContent=(e.is_active?'✓ ':'')+e.name;
    sel.appendChild(o);
  });
  sel.value=(engines.find(e=>e.is_active)||{}).id||active.id||'whisper';
  sel.disabled=ASR_SETTINGS.env;
  $('#asr-engine-env-note').classList.toggle('hide',!ASR_SETTINGS.env);
  const service=sel.value==='tinyasr';
  asrToggleServiceUI(service);
  const uin=$('#asr-tinyasr-url');
  uin.value=active.tinyasr_url||'';
  uin.disabled=service?ASR_SETTINGS.env:false;
  asrShowHealth(data.health||null,service);
}
function asrShowHealth(h,service){
  const box=$('#asr-probe-result');
  if(!h||!service){box.classList.add('hide');return;}
  box.classList.remove('hide');
  if(h.ok){
    box.innerHTML='✓ '+esc(t('ai.asr.ok'))+' — '+esc(h.url||'')
      +((h.engines_loaded&&h.engines_loaded.length)
        ?' ('+h.engines_loaded.map(esc).join(', ')+')':'');
  }else{
    box.innerHTML='✕ '+esc(h.error||'?')+' — '+esc(h.url||'');
  }
}
async function asrProbe(){
  let d;
  try{d=await api('/api/jobs/asr');}catch(e){return;}
  asrShowHealth(d.health||null,(d.default||{}).id==='tinyasr');
}
async function aiLoad(){
  const sel=$('#ai-server'), msel=$('#ai-model');
  let data;
  try{data=await api('/api/jobs/llm-servers');}catch(e){return;}
  const servers=data.servers||[];
  const active=data.default||{};
  const override=data.model_override||null;
  AI_SETTINGS.env=data.env_overridden===true;
  AI_SETTINGS.active=active;
  AI_SETTINGS.servers=servers;
  const envNote=$('#ai-server-env-note');
  envNote.classList.toggle('hide',!AI_SETTINGS.env);
  const fillModels=async()=>{
    msel.innerHTML='';
    // probe the server the select currently points at (sel.value mirrors the
    // API's active server, kept in sync by the change handler).
    const curId=sel.value||active.id;
    let ids=[];
    try{
      const p=await api(curId?'/api/jobs/llm-servers/'+encodeURIComponent(curId)+'/probe':'/api/jobs/llm-servers/probe',{method:'POST'});
      ids=(p&&p.models)||[];
    }catch(e){ids=[];}
    // "the profile's own model" = clear the global override.
    const ov=document.createElement('option');
    ov.value='';
    ov.textContent=t('ai.modelProfile');
    msel.appendChild(ov);
    if(!ids.length){
      if(active.model){
        const o=document.createElement('option');
        o.value=active.model;o.textContent=active.model+' (∅)';
        msel.appendChild(o);
      }
      msel.value=override?active.model:'';
      return;
    }
    ids.forEach(id=>{
      const o=document.createElement('option');
      o.value=id;o.textContent=id;msel.appendChild(o);
    });
    // the effective active model (override or profile model) may not be in
    // the served list — make sure it is selectable.
    if(active.model&&![...msel.options].some(o=>o.value===active.model)){
      const o=document.createElement('option');
      o.value=active.model;o.textContent=active.model+' (∅)';msel.appendChild(o);
    }
    // the select shows the GLOBAL OVERRIDE — when the active model is just
    // the profile's own model, the select points at the "profile default"
    // row, not at the model id.
    msel.value=override?active.model:'';
  };
  sel.innerHTML='';
  if(!servers.length){
    const o=document.createElement('option');
    o.value='';o.textContent=active.name||t('ai.serverBuiltin');
    sel.appendChild(o);
    sel.disabled=true;sel.title=active.base_url||'';
  }else{
    servers.forEach(s=>{
      const o=document.createElement('option');
      o.value=s.id;
      o.textContent=(s.is_active?'✓ ':'')+s.name;
      o.title=s.base_url+' · '+s.model;
      sel.appendChild(o);
    });
    // prefer the in-app default (source==='setting' or file-default); the API
    // reports the EFFECTIVE active server, so select its id when it exists.
    sel.value=(servers.find(s=>s.is_active)||{}).id||active.id||'';
  }
  sel.disabled=AI_SETTINGS.env;
  msel.disabled=AI_SETTINGS.env;
  if(AI_SETTINGS.env){
    sel.title=t('ai.serverEnvNote');
    msel.title=t('ai.modelEnvNote');
  }
  aiRenderProfiles(servers);
  await fillModels();
}
function aiRenderProfiles(servers){
  const box=$('#ai-prof-list');
  if(!servers.length){
    box.innerHTML='<div class="muted" style="font-size:13px">'+esc(t('ai.profilesEmpty'))+'</div>';
    return;
  }
  box.innerHTML='<div style="display:flex;flex-direction:column;gap:8px">'+servers.map(s=>{
    const opts=(s.options||{});
    const optLine=Object.keys(opts).length
      ?'<div class="muted" style="font-size:12px;margin-top:2px">'+esc(t('ai.optsLabel')+' '+Object.entries(opts).map(([k,v])=>k+'='+esc(String(v))).join(' · '))+'</div>'
      :'';
    const keyBadge=s.has_api_key?'<span class="pill muted" style="margin-left:6px;font-size:11px">'+esc(t('ai.keySet'))+'</span>':'';
    return '<div style="border:1px solid var(--line);border-radius:10px;padding:8px 10px;display:flex;align-items:center;gap:10px;flex-wrap:wrap">'
      +'<div style="flex:1;min-width:160px">'
      +'<b>'+esc(s.name)+'</b>'+keyBadge
      +'<div class="muted" style="font-size:12px;margin-top:1px">'+esc(s.id)+' · '+esc(s.base_url)+' · '+esc(s.model)+'</div>'
      +optLine+'</div>'
      +'<div style="display:flex;gap:6px;margin-left:auto">'
      +'<button class="btn sm ghost" data-ai-prof-edit="'+esc(s.id)+'" data-i18n-title="ai.profEdit">'+esc(t('ai.profEdit'))+'</button>'
      +'<button class="btn sm ghost" data-ai-prof-del="'+esc(s.id)+'" data-i18n-title="ai.profDel" style="color:var(--err)">✕</button>'
      +'</div></div>';
  }).join('')+'</div>';
}
$('#ai-prof-list').addEventListener('click',async e=>{
  const ed=e.target.closest('[data-ai-prof-edit]');
  if(ed){openAiProfEditor(ed.dataset.aiProfEdit);return;}
  const dl=e.target.closest('[data-ai-prof-del]');
  if(dl){
    const pid=dl.dataset.aiProfDel;
    if(!confirm(t('ai.profDelConfirm').replace('{id}',pid)))return;
    try{
      const r=await api('/api/jobs/llm-servers/'+encodeURIComponent(pid),{method:'DELETE'});
      toast('✓ '+t('ai.profDelToast'),3000);
      await aiLoadFrom(r);
    }catch(err){toast(t('ai.err')+' — '+err.message,5000);}
  }
});
/* apply a save/delete API response (carries default + servers) without a
   fresh GET. */
async function aiLoadFrom(r){
  AI_SETTINGS.active=(r&&r.default)||AI_SETTINGS.active;
  const servers=(r&&r.servers)||[];
  AI_SETTINGS.servers=servers;
  aiRenderProfiles(servers);
  const sel=$('#ai-server');
  // keep the option set in sync with the file (new/removed profiles).
  const cur=sel.value;
  sel.innerHTML='';
  servers.forEach(s=>{
    const o=document.createElement('option');
    o.value=s.id;o.textContent=(s.is_active?'✓ ':'')+s.name;
    o.title=s.base_url+' · '+s.model;sel.appendChild(o);
  });
  sel.value=servers.some(s=>s.id===cur)?cur:((servers.find(s=>s.is_active)||{}).id||'');
  const p=await fetch('/api/jobs/llm-servers');
  const d=await p.json();
  AI_SETTINGS.env=d.env_overridden===true;
  sel.disabled=AI_SETTINGS.env;$('#ai-model').disabled=AI_SETTINGS.env;
  $('#ai-server-env-note').classList.toggle('hide',!AI_SETTINGS.env);
}

/* --- profile editor (create / edit one profile incl. its options) --- */
const AI_PROF={editing:null,opts:[]}; // opts: [{k,v}] strings; parsed on save
function aiOptRowHtml(k,v){
  return '<div style="display:flex;gap:6px;align-items:center;margin-bottom:6px">'
    +'<input type="text" class="ai-opt-k" value="'+esc(k)+'" placeholder="'+esc(t('ai.optKeyPh'))+'" style="width:40%;min-width:90px;padding:5px 8px" spellcheck="false">'
    +'<input type="text" class="ai-opt-v" value="'+esc(v)+'" placeholder="'+esc(t('ai.optValPh'))+'" style="flex:1;min-width:90px;padding:5px 8px" spellcheck="false">'
    +'<button class="btn sm ghost ai-opt-del" title="'+esc(t('ai.optDel'))+'" style="color:var(--err)">✕</button></div>';
}
function aiOptParse(v){
  const s=(v||'').trim();
  if(s==='true')return true;
  if(s==='false')return false;
  if(s!==''&&s!=='-'&&!isNaN(Number(s)))return Number(s);
  return s;
}
function openAiProfEditor(pid){
  const servers=AI_SETTINGS.servers||[];
  const prof=pid?servers.find(s=>s.id===pid):null;
  AI_PROF.editing=pid||null;
  $('#ai-prof-overlay').classList.remove('hide');
  $('#ai-prof-title').textContent=t(prof?'ai.profEditTitle':'ai.profNewTitle');
  $('#ai-prof-id').value=prof?prof.id:'';
  $('#ai-prof-id').disabled=!!prof;
  $('#ai-prof-name').value=prof?prof.name:'';
  $('#ai-prof-base').value=prof?prof.base_url:'';
  $('#ai-prof-model').value=prof?prof.model:'';
  $('#ai-prof-key').value='';
  $('#ai-prof-key-note').textContent=t(prof
    ?(prof.has_api_key?'ai.keyNoteKept':'ai.keyNoteNone')
    :'ai.keyNoteNew');
  AI_PROF.opts=prof?Object.entries(prof.options||{}).map(([k,v])=>({k,v:String(v)})):[];
  aiRenderOptRows();
  $('#ai-prof-name').focus();
}
function closeAiProf(){$('#ai-prof-overlay').classList.add('hide');}
function aiRenderOptRows(){
  $('#ai-prof-opts').innerHTML=AI_PROF.opts.length
    ?AI_PROF.opts.map(o=>aiOptRowHtml(o.k,o.v)).join('')
    :'<div class="muted" style="font-size:12px">'+esc(t('ai.optsEmpty'))+'</div>';
  // sync the state back as the teacher types (the inputs are re-painted from
  // AI_PROF.opts, so every change must be captured on input).
  const rows=$('#ai-prof-opts').querySelectorAll('.ai-opt-k');
  rows.forEach((kEl,i)=>{
    const k=AI_PROF.opts[i];if(!k)return;
    const vEl=kEl.nextElementSibling;
    kEl.addEventListener('input',()=>{k.k=kEl.value;});
    if(vEl)vEl.addEventListener('input',()=>{k.v=vEl.value;});
  });
}
$('#ai-prof-opt-add').addEventListener('click',()=>{
  AI_PROF.opts.push({k:'',v:''});
  aiRenderOptRows();
  const rows=$('#ai-prof-opts').querySelectorAll('.ai-opt-k');
  if(rows.length)rows[rows.length-1].focus();
});
$('#ai-prof-opts').addEventListener('click',e=>{
  const del=e.target.closest('.ai-opt-del');
  if(!del)return;
  const row=del.parentElement; // the flex row of this pair
  const keys=[...$('#ai-prof-opts').querySelectorAll('.ai-opt-k')];
  const idx=keys.indexOf(row.querySelector('.ai-opt-k'));
  if(idx<0)return;
  AI_PROF.opts.splice(idx,1);
  aiRenderOptRows();
});

function docExtractAid(j){
  const p=j.payload||{};
  return (p&&p.assignment_id!=null)?p.assignment_id:null;
}
function docxViewerHtml(aid,stateEl,txtEl,cache,running){
  const ctext=docxCacheText(cache);
  let line='';
  if(running)line=t('td.docxRunning');
  else if(ctext)line=t('td.docxReady');
  else line=t('td.docxNone');
  const warn=(cache&&(cache.warnings||[]).length)
    ?`<div class="muted" style="font-size:.85em;margin:4px 0">⚠ ${esc(cache.warnings.join(' · '))}</div>`:'';
  /* feat-doc-segments: the 👁 shows the same tinted role split as the
     subject detail (which part of the extracted text goes into which
     prompt block); the full transcription stays the neutral fallback. */
  const body=(()=>{const s=docxSegmentsHtml(cache);
    return s||`<pre style="white-space:pre-wrap;margin:8px 0;padding:8px;border:1px solid var(--line);border-radius:8px;max-height:320px;overflow:auto;font-size:13px">${esc(ctext||'—')}</pre>`;})();
  return `<div style="border:1px solid var(--line);border-radius:10px;padding:10px 12px;margin:8px 0">
    <div class="muted" style="font-size:.85em;margin-bottom:6px">${esc(line)}</div>${warn}
    <details style="margin-top:6px" ${ctext?'open':''}>
      <summary style="cursor:pointer;font-weight:600">${esc(t('td.docxShow'))}</summary>
      ${body}
    </details>
  </div>`;
}
/* Bug 2 (2026-12-23): the ▶ of a FINISHED doc_extract job "did nothing"
   (followJob rendered an analysis-style report for a plain transcription).
   It is now an EYE: it opens the follow card with the job's static meta and
   shows the cache STATE + the transcription content (GET /doc-extract,
   form 1 or 2). No SSE is opened — the job is finished; the transcription
   is what the teacher wants, not a live stream. The close button on the
   card still works (closeJobFollow). */
function docxMetaLine(jobId){
  const j=(JOBS.list||[]).find(z=>z.id===jobId)||{};
  const parts=[];
  parts.push(`#${jobId} · ${esc(t('jobs.k.'+(j.kind||'doc_extract'))||j.kind||'doc_extract')}`);
  if(j.status)parts.push(jobStatusPill(j.status,null));
  if(j.created_at)parts.push(`${esc(t('jobs.queuedAt'))} ${jobTimeHMS(j.created_at)}`);
  if(j.started_at)parts.push(`${esc(t('jobs.started'))} ${jobTimeHMS(j.started_at)}`);
  if(j.finished_at)parts.push(`${esc(t('jobs.finished'))} ${jobTimeHMS(j.finished_at)}`);
  if(j.elapsed_s!=null)parts.push(`${fmtClock(j.elapsed_s)} ${esc(t('jobs.elapsed'))}`);
  if(j.error)parts.push(`<span style="color:var(--err)">${esc(j.error.slice(0,140))}</span>`);
  return parts.join(' · ');
}
async function openDocxJob(jobId,aid){
  const card=$('#job-follow');
  card.classList.remove('hide');
  const stale=$('#job-follow-docx');if(stale)stale.remove();
  $('#job-follow-report').innerHTML='';
  $('#job-follow-phases').innerHTML='';
  $('#job-follow-stream').textContent='';$('#job-follow-stream').classList.add('hide');
  $('#job-follow-foot').classList.add('hide');
  $('#job-follow-meta').innerHTML=docxMetaLine(jobId);
  const anchor=$('#job-follow-report');
  const box=document.createElement('div');
  box.id='job-follow-docx';
  box.innerHTML=`<div style="border:1px solid var(--line);border-radius:10px;padding:10px 12px;margin:8px 0">
    <div class="muted" style="font-size:.85em;margin-bottom:6px">…</div>
    <details style="margin-top:6px"><summary style="cursor:pointer;font-weight:600">${esc(t('td.docxShow'))}</summary></details>
  </div>`;
  if(anchor&&anchor.parentElement)anchor.parentElement.insertBefore(box,anchor);
  else card.appendChild(box);
  card.scrollIntoView({behavior:'smooth',block:'start'});
  let st=null;
  try{st=await api('/api/assignments/'+aid+'/doc-extract');}catch(e){}
  if($('#job-follow-docx')===null)return;   /* card was closed meanwhile */
  $('#job-follow-docx').innerHTML=docxViewerHtml(aid,null,null,
    st?st.cache:null,st?st.running_job:null);
}
function docxAct(j,active){
  /* Bug 2: finished source-document reads get an EYE (state + transcription)
     instead of the inert ▶; an in-flight one keeps the live "Suivre" button
     and ALSO offers the eye. The eye reads the cache for the job's subject. */
  if(j.kind!=='doc_extract')return null;
  const aid=docExtractAid(j);
  if(aid==null)return null;
  const eye=`<button class="btn ghost sm" data-jdocx="${j.id}" data-aid="${aid}" title="${esc(t('td.docxShow'))}">👁</button>`;
  return active
    ?`<button class="btn sm" data-jfollow="${j.id}" title="${esc(t('jobs.open'))}">${esc(t('jobs.open'))}</button>
       <button class="btn ghost sm" data-jcancel="${j.id}" title="${esc(t('jobs.cancel'))}">✕</button>${eye}`
    :`${eye}`+(j.analysis_id?`<button class="btn ghost sm" data-jopen="${j.analysis_id}" title="${esc(t('jobs.result'))}">📋</button>`:'')+jobRetryAct(j);
}
/* ⟳ retry: a job that FINISHED in error (or was cancelled) runs again with
   the SAME input — the server flips the row back to queued (same job id,
   the runner re-stages idempotently). Shown on error/cancelled rows, after
   the result button. 2026-12-29 (tibo). */
function jobRetryAct(j){
  if(j.status!=='error'&&j.status!=='cancelled')return '';
  return `<button class="btn ghost sm" data-jretry="${j.id}" title="${esc(t('jobs.retry'))}">⟳</button>`;
}
function renderJobs(){
  const c=JOBS.counts||{};
  $('#jobs-counts').innerHTML=`⏳ ${c.queued||0} · ▶ ${c.running||0} · ✓ ${c.done||0}${c.error?' · ✕ '+c.error:''}`;
  $$('#view-jobs [data-jfilter]').forEach(b=>b.classList.toggle('on',b.dataset.jfilter===JOBS.filter));
  const rows=JOBS.list.filter(j=>!JOBS.filter||j.status===JOBS.filter);
  const tb=$('#jobs tbody');
  if(!rows.length){tb.innerHTML=`<tr><td colspan="9" class="muted" style="padding:10px">${esc(t('jobs.empty'))}</td></tr>`;
    $('#job-cards').innerHTML=`<div class="card muted">${esc(t('jobs.empty'))}</div>`;
    refreshTblWraps();return;}
  tb.innerHTML=rows.map(j=>{
    const sub=(j.submission_title||j.submission_kind||'')+(j.student_name?' · '+esc(j.student_name):'');
    const phase=j.phase?t('jobs.phase.'+j.phase)||j.phase:'';
    const active=j.status==='queued'||j.status==='running';
    return `<tr style="${active?'background:var(--acc-soft)':'cursor:default'}">
      <td>${j.id}</td>
      <td>${esc(t('jobs.k.'+j.kind)||j.kind)}</td>
      <td>${jobStatusPill(j.status,j.queue_pos)}</td>
      <td class="muted" style="font-size:12.5px">${esc(phase)}</td>
      <td style="max-width:280px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${esc(sub)}">${esc(sub)||'—'}</td>
      <td class="muted" style="font-size:12.5px">${jobWhen(j.created_at)}</td>
      <td style="font-variant-numeric:tabular-nums">${jobDur(j)}</td>
      <td class="muted" style="font-size:12.5px;max-width:280px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${esc(j.error||'') + (j.retry_count>0?' (retry '+j.retry_count+'/2)':'')}">${(j.retry_count>0?'⟳'+j.retry_count+' ':'') + (esc((j.error||'').slice(0,140)) || '—')}</td>
      <td style="white-space:nowrap">${docxAct(j,active)
        ||(active
        ?`<button class="btn sm" data-jfollow="${j.id}" title="${esc(t('jobs.open'))}">${esc(t('jobs.open'))}</button>
          <button class="btn ghost sm" data-jcancel="${j.id}" title="${esc(t('jobs.cancel'))}">✕</button>`
        :`<button class="btn sm ghost" data-jfollow="${j.id}" title="${esc(t('jobs.open'))}">▶</button>`
          +(j.analysis_id?`<button class="btn ghost sm" data-jopen="${j.analysis_id}" title="${esc(t('jobs.result'))}">📋</button>`:'')
          +jobRetryAct(j))}</td>
    </tr>`;}).join('');
  /* mobile: stacked cards (1 job = 1 card), same data-* contract as the rows
     so the delegated click handler works on both — mirrors #asg-cards (2026-12-20, tibo) */
  $('#job-cards').innerHTML=rows.map(j=>{
    const sub=(j.submission_title||j.submission_kind||'')+(j.student_name?' · '+esc(j.student_name):'');
    const phase=j.phase?t('jobs.phase.'+j.phase)||j.phase:'';
    const active=j.status==='queued'||j.status==='running';
    const acts=docxAct(j,active)
      ||(active
      ?`<button class="btn sm" data-jfollow="${j.id}" title="${esc(t('jobs.open'))}">${esc(t('jobs.open'))}</button>
          <button class="btn ghost sm" data-jcancel="${j.id}" title="${esc(t('jobs.cancel'))}">✕</button>`
      :`<button class="btn sm ghost" data-jfollow="${j.id}" title="${esc(t('jobs.open'))}">▶</button>`
        +(j.analysis_id?`<button class="btn ghost sm" data-jopen="${j.analysis_id}" title="${esc(t('jobs.result'))}">📋</button>`:'')
        +jobRetryAct(j));
    return `
    <div class="hcard" style="${active?'background:var(--acc-soft)':''}">
      <div class="hcard-top">
        <b>#${j.id} · ${esc(t('jobs.k.'+j.kind)||j.kind)}</b>
        ${jobStatusPill(j.status,j.queue_pos)}
      </div>
      <div class="hcard-meta">
        ${esc(phase)||'—'} · ${esc(sub)||'—'}
        <span class="muted"> · ${esc(jobWhen(j.created_at))} · ${esc(jobDur(j))}</span>
      </div>
      ${(j.error||j.retry_count>0)
        ?`<div class="hcard-sub" style="color:var(--err)">${(j.retry_count>0?'⟳'+j.retry_count+' ':'')+esc((j.error||'').slice(0,140))}</div>`:''}
      <div class="hcard-acts">${acts}</div>
    </div>`;}).join('');
  refreshTblWraps();
}
const PHASE_ICONS={preparing:'⚙️',transcribing:'🎧',analyzing:'🤖',persisting:'💾',stats_ai:'📊'};
function jobFollowClock(jf,nowMs){
  const s=jf.startedAt?new Date(jf.startedAt).getTime():null;
  const f=jf.finishedAt?new Date(jf.finishedAt).getTime():null;
  if(jf.elapsed!=null)return fmtClock(jf.elapsed);
  if(f!=null&&s!=null)return fmtClock((f-s)/1000);
  if(s!=null)return fmtClock(Math.max(0,(nowMs-s)/1000));
  return '0:00';}
function jobTimeHMS(iso){
  // DB stores UTC ISO; render in the BROWSER's local timezone (matches the
  // live phase timestamps below — the app shows local times everywhere).
  if(!iso)return '';
  const d=new Date(iso);
  if(isNaN(d))return iso.slice(11,19);
  return d.toLocaleTimeString('fr-FR',{hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false});}
function nowHMS(){
  const d=new Date();
  return String(d.getHours()).padStart(2,'0')+':'+String(d.getMinutes()).padStart(2,'0')+':'+String(d.getSeconds()).padStart(2,'0');}
function jobFollowMeta(jf){
  const parts=[];
  parts.push(`#${jf.jobId} · ${esc(t('jobs.k.'+(jf.kind||''))||jf.kind||'')}`);
  // V5-C3: while queued, show the live position in the queue (n°X).
  if(jf.status==='queued'&&jf.queuePos!=null)
    parts.push(`⏳ ${esc(t('jobs.qpos').replace('{n}',jf.queuePos))}`);
  if(jf.analysisId!=null)parts.push(`${esc(t('jobs.metaAnalysis'))} ${jf.analysisId}`);
  if(jf.createdAt)parts.push(`${esc(t('jobs.queuedAt'))} ${jobTimeHMS(jf.createdAt)}`);
  if(jf.startedAt)parts.push(`${esc(t('jobs.started'))} ${jobTimeHMS(jf.startedAt)}`);
  if(jf.finishedAt)parts.push(`${esc(t('jobs.finished'))} ${jobTimeHMS(jf.finishedAt)}`);
  if(jf.elapsed!=null)parts.push(`${fmtClock(jf.elapsed)} ${esc(t('jobs.elapsed'))}`);
  return parts.join(' · ');}
function jobPhaseLine(phase){
  const ic=PHASE_ICONS[phase]||'·';
  const label=t('jobs.phase.'+phase)||phase;
  return `<div class="jobphase">`
    +`<span class="ph-ic">${ic}</span>${esc(label)}`
    +`<span class="ph-t">${nowHMS()}</span></div>`;}
function followJob(jobId, opts={}){
  const onDone=typeof opts.onDone==='function'?opts.onDone:null;
  JOBS.followId=jobId;JOBS.lastReport=null;
  $('#job-follow').classList.remove('hide');
  const jf=JOBS.follow={jobId,createdAt:null,startedAt:null,finishedAt:null,
    elapsed:null,kind:null,analysisId:null,status:null,queuePos:null};
  const stale=$('#job-follow-docx');   /* a previous doc_extract eye */
  if(stale)stale.remove();
  const phases=$('#job-follow-phases');phases.innerHTML='';
  const box=$('#job-follow-stream');box.textContent='';box.classList.add('hide');
  $('#job-follow-report').innerHTML='';
  $('#job-follow-foot').classList.add('hide');
  $('#job-follow-meta').innerHTML=jobFollowMeta(jf);
  clearInterval(JOBS.followTick);
  JOBS.followTick=setInterval(()=>{
    const c=$('#job-follow-clock');
    if(c&&JOBS.follow)c.textContent=jobFollowClock(JOBS.follow,Date.now());
    if(JOBS.follow)$('#job-follow-meta').innerHTML=jobFollowMeta(JOBS.follow);
  },1000);
  let report=null,seenMeta=false;
  const ctrl=new AbortController();JOBS.followCtrl=ctrl;
  fetch(`/api/jobs/${jobId}/events`,{signal:ctrl.signal})
    .then(res=>res.body.getReader())
    .then(reader=>{
      const dec=new TextDecoder();let buf='';let phase='';
      return (function step(){reader.read().then(({value,done:dn})=>{
        if(dn)return;
        buf+=dec.decode(value,{stream:true});
        let i;
        while((i=buf.indexOf('\n\n'))>=0){
          const chunk=buf.slice(0,i);buf=buf.slice(i+2);
          const lines=chunk.split('\n');
          const ev=lines.find(l=>l.startsWith('event:'))?.slice(6).trim()||'message';
          const data=lines.filter(l=>l.startsWith('data:')).map(l=>l.slice(5)).join('\n');
          let d;try{d=JSON.parse(data)}catch(e){continue}
          if(ev==='meta'){
            // The DB prelude meta (first, carries the real times from the jobs
            // table) is authoritative; later in-memory metas may lag, so merge.
            if(d.created_at)jf.createdAt=d.created_at;
            if(d.started_at)jf.startedAt=d.started_at;
            if(d.finished_at)jf.finishedAt=d.finished_at;
            if(d.elapsed_s!=null)jf.elapsed=d.elapsed_s;
            if(d.kind)jf.kind=d.kind;
            if(d.analysis_id!=null)jf.analysisId=d.analysis_id;
            if(d.status)jf.status=d.status;
            if(d.queue_pos!=null)jf.queuePos=d.queue_pos;   // V5-C3
            if(!seenMeta){seenMeta=true;$('#job-follow-meta').innerHTML=jobFollowMeta(jf);}
          }
          else if(ev==='phase'){
            phase=d.phase;
            // the new line becomes the last child -> .jobphase:last-child
            // styles it as the active (accent) phase; previous lines settle.
            phases.insertAdjacentHTML('beforeend',jobPhaseLine(phase));
          }
          else if(ev==='token'){
            box.classList.remove('hide');
            box.textContent+=d.t;box.scrollTop=box.scrollHeight;
          }
          else if(ev==='result'){report=d;}
          else if(ev==='done'||ev==='cancelled'||ev==='error'){
            clearInterval(JOBS.followTick);
            if(d.elapsed_s!=null)jf.elapsed=d.elapsed_s;
            if(report&&ev==='done'){
              JOBS.lastReport=report;
              box.classList.add('hide');
              if(jf.kind==='doc_extract'){
                /* Bug 2: a finished source-document read is NOT an analysis
                   report — don't run renderReport; the follow card shows the
                   doc-extract viewer (injected by openDocxJob / re-painted
                   here for the live "Suivre" case). */
                const aid=(report&&report.assignment_id!=null)?report.assignment_id
                  :((jf.payload&&jf.payload.assignment_id)||null);
                if(aid!=null&&$('#job-follow-docx')===null){
                  const anchor=$('#job-follow-report');
                  const b=document.createElement('div');
                  b.id='job-follow-docx';
                  b.innerHTML=docxViewerHtml(aid,null,null,null,null);
                  if(anchor&&anchor.parentElement)
                    anchor.parentElement.insertBefore(b,anchor);
                  else $('#job-follow').appendChild(b);
                  api('/api/assignments/'+aid+'/doc-extract').then(st2=>{
                    const el=$('#job-follow-docx');
                    if(el)el.innerHTML=docxViewerHtml(aid,null,null,
                      st2.cache,null);
                  }).catch(()=>{});
                }
                loadJobs();
              }else{
                renderReport(report,'#job-follow-report');
                loadHistory();
              }
            }
            else{
              box.classList.add('hide');
              if(ev==='error')phases.insertAdjacentHTML('beforeend',
                `<div class="jobphase" style="color:var(--err)">✕ ${esc(d.error||'')}</div>`);
              if(ev==='cancelled')phases.insertAdjacentHTML('beforeend',
                `<div class="jobphase" style="color:var(--muted)">◌ ${esc(t('jobs.st.cancelled'))}</div>`);
            }
            /* caller hook (reanalyze retry): re-sync the open history detail
               with whatever the analysis holds now — success shows the fresh
               grade, failure/error still refreshes the list + detail. */
            if(onDone){try{onDone(ev==='done',report,d);}catch(e){}}
            const c=$('#job-follow-clock');
            if(c)c.textContent=jobFollowClock(jf,Date.now());
            $('#job-follow-meta').innerHTML=jobFollowMeta(jf);
            if(report)$('#job-follow-foot').classList.remove('hide');
            jf.status=d.status||ev;
            loadJobs();
            return;
          }
        }
        step();}).catch(e=>{
          if(e.name!=='AbortError'){
            clearInterval(JOBS.followTick);
            box.textContent='✕ '+e.message;}
        });})();
    })
    .catch(e=>{if(e.name!=='AbortError'){
      clearInterval(JOBS.followTick);
      box.textContent='✕ '+e.message;}});
}
function jobJsonPayload(){
  // the full stored result of the followed job (the SSE `result` event — the
  // same _report_payload the backend persists; for OCR jobs the ocr result).
  const r=JOBS.lastReport;
  if(!r)return null;
  const f=JOBS.follow||{};
  return {job:f.jobId,kind:f.kind,
    created_at:f.createdAt,started_at:f.startedAt,
    finished_at:f.finishedAt,elapsed_s:f.elapsed,
    result:r};}
function openJobJson(){
  const p=jobJsonPayload();
  if(!p){toast(t('jobs.jsonEmpty'),4000);return;}
  const txt=JSON.stringify(p,null,2);
  JOBS.jsonText=txt;
  $('#job-json-pre').textContent=txt;
  const f=JOBS.follow||{};
  $('#job-json-title').textContent=`📄 #${f.jobId??JOBS.followId} · ${esc(t('jobs.k.'+(f.kind||''))||f.kind||'')}`
    +(f.finishedAt?` · ${esc(t('jobs.finished'))} ${jobTimeHMS(f.finishedAt)}`:'');
  $('#job-json-overlay').classList.remove('hide');
}
function closeJobJson(){$('#job-json-overlay').classList.add('hide');}
$('#job-json-close').addEventListener('click',closeJobJson);
$('#job-json-overlay').addEventListener('click',e=>{
  if(e.target===e.currentTarget)closeJobJson();});
document.addEventListener('keydown',e=>{
  if(e.key==='Escape'&&!$('#job-json-overlay').classList.contains('hide'))closeJobJson();});
$('#job-json-open').addEventListener('click',openJobJson);
$('#job-json-copy').addEventListener('click',async ()=>{
  if(JOBS.jsonText){try{await navigator.clipboard.writeText(JOBS.jsonText);
    toast('✓',2000);}catch(e){toast('Copy: '+e.message,4000);}}});
$('#job-json-download').addEventListener('click',()=>{
  if(!JOBS.jsonText)return;
  const blob=new Blob([JOBS.jsonText],{type:'application/json'});
  const a=document.createElement('a');
  a.href=URL.createObjectURL(blob);
  a.download=`elt-job-${JOBS.followId||'unknown'}.json`;a.click();});
function stopJobFollow(){
  clearInterval(JOBS.followTick);
  if(JOBS.followCtrl)JOBS.followCtrl.abort();
  JOBS.followCtrl=null;JOBS.follow=null;JOBS.followId=null;JOBS.lastReport=null;
}
function closeJobFollow(){
  stopJobFollow();
  $('#job-follow').classList.add('hide');
}
$('#job-follow-close').addEventListener('click',closeJobFollow);
/* delegated on the whole view (not just the table) so the mobile stacked
   cards in #job-cards share the same data-* handlers — same move as the
   assignments/students views did for #asg-cards / #st-cards (2026-12-20) */
$('#view-jobs').addEventListener('click',async e=>{
  const dx=e.target.closest('[data-jdocx]');   /* Bug 2: doc_extract eye */
  if(dx){openDocxJob(+dx.dataset.jdocx,+dx.dataset.aid);return;}
  const f=e.target.closest('[data-jfollow]');
  if(f){followJob(+f.dataset.jfollow);
    $('#job-follow').scrollIntoView({behavior:'smooth',block:'start'});return;}
  const c=e.target.closest('[data-jcancel]');
  if(c){
    try{await api(`/api/jobs/${c.dataset.jcancel}/cancel`,{method:'POST'});
      toast(t('jobs.cancelledToast'),4000);loadJobs();}
    catch(err){toast('Cancel: '+err.message,5000);}
    return;
  }
  const r=e.target.closest('[data-jretry]');   /* ⟳ retry a job in error/cancelled */
  if(r){
    try{await api(`/api/jobs/${r.dataset.jretry}/retry`,{method:'POST'});
      toast(t('jobs.retry'),4000);loadJobs();}
    catch(err){toast('Retry: '+err.message,5000);}
    return;
  }
  const o=e.target.closest('[data-jopen]');
  if(o){
    // open the finished analysis in the Evaluations view
    stopJobFollow();$('#job-follow').classList.add('hide');
    $('#nav button[data-view="history"]').click();
    _histPendingAid=+o.dataset.jopen;
    return;
  }
});
$$('#view-jobs [data-jfilter]').forEach(b=>b.addEventListener('click',()=>{
  JOBS.filter=b.dataset.jfilter||'';renderJobs();}));
$('#jobs-refresh').addEventListener('click',loadJobs);
$('#jobs-max-workers').addEventListener('change',async e=>{
  try{await api('/api/jobs/settings',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({max_workers:+e.target.value})});
    toast('✓ '+t('jobs.workers')+': '+e.target.value,3000);}
  catch(err){toast('Settings: '+err.message,5000);}
});

/* AI settings modal — wiring (2026-12-28): the server/model selects moved
   out of the Jobs view (the old #jobs-llm-server / #jobs-llm-model
   listeners were removed with the selects). */
$('#ai-cancel').addEventListener('click',closeAiSettings);
$('#ai-overlay').addEventListener('click',e=>{if(e.target===$('#ai-overlay'))closeAiSettings();});
/* ASR engine switch (2027-01-02): engine select + service URL + probe.
   Picking the service shows the URL field + probe (asrToggleServiceUI);
   whisper local hides them (in-process, nothing to reach). asrLoad()
   re-fetches + repaints the whole block, so the POST result needs no
   separate health paint. */
$('#asr-engine').addEventListener('change',async e=>{
  const sel=e.target;
  try{
    await api('/api/jobs/asr',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({engine:sel.value||null})});
    toast('✓ '+t('ai.asr.engine')+': '+esc(sel.options[sel.selectedIndex].textContent.replace('✓ ','')),3000);
    await asrLoad();
  }catch(err){toast(t('ai.asr.engine')+' — '+err.message,5000);}
});
$('#asr-tinyasr-url').addEventListener('change',async e=>{
  const u=e.target.value.trim();
  try{
    await api('/api/jobs/asr/url',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({url:u||null})});
    toast('✓ '+t('ai.asr.url'),3000);
    await asrLoad();
  }catch(err){toast(t('ai.asr.url')+' — '+err.message,5000);}
});
$('#asr-probe-btn').addEventListener('click',async()=>{
  const box=$('#asr-probe-result');
  box.classList.remove('hide');
  box.textContent='…';
  await asrProbe();
});
$('#ai-server').addEventListener('change',async e=>{
  const sel=e.target;
  try{
    await api('/api/jobs/llm-servers',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({default:sel.value||null})});
    toast('✓ '+t('ai.server')+': '+esc(sel.options[sel.selectedIndex].textContent.replace('✓ ','')),3000);
    await aiLoad();
  }catch(err){toast(t('ai.server')+' — '+err.message,5000);}
});
$('#ai-model').addEventListener('change',async e=>{
  const sel=e.target;
  try{
    await api('/api/jobs/llm-servers/model',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({model:sel.value||null})});
    toast('✓ '+t('ai.model')+': '+(esc(sel.value)||t('ai.modelProfile')),3000);
    await aiLoad();
  }catch(err){toast(t('ai.model')+' — '+err.message,5000);}
});
$('#ai-probe-btn').addEventListener('click',async()=>{
  const box=$('#ai-probe-result');
  box.classList.remove('hide');
  box.textContent='…';
  let p;
  try{
    const activeId=$('#ai-server').value;
    p=await api(activeId?'/api/jobs/llm-servers/'+encodeURIComponent(activeId)+'/probe':'/api/jobs/llm-servers/probe',{method:'POST'});
  }catch(err){box.textContent='✕ '+err.message;return;}
  if(p&&p.ok){
    const n=(p.models||[]).length;
    box.innerHTML='✓ '+esc(t('ai.probeOk'))+' — '+n+' '+esc(t('ai.probeModels'))
      +((p.models&&p.models.length<=8)?' ('+p.models.map(esc).join(', ')+')':'');
  }else{
    box.innerHTML='✕ '+esc((p&&p.error)||'?')+' — '+esc((p&&p.base_url)||'');
  }
});
$('#ai-prof-new-btn').addEventListener('click',()=>openAiProfEditor(null));
$('#ai-prof-cancel').addEventListener('click',closeAiProf);
$('#ai-prof-overlay').addEventListener('click',e=>{if(e.target===$('#ai-prof-overlay'))closeAiProf();});
$('#ai-prof-save').addEventListener('click',async()=>{
  const pid=$('#ai-prof-id').value.trim();
  const name=$('#ai-prof-name').value.trim();
  const base=$('#ai-prof-base').value.trim();
  const model=$('#ai-prof-model').value.trim();
  const key=$('#ai-prof-key').value;
  const opts={};
  for(const o of AI_PROF.opts){
    const k=(o.k||'').trim();
    if(!k&&!String(o.v||'').trim())continue;
    if(!k){toast(t('ai.optKeyEmpty'),5000);return;}
    if(k in opts){toast(t('ai.optDup').replace('{k}',k),5000);return;}
    opts[k]=aiOptParse(o.v);
  }
  const body={name:name||pid,base_url:base,model,api_key:key||null,options:opts};
  if(!AI_PROF.editing&&pid===''){toast(t('ai.optKeyEmpty'),5000);return;}
  try{
    const r=await api('/api/jobs/llm-servers/'+encodeURIComponent(pid),
      {method:'PUT',headers:{'Content-Type':'application/json'},
       body:JSON.stringify(body)});
    toast('✓ '+t('ai.profSaved'),3000);
    closeAiProf();
    await aiLoadFrom(r);
  }catch(err){toast(t('ai.err')+' — '+err.message,6000);}
});
document.addEventListener('keydown',e=>{
  if(e.key!=='Escape')return;
  if(!$('#ai-prof-overlay').classList.contains('hide')){closeAiProf();return;}
  if(!$('#ai-overlay').classList.contains('hide'))closeAiSettings();
});



/* ---------------- boot ---------------- */
/* bootApp = the pre-multi-user boot body: only runs AFTER the auth gate
   proves a session (authBoot above). */
async function bootApp(){
  /* feat-eval-language (2026-12-29): the report-language selector defaults
     to the ACTIVE INTERFACE LANGUAGE on every boot/login (preserves the
     pre-feature behavior of sending LANG) — the teacher can then pick a
     different target, which sticks until the next boot. */
  const rl=$('#report-lang');if(rl)rl.value=LANG;
  anInitPanel();
  refreshMFields();   /* the mode-field panels are built from i18n labels — render them once */
  /* nav: seed the initial history entry (the boot entry — index 0 — always
     exists so event.state can be matched on back/forward) and honour any
     deep link (#evaluator, #history/42, #docs/async-jobs …). 2026-10-14 P0:
     ststats deep links open AFTER the loaders, so the student lookup in
     openStudentStats finds the student. */
  /* boot (2026-10-27): no hash = the simplified home screen; a hash deep
     links to its screen as before (#history/42, #ststats/7 …). */
  const boot=_navParseHash()||{view:'home',sub:null};
  const bootStack=(boot.view==='ststats')?{view:'students',sub:null}:boot;
  NAV_HISTORY=[bootStack];
  history.replaceState(bootStack,null,navHashOf(bootStack));
  /* a boot deep link into a history detail must open it: loadHistory()'s
     reconciler does the row click, but it only runs when pending. */
  if(boot.view==='history'&&boot.sub!=null)_navReconcilePending=true;
  navApplyView(boot.view,boot.view==='ststats'?null:boot.sub);
  syncWhisperPill();   /* V3-D4: dim the Whisper pill for the default written channel */
  /* M4 (V4, 2026-11-24): keep --hdr-h live — the header height shifts with view
     (home trim), font load, and the detail-meta row appearing. The nav
     branches above re-measure on view swap; this ResizeObserver is the
     catch-all so the mobile essentials band's sticky offset never lags. */
  syncHdrH();
  new ResizeObserver(syncHdrH).observe(document.querySelector('header'));
  await Promise.all([loadRubrics(),loadStudents(),loadRubricList(),loadAssignments()]);
  if(boot.view==='ststats'&&boot.sub!=null)openStudentStats(boot.sub);
  syncAssignmentForm();
  initTblWraps();
  health();setTimeout(health,4000);
}
(async()=>{
  applyI18n();
  wireAuth();
  await authBoot();   /* login gate first, then the real app */
})();

