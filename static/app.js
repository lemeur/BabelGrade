
const $=s=>document.querySelector(s), $$=s=>[...document.querySelectorAll(s)];
const esc=v=>(v??'').toString().replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
/* JS MAP (2026-12-03, P2.8 gen 1) — ordre réel, bannières « ═══ » par section :
   a11y focus-trap · I18N (packs + applyI18n) · AUTH · TOAST + run-chip ·
   MENU RADIAL (moteur home) · NAV (back-button aware) · DATA menu · HEALTH ·
   RUBRICS/STUDENTS loaders · STUDENTS (table + modales) · per-student STATS ·
   PURGE · RÔLE (import photos) · SUJETS (listes + stats + IA classe) ·
   WIZARD + mode-field engine · LIGHTBOX + CROP · RUN ANALYSIS (SSE) ·
   REPORT (renderReport + attestation) · HISTORIQUE · GRILLES (list + editor) ·
   MODE ÉVALUATION (#eval) · TÂCHES (queue async) · ANNOTER · BOOT */
let KIND='written', RUBRICS=[], currenasgnFiles=[], currentAudio=null, currentDocAudio=null,
    currentDocPdf=null, currentInstrPdf=null,
    currentCopyPdf=null,
    currentInstrPhotos=[], currentDocPhotos=[], currentEvalPdf=null;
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
/* ═══ I18N — packs EN/FR/ES/DE + applyI18n / setLang / t() ═══ */
const I18N={
 en:{
  'nav.history':'Evaluations','nav.assignments':'Assignments','nav.rubrics':'Rubrics','nav.students':'Students','nav.data':'Data','nav.dataTip':'Data: export / import students (CSV), reset the database','nav.jobs':'Jobs',
  'home.title':'What would you like to do?','home.prepare':'Prepare','home.evaluate':'Evaluate','home.analyze':'Analyze','home.advanced':'Advanced mode ▸','home.closeMenu':'Close the menu','home.reopen':'Open the menu','home.homeAria':'Home — back to the start screen (radial menu)','home.advBackTip':'Back to the home screen (simplified mode with the radial menu)','home.prepClass':'Class / students','home.prepSubject':'Assignment','home.anStudent':'Student progression','home.anAssignment':'Results for an assignment','home.anHistory':'History','home.evOnSubject':'On an assignment','home.evDirect':'New subject','home.prepImportClass':'Import class (photos)',
  'menu.export':'Export students CSV','menu.import':'Import students CSV','menu.purge':'Purge by classroom prefix','menu.reset':'Reset database','menu.wipe':'Reset + wipe files','menu.confirmWipe':'RESET the database AND delete all stored files (photos, audio, PDFs) in data/uploads/?\n\nAll students, submissions and analyses will be erased. This cannot be undone.','menu.confirmReset':'RESET the database?\n\nAll students, submissions and analyses will be erased (stored files kept on disk). This cannot be undone.',
  'an.1':'What are we assessing?','an.2':'Student & target level','an.3':'The student’s work','an.4':'Evaluation settings','an.rubricNote':'The rubric defines the criteria the AI will grade (and the report you’ll review).',
  'an.assignment':'Assignment (instruction + source document)','an.newSubject':'New subject','an.pickSubject':'Pick or create a subject — choose one in the list above (or the ＋ button opens the new-subject form).',
  'an.transcribed':'transcribed locally before analysis',
  'an.readDirect':'the model reads them directly','an.orBrowse':'or click to browse',
  'an.student':'Student','an.none':'— none —','an.accommodations':'Accommodations for this student',
  'an.targetLevel':'Target level','an.lvlInheritedTail':'(inherited from the assignment)','an.specificTargetLevel':'Specific target level','an.lvlSpecificTail':'(specific)','an.lvlOverrideTail':'(for this student)',
  'an.noTarget':'No target','an.noTargetPlain':'No target (assess only)',
  'an.mode':'Mode',
  'an.copyWork':'Copy of the work','an.copyPhotos':'Copy photos (the model OCRs them directly)','an.copyPdf':'Copy as PDF (the model reads the text layer, or scans the pages)','an.lbPrev':'Previous photo','an.lbNext':'Next photo','an.lbRot90':'Rotate 90°','an.lbCrop':'Crop around the text','an.lbCropAuto':'Auto-detect the text','an.lbCropApply':'Apply the crop','an.lbCropCancel':'Cancel the crop','an.lbCropHint':'Drag the frame to move it, drag a handle to resize it — or tap Auto to jump onto the text, then apply.','an.phPrev':'Move photo earlier','an.phNext':'Move photo later',
  'an.audio':'Audio recording','an.dropAudio':'Drop the student’s recording',
  'an.audioFormats':'wav / mp3 / m4a / ogg / opus / flac · max 100 MB · or click to browse',
  'an.studentLanguage':'Student language','an.audioNote':'Audio is transcribed locally (offline Whisper) with timestamps before analysis.',
  'an.rubric':'Rubric','an.evalNotes':'Evaluation instructions',
  'an.evalPdf':'…or upload the evaluation instructions as PDF','an.evalNotesHelp':'Tell the model what to check in this specific work — each point is verified one by one with cited evidence.',
  'an.run':'Analyze with AI','an.runEval':'Evaluate first','an.runTip':'AI analysis of this submission (level per criterion + attestation + draft feedback).','an.runEvalTip':'Evaluate first, yourself: the AI pre-fills a level per criterion from the evidence — you decide each one.','an.working':'Working…','an.keepWorking':'Keep working — the analysis continues in the background.','an.runChip':'AI analysis running','an.runChipDone':'AI analysis done in {n}s','an.runChipErr':'AI analysis failed','an.runChipTitle':'Go back to the analysis','an.missingWorkWritten':'Add the written work: paste the text or attach the page photo(s).','an.missingAudio':'Attach the student’s audio recording.',
  'ai.col':'AI','ai.banner':'AI analysis (optional)','ai.bannerAfter':'You evaluated first. Run the AI now: it will confirm your levels or propose its own, and add its feedback.','ai.bannerAiFirst':'The AI already ran. You can re-run it anytime — the new opinion replaces the previous one.',
  'lvl.clear':'Clear',
  'ai.blind':'AI blind','ai.aware':'AI with your levels','ai.blindHint':'The AI grades independently, without seeing your levels.','ai.awareHint':'The AI sees your levels and must confirm or refute each one, with evidence.',
  'ai.run':'Run AI analysis','ai.rerun':'Re-run AI (replaces this opinion)','ai.rerunHint':'New analysis: the opinion below will be replaced by the next one (only the last one is kept).',
  'ai.received':'AI opinion','ai.last':'last opinion','ai.vsLevels':'AI opinion vs your levels:','ai.confirm':'confirmed','ai.diff':'differs','ai.runFailed':'AI analysis failed','ai.running':'AI analysis in progress…','ai.evalReady':'Evaluation ready — grade it criterion by criterion, then run the AI if you like.',
  'hist.ai':'AI ran','hist.noAi':'Teacher evaluated first, no AI opinion yet','ai.unfilled':'unfilled','rep.levelLbl':'Result','wiz.s1':'Assignment','wz.next':'Next step','wz.prev':'Previous step','wz.of':'Step {a} of {b}','wiz.s2':'Student & level','wiz.s3':"Student's work",'wiz.s4':'Rubric','wiz.specificOpts':'Specific level & accommodations','wiz.evalNotes':'Evaluation instructions (optional)',
'tip.att':'Attests a CEFR level (A1\u2013C2) from the official /120 grid (B.O. LVA/LVB). It is a recommendation \u2014 the teacher makes the final call.','tip.modalite':'Modality = whether the assessment covers comprehension or expression. The official point thresholds differ between the two.','tip.note20':'Hand-entered /20 mark. Reference only \u2014 the attested level is never computed from the /20.','tip.vsTarget':'Compares the attested level with the target level of the assignment.','tip.aiCol':'AI opinion per criterion: \u2713 if it matches your level, \u2260 if it differs.','tip.just':'AI justification + verbatim quotes from the production (evidence).','tip.points':'Points out of 120: A1=1, A2=3, B1=5, B2=10, C1=20, C2=30.','tip.result':'Overall level computed from the /120 grid (official thresholds).','tip.critGrid':'The six official sub-scores (comprehension or expression) make up the /120 total; the level is read from the official B.O. grid.',
  'an.assignmentTarget':'Assignment target','an.overrideDiff':'differs from the assignment',
  'an.savedMedia':'stored assignment materials were sent to the model',
  'mode.written':'Written','mode.oral':'Oral','mode.photo':'Photo','mode.pdf':'PDF','mode.text':'Text','mode.audio':'Audio',
  'skill.comprehension':'Comprehension','skill.expression':'Expression','assignments.skill':'Exercise type','assignments.channel':'Channel','assignments.skillNote':'The type suggests the matching evaluation grid in the evaluation settings.','an.rubricSuggest':'suggested grid',
  'hist.title':'Evaluations','hist.classroom':'Classroom (prefix)','hist.student':'Student','hist.assignment':'Assignment','hist.all':'— all students —','hist.reset':'Reset','f.filters':'Filters','fchip.clear':'Remove the {k} filter',
  'hist.hint':'Click a row or card to open its detail below.','hist.swipe':'← → swipe the table for more columns','hist.valid':'validated',
  'h.when':'When','h.student':'Student','h.classroom':'Classroom','h.assignment':'Assignment','h.kind':'Kind','h.title':'Title','h.rubric':'Rubric','h.level':'Level',
  'hist.adhoc':'ad-hoc','hist.close':'✕ Close','hist.back':'← Back to the list','hist.countUnit':'productions','hist.assignmentPill':'Assignment','hist.rubricPill':'Rubric','hist.target':'Target','hist.noAnalysis':'No analysis yet — run one from the Analyze tab.','hist.loadFail':'analysis load failed',
  'hist.loading':'Loading…','hist.studentText':'Student text','hist.transcript':'Transcript','hist.assignmentCtx':'Assignment context',
  'hist.instruction':'Instruction','hist.doc':'Source document','hist.instrPhotos':'Instruction photo(s)','hist.docPhotos':'Source document photo(s)',
  'hist.evalInstr':'Evaluation instructions','hist.copyPhotos':'Copy photos','hist.showDoc':'Show full document',
  'hist.from':'from','hist.scanned':'scanned PDF — no text layer, read via vision','hist.listen':'listen to the source audio','hist.downloadPdf':'download the source PDF','hist.download':'download','hist.page':'Page','hist.readBy':'read by the model',
  'assignments.title':'Assignments','assignments.sub':'the work to be assessed',

  'assignments.add':'New assignment','assignments.new':'New assignment','assignments.editTitle':'Edit assignment','assignments.name':'Name','assignments.level':'Target level','assignments.instruction':'Instruction (given to students)',
  'assignments.doc':'Source document (the work is based on it)','assignments.eval':'Evaluation instructions (optional)','assignments.addBtn':'Save assignment','assignments.delConfirm':'Delete assignment “{name}” ?','assignments.delConfirmLinked':'Delete assignment “{name}”? {n} evaluation(s) are linked to it — they keep their context snapshot and analyses but lose the assignment link.',
  'assignments.editNote':'Editing: the name, level and text fields below are updated. For the files below — leave a box empty to keep its current file, drop a new file to replace it, or press × to remove it.',
  'assignments.instrPdf':'📄 Instruction PDF','assignments.instrPhotos':'📷 Instruction photos','assignments.docPdf':'📄 PDF','assignments.docAudio':'🎧 Audio','assignments.docPhotos':'📷 Photos','assignments.docMutex':'For the source document: pasted text, PDF, audio or photos — only one source is used (priority: text > audio > PDF > photos).',
  'assignments.evalPdf':'📄 Evaluation instructions PDF','assignments.editBtn':'Save changes','assignments.empty':'No assignments yet — use “New assignment” or “Save as assignment” in the evaluator.',
  'asgn.name':'Name','asgn.level':'Level','asgn.resources':'Resources','asgn.subs':'Submissions','asgn.since':'Since','asgn.subsTitle':'View the productions of this assignment in Evaluations','asgn.details':'👁 Details','asgn.use':'▶ Use','asgn.edit':'✎','asgn.del':'✕','asgn.type':'Type','asgn.all':'— all —','asgn.emptyFiltered':'No assignments match the filter.','asgn.stats':'📊 Stats — results analysis of this assignment','rub.emptyFiltered':'No rubrics match the filter.','st.emptyFiltered':'No students match the filter.','ph.filterName':'Filter by name…','ph.filterClass':'Filter by classroom…','ph.filterTitle':'Filter by title…','td.stats':'📊 Stats','stat.pill':'{n} evaluation(s)','stat.rubrics':'Rubric','stat.mixedRubrics':'Several rubrics were used on this assignment — the criterion rows mix their criteria. Statistics stay per class.','stat.noData':'No evaluation with a filled level yet on this assignment ({n} requested).','stat.loading':'Loading statistics','stat.noLevels':'No level filled yet for this row','stat.unlevelled':'unlevelled','stat.global':'Overall (global level)','stat.students':'{n} student(s)','stat.criterion':'Criterion','stat.distribution':'Distribution','stat.moments':'Moments (0–30 points scale)','stat.momTip':'μ = mean, M = median, σ = standard deviation — on the 0–30 point scale (A1=1, A2=3, B1=5, B2=10, C1=20, C2=30). Criterion rows: the criterion points of each evaluation. Global row: the points of the overall (attested) level of each evaluation.','stat.noData2':'No evaluation with a level yet — points will appear here as the student is assessed.','stat.ai.title':'AI insight','stat.ai.hint':'The AI reads the assignment, each evaluation summary and the reference points, then analyzes the class: level, heterogeneity, what worked well and what caused problems.','stat.ai.run':'✨ Analyze with the AI','stat.ai.none':'No evaluation with a level yet','stat.ai.running':'Analyzing…','stat.ai.cancel':'Cancel','stat.ai.at':'Generated','stat.ai.classLevel':'Class level','stat.ai.heterogeneity':'Heterogeneity','stat.ai.worked':'What worked well','stat.ai.problems':'What caused problems','stat.ai.recommendations':'Recommendations','stat.ai.notes':'Notes','stat.ai.rerun':'Re-run','stat.ai.rerunHint':'Re-runs the analysis on the current evaluations (replaces this insight)','stat.ai.del':'Forget this insight','stat.ai.delConfirm':'Forget the saved AI insight for this assignment?','stat.ai.runFailed':'AI insight failed','stat.ai.cancelled':'AI insight cancelled',
  'td.use':'▶ Use in the evaluator','td.edit':'Edit','td.instr':'Instruction','td.doc':'Source document','td.eval':'Evaluation instructions','td.noMedia':'text only / none','td.pdf':'PDF','td.ph':'photo(s)','td.pages':'pages','td.audio':'audio',
  'rub.title':'Grading rubrics','rub.editCreate':'Edit / create','rub.cancel':'Cancel','rub.new':'+ New rubric','rub.detail':'Detail','rub.points':'Points','rub.scale':'Point scale per criterion:','rub.noLevels':'Level descriptors not available in this grid.','rub.conv':'Official conversion — note /20 → attestation','rub.convClass':'Class','rub.convTrack':'LVA / LVB','rub.convVise':'Target level','rub.convThr':'Official thresholds (score points)','rub.convPts':'score points','rub.convNote20':'note /20 (ref.)','rub.convNote20Body':'"Note sur 20" scale printed in the official document','rub.convAst':'*= level derived from official thresholds (not printed) — cross-check with the document.','rub.convRef':'Official reference from the LVA/LVB tables — cross-check with the document. The app computes attestation from the /120 score, not from these bands.','rub.id':'Rubric ID','rub.name':'Name','rub.mode':'Mode','rub.criteria':'Criteria','rub.add':'+ Add criterion','rub.save':'Save rubric','rub.delete':'Delete','rub.preset':'preset','rub.custom':'custom','rub.edit':'Edit','rub.noneMode':'No rubric for this mode — create one in the Rubrics tab',
  'st.title':'Students','st.name':'Name','st.classroom':'Classroom','st.add':'Add','st.addTgl':'Add a student','st.enrolled':'Enrolled','st.subs':'Submissions','st.since':'Since','st.statsTitle':'📈 Stats — level evolution over time','st.back':'← Back','st.chartGlobal':'Overall evolution (all evaluations)','st.chartTypes':'Per evaluation type (comprehension / expression × written / oral)','st.chartTypesEmpty':'No typed evaluations yet for this student.','st.kindUnknown':'Untyped','st.chartPts':'evaluation(s)','st.chartPtsTip':'μ = mean, med = median — on the 0–30 point scale','st.pillEval':'evaluated / total submissions','st.codeL':'Listening','st.codeR':'Reading','st.codeS':'Speaking','st.codeW':'Writing',
  'st.codeHelp':'Suggested classroom code: YYYY/YY-SCHOOL-CLASS — e.g. 26/27-LMY-2G1 (academic year, school code, class). The code drives prefix purging in the Data menu.',
  'st.purge':'Purge by classroom prefix','st.preview':'Preview','st.purgeBtn':'Purge','st.export':'Export CSV','st.import':'Import CSV','st.history':'📋 History',
  'conf.cancel':'Cancel','conf.delete':'Delete','conf.deleteAlso':'Delete their submissions & analyses too','conf.deleteAlsoNote':'— this also removes the stored files (photos, audio, PDFs) that belong only to them. Untick to keep the work in the history without the student’s name.',
  'rep.exec':'Executive summary','rep.attTitle':'Attestation LVA/LVB — synthèse sur grille officielle','rep.rec':'(AI recommendation — editable below)','rep.strong':'Strong points (verified)','rep.areas':'Areas for improvement (recurring)',
  'rep.matrix':'CEFR rubric mapping — Proof Matrix','rep.criterion':'Criterion','rep.suggested':'Suggested','rep.just':'Justification & evidence',
  'rep.recNote':'All levels are recommendations for the teacher to validate or override — no grade is assigned by the app.',
  'rep.feedback':'Draft feedback for the student','rep.keySuccess':'★ Key success:','rep.targetArea':'◎ Target area:','rep.comment':'Comment:','rep.copy':'Copy comment','rep.print':'Print / PDF','rep.download':'Download JSON','rep.sheetTitle':'Attestation — LVA/LVB','rep.sheetStudent':'Student','rep.sheetClass':'Class','rep.sheetAssignment':'Assignment','rep.sheetDate':'Date','rep.sheetTarget':'Target level','rep.sheetSig':'Teacher signature','rep.sheetNote20':'Mark /20','rep.sheetNone':'—',
  'rep.unstructured':'Analysis result (unstructured)','rep.newAnalysis':'New analysis','rep.newAnalysisHint':'Re-run the grading AI on this submission and replace its result','rep.fluency':'Fluency metrics','rep.fluencyPill':'computed from local ASR','rep.wpm':'words / minute','rep.words':'words','rep.pauses':'pauses ≥1.2s / ≥0.6s','rep.longest':'longest pause','rep.hesit':'filler/hesitation tokens','rep.examples':'Examples:','rep.transcript':'Transcript','rep.thresholds':'Official thresholds (modality','rep.note20':'Mark out of 20 (teacher input)','rep.note20Mini':'/20','rep.note20Title':'Note out of 20 — enter your mark, then check it against the official table below','rep.noteLevel':'official table level','rep.vsNote':'vs app level','rep.match':'consistent','rep.mismatch':'careful: mismatch','rep.noteHint':'Compare the hand-set /20 mark with the level derived from the /120 grid — the official bands do not auto-grade.','rep.saveAtt':'Save my counter-proposal','rep.validated':'Teacher-validated evaluation','rep.saveToast':'Counter-proposal saved','rep.saveErr':'Save failed','rep.savedNote':'/20 saved:',
  'rep.unmapped':'Criteria to rate on the A1–C2 scale to finalize the score:','rep.recalc':'Change the levels: the score /',
  'db.reset':'Database reset','db.reseeded':'rubric(s) re-seeded','db.files':'file(s)','hist.empty':'No submissions for this filter.','conf.delSub':'Delete this submission and its analyses?','hist.delBtn':'Delete',
  'purge.none':'No student matches this prefix.','purge.students':'student(s)','purge.conj':' and ','purge.sums':'linked submission(s) would be purged','purge.fate':'(the fate of the submissions is chosen in the confirmation dialog).','purge.show':'Show matches','purge.subs':'submission(s)',
  'rep.evalUsedFor':'Evaluation instructions used for this analysis','rep.evalPdf':'Evaluation instructions PDF','rep.ctxUsed':'Assignment context used for this analysis','rep.accom':'Student accommodations for this analysis','rep.vsTarget':'vs target','rep.conf':'confidence','rep.modelTime':'model time','rep.critGrid':'Criterion (official grid)','rep.levelEdit':'Level (editable)','rep.points':'Points','rep.recalcTail':'and the attested level recompute instantly (deterministic, official thresholds). The attestation stays a recommendation — the teacher decides.','rep.pages':' pages','rep.order':'reading order','hist.assessedAssignment':'Assessed against this assignment','hist.accomTip':'Per-student evaluation accommodations','rub.delCustom':'Delete this custom rubric?','rub.critName':'Criterion name','rub.critDesc':'Descriptor text the model should assess against','rub.delConfirm':'Delete this rubric?','eval.btn':'📋 Evaluate criterion by criterion','eval.btnAgain':'📋 Revise criterion by criterion','eval.set':'ENTERED LEVEL','eval.dsFull':'Full descriptor','eval.vs':'vs {lv}','eval.ai':'AI','eval.aiPanel':'📎 AI report','eval.evidence':'Evidence kept','eval.fin':'— end of scale —','eval.save':'💾 Save','eval.picked':'Level set: {lv} · {diff} pts → total {total}/120','eval.saved':'Counter-proposal saved','eval.pdEmpty':'Pick a level in the grid above','eval.swipe':'← swipe to pick the left or right level →','eval.kbd':'← / →: pick a neighbour level · 1-4: switch criterion · Esc: close','eval.rotate':'Rotate your phone','eval.rotateSub':'Evaluation mode uses landscape to compare levels side by side.','eval.total':'Total','eval.pts':'pts','eval.gainUp':'What it takes to reach','eval.settleFor':'At {lv} you settle for','eval.aiNone':'No AI analysis yet','eval.exitMsg':'You have unsaved changes in this session. What would you like to do?','eval.exitSave':'💾 Save','eval.exitDiscard':'Discard & exit','eval.exitKeep':'Keep editing','annot.btn':'Annotate the copy','annot.panelTitle':'Add a marker','annot.hintWritten':'Click a first word, then a last word to select a passage — the photo crops to it','annot.cropSel':'zoom on selection','annot.level':'Est. level','annot.note':'Note','annot.save':'💾 Save annotation','annot.clearSel':'Clear selection','annot.select':'Select a passage…','annot.saved':'Annotation saved','annot.saveErr':'Could not save annotation','annot.deleted':'Annotation deleted','annot.list':'Annotations','annot.empty':'No annotations yet.','annot.page':'Page','annot.noOcr':'No OCR yet for this copy.','annot.ocr':'🔍 Run OCR','annot.ocrErr':'OCR failed','annot.ocrRunning':'OCR in progress — the transcription will appear here automatically','rep.copyText':'📝 Copy transcription','rep.copyTextPasted':'pasted text','rep.copyTextOcr':'OCR of the page photos','rep.copyTextRunning':'OCR in progress — it will appear here automatically (a few minutes)','rep.copyTextBtn':'🔍 Run OCR now','annot.noPhotos':'No photos attached to this copy','annot.noAudio':'No audio attached to this submission','annot.noSub':'No analysis selected','annot.loadErr':'Could not load the copy','annot.kindWritten':'Written copy','annot.kindOral':'Oral recording','annot.editTitle':'Edit annotation','annot.delete':'🗑 Delete','annot.link':'Link to criterion','annot.unlink':'Unlink','annot.linkedPassages':'Linked passages','annot.editTranscript':'✏️ Correct the transcript','annot.saveTranscript':'💾 Save corrections','annot.discardTranscript':'Discard corrections','annot.transOrig':'Original (ASR)','annot.transCorr':'Corrected','annot.editTranscriptHint':'Click a line to edit it, then “Save corrections”.','annot.transSaved':'Transcript correction saved','annot.transDiscarded':'Correction discarded','annot.phNote':'e.g. Beautiful control of the argument here','ph.accom':'e.g. The student is dyslexic — do not count spelling mistakes as harshly.','ph.written':'Paste the student’s written work here. If the copy is handwritten you can instead attach the page photos below — the model reads them directly.','ph.evalNotes':'e.g. The student must have understood the ironic tone of the text. The closing must be polite.','ph.histClass':'e.g. 26/27-LMY','ph.asgnInstr':'e.g. Write a 250-word review of the documentary ’The Last Horizon’.','ph.asgnDoc':'Paste the document / questions… (or attach a file below)','ph.asgnEval':'What to check in this work…','ph.purge':'e.g. 25/26 — deletes every student whose code starts with this','ph.fullName':'Full name','st.noPhoto':'No photo attached (text only)','st.photosN':'photo(s), in reading order','st.noLabelPhotos':'No {label} photo(s) (use the text / PDF above instead)','st.removePhoto':'Remove photo','st.removePage':'Remove page','st.noDocAudio':'No document audio (use the text box above instead)','st.noDocPdf':'No source-document PDF attached','st.photosImages':'Photos must be images (png/jpg/webp/heic)','st.filesN':'file(s)','st.noInstrPdf':'No instruction PDF attached','st.noEvalPdf':'No evaluation-instructions PDF attached','st.removePdf':'Remove {label} PDF','st.removeBtn':'Remove','st.noAudio':'No audio (paste the text above instead)','st.removeDocAudio':'Remove audio','st.audioPriority':'audio takes priority over this PDF','an.chooseRubric':'Choose a rubric first','lang.en':'English','lang.fr':'French','lang.es':'Spanish','lang.de':'German','lang.label':'Language','a11y.close':'Close','a11y.zoomIn':'Zoom in','a11y.zoomOut':'Zoom out','a11y.removePhoto':'Remove photo','a11y.clearSel':'Clear selection',
  'jobs.title':'Processing queue','jobs.help':'Long processing (Whisper transcription, document extraction, AI analysis) runs as background jobs. Click a running or queued job to follow its live progress.','jobs.workers':'Simultaneous jobs','jobs.queued':'Queued','jobs.running':'Running','jobs.all':'All','jobs.refresh':'Refresh','jobs.type':'Type','jobs.status':'Status','jobs.phase':'Phase','jobs.submission':'Submission','jobs.queuedAt':'Queued','jobs.duration':'Duration','jobs.error':'Error','jobs.follow':'Live job','jobs.keepWorking':'The job continues in the background — you can navigate away.','jobs.empty':'No jobs for this filter.','jobs.cancel':'Cancel','jobs.open':'▶ Follow','jobs.close':'✕ Close','jobs.phase.preparing':'Preparing','jobs.phase.transcribing':'Transcribing audio (Whisper)','jobs.phase.analyzing':'AI analysis','jobs.phase.persisting':'Saving results','jobs.k.analyze':'AI analysis','jobs.k.evaluate':'Evaluate first','jobs.k.run_ai':'AI re-run','jobs.k.reanalyze':'Re-grade','jobs.k.stats_ai':'AI insight (stats)','jobs.st.queued':'⏳ Queued','jobs.st.running':'▶ Running','jobs.st.done':'✓ Done','jobs.st.error':'✕ Error','jobs.st.cancelled':'◌ Cancelled','jobs.cancelledToast':'Job cancelled','jobs.result':'Result','jobs.qpos':'In queue n°{n}',
'jobs.started':'Started','jobs.finished':'Finished','jobs.elapsed':'elapsed','jobs.metaAnalysis':'analysis','jobs.jsonBtn':'Output (JSON)','jobs.jsonEmpty':'No result yet — the job is still running.','nav.docs':'Docs','nav.menu':'Menu',
  'auth.sub':'Multi-user assessment · CEFR Proof Matrix','auth.username':'Username','auth.password':'Password','auth.login':'Log in','auth.register':'Create account','auth.logout':'Log out','auth.hint':'Only teachers: your students, assignments and evaluations stay private to you.','auth.setupNote':'First account on this server — the username becomes the operator name.',
  'roster.title':'Import a class from photos','roster.help':'Photo(s) of the school’s student list — the class name, the school and the students’ names are read automatically, then checked before anything is created.','roster.dropTitle':'Drop the roster photo(s)','roster.dropSub':'png / jpg / webp / heic · up to 10 photos · or click to browse','roster.classCode':'Class code (optional)','roster.extract':'Read the list','roster.running':'Reading the list…','roster.reviewTitle':'Check the extracted list','roster.reviewNote':'Edit any name, untick a row to skip it. Existing students with the same name + class code are updated, not duplicated.','roster.firstName':'First name','roster.lastName':'Last name','roster.school':'School','roster.commit':'Create {n} students','roster.done':'{created} created, {updated} updated{skipped}. The class is ready.','roster.doneSkipped':' and {n} skipped','roster.error':'Extraction failed — retry, or use the CSV import.','roster.cancelled':'Import cancelled','roster.noPhotos':'No photo selected yet','roster.tooMany':'Up to 10 photos — remove some','st.importPhotos':'Import class','st.importPhotosTtl':'Import a class from the roster photos — the AI reads the student list, you check it, then the students are created',
 },
 fr:{
  'nav.history':'Évaluations','nav.assignments':'Sujets','nav.rubrics':'Grilles','nav.students':'Élèves','nav.data':'Données','nav.dataTip':'Données : export / import des élèves (CSV), réinitialisation de la base',
  'home.title':'Que souhaitez-vous faire ?','home.prepare':'Préparer','home.evaluate':'Évaluer','home.analyze':'Analyser','home.advanced':'Mode avancé ▸','home.closeMenu':'Fermer le menu','home.reopen':'Ouvrir le menu','home.homeAria':'Accueil — retour à l’écran de départ (menu radial)','home.advBackTip':'Retour à l’écran d’accueil (mode simplifié avec le menu radial)','home.prepClass':'Classe / élèves','home.prepSubject':'Sujet','home.anStudent':'Progression d’un élève','home.anAssignment':'Résultats sur un sujet','home.anHistory':'Historique','home.evOnSubject':'Sur sujet','home.evDirect':'Nouveau sujet','home.prepImportClass':'Importer une classe (photos)',
  'menu.export':'Exporter les élèves (CSV)','menu.import':'Importer les élèves (CSV)','menu.purge':'Purger par préfixe de classe','menu.reset':'Réinitialiser la base','menu.wipe':'Réinit. + effacer les fichiers','menu.confirmWipe':'RÉINITIALISER la base ET supprimer tous les fichiers stockés (photos, audio, PDFs) dans data/uploads/ ?\n\nTous les élèves, productions et analyses seront effacés. Irréversible.','menu.confirmReset':'RÉINITIALISER la base ?\n\nTous les élèves, productions et analyses seront effacés (fichiers stockés conservés sur disque). Irréversible.',
  'an.1':'Qu’est-ce qu’on évalue ?','an.2':'Élève & niveau cible','an.3':'Le travail de l’élève','an.4':'Paramètres d’évaluation','an.rubricNote':'La grille définit les critères notés par l’IA (et le rapport que vous relirez).',
  'an.assignment':'Sujet (la consigne + le document source)','an.newSubject':'Nouveau sujet','an.pickSubject':'Choisissez un sujet — sélectionnez-en un dans la liste ci-dessus (ou le bouton ＋ ouvre le formulaire de nouveau sujet).',
  'an.transcribed':'transcrit localement avant l’analyse',
  'an.readDirect':'le modèle les lit directement','an.orBrowse':'ou cliquer pour parcourir',
  'an.student':'Élève','an.none':'— aucun —','an.accommodations':'Aménagements pour cet élève',
  'an.targetLevel':'Niveau cible','an.lvlInheritedTail':'(hérité du sujet)','an.specificTargetLevel':'Niveau cible spécifique','an.lvlSpecificTail':'(spécifique)','an.lvlOverrideTail':'(pour cet élève)',
  'an.noTarget':'Sans niveau','an.noTargetPlain':'Sans niveau (évaluer seulement)',
  'an.mode':'Mode',
  'an.copyWork':'La copie de l’élève','an.copyPhotos':'Photos de la copie (le modèle fait l’OCR directement)','an.copyPdf':'Copie en PDF (le modèle lit la couche texte, ou numérise les pages)','an.lbPrev':'Photo précédente','an.lbNext':'Photo suivante','an.lbRot90':'Pivoter de 90°','an.lbCrop':'Recadrer autour du texte','an.lbCropAuto':'Détection auto du texte','an.lbCropApply':'Appliquer le recadrage','an.lbCropCancel':'Annuler le recadrage','an.lbCropHint':'Glissez le cadre pour le déplacer, tirez une poignée pour le redimensionner — ou touchez Auto pour coller au texte, puis appliquez.','an.phPrev':'Déplacer la photo avant','an.phNext':'Déplacer la photo après',
  'an.audio':'Enregistrement audio','an.dropAudio':'Déposer l’enregistrement de l’élève',
  'an.audioFormats':'wav / mp3 / m4a / ogg / opus / flac · max 100 Mo · ou cliquer pour parcourir',
  'an.studentLanguage':'Langue de l’élève','an.audioNote':'L’audio est transcrit localement (Whisper hors-ligne) avec horodatage avant l’analyse.',
  'an.rubric':'Grille','an.evalNotes':'Consignes d’évaluation',
  'an.evalPdf':'…ou déposer les consignes d’évaluation en PDF','an.evalNotesHelp':'Indiquez au modèle ce qu’il doit vérifier dans ce travail précis — chaque point est vérifié un par un avec preuve citée.',
  'an.run':'Analyser avec l’IA','an.runEval':'Évaluer d’abord','an.runTip':'Analyse IA de cette production (niveau par critère + attestation + brouillon de feedback).','an.runEvalTip':'Évaluez d’abord vous-même : l’IA pré-remplit un niveau par critère à partir des preuves — chaque niveau est à trancher.','an.working':'En cours…','an.keepWorking':'Continuez à travailler — l’analyse se poursuit en arrière-plan.','an.runChip':'Analyse IA en cours','an.runChipDone':'Analyse IA terminée en {n} s','an.runChipErr':'Échec de l’analyse IA','an.runChipTitle':'Revenir à l’analyse','an.missingWorkWritten':'Ajoutez le travail écrit : collez le texte ou joignez les photos des pages.','an.missingAudio':'Joignez l’enregistrement audio de l’élève.',
  'ai.col':'IA','ai.banner':'Analyse IA (optionnelle)','ai.bannerAfter':'Vous avez évalué d’abord. Lancez maintenant l’IA : elle confirmera vos niveaux ou proposera les siens, et ajoutera son feedback.','ai.bannerAiFirst':'L’IA a déjà tourné. Vous pouvez la relancer à tout moment — le nouvel avis remplace le précédent.',
  'lvl.clear':'Effacer',
  'ai.blind':'IA en aveugle','ai.aware':'IA avec vos niveaux','ai.blindHint':'L’IA évalue indépendamment, sans voir vos niveaux.','ai.awareHint':'L’IA voit vos niveaux et doit les confirmer ou les infirmer, critère par critère, avec des preuves.',
  'ai.run':'Lancer l’analyse IA','ai.rerun':'↻ Relancer l’IA (remplace cet avis)','ai.rerunHint':'Nouvelle analyse : l’avis ci-dessous sera remplacé par le prochain (le seul conservé).',
  'ai.received':'Avis IA','ai.last':'dernier avis','ai.vsLevels':'L’avis IA par rapport à vos niveaux :','ai.confirm':'confirmés','ai.diff':'divergence','ai.runFailed':'Échec de l’analyse IA','ai.running':'Analyse IA en cours…','ai.evalReady':'Évaluation prête — corrigez-la critère par critère, puis lancez l’IA si vous voulez.',
  'hist.ai':'IA lancée','hist.noAi':'Évalué d’abord par l’enseignant, pas encore d’avis IA','ai.unfilled':'non saisi(s)','rep.levelLbl':'Résultat','wiz.s1':'Sujet','wz.next':'Étape suivante','wz.prev':'Étape précédente','wz.of':'Étape {a} sur {b}','wiz.s2':'Élève & niveau','wiz.s3':'Travail de l’élève','wiz.s4':'Grille','wiz.specificOpts':'Niveau spécifique et aménagements','wiz.evalNotes':'Consignes d’évaluation (facultatif)',
'tip.att':'Atteste un niveau CECRL (A1\u2013C2) à partir de la grille officielle /120 (B.O. LVA/LVB). C’est une recommandation \u2014 l’enseignant tranche en dernier.','tip.modalite':'Modalité = la compétence évaluée : réception (compréhension) ou production (expression). Les seuils de points officiels diffèrent selon la modalité.','tip.note20':'Note /20 saisie à la main. À titre de référence uniquement \u2014 le niveau attesté ne se calcule jamais à partir du /20.','tip.vsTarget':'Compare le niveau attesté avec le niveau cible du sujet.','tip.aiCol':'Avis IA par critère : \u2713 s’il coïncide avec votre niveau, \u2260 s’il diffère.','tip.just':'Justification de l’IA + citations littérales de la production (preuves).','tip.points':'Points sur 120 : A1=1, A2=3, B1=5, B2=10, C1=20, C2=30.','tip.result':'Niveau global calculé sur la grille /120 (seuils officiels).','tip.critGrid':'Les six sous-critères officiels (réception ou production) composent le /120 ; le niveau se lit sur la grille B.O. officielle.',
  'an.assignmentTarget':'Niveau du sujet','an.overrideDiff':'diffère du sujet',
  'an.savedMedia':'les ressources stockées du sujet ont été envoyées au modèle',
  'mode.written':'Écrit','mode.oral':'Oral','mode.photo':'Photo','mode.pdf':'PDF','mode.text':'Texte','mode.audio':'Audio',
  'skill.comprehension':'Compréhension','skill.expression':'Expression','assignments.skill':'Type d’exercice','assignments.channel':'Canal','assignments.skillNote':'Le type détermine la grille d’évaluation suggérée dans les paramètres d’évaluation.','an.rubricSuggest':'grille suggérée',
  'hist.title':'Évaluations','hist.classroom':'Classe (préfixe)','hist.student':'Élève','hist.assignment':'Sujet','hist.all':'— tous les élèves —','hist.reset':'Réinitialiser','f.filters':'Filtres','fchip.clear':'Retirer le filtre {k}',
  'hist.hint':'Cliquez sur une ligne ou une carte pour ouvrir son détail ci-dessous.','hist.swipe':'← → faites glisser le tableau pour plus de colonnes','hist.valid':'validé',
  'h.when':'Quand','h.student':'Élève','h.classroom':'Classe','h.assignment':'Sujet','h.kind':'Type','h.title':'Titre','h.rubric':'Grille','h.level':'Niveau',
  'hist.adhoc':'ad-hoc','hist.close':'✕ Fermer','hist.back':'← Retour à la liste','hist.countUnit':'productions','hist.assignmentPill':'Sujet','hist.rubricPill':'Grille','hist.target':'Cible','hist.noAnalysis':'Pas encore d’analyse — lancez-en une depuis l’onglet Analyser.','hist.loadFail':'chargement de l’analyse échoué',
  'hist.loading':'Chargement…','hist.studentText':'Texte de l’élève','hist.transcript':'Transcription','hist.assignmentCtx':'Contexte du sujet',
  'hist.instruction':'Consigne','hist.doc':'Document source','hist.instrPhotos':'Photo(s) de la consigne','hist.docPhotos':'Photo(s) du document source',
  'hist.evalInstr':'Consignes d’évaluation','hist.copyPhotos':'Photos de la copie','hist.showDoc':'Afficher le document complet',
  'hist.from':'de','hist.scanned':'PDF scanné — pas de couche texte, lu par vision','hist.listen':'écouter l’audio source','hist.downloadPdf':'télécharger le PDF source','hist.download':'télécharger','hist.page':'Page','hist.readBy':'lu par le modèle',
  'assignments.title':'Sujets','assignments.sub':'le travail à évaluer',

  'assignments.add':'Nouveau sujet','assignments.new':'Nouveau sujet','assignments.editTitle':'Modifier le sujet','assignments.name':'Nom','assignments.level':'Niveau cible','assignments.instruction':'Consigne (donnée aux élèves)',
  'assignments.doc':'Document source (le travail s’y base)','assignments.eval':'Consignes d’évaluation (facultatif)','assignments.addBtn':'Enregistrer le sujet','assignments.delConfirm':'Supprimer le sujet « {name} » ?','assignments.delConfirmLinked':'Supprimer le sujet « {name} » ? {n} évaluation(s) y sont liées — elles conservent leur instantané de contexte et leurs analyses, mais perdent le lien au sujet.',
  'assignments.editNote':'Édition : le nom, le niveau et les champs texte ci-dessous sont mis à jour. Pour les fichiers ci-dessous — laissez un emplacement vide pour conserver le fichier actuel, déposez un nouveau fichier pour le remplacer, ou appuyez sur × pour le retirer.',
  'assignments.instrPdf':'📄 PDF de la consigne','assignments.instrPhotos':'📷 Photos de la consigne','assignments.docPdf':'📄 PDF','assignments.docAudio':'🎧 Audio','assignments.docPhotos':'📷 Photos','assignments.docMutex':'Document source : texte collé, PDF, audio ou photos — une seule source est utilisée (priorité : texte > audio > PDF > photos).',
  'assignments.evalPdf':'📄 PDF des consignes d’évaluation','assignments.editBtn':'Enregistrer les modifications','assignments.empty':'Aucun sujet — utilisez « Nouveau sujet » ou « Enregistrer en sujet » dans l’évaluateur.',
  'asgn.name':'Nom','asgn.level':'Niveau','asgn.resources':'Ressources','asgn.subs':'Productions','asgn.since':'Depuis','asgn.subsTitle':'Voir les productions de ce sujet dans Évaluations','asgn.details':'👁 Détails','asgn.use':'▶ Utiliser','asgn.edit':'✎','asgn.del':'✕','asgn.type':'Mode','asgn.all':'— tous —','asgn.emptyFiltered':'Aucun sujet ne correspond au filtre.','asgn.stats':'📊 Stats — analyse des résultats de ce sujet','rub.emptyFiltered':'Aucune grille ne correspond au filtre.','st.emptyFiltered':'Aucun élève ne correspond au filtre.','ph.filterName':'Filtrer par nom…','ph.filterClass':'Filtrer par classe…','ph.filterTitle':'Filtrer par titre…','td.stats':'📊 Stats','stat.pill':'{n} évaluation(s)','stat.rubrics':'Grille','stat.mixedRubrics':'Plusieurs grilles ont servi sur ce sujet — les lignes de critères mélangent les critères de chaque grille. Les statistiques restent par classe.','stat.noData':'Aucune évaluation avec un niveau renseigné sur ce sujet pour l’instant ({n} demandée(s)).','stat.loading':'Chargement des statistiques','stat.noLevels':'Aucun niveau renseigné sur cette ligne','stat.unlevelled':'non noté','stat.global':'Global (niveau général)','stat.students':'{n} élève(s)','stat.criterion':'Critère','stat.distribution':'Distribution','stat.moments':'Moments (échelle 0–30 pts)','stat.momTip':'μ = moyenne, M = médiane, σ = écart type — sur l’échelle 0–30 points (A1=1, A2=3, B1=5, B2=10, C1=20, C2=30). Lignes de critères : les points du critère de chaque évaluation. Ligne globale : les points du niveau global (attesté) de chaque évaluation.','stat.noData2':'Aucune évaluation notée pour l’instant — les points apparaîtront ici au fil des évaluations.','stat.ai.title':'Avis IA','stat.ai.hint':'L’IA lit le sujet, chaque synthèse d’évaluation et les points repères, puis analyse la classe : niveau, hétérogénéité, ce qui a bien fonctionné et ce qui a posé problème.','stat.ai.run':'✨ Analyser avec l’IA','stat.ai.none':'Aucune évaluation notée pour l’instant','stat.ai.running':'Analyse en cours…','stat.ai.cancel':'Annuler','stat.ai.at':'Généré le','stat.ai.classLevel':'Niveau de la classe','stat.ai.heterogeneity':'Hétérogénéité','stat.ai.worked':'Ce qui a bien fonctionné','stat.ai.problems':'Ce qui a posé problème','stat.ai.recommendations':'Recommandations','stat.ai.notes':'Remarques','stat.ai.rerun':'Relancer','stat.ai.rerunHint':'Relance l’analyse sur les évaluations actuelles (remplace cet avis)','stat.ai.del':'Oublier cet avis','stat.ai.delConfirm':'Oublier l’avis IA enregistré pour ce sujet ?','stat.ai.runFailed':'Échec de l’avis IA','stat.ai.cancelled':'Avis IA annulé',
  'td.use':'▶ Utiliser dans l’évaluateur','td.edit':'Modifier','td.instr':'Consigne','td.doc':'Document source','td.eval':'Consignes d’évaluation','td.noMedia':'texte uniquement / rien','td.pdf':'PDF','td.ph':'photo(s)','td.pages':'pages','td.audio':'audio',
  'rub.title':'Grilles de notation','rub.editCreate':'Modifier / créer','rub.cancel':'Annuler','rub.new':'+ Nouvelle grille','rub.detail':'Détail','rub.points':'Points','rub.scale':'Barème par critère :','rub.noLevels':'Descripteurs de niveaux indisponibles pour cette grille.','rub.conv':'Conversion officielle — note /20 → attestation','rub.convClass':'Classe','rub.convTrack':'LVA / LVB','rub.convVise':'Niveau visé','rub.convThr':'Seuils officiels (points score)','rub.convPts':'points score','rub.convNote20':'note /20 (réf.)','rub.convNote20Body':'échelle « Note sur 20 » imprimée dans le document officiel','rub.convAst':'* = niveau déduit des seuils officiels (non imprimé) — à recouper avec le document.','rub.convRef':'Référence issue des tableaux officiels LVA/LVB — à recouper avec le document. L’app calcule l’attestation sur le score /120, pas sur ces bandes.','rub.id':'ID de la grille','rub.name':'Nom','rub.mode':'Mode','rub.criteria':'Critères','rub.add':'+ Ajouter un critère','rub.save':'Enregistrer la grille','rub.delete':'Supprimer','rub.preset':'prédéfinie','rub.custom':'personnalisée','rub.edit':'Modifier','rub.noneMode':'Pas de grille pour ce mode — créez-en une dans l’onglet Grilles',
  'st.title':'Élèves','st.name':'Nom','st.classroom':'Classe','st.add':'Ajouter','st.addTgl':'Ajouter un élève','st.enrolled':'Inscrits','st.subs':'Productions','st.since':'Depuis','st.statsTitle':'📈 Stats — évolution des niveaux dans le temps','st.back':'← Retour','st.chartGlobal':'Évolution globale (toutes évaluations)','st.chartTypes':'Par type d’évaluation (compréhension / expression × écrit / oral)','st.chartTypesEmpty':'Pas encore d’évaluation typée pour cet élève.','st.kindUnknown':'Sans type','st.chartPts':'évaluation(s)','st.chartPtsTip':'μ = moyenne, med = médiane — sur l’échelle 0–30 points','st.pillEval':'évaluations notées / productions au total','st.codeL':'Compréhension orale','st.codeR':'Compréhension écrite','st.codeS':'Expression orale','st.codeW':'Expression écrite',
  'st.codeHelp':'Code de classe suggéré : AAAA/AA-COLE-CLASSE — ex. 26/27-LMY-2G1 (année scolaire, code école, classe). Ce code sert à la purge par préfixe dans le menu Données.',
  'st.purge':'Purger par préfixe de classe','st.preview':'Aperçu','st.purgeBtn':'Purger','st.export':'Exporter CSV','st.import':'Importer CSV','st.history':'📋 Historique',
  'conf.cancel':'Annuler','conf.delete':'Supprimer','conf.deleteAlso':'Supprimer aussi leurs productions & analyses','conf.deleteAlsoNote':'— cela efface aussi les fichiers stockés (photos, audio, PDF) qui leur sont réservés. Décochez pour conserver le travail dans l’historique sans le nom de l’élève.',
  'rep.exec':'Synthèse exécutive','rep.attTitle':'Attestation LVA/LVB — synthèse sur grille officielle','rep.rec':'(recommandation IA — modifiable ci-dessous)','rep.thresholds':'Seuils officiels (modalité','rep.note20':'Note sur 20 (saisie enseignant)','rep.note20Mini':'Note /20 :','rep.note20Title':'Note sur 20 — saisissez votre note, puis vérifiez-la contre le tableau officiel ci-dessous','rep.noteLevel':'niveau du tableau officiel','rep.vsNote':'vs niveau app','rep.match':'cohérent','rep.mismatch':'attention : divergence','rep.noteHint':'Comparez la note /20 posée à la main avec le niveau issu de la grille /120 — les bandes officielles ne notent pas automatiquement.','rep.saveAtt':'💾 Sauvegarder ma contre-proposition','rep.validated':'Évaluation validée par l’enseignant','rep.saveToast':'Contre-proposition enregistrée','rep.saveErr':'Échec de l’enregistrement','rep.savedNote':'/20 enregistré :','rep.strong':'Points forts (vérifiés)','rep.areas':'Axes d’amélioration (récurrents)',
  'rep.matrix':'Mapping CEFR — Proof Matrix','rep.criterion':'Critère','rep.suggested':'Suggéré','rep.just':'Justification & preuves',
  'rep.recNote':'Tous les niveaux sont des recommandations à valider ou modifier par l’enseignant — l’app n’assigne aucune note.',
  'rep.feedback':'Brouillon de feedback pour l’élève','rep.keySuccess':'★ Succès clé :','rep.targetArea':'◎ Axe à travailler :','rep.comment':'Commentaire :','rep.copy':'Copier le commentaire','rep.print':'Imprimer / PDF','rep.download':'Télécharger JSON','rep.sheetTitle':'Attestation — LVA/LVB','rep.sheetStudent':'Élève','rep.sheetClass':'Classe','rep.sheetAssignment':'Sujet','rep.sheetDate':'Date','rep.sheetTarget':'Niveau cible','rep.sheetSig':'Signature de l’enseignant','rep.sheetNote20':'Note /20','rep.sheetNone':'—',
  'rep.unstructured':'Résultat d’analyse (non structuré)','rep.newAnalysis':'Nouvelle analyse','rep.newAnalysisHint':'Relancer l’IA de notation sur cette production et remplacer son résultat','rep.fluency':'Métriques de fluidité','rep.fluencyPill':'calculées par ASR local','rep.wpm':'mots / minute','rep.words':'mots','rep.pauses':'pauses ≥1,2s / ≥0,6s','rep.longest':'plus longue pause','rep.hesit':'tokens de hésitation','rep.examples':'Exemples :','rep.transcript':'Transcription',
  'rep.unmapped':'Critères à noter sur l’échelle A1–C2 pour finaliser le score :','rep.recalc':'Modifiez les niveaux : le score /',
  'db.reset':'Base réinitialisée','db.reseeded':'grille(s) rechargée(s)','db.files':'fichier(s)','hist.empty':'Aucune production pour ce filtre.','conf.delSub':'Supprimer cette production et ses analyses ?','hist.delBtn':'Supprimer',
  'purge.none':'Aucun élève ne correspond à ce préfixe.','purge.students':'élève(s)','purge.conj':' et ','purge.sums':'production(s) liée(s) seraient purgées','purge.fate':'(le sort des productions se choisit dans la boîte de confirmation).','purge.show':'Afficher les correspondances','purge.subs':'production(s)',
  'rep.evalUsedFor':'Consignes d’évaluation utilisées','rep.evalPdf':'Consignes d’évaluation PDF','rep.ctxUsed':'Contexte du sujet utilisé pour cette analyse','rep.accom':'Aménagements de l’élève pour cette analyse','rep.vsTarget':'vs cible','rep.conf':'confiance','rep.modelTime':'temps modèle','rep.critGrid':'Critère (grille officielle)','rep.levelEdit':'Niveau (modifiable)','rep.points':'Points','rep.recalcTail':'et le niveau attesté se recalculent instantanément (déterministe, seuils officiels). L’attestation reste une recommandation — l’enseignant décide.','rep.pages':' pages','rep.order':'ordre de lecture','hist.assessedAssignment':'Évaluée par rapport à ce sujet','hist.accomTip':'Aménagements d’évaluation pour cet élève','rub.delCustom':'Supprimer cette grille personnalisée ?','rub.critName':'Nom du critère','rub.critDesc':'Descripteur que le modèle doit évaluer','rub.delConfirm':'Supprimer cette grille ?','eval.btn':'📋 Évaluer critère par critère','eval.btnAgain':'📋 Revoir critère par critère','eval.set':'NIVEAU SAISI','eval.dsFull':'Descripteur complet','eval.vs':'vs {lv}','eval.ai':'IA','eval.aiPanel':'📎 Rapport IA','eval.evidence':'Preuves retenues','eval.fin':'— fin d’échelle —','eval.save':'💾 Sauvegarder','eval.picked':'Niveau saisi : {lv} · {diff} pts → total {total}/120','eval.saved':'Contre-proposition enregistrée','eval.pdEmpty':'Choisissez un niveau dans la grille ci-dessus','eval.swipe':'← glissez pour choisir le niveau de gauche ou de droite →','eval.kbd':'← / → : choisir le niveau voisin · 1-4 : changer de critère · Échap : quitter','eval.rotate':'Tournez votre téléphone','eval.rotateSub':'Le mode évaluation utilise le mode paysage pour comparer les niveaux côte à côte.','eval.total':'Total','eval.pts':'pts','eval.gainUp':'Pour atteindre','eval.settleFor':'À {lv} on se contente de','eval.aiNone':'Pas encore d’analyse IA','eval.exitMsg':'Vous avez des modifications non enregistrées dans cette session. Que souhaitez-vous faire ?','eval.exitSave':'💾 Sauvegarder','eval.exitDiscard':'Quitter sans enregistrer','eval.exitKeep':'Continuer l’édition','annot.btn':'Annoter la copie','annot.panelTitle':'Ajouter un repère','annot.hintWritten':'Cliquez sur un 1er mot puis un dernier mot pour sélectionner un passage — la photo est recadrée dessus','annot.cropSel':'zoom sur la sélection','annot.level':'Niveau est.','annot.note':'Note','annot.save':'💾 Enregistrer','annot.clearSel':'Effacer la sélection','annot.select':'Sélectionnez un passage…','annot.saved':'Annotation enregistrée','annot.saveErr':'Impossible d’enregistrer l’annotation','annot.deleted':'Annotation supprimée','annot.list':'Annotations','annot.empty':'Aucune annotation pour l’instant.','annot.page':'Page','annot.noOcr':'Pas encore d’OCR pour cette copie.','annot.ocr':'🔍 Lancer l’OCR','annot.ocrErr':'L’OCR a échoué','annot.ocrRunning':'OCR en cours — la transcription apparaîtra ici automatiquement','rep.copyText':'📝 Transcription de la copie','rep.copyTextPasted':'texte collé','rep.copyTextOcr':'OCR des photos','rep.copyTextRunning':'OCR en cours — il apparaîtra ici automatiquement (quelques minutes)','rep.copyTextBtn':'🔍 Lancer l’OCR maintenant','annot.noPhotos':'Aucune photo attachée à cette copie','annot.noAudio':'Aucun audio attaché à cette production','annot.noSub':'Aucune analyse sélectionnée','annot.loadErr':'Impossible de charger la copie','annot.kindWritten':'Copie écrite','annot.kindOral':'Production orale','annot.editTitle':'Modifier l’annotation','annot.delete':'🗑 Supprimer','annot.link':'Lier au critère','annot.unlink':'Dissocier','annot.linkedPassages':'Passages liés','annot.editTranscript':'✏️ Corriger le transcript','annot.saveTranscript':'💾 Enregistrer les corrections','annot.discardTranscript':'Abandonner les corrections','annot.transOrig':'Original (ASR)','annot.transCorr':'Corrigé','annot.editTranscriptHint':'Cliquez sur une ligne pour la modifier, puis « Enregistrer les corrections ».','annot.transSaved':'Correction du transcript enregistrée','annot.transDiscarded':'Correction abandonnée','annot.phNote':'ex. Très belle maîtrise de l’argumentation ici','ph.accom':'ex. L’élève est dyslexique — ne pas compter les fautes d’orthographe aussi lourdement.','ph.written':'Collez ici la production écrite de l’élève. Si la copie est manuscrite, vous pouvez à la place joindre les photos des pages ci-contre — le modèle les lit directement.','ph.evalNotes':'ex. L’élève a dû comprendre le ton ironique du texte. La conclusion doit être polie.','ph.histClass':'ex. 26/27-LMY','ph.asgnInstr':'ex. Écrire une critique de 250 mots du documentaire ’The Last Horizon’.','ph.asgnDoc':'Collez le document / les questions… (ou joignez un fichier ci-dessous)','ph.asgnEval':'Ce qu’il faut vérifier dans ce travail…','ph.purge':'ex. 25/26 — supprime tout élève dont le code commence par ceci','ph.fullName':'Nom complet','st.noPhoto':'Aucune photo jointe (texte seul)','st.photosN':'photo(s), dans l’ordre de lecture','st.noLabelPhotos':'Aucune photo de {label} (utilisez le texte / PDF ci-dessus à la place)','st.removePhoto':'Retirer la photo','st.removePage':'Retirer la page','st.noDocAudio':'Aucun audio du document (utilisez la boîte de texte ci-dessus à la place)','st.noDocPdf':'Aucun PDF du document source joint','st.photosImages':'Les photos doivent être des images (png/jpg/webp/heic)','st.filesN':'fichier(s)','st.noInstrPdf':'Aucun PDF de consigne joint','st.noEvalPdf':'Aucun PDF de consignes d’évaluation joint','st.removePdf':'Retirer le PDF ({label})','st.removeBtn':'Retirer','st.noAudio':'Aucun audio (collez le texte ci-dessus à la place)','st.removeDocAudio':'Retirer l’audio','st.audioPriority':'l’audio a priorité sur ce PDF','an.chooseRubric':'Choisissez d’abord une grille','lang.en':'Anglais','lang.fr':'Français','lang.es':'Espagnol','lang.de':'Allemand','lang.label':'Langue','a11y.close':'Fermer','a11y.zoomIn':'Zoomer','a11y.zoomOut':'Réduire','a11y.removePhoto':'Retirer la photo','a11y.clearSel':'Effacer la sélection',
  'nav.jobs':'Tâches','jobs.title':'File de traitement','jobs.help':'Les traitements longs (transcription Whisper, extraction de documents, analyse IA) s’exécutent en arrière-plan comme des tâches. Cliquez sur une tâche en cours ou en attente pour suivre sa progression en direct.','jobs.workers':'Tâches simultanées','jobs.queued':'En attente','jobs.running':'En cours','jobs.all':'Toutes','jobs.refresh':'Actualiser','jobs.type':'Type','jobs.status':'Statut','jobs.phase':'Phase','jobs.submission':'Production','jobs.queuedAt':'Mise en file','jobs.duration':'Durée','jobs.error':'Erreur','jobs.follow':'Tâche en direct','jobs.keepWorking':'La tâche continue en arrière-plan — vous pouvez naviguer.','jobs.empty':'Aucune tâche pour ce filtre.','jobs.cancel':'Annuler','jobs.open':'▶ Suivre','jobs.close':'✕ Fermer','jobs.phase.preparing':'Préparation','jobs.phase.transcribing':'Transcription audio (Whisper)','jobs.phase.analyzing':'Analyse IA','jobs.phase.persisting':'Enregistrement des résultats','jobs.k.analyze':'Analyse IA','jobs.k.evaluate':'Évaluer d’abord','jobs.k.run_ai':'Relance IA','jobs.k.reanalyze':'Re-notation','jobs.k.stats_ai':'Avis IA (stats)','jobs.st.queued':'⏳ En attente','jobs.st.running':'▶ En cours','jobs.st.done':'✓ Terminé','jobs.st.error':'✕ Erreur','jobs.st.cancelled':'◌ Annulé','jobs.cancelledToast':'Tâche annulée','jobs.result':'Résultat','jobs.qpos':'En file n°{n}',
'jobs.started':'Démarrée à','jobs.finished':'Terminée à','jobs.elapsed':'durée','jobs.metaAnalysis':'analyse','jobs.jsonBtn':'Résultat (JSON)','jobs.jsonEmpty':'Pas encore de résultat — la tâche est en cours.','nav.docs':'Docs','nav.menu':'Menu',
  'auth.sub':'Évaluation multi-utilisateurs · Proof Matrix CEFR','auth.username':'Nom d’utilisateur','auth.password':'Mot de passe','auth.login':'Se connecter','auth.register':'Créer un compte','auth.logout':'Se déconnecter','auth.hint':'Enseignants uniquement : vos étudiants, sujets et évaluations restent privés.','auth.setupNote':'Premier compte de ce serveur — le nom d’utilisateur devient l’identité de l’opérateur.',
  'roster.title':'Importer une classe depuis des photos','roster.help':'Photo(s) de la liste des élèves de l’établissement — nom de la classe, école et noms des élèves sont lus automatiquement, puis relus avant toute création.','roster.dropTitle':'Déposez la liste des élèves (photos)','roster.dropSub':'png / jpg / webp / heic · 10 photos max · ou cliquez pour parcourir','roster.classCode':'Code de classe (optionnel)','roster.extract':'Lire la liste','roster.running':'Lecture de la liste…','roster.reviewTitle':'Vérifiez la liste extraite','roster.reviewNote':'Modifiez les noms, décochez une ligne pour l’ignorer. Les élèves déjà connus (même nom + code de classe) sont mis à jour, pas dupliqués.','roster.firstName':'Prénom','roster.lastName':'Nom','roster.school':'École / établissement','roster.commit':'Créer {n} élèves','roster.done':'{created} créés, {updated} mis à jour{skipped}. La classe est prête.','roster.doneSkipped':' et {n} ignorés','roster.error':'Échec de l’extraction — réessayez, ou utilisez l’import CSV.','roster.cancelled':'Import annulé','roster.noPhotos':'Aucune photo sélectionnée pour l’instant','roster.tooMany':'10 photos maximum — retirez-en quelques-unes','st.importPhotos':'Importer classe','st.importPhotosTtl':'Importer une classe depuis les photos de la liste des élèves — l’IA lit la liste, vous vérifiez, puis les élèves sont créés',
 },
 es:{
  'nav.history':'Evaluaciones','nav.assignments':'Tareas','nav.rubrics':'Rúbricas','nav.students':'Estudiantes','nav.data':'Datos','nav.dataTip':'Datos: exportar / importar estudiantes (CSV), restablecer la base de datos',
  'home.title':'¿Qué te gustaría hacer?','home.prepare':'Preparar','home.evaluate':'Evaluar','home.analyze':'Analizar','home.advanced':'Modo avanzado ▸','home.closeMenu':'Cerrar el menú','home.reopen':'Abrir el menú','home.homeAria':'Inicio — volver a la pantalla de inicio (menú radial)','home.advBackTip':'Volver a la pantalla de inicio (modo simplificado con el menú radial)','home.prepClass':'Clase / estudiantes','home.prepSubject':'Tarea','home.anStudent':'Progreso de un estudiante','home.anAssignment':'Resultados de una tarea','home.anHistory':'Historial','home.evOnSubject':'Sobre una tarea','home.evDirect':'Nueva tarea','home.prepImportClass':'Importar clase (fotos)',
  'menu.export':'Exportar estudiantes (CSV)','menu.import':'Importar estudiantes (CSV)','menu.purge':'Purgar por prefijo de aula','menu.reset':'Reiniciar la base de datos','menu.wipe':'Reiniciar + borrar archivos','menu.confirmWipe':'¿REINICIAR la base de datos Y borrar todos los archivos guardados (fotos, audio, PDFs) en data/uploads/?\n\nSe borrarán todos los estudiantes, producciones y análisis. No se puede deshacer.','menu.confirmReset':'¿REINICIAR la base de datos?\n\nSe borrarán todos los estudiantes, producciones y análisis (los archivos guardados se conservan en disco). No se puede deshacer.',
  'an.1':'¿Qué estamos evaluando?','an.2':'Estudiante y nivel objetivo','an.3':'El trabajo del estudiante','an.4':'Ajustes de evaluación','an.rubricNote':'La rúbrica define los criterios que la IA puntuará (y el informe que revisarás).',
  'an.assignment':'Tarea (consigna + documento fuente)','an.newSubject':'Nueva tarea','an.pickSubject':'Elige una tarea — selecciónala en la lista de arriba (o el botón ＋ abre el formulario de nueva tarea).',
  'an.transcribed':'transcrito localmente antes del análisis',
  'an.readDirect':'el modelo las lee directamente','an.orBrowse':'o haz clic para explorar',
  'an.student':'Estudiante','an.none':'— ninguno —','an.accommodations':'Adaptaciones para este estudiante',
  'an.targetLevel':'Nivel objetivo','an.lvlInheritedTail':'(heredado de la tarea)','an.specificTargetLevel':'Nivel objetivo específico','an.lvlSpecificTail':'(específico)','an.lvlOverrideTail':'(para este estudiante)',
  'an.noTarget':'Sin nivel','an.noTargetPlain':'Sin nivel (solo evaluar)',
  'an.mode':'Modo',
  'an.copyWork':'La copia del estudiante','an.copyPhotos':'Fotos de la copia (el modelo hace la OCR directamente)','an.copyPdf':'Copia en PDF (el modelo lee la capa de texto, o digitaliza las páginas)','an.lbPrev':'Foto anterior','an.lbNext':'Foto siguiente','an.lbRot90':'Girar 90°','an.lbCrop':'Recortar alrededor del texto','an.lbCropAuto':'Detección automática del texto','an.lbCropApply':'Aplicar el recorte','an.lbCropCancel':'Cancelar el recorte','an.lbCropHint':'Arrastra el recuadro para moverlo, arrastra un asa para redimensionarlo — o toca Auto para encajar el texto y luego aplica.','an.phPrev':'Mover la foto antes','an.phNext':'Mover la foto después',
  'an.audio':'Grabación de audio','an.dropAudio':'Suelta la grabación del estudiante',
  'an.audioFormats':'wav / mp3 / m4a / ogg / opus / flac · máx. 100 MB · o haz clic para explorar',
  'an.studentLanguage':'Idioma del estudiante','an.audioNote':'El audio se transcribe localmente (Whisper offline) con marcas de tiempo antes del análisis.',
  'an.rubric':'Rúbrica','an.evalNotes':'Consignas de evaluación',
  'an.evalPdf':'…o sube las consignas de evaluación en PDF','an.evalNotesHelp':'Indica al modelo qué comprobar en este trabajo concreto — cada punto se verifica uno a uno con evidencia citada.',
  'an.run':'Analizar con la IA','an.runEval':'Evaluar primero','an.runTip':'Análisis IA de esta producción (nivel por criterio + certificación + borrador de feedback).','an.runEvalTip':'Evaluas primero tú: la IA pre-rellena un nivel por criterio a partir de la evidencia — cada nivel lo decides tú.','an.working':'Trabajando…','an.keepWorking':'Siga trabajando — el análisis continúa en segundo plano.','an.runChip':'Análisis IA en curso','an.runChipDone':'Análisis IA completado en {n} s','an.runChipErr':'Fallo del análisis IA','an.runChipTitle':'Volver al análisis','an.missingWorkWritten':'Añade el trabajo escrito: pega el texto o adjunta las fotos de las páginas.','an.missingAudio':'Adjunta la grabación de audio del estudiante.',
  'ai.col':'IA','ai.banner':'Análisis IA (opcional)','ai.bannerAfter':'Has evaluado primero. Ejecuta ahora la IA: confirmará tus niveles o propondrá los suyos, y añadirá su comentario.','ai.bannerAiFirst':'La IA ya se ejecutó. Puedes relanzarla en cualquier momento — la nueva opinión reemplaza a la anterior.',
  'lvl.clear':'Borrar',
  'ai.blind':'IA a ciegas','ai.aware':'IA con tus niveles','ai.blindHint':'La IA evalúa de forma independiente, sin ver tus niveles.','ai.awareHint':'La IA ve tus niveles y debe confirmarlos o refutarlos, criterio a criterio, con evidencia.',
  'ai.run':'Ejecutar análisis IA','ai.rerun':'↻ Relanzar IA (reemplaza esta opinión)','ai.rerunHint':'Nuevo análisis: la opinión de abajo será reemplazada por la siguiente (solo se conserva la última).',
  'ai.received':'Opinión IA','ai.last':'última opinión','ai.vsLevels':'Opinión IA frente a tus niveles:','ai.confirm':'confirmados','ai.diff':'diferencia','ai.runFailed':'Fallo en el análisis IA','ai.running':'Análisis IA en curso…','ai.evalReady':'Evaluación lista: corrígela criterio a criterio y ejecuta la IA si quieres.',
  'hist.ai':'IA ejecutada','hist.noAi':'Evaluado primero por el docente, sin opinión IA todavía','ai.unfilled':'sin rellenar','rep.levelLbl':'Resultado','wiz.s1':'Tarea','wz.next':'Paso siguiente','wz.prev':'Paso anterior','wz.of':'Paso {a} de {b}','wiz.s2':'Estudiante y nivel','wiz.s3':'Trabajo del estudiante','wiz.s4':'Rejilla','wiz.specificOpts':'Nivel específico y adaptaciones','wiz.evalNotes':'Instrucciones de evaluación (opcional)',
'tip.att':'Certifica un nivel MCER (A1–C2) a partir de la cuadrícula oficial /120 (B.O. LVA/LVB). Es una recomendación: el docente toma la decisión final.','tip.modalite':'Modalidad = si la evaluación cubre comprensión o expresión. Los umbrales de puntos oficiales difieren entre ambas.','tip.note20':'Nota /20 introducida a mano. Solo como referencia: el nivel certificado nunca se calcula a partir del /20.','tip.vsTarget':'Compara el nivel certificado con el nivel objetivo de la tarea.','tip.aiCol':'Opinión IA por criterio: ✓ si coincide con su nivel, ≠ si difiere.','tip.just':'Justificación de la IA + citas literales de la producción (pruebas).','tip.points':'Puntos sobre 120: A1=1, A2=3, B1=5, B2=10, C1=20, C2=30.','tip.result':'Nivel global calculado sobre la cuadrícula /120 (umbrales oficiales).','tip.critGrid':'Los seis subcriterios oficiales (comprensión o expresión) componen el /120; el nivel se lee en la rejilla oficial B.O.',
  'an.assignmentTarget':'Nivel de la tarea','an.overrideDiff':'difiere de la tarea',
  'an.savedMedia':'los materiales guardados de la tarea se enviaron al modelo',
  'mode.written':'Escrito','mode.oral':'Oral','mode.photo':'Foto','mode.pdf':'PDF','mode.text':'Texto','mode.audio':'Audio',
  'skill.comprehension':'Comprensión','skill.expression':'Expresión','assignments.skill':'Tipo de ejercicio','assignments.channel':'Canal','assignments.skillNote':'El tipo determina la rúbrica de evaluación sugerida en los ajustes de evaluación.','an.rubricSuggest':'rúbrica sugerida',
  'hist.title':'Evaluaciones','hist.classroom':'Aula (prefijo)','hist.student':'Estudiante','hist.assignment':'Tarea','hist.all':'— todos los estudiantes —','hist.reset':'Reiniciar','f.filters':'Filtros','fchip.clear':'Quitar el filtro {k}',
  'hist.hint':'Haz clic en una fila o tarjeta para abrir su detalle abajo.','hist.swipe':'← → desliza la tabla para más columnas','hist.valid':'validado',
  'h.when':'Cuándo','h.student':'Estudiante','h.classroom':'Aula','h.assignment':'Tarea','h.kind':'Tipo','h.title':'Título','h.rubric':'Rúbrica','h.level':'Nivel',
  'hist.adhoc':'ad hoc','hist.close':'✕ Cerrar','hist.back':'← Volver a la lista','hist.countUnit':'producciones','hist.assignmentPill':'Tarea','hist.rubricPill':'Rúbrica','hist.target':'Objetivo','hist.noAnalysis':'Aún no hay análisis — lánzalo desde la pestaña Analizar.','hist.loadFail':'fallo al cargar el análisis',
  'hist.loading':'Cargando…','hist.studentText':'Texto del estudiante','hist.transcript':'Transcripción','hist.assignmentCtx':'Contexto de la tarea',
  'hist.instruction':'Consigna','hist.doc':'Documento fuente','hist.instrPhotos':'Foto(s) de la consigna','hist.docPhotos':'Foto(s) del documento fuente',
  'hist.evalInstr':'Consignas de evaluación','hist.copyPhotos':'Fotos de la copia','hist.showDoc':'Mostrar el documento completo',
  'hist.from':'de','hist.scanned':'PDF escaneado — sin capa de texto, leído por visión','hist.listen':'escuchar el audio fuente','hist.downloadPdf':'descargar el PDF fuente','hist.download':'descargar','hist.page':'Página','hist.readBy':'leído por el modelo',
  'assignments.title':'Tareas','assignments.sub':'el trabajo a evaluar',

  'assignments.add':'Nueva tarea','assignments.new':'Nueva tarea','assignments.editTitle':'Editar tarea','assignments.name':'Nombre','assignments.level':'Nivel objetivo','assignments.instruction':'Consigna (dada a los estudiantes)',
  'assignments.doc':'Documento fuente (el trabajo se basa en él)','assignments.eval':'Consignas de evaluación (opcional)','assignments.addBtn':'Guardar tarea','assignments.delConfirm':'¿Borrar la tarea «{name}» ?','assignments.delConfirmLinked':'¿Borrar la tarea «{name}»? {n} evaluación(es) están vinculadas — conservan su instantánea de contexto y sus análisis, pero pierden el enlace a la tarea.',
  'assignments.editNote':'Edición: el nombre, el nivel y los campos de texto se actualizan. Para los archivos — deja un recuadro vacío para conservar el archivo actual, suelta un archivo nuevo para reemplazarlo, o pulsa × para quitarlo.',
  'assignments.instrPdf':'📄 PDF de la consigna','assignments.instrPhotos':'📷 Fotos de la consigna','assignments.docPdf':'📄 PDF','assignments.docAudio':'🎧 Audio','assignments.docPhotos':'📷 Fotos','assignments.docMutex':'Documento fuente: texto pegado, PDF, audio o fotos — solo se usa una fuente (prioridad: texto > audio > PDF > fotos).',
  'assignments.evalPdf':'📄 PDF de las consignas de evaluación','assignments.editBtn':'Guardar cambios','assignments.empty':'Sin tareas — usa «Nueva tarea» o «Guardar como tarea» en el evaluador.',
  'asgn.name':'Nombre','asgn.level':'Nivel','asgn.resources':'Recursos','asgn.subs':'Producciones','asgn.since':'Desde','asgn.subsTitle':'Ver las producciones de esta tarea en Evaluaciones','asgn.details':'👁 Detalles','asgn.use':'▶ Usar','asgn.edit':'✎','asgn.del':'✕','asgn.type':'Tipo','asgn.all':'— todos —','asgn.emptyFiltered':'No hay tareas que coincidan con el filtro.','asgn.stats':'📊 Estadísticas — análisis de los resultados de esta tarea','rub.emptyFiltered':'No hay rúbricas que coincidan con el filtro.','st.emptyFiltered':'No hay estudiantes que coincidan con el filtro.','ph.filterName':'Filtrar por nombre…','ph.filterClass':'Filtrar por aula…','ph.filterTitle':'Filtrar por título…','td.stats':'📊 Estadísticas','stat.pill':'{n} evaluación(es)','stat.rubrics':'Rúbrica','stat.mixedRubrics':'Se usaron varias rúbricas en esta tarea — las filas de criterio mezclan los criterios de cada rúbrica. Las estadísticas siguen por clase.','stat.noData':'Todavía no hay ninguna evaluación con un nivel cumplido en esta tarea ({n} solicitada(s)).','stat.loading':'Cargando estadísticas','stat.noLevels':'Aún no hay ningún nivel cumplido en esta fila','stat.unlevelled':'sin nivel','stat.global':'Global (nivel general)','stat.students':'{n} estudiante(s)','stat.criterion':'Criterio','stat.distribution':'Distribución','stat.moments':'Momentos (escala 0–30 pts)','stat.momTip':'μ = media, M = mediana, σ = desviación estándar — en la escala 0–30 puntos (A1=1, A2=3, B1=5, B2=10, C1=20, C2=30). Filas de criterio: los puntos del criterio de cada evaluación. Fila global: los puntos del nivel global (acreditado) de cada evaluación.','stat.noData2':'Todavía no hay ninguna evaluación con nivel — los puntos aparecerán aquí a medida que se evalúe al estudiante.','stat.ai.title':'Aviso de la IA','stat.ai.hint':'La IA lee la tarea, cada resumen de evaluación y los puntos de referencia y analiza la clase: nivel, heterogeneidad, qué ha funcionado bien y qué ha causado problemas.','stat.ai.run':'✨ Analizar con la IA','stat.ai.none':'Aún no hay ninguna evaluación con nivel','stat.ai.running':'Analizando…','stat.ai.cancel':'Cancelar','stat.ai.at':'Generado el','stat.ai.classLevel':'Nivel de la clase','stat.ai.heterogeneity':'Heterogeneidad','stat.ai.worked':'Lo que ha funcionado bien','stat.ai.problems':'Lo que ha causado problemas','stat.ai.recommendations':'Recomendaciones','stat.ai.notes':'Observaciones','stat.ai.rerun':'Relanzar','stat.ai.rerunHint':'Relanza el análisis sobre las evaluaciones actuales (sustituye este aviso)','stat.ai.del':'Olvidar este aviso','stat.ai.delConfirm':'¿Olvidar el aviso de la IA guardado para esta tarea?','stat.ai.runFailed':'Fallo del aviso de la IA','stat.ai.cancelled':'Aviso de la IA cancelado',
  'td.use':'▶ Usar en el evaluador','td.edit':'Editar','td.instr':'Consigna','td.doc':'Documento fuente','td.eval':'Consignas de evaluación','td.noMedia':'solo texto / nada','td.pdf':'PDF','td.ph':'fotografía(s)','td.pages':'páginas','td.audio':'audio',
  'rub.title':'Rúbricas de evaluación','rub.editCreate':'Editar / crear','rub.cancel':'Cancelar','rub.new':'+ Nueva rúbrica','rub.detail':'Detalle','rub.points':'Puntos','rub.scale':'Escala de puntos por criterio:','rub.noLevels':'No hay descriptores de nivel para esta rúbrica.','rub.conv':'Conversión oficial — nota /20 → certificado','rub.convClass':'Curso','rub.convTrack':'LVA / LVB','rub.convVise':'Nivel objetivo','rub.convThr':'Umbrales oficiales (puntos de score)','rub.convPts':'puntos de score','rub.convNote20':'nota /20 (ref.)','rub.convNote20Body':'escala « Note sur 20 » impresa en el documento oficial','rub.convAst':'* = nivel deducido de los umbrales oficiales (no impreso) — compruébelo con el documento.','rub.convRef':'Referencia de las tablas oficiales LVA/LVB — compruébela con el documento. La app calcula el certificado sobre el score /120, no sobre estas bandas.','rub.id':'ID de la rúbrica','rub.name':'Nombre','rub.mode':'Modo','rub.criteria':'Criterios','rub.add':'+ Añadir criterio','rub.save':'Guardar rúbrica','rub.delete':'Borrar','rub.preset':'predefinida','rub.custom':'personalizada','rub.edit':'Editar','rub.noneMode':'Sin rúbrica para este modo — crea una en la pestaña Rúbricas',
  'st.title':'Estudiantes','st.name':'Nombre','st.classroom':'Aula','st.add':'Añadir','st.addTgl':'Añadir un estudiante','st.enrolled':'Matriculados','st.subs':'Producciones','st.since':'Desde','st.statsTitle':'📈 Estadísticas — evolución de los niveles en el tiempo','st.back':'← Volver','st.chartGlobal':'Evolución global (todas las evaluaciones)','st.chartTypes':'Por tipo de evaluación (comprensión / expresión × escrito / oral)','st.chartTypesEmpty':'Todavía no hay evaluaciones tipificadas para este estudiante.','st.kindUnknown':'Sin tipo','st.chartPts':'evaluación(es)','st.chartPtsTip':'μ = media, med = mediana — en la escala 0–30 puntos','st.pillEval':'evaluaciones con nivel / producciones en total','st.codeL':'Comprensión oral','st.codeR':'Comprensión escrita','st.codeS':'Expresión oral','st.codeW':'Expresión escrita',
  'st.codeHelp':'Código de aula sugerido: AAAA/AA-ESCUELA-CLASE — p. ej. 26/27-LMY-2G1 (año escolar, código de escuela, clase). El código gobierna la purga por prefijo en el menú de Datos.',
  'st.purge':'Purgar por prefijo de aula','st.preview':'Vista previa','st.purgeBtn':'Purgar','st.export':'Exportar CSV','st.import':'Importar CSV','st.history':'📋 Historial',
  'conf.cancel':'Cancelar','conf.delete':'Borrar','conf.deleteAlso':'Borrar también sus producciones y análisis','conf.deleteAlsoNote':'— esto borra también los archivos guardados (fotos, audio, PDFs) que son solo suyos. Desmarca para conservar el trabajo en el historial sin el nombre del estudiante.',
  'rep.exec':'Resumen ejecutivo','rep.attTitle':'Certificación LVA/LVB — síntesis sobre la rejilla oficial','rep.rec':'(recomendación de IA — editable abajo)','rep.strong':'Puntos fuertes (verificados)','rep.areas':'Áreas de mejora (recurrentes)',
  'rep.matrix':'Mapeo CEFR — Proof Matrix','rep.criterion':'Criterio','rep.suggested':'Sugerido','rep.just':'Justificación y evidencias',
  'rep.recNote':'Todos los niveles son recomendaciones para que el profesor las valide o modifique — la app no asigna ninguna nota.',
  'rep.feedback':'Borrador de feedback para el estudiante','rep.keySuccess':'★ Éxito clave:','rep.targetArea':'◎ Área a trabajar:','rep.comment':'Comentario:','rep.copy':'Copiar comentario','rep.print':'Imprimir / PDF','rep.download':'Descargar JSON','rep.sheetTitle':'Certificación — LVA/LVB','rep.sheetStudent':'Estudiante','rep.sheetClass':'Clase','rep.sheetAssignment':'Tarea','rep.sheetDate':'Fecha','rep.sheetTarget':'Nivel objetivo','rep.sheetSig':'Firma del docente','rep.sheetNote20':'Nota /20','rep.sheetNone':'—',
  'rep.unstructured':'Resultado del análisis (no estructurado)','rep.newAnalysis':'Nuevo análisis','rep.newAnalysisHint':'Volver a ejecutar la IA de evaluación sobre esta producción y sustituir su resultado','rep.fluency':'Métricas de fluidez','rep.fluencyPill':'calculadas por ASR local','rep.wpm':'palabras / minuto','rep.words':'palabras','rep.pauses':'pausas ≥1,2s / ≥0,6s','rep.longest':'pausa más larga','rep.hesit':'tokens de vacilación','rep.examples':'Ejemplos:','rep.transcript':'Transcripción','rep.thresholds':'Umbrales oficiales (modalidad','rep.note20':'Nota sobre 20 (entrada del docente)','rep.note20Mini':'Nota /20:','rep.note20Title':'Nota sobre 20 — introduzca su nota y compruébela contra la tabla oficial de abajo','rep.noteLevel':'nivel de la tabla oficial','rep.vsNote':'vs nivel de la app','rep.match':'coherente','rep.mismatch':'atención: divergencia','rep.noteHint':'Compare la nota /20 manual con el nivel derivado de la cuadrícula /120 — las bandas oficiales no puntúan automáticamente.','rep.saveAtt':'💾 Guardar mi contrapropuesta','rep.validated':'Evaluación validada por el docente','rep.saveToast':'Contrapropuesta guardada','rep.saveErr':'Error al guardar','rep.savedNote':'/20 guardado:',
  'rep.unmapped':'Criterios a valorar en la escala A1–C2 para fijar la puntuación:','rep.recalc':'Cambia los niveles: la puntuación /',
  'db.reset':'Base de datos reiniciada','db.reseeded':'rúbrica(s) re-sembrada(s)','db.files':'archivo(s)','hist.empty':'Sin producciones para este filtro.','conf.delSub':'¿Borrar esta producción y sus análisis?','hist.delBtn':'Eliminar',
  'purge.none':'Ningún estudiante coincide con este prefijo.','purge.students':'estudiante(s)','purge.conj':' y ','purge.sums':'producción(es) vinculada(s) serían purgadas','purge.fate':'(el destino de las producciones se elige en el diálogo de confirmación).','purge.show':'Mostrar coincidencias','purge.subs':'producción(es)',
  'rep.evalUsedFor':'Consignas de evaluación utilizadas en este análisis','rep.evalPdf':'Consignas de evaluación PDF','rep.ctxUsed':'Contexto de la tarea usado en esta evaluación','rep.accom':'Adaptaciones del estudiante para este análisis','rep.vsTarget':'vs objetivo','rep.conf':'confianza','rep.modelTime':'tiempo del modelo','rep.critGrid':'Criterio (rejilla oficial)','rep.levelEdit':'Nivel (editable)','rep.points':'Puntos','rep.recalcTail':'y el nivel certificado se recalculan al instante (determinista, umbrales oficiales). La certificación sigue siendo una recomendación — el profesor decide.','rep.pages':' páginas','rep.order':'orden de lectura','hist.assessedAssignment':'Evaluada respecto a esta tarea','hist.accomTip':'Adaptaciones de evaluación para este estudiante','rub.delCustom':'¿Borrar esta rúbrica personalizada?','rub.critName':'Nombre del criterio','rub.critDesc':'Texto descriptivo contra el cual el modelo debe evaluar','rub.delConfirm':'¿Borrar esta rúbrica?','eval.btn':'📋 Evaluar criterio a criterio','eval.btnAgain':'📋 Revisar criterio a criterio','eval.set':'NIVEL INTRODUCIDO','eval.dsFull':'Descriptor completo','eval.vs':'vs {lv}','eval.ai':'IA','eval.aiPanel':'📎 Informe IA','eval.evidence':'Evidencias retenidas','eval.fin':'— fin de la escala —','eval.save':'💾 Guardar','eval.picked':'Nivel introducido: {lv} · {diff} pts → total {total}/120','eval.saved':'Contrapropuesta guardada','eval.pdEmpty':'Elige un nivel en la rejilla de arriba','eval.swipe':'← deslice para elegir el nivel de la izquierda o de la derecha →','eval.kbd':'← / →: elegir un nivel vecino · 1-4: cambiar de criterio · Esc: cerrar','eval.rotate':'Gire su teléfono','eval.rotateSub':'El modo de evaluación usa el modo horizontal para comparar niveles lado a lado.','eval.total':'Total','eval.pts':'pts','eval.gainUp':'Para alcanzar','eval.settleFor':'En {lv} te conformas a','eval.aiNone':'Aún sin análisis de IA','eval.exitMsg':'Tiene cambios sin guardar en esta sesión. ¿Qué desea hacer?','eval.exitSave':'💾 Guardar','eval.exitDiscard':'Salir sin guardar','eval.exitKeep':'Seguir editando','annot.btn':'Anotar la copia','annot.panelTitle':'Añadir un marcador','annot.hintWritten':'Haz clic en una primera palabra y luego en la última para seleccionar un pasaje — la foto se recorta a él','annot.cropSel':'zoom en la selección','annot.level':'Niv. est.','annot.note':'Nota','annot.save':'💾 Guardar anotación','annot.clearSel':'Limpiar selección','annot.select':'Selecciona un pasaje…','annot.saved':'Anotación guardada','annot.saveErr':'No se pudo guardar la anotación','annot.deleted':'Anotación eliminada','annot.list':'Anotaciones','annot.empty':'Aún no hay anotaciones.','annot.page':'Página','annot.noOcr':'Todavía no hay OCR de esta copia.','annot.ocr':'🔍 Ejecutar OCR','annot.ocrErr':'El OCR falló','annot.ocrRunning':'OCR en curso: la transcripción aparecerá aquí automáticamente','rep.copyText':'📝 Transcripción de la copia','rep.copyTextPasted':'texto pegado','rep.copyTextOcr':'OCR de las fotos','rep.copyTextRunning':'OCR en curso: aparecerá aquí automáticamente (unos minutos)','rep.copyTextBtn':'🔍 Ejecutar OCR ahora','annot.noPhotos':'No hay fotos adjuntas a esta copia','annot.noAudio':'No hay audio adjunto a esta producción','annot.noSub':'No se seleccionó ningún análisis','annot.loadErr':'No se pudo cargar la copia','annot.kindWritten':'Copia escrita','annot.kindOral':'Producción oral','annot.editTitle':'Editar anotación','annot.delete':'🗑 Eliminar','annot.link':'Vincular al criterio','annot.unlink':'Desvincular','annot.linkedPassages':'Pasajes vinculados','annot.editTranscript':'✏️ Corregir la transcripción','annot.saveTranscript':'💾 Guardar correcciones','annot.discardTranscript':'Descartar correcciones','annot.transOrig':'Original (ASR)','annot.transCorr':'Corregido','annot.editTranscriptHint':'Haz clic en una línea para editarla y luego « Guardar correcciones ».','annot.transSaved':'Corrección de la transcripción guardada','annot.transDiscarded':'Corrección descartada','annot.phNote':'p. ej. Muy buen dominio del argumento aquí','ph.accom':'p. ej. El estudiante es disléxico: no castigues demasiado las erratas.','ph.written':'Pega aquí el trabajo escrito del estudiante. Si la copia es manuscrita, puedes adjuntar las fotos de las páginas abajo — el modelo las lee directamente.','ph.evalNotes':'p. ej. El estudiante debe haber captado el tono irónico del texto. El cierre debe ser cortés.','ph.histClass':'p. ej. 26/27-LMY','ph.asgnInstr':'p. ej. Escribe una reseña de 250 palabras del documental ’The Last Horizon’.','ph.asgnDoc':'Pega el documento / las preguntas… (o adjunta un archivo abajo)','ph.asgnEval':'Qué comprobar en este trabajo…','ph.purge':'p. ej. 25/26 — borra todo estudiante cuyo código empiece por esto','ph.fullName':'Nombre completo','st.noPhoto':'Sin foto adjunta (solo texto)','st.photosN':'foto(s), en orden de lectura','st.noLabelPhotos':'Sin foto(s) de {label} (usa el texto / PDF de arriba en su lugar)','st.removePhoto':'Retirar la foto','st.removePage':'Retirar la página','st.noDocAudio':'Sin audio del documento (usa el cuadro de texto de arriba en su lugar)','st.noDocPdf':'Sin PDF del documento fuente adjunto','st.photosImages':'Las fotos deben ser imágenes (png/jpg/webp/heic)','st.filesN':'archivo(s)','st.noInstrPdf':'Sin PDF de la consigna adjunto','st.noEvalPdf':'Sin PDF de las consignas de evaluación adjunto','st.removePdf':'Quitar el PDF ({label})','st.removeBtn':'Quitar','st.noAudio':'Sin audio (pega el texto de arriba en su lugar)','st.removeDocAudio':'Quitar audio','st.audioPriority':'el audio tiene prioridad sobre este PDF','an.chooseRubric':'Elige primero una rúbrica','lang.en':'Inglés','lang.fr':'Francés','lang.es':'Español','lang.de':'Alemán','lang.label':'Idioma','a11y.close':'Cerrar','a11y.zoomIn':'Aumentar zoom','a11y.zoomOut':'Reducir zoom','a11y.removePhoto':'Quitar foto','a11y.clearSel':'Limpiar selección',
  'nav.jobs':'Tareas','jobs.title':'Cola de procesamiento','jobs.help':'Los procesos largos (transcripción Whisper, extracción de documentos, análisis IA) se ejecutan en segundo plano como tareas. Haz clic en una tarea en curso o en cola para seguir su progreso en directo.','jobs.workers':'Tareas simultáneas','jobs.queued':'En cola','jobs.running':'En curso','jobs.all':'Todas','jobs.refresh':'Actualizar','jobs.type':'Tipo','jobs.status':'Estado','jobs.phase':'Fase','jobs.submission':'Producción','jobs.queuedAt':'En cola desde','jobs.duration':'Duración','jobs.error':'Error','jobs.follow':'Tarea en directo','jobs.keepWorking':'La tarea continúa en segundo plano — puedes navegar.','jobs.empty':'No hay tareas para este filtro.','jobs.cancel':'Cancelar','jobs.open':'▶ Seguir','jobs.close':'✕ Cerrar','jobs.phase.preparing':'Preparando','jobs.phase.transcribing':'Transcribiendo audio (Whisper)','jobs.phase.analyzing':'Análisis IA','jobs.phase.persisting':'Guardando resultados','jobs.k.analyze':'Análisis IA','jobs.k.evaluate':'Evaluar antes','jobs.k.run_ai':'Repetir IA','jobs.k.reanalyze':'Re-evaluar','jobs.k.stats_ai':'Aviso IA (estadísticas)','jobs.st.queued':'⏳ En cola','jobs.st.running':'▶ En curso','jobs.st.done':'✓ Hecho','jobs.st.error':'✕ Error','jobs.st.cancelled':'◌ Cancelada','jobs.cancelledToast':'Tarea cancelada','jobs.result':'Resultado','jobs.qpos':'En cola n.º {n}',
'jobs.started':'Iniciada a las','jobs.finished':'Terminada a las','jobs.elapsed':'duración','jobs.metaAnalysis':'análisis','jobs.jsonBtn':'Resultado (JSON)','jobs.jsonEmpty':'Aún no hay resultado: la tarea sigue en curso.','nav.docs':'Docs','nav.menu':'Menú',
  'auth.sub':'Evaluación multiusuario · Proof Matrix CMC','auth.username':'Nombre de usuario','auth.password':'Contraseña','auth.login':'Iniciar sesión','auth.register':'Crear cuenta','auth.logout':'Cerrar sesión','auth.hint':'Solo docentes: tus estudiantes, tareas y evaluaciones siguen siendo privadas.','auth.setupNote':'Primera cuenta de este servidor — el nombre de usuario será la identidad del operador.',
  'roster.title':'Importa una clase desde fotos','roster.help':'Foto(s) de la lista de estudiantes — el nombre de la clase, el centro y los nombres se leen automáticamente y se comprueban antes de crear nada.','roster.dropTitle':'Suelta las fotos de la lista','roster.dropSub':'png / jpg / webp / heic · máx. 10 fotos · o haz clic para explorar','roster.classCode':'Código de clase (opcional)','roster.extract':'Leer la lista','roster.running':'Leyendo la lista…','roster.reviewTitle':'Comprueba la lista extraída','roster.reviewNote':'Edita cualquier nombre, desmarca una fila para saltarla. Los estudiantes existentes con el mismo nombre + código se actualizan, no se duplican.','roster.firstName':'Nombre','roster.lastName':'Apellidos','roster.school':'Centro','roster.commit':'Crear {n} estudiantes','roster.done':'{created} creados, {updated} actualizados{skipped}. La clase está lista.','roster.doneSkipped':' y {n} omitidos','roster.error':'Error al extraer — reintenta o usa la importación CSV.','roster.cancelled':'Importación cancelada','roster.noPhotos':'Aún no hay ninguna foto','roster.tooMany':'Máximo 10 fotos — elimina algunas','st.importPhotos':'Importar clase','st.importPhotosTtl':'Importa una clase desde las fotos de la lista de estudiantes — la IA lee la lista, tú compruebas y luego se crean los estudiantes',
 },
 de:{
  'nav.history':'Bewertungen','nav.assignments':'Aufgaben','nav.rubrics':'Rubriken','nav.students':'Schüler','nav.data':'Daten','nav.dataTip':'Daten: Schüler:innen exportieren / importieren (CSV), Datenbank zurücksetzen',
  'home.title':'Was möchtest du tun?','home.prepare':'Vorbereiten','home.evaluate':'Bewerten','home.analyze':'Analysieren','home.advanced':'Erweiterter Modus ▸','home.closeMenu':'Menü schließen','home.reopen':'Menü öffnen','home.homeAria':'Start — zurück zur Startansicht (Radialmenü)','home.advBackTip':'Zurück zur Startansicht (Vereinfachter Modus mit Radialmenü)','home.prepClass':'Klasse / Schüler','home.prepSubject':'Aufgabe','home.anStudent':'Lernfortschritt eines Schülers','home.anAssignment':'Ergebnisse einer Aufgabe','home.anHistory':'Verlauf','home.evOnSubject':'Zu einer Aufgabe','home.evDirect':'Neue Aufgabe','home.prepImportClass':'Klasse importieren (Fotos)',
  'menu.export':'Schüler:innen CSV exportieren','menu.import':'Schüler:innen CSV importieren','menu.purge':'Nach Klassen-Code-Präfix purgen','menu.reset':'Datenbank zurücksetzen','menu.wipe':'Zurücksetzen + Dateien löschen','menu.confirmWipe':'DATENBANK ZURÜCKSETZEN und alle gespeicherten Dateien (Fotos, Audio, PDFs) in data/uploads/ löschen?\n\nAlle Schüler:innen, Einreichungen und Analysen werden gelöscht. Das kann nicht rückgängig gemacht werden.','menu.confirmReset':'DATENBANK ZURÜCKSETZEN?\n\nAlle Schüler:innen, Einreichungen und Analysen werden gelöscht (gespeicherte Dateien bleiben auf der Platte). Das kann nicht rückgängig gemacht werden.',
  'an.1':'Was bewerten wir?','an.2':'Schüler:in & Zielstufe','an.3':'Die Arbeit der Schüler:in','an.4':'Bewertungseinstellungen','an.rubricNote':'Die Rubrik bestimmt die Kriterien, die die KI bewertet (und den Bericht, den Sie prüfen werden).',
  'an.assignment':'Aufgabe (Anleitung + Quelldokument)','an.newSubject':'Neue Aufgabe','an.pickSubject':'Wähle eine Aufgabe — wähle sie in der Liste oben (oder der ＋-Button öffnet das Formular für eine neue Aufgabe).',
  'an.transcribed':'lokal transkribiert vor der Analyse',
  'an.readDirect':'das Modell liest sie direkt','an.orBrowse':'oder klicken zum Durchsuchen',
  'an.student':'Schüler:in','an.none':'— keine:r —','an.accommodations':'Bewertungsanpassungen für diese:n Schüler:in',
  'an.targetLevel':'Zielstufe','an.lvlInheritedTail':'(übernommen von der Aufgabe)','an.specificTargetLevel':'Spezifische Zielstufe','an.lvlSpecificTail':'(spezifisch)','an.lvlOverrideTail':'(für diese:n Schüler:in)',
  'an.noTarget':'Ohne Ziel','an.noTargetPlain':'Ohne Ziel (nur bewerten)',
  'an.mode':'Modus',
  'an.copyWork':'Die Arbeit (Kopie)','an.copyPhotos':'Fotos des Blatts (das Modell macht das OCR direkt)','an.copyPdf':'Blatt als PDF (das Modell liest die Textschicht oder digitalisiert die Seiten)','an.lbPrev':'Vorheriges Foto','an.lbNext':'Nächstes Foto','an.lbRot90':'90° drehen','an.lbCrop':'Um den Text zuschneiden','an.lbCropAuto':'Text automatisch erkennen','an.lbCropApply':'Zuschnitt anwenden','an.lbCropCancel':'Zuschnitt abbrechen','an.lbCropHint':'Rahmen ziehen zum Verschieben, Griffe ziehen zum Skalieren — oder Auto antippen, damit er an den Text springt, dann anwenden.','an.phPrev':'Foto nach vorne verschieben','an.phNext':'Foto nach hinten verschieben',
  'an.audio':'Audioaufnahme','an.dropAudio':'Aufnahme der Schüler:in ablegen',
  'an.audioFormats':'wav / mp3 / m4a / ogg / opus / flac · max. 100 MB · oder klicken zum Durchsuchen',
  'an.studentLanguage':'Sprache der Schüler:in','an.audioNote':'Audio wird lokal transkribiert (Offline-Whisper) mit Zeitstempeln vor der Analyse.',
  'an.rubric':'Rubrik','an.evalNotes':'Bewertungsanweisungen',
  'an.evalPdf':'…oder Bewertungsanweisungen als PDF hochladen','an.evalNotesHelp':'Sag dem Modell, was in dieser konkreten Arbeit zu prüfen ist — jeder Punkt wird einzeln mit zitierter Evidenz geprüft.',
  'an.run':'Mit der KI analysieren','an.runEval':'Erst bewerten','an.runTip':'KI-Analyse dieser Einreichung (Niveau pro Kriterium + Attest + Feedback-Entwurf).','an.runEvalTip':'Erst selbst bewerten: die KI schlägt ein Niveau pro Kriterium auf Basis der Beweise vor — jedes Niveau entscheidest du.','an.working':'Arbeitet…','an.keepWorking':'Weiterarbeiten — die Analyse läuft im Hintergrund fort.','an.runChip':'KI-Analyse läuft','an.runChipDone':'KI-Analyse in {n} s beendet','an.runChipErr':'KI-Analyse fehlgeschlagen','an.runChipTitle':'Zur Analyse zurückkehren','an.missingWorkWritten':'Füge die schriftliche Arbeit hinzu: Text einfügen oder Seitenfotos anhängen.','an.missingAudio':'Hänge die Audio-Aufnahme der Schüler:in an.',
  'ai.col':'KI','ai.banner':'KI-Analyse (optional)','ai.bannerAfter':'Sie haben zuerst bewertet. Führen Sie jetzt die KI aus: Sie bestätigt Ihre Stufen oder schlägt eigene vor und ergänzt ihr Feedback.','ai.bannerAiFirst':'Die KI lief bereits. Sie können sie jederzeit erneut ausführen — die neue Meinung ersetzt die vorherige.',
  'lvl.clear':'Leeren',
  'ai.blind':'KI blind','ai.aware':'KI mit Ihren Stufen','ai.blindHint':'Die KI bewertet unabhängig, ohne Ihre Stufen zu sehen.','ai.awareHint':'Die KI sieht Ihre Stufen und muss jede bestätigen oder widerlegen, mit Belegen.',
  'ai.run':'KI-Analyse starten','ai.rerun':'↻ KI erneut ausführen (ersetzt diese Meinung)','ai.rerunHint':'Neue Analyse: die Meinung unten wird durch die nächste ersetzt (nur die letzte wird behalten).',
  'ai.received':'KI-Meinung','ai.last':'letzte Meinung','ai.vsLevels':'KI-Meinung im Vergleich zu Ihren Stufen:','ai.confirm':'bestätigt','ai.diff':'abweichend','ai.runFailed':'KI-Analyse fehlgeschlagen','ai.running':'KI-Analyse läuft…','ai.evalReady':'Bewertung bereit — korrigieren Sie sie Kriterium für Kriterium, dann die KI ausführen, wenn gewünscht.',
  'hist.ai':'KI ausgeführt','hist.noAi':'Erst vom Lehrer bewertet, noch keine KI-Meinung','ai.unfilled':'ungefüllt','rep.levelLbl':'Ergebnis','wiz.s1':'Aufgabe','wz.next':'Nächster Schritt','wz.prev':'Vorheriger Schritt','wz.of':'Schritt {a} von {b}','wiz.s2':'Schüler:in & Stufe','wiz.s3':'Leistung','wiz.s4':'Skala','wiz.specificOpts':'Spezifisches Niveau & Anpassungen','wiz.evalNotes':'Bewertungsanweisungen (optional)',
'tip.att':'Attestiert ein GER-Niveau (A1–C2) aus dem offiziellen /120-Raster (B.O. LVA/LVB). Es ist eine Empfehlung — die Lehrkraft entscheidet letztinstanzlich.','tip.modalite':'Modalität = ob die Bewertung Rezeption (Verstehen) oder Produktion (Ausdrücken) betrifft. Die offiziellen Punkteschwellen unterscheiden sich.','tip.note20':'Von Hand eingetragene Note von 20. Nur als Referenz — das attestierte Niveau wird niemals aus der /20 berechnet.','tip.vsTarget':'Vergleicht das attestierte Niveau mit dem Zielniveau der Aufgabe.','tip.aiCol':'KI-Meinung pro Kriterium: ✓ bei Übereinstimmung mit Ihrer Stufe, ≠ bei Abweichung.','tip.just':'KI-Begründung + wörtliche Zitate aus der Produktion (Belege).','tip.points':'Punkte von 120: A1=1, A2=3, B1=5, B2=10, C1=20, C2=30.','tip.result':'Gesamtstufe, berechnet aus dem /120-Raster (offizielle Schwellen).','tip.critGrid':'Die sechs offiziellen Teilpunkte (Rezeption oder Produktion) ergeben die 120; die Stufe wird aus dem offiziellen B.O.-Raster abgelesen.',
  'an.assignmentTarget':'Ziel der Aufgabe','an.overrideDiff':'weicht von der Aufgabe ab',
  'an.savedMedia':'die gespeicherten Materialien der Aufgabe wurden an das Modell gesendet',
  'mode.written':'Geschrieben','mode.oral':'Mündlich','mode.photo':'Foto','mode.pdf':'PDF','mode.text':'Text','mode.audio':'Audio',
  'skill.comprehension':'Verstehen','skill.expression':'Ausdruck','assignments.skill':'Übungstyp','assignments.channel':'Kanal','assignments.skillNote':'Der Typ bestimmt das in den Bewertungseinstellungen vorgeschlagene Bewertungsraster.','an.rubricSuggest':'empfohlenes Raster',
  'hist.title':'Bewertungen','hist.classroom':'Klasse (Präfix)','hist.student':'Schüler:in','hist.assignment':'Aufgabe','hist.all':'— alle Schüler:innen —','hist.reset':'Zurücksetzen','f.filters':'Filter','fchip.clear':'Filter {k} entfernen',
  'hist.hint':'Zeile oder Karte anklicken, um die Details unten zu öffnen.','hist.swipe':'← → Tabelle wischen für mehr Spalten','hist.valid':'validiert',
  'h.when':'Wann','h.student':'Schüler:in','h.classroom':'Klasse','h.assignment':'Aufgabe','h.kind':'Art','h.title':'Titel','h.rubric':'Rubrik','h.level':'Stufe',
  'hist.adhoc':'Ad-hoc','hist.close':'✕ Schließen','hist.back':'← Zur Liste zurück','hist.countUnit':'Produktionen','hist.assignmentPill':'Aufgabe','hist.rubricPill':'Rubrik','hist.target':'Ziel','hist.noAnalysis':'Noch keine Analyse — starte eine über den Tab Analysieren.','hist.loadFail':'Analyse-Load fehlgeschlagen',
  'hist.loading':'Wird geladen…','hist.studentText':'Text der Schüler:in','hist.transcript':'Transkript','hist.assignmentCtx':'Aufgabenkontext',
  'hist.instruction':'Anleitung','hist.doc':'Quelldokument','hist.instrPhotos':'Foto(s) der Anleitung','hist.docPhotos':'Foto(s) des Quelldokuments',
  'hist.evalInstr':'Bewertungsanweisungen','hist.copyPhotos':'Fotos des Blatts','hist.showDoc':'Volles Dokument anzeigen',
  'hist.from':'aus','hist.scanned':'gescanntes PDF — keine Textebene, per Vision gelesen','hist.listen':'Quellaudio anhören','hist.downloadPdf':'Quell-PDF herunterladen','hist.download':'herunterladen','hist.page':'Seite','hist.readBy':'vom Modell gelesen',
  'assignments.title':'Aufgaben','assignments.sub':'die zu bewertende Arbeit',

  'assignments.add':'Neue Aufgabe','assignments.new':'Neue Aufgabe','assignments.editTitle':'Aufgabe bearbeiten','assignments.name':'Name','assignments.level':'Zielstufe','assignments.instruction':'Anleitung (den Schüler:innen gestellt)',
  'assignments.doc':'Quelldokument (die Arbeit basiert darauf)','assignments.eval':'Bewertungsanweisungen (optional)','assignments.addBtn':'Aufgabe speichern','assignments.delConfirm':'Aufgabe „{name}“ löschen?','assignments.delConfirmLinked':'Aufgabe „{name}“ löschen? {n} Bewertung(en) sind verknüpft — sie behalten ihren Kontext-Snapshot und ihre Analysen, verlieren aber den Aufgabenlink.',
  'assignments.editNote':'Bearbeitung: Name, Stufe und die Textfelder unten werden aktualisiert. Für die Dateien unten — lassen Sie ein Feld leer, um die aktuelle Datei zu behalten, legen Sie eine neue Datei ab, um sie zu ersetzen, oder drücken Sie ×, um sie zu entfernen.',
  'assignments.instrPdf':'📄 Anleitung PDF','assignments.instrPhotos':'📷 Anleitung-Fotos','assignments.docPdf':'📄 PDF','assignments.docAudio':'🎧 Audio','assignments.docPhotos':'📷 Fotos','assignments.docMutex':'Quelldokument: eingefügter Text, PDF, Audio oder Fotos — nur eine Quelle wird verwendet (Priorität: Text > Audio > PDF > Fotos).',
  'assignments.evalPdf':'📄 Bewertungsanweisungen PDF','assignments.editBtn':'Änderungen speichern','assignments.empty':'Noch keine Aufgaben — nutze „Neue Aufgabe” oder „Als Aufgabe speichern” im Bewerter.',
  'asgn.name':'Name','asgn.level':'Stufe','asgn.resources':'Ressourcen','asgn.subs':'Einreichungen','asgn.since':'Seit','asgn.subsTitle':'Die Einreichungen dieser Aufgabe in Bewertungen ansehen','asgn.details':'👁 Details','asgn.use':'▶ Verwenden','asgn.edit':'✎','asgn.del':'✕','asgn.type':'Typ','asgn.all':'— alle —','asgn.emptyFiltered':'Keine Aufgaben entsprechen dem Filter.','asgn.stats':'📊 Statistik — Auswertung der Ergebnisse dieser Aufgabe','rub.emptyFiltered':'Keine Rubriken entsprechen dem Filter.','st.emptyFiltered':'Keine Schüler:innen entsprechen dem Filter.','ph.filterName':'Nach Namen filtern…','ph.filterClass':'Nach Klasse filtern…','ph.filterTitle':'Nach Titel filtern…','td.stats':'📊 Statistik','stat.pill':'{n} Bewertung(en)','stat.rubrics':'Rubrik','stat.mixedRubrics':'Für diese Aufgabe wurden mehrere Rubriken verwendet — die Kriterienzeilen mischen die Kriterien. Die Statistik bleibt pro Klasse.','stat.noData':'Noch keine Bewertung mit gefülltem Niveau für diese Aufgabe ({n} angefragt).','stat.loading':'Statistik wird geladen','stat.noLevels':'Für diese Zeile wurde noch kein Niveau gefüllt','stat.unlevelled':'ohne Niveau','stat.global':'Gesamtniveau','stat.students':'{n} Schüler:innen','stat.criterion':'Kriterium','stat.distribution':'Verteilung','stat.moments':'Momente (Skala 0–30 Pkte)','stat.momTip':'μ = Mittelwert, M = Median, σ = Standardabweichung — auf der 0–30-Punkte-Skala (A1=1, A2=3, B1=5, B2=10, C1=20, C2=30). Kriterienzeilen: die Kriteriumpunkte jeder Bewertung. Gesamtzeile: die Punkte des globalen (attestierten) Niveaus jeder Bewertung.','stat.noData2':'Noch keine Bewertung mit Niveau — die Punkte erscheinen hier, sobald die:r Schüler:in bewertet wird.','stat.ai.title':'KI-Einschätzung','stat.ai.hint':'Die KI liest die Aufgabe, jede Bewertungszusammenfassung und die Bezugspunkte und analysiert die Klasse: Niveau, Heterogenität, was gut geklappt hat und was Probleme bereitet hat.','stat.ai.run':'✨ Mit der KI analysieren','stat.ai.none':'Noch keine Bewertung mit Niveau','stat.ai.running':'Analyse läuft…','stat.ai.cancel':'Abbrechen','stat.ai.at':'Erstellt am','stat.ai.classLevel':'Klassen-Niveau','stat.ai.heterogeneity':'Heterogenität','stat.ai.worked':'Was gut geklappt hat','stat.ai.problems':'Was Probleme bereitet hat','stat.ai.recommendations':'Empfehlungen','stat.ai.notes':'Hinweise','stat.ai.rerun':'Neu ausführen','stat.ai.rerunHint':'Führt die Analyse über die aktuellen Bewertungen neu aus (ersetzt diese Einschätzung)','stat.ai.del':'Diese Einschätzung vergessen','stat.ai.delConfirm':'Die gespeicherte KI-Einschätzung für diese Aufgabe vergessen?','stat.ai.runFailed':'KI-Einschätzung fehlgeschlagen','stat.ai.cancelled':'KI-Einschätzung abgebrochen',
  'td.use':'▶ Im Bewerter verwenden','td.edit':'Bearbeiten','td.instr':'Anleitung','td.doc':'Quelldokument','td.eval':'Bewertungsanweisungen','td.noMedia':'nur Text / nichts','td.pdf':'PDF','td.ph':'Foto(s)','td.pages':'Seiten','td.audio':'Audio',
  'rub.title':'Bewertungsrubriken','rub.editCreate':'Bearbeiten / erstellen','rub.cancel':'Abbrechen','rub.new':'+ Neue Rubrik','rub.detail':'Details','rub.points':'Punkte','rub.scale':'Punkte pro Kriterium:','rub.noLevels':'Keine Niveaubeschreibungen für diese Rubrik.','rub.conv':'Offizielle Umrechnung — Note /20 → Zertifikat','rub.convClass':'Klasse','rub.convTrack':'LVA / LVB','rub.convVise':'Zielstufe','rub.convThr':'Offizielle Schwellen (Punkte Score)','rub.convPts':'Punkte Score','rub.convNote20':'Note /20 (Ref.)','rub.convNote20Body':'Skala „Note sur 20" aus dem offiziellen Dokument','rub.convAst':'* = aus den offiziellen Schwellen abgeleitet (nicht gedruckt) — bitte mit dem Dokument abgleichen.','rub.convRef':'Referenz aus den offiziellen LVA/LVB-Tabellen — bitte mit dem Dokument abgleichen. Die App berechnet das Zertifikat über den /120-Score, nicht über diese Banden.','rub.id':'Rubrik-ID','rub.name':'Name','rub.mode':'Modus','rub.criteria':'Kriterien','rub.add':'+ Kriterium hinzufügen','rub.save':'Rubrik speichern','rub.delete':'Löschen','rub.preset':'Preset','rub.custom':'individuell','rub.edit':'Bearbeiten','rub.noneMode':'Keine Rubrik für diesen Modus — erstelle eine im Tab Rubriken',
  'st.title':'Schüler:innen','st.name':'Name','st.classroom':'Klasse','st.add':'Hinzufügen','st.addTgl':'Schüler:in hinzufügen','st.enrolled':'Eingetragen','st.subs':'Einreichungen','st.since':'Seit','st.statsTitle':'📈 Statistik — Niveauentwicklung über die Zeit','st.back':'← Zurück','st.chartGlobal':'Gesamte Entwicklung (alle Bewertungen)','st.chartTypes':'Nach Bewertungstyp (Verstehen / Ausdruck × schriftlich / mündlich)','st.chartTypesEmpty':'Für diese:n Schüler:in gibt es noch keine typisierten Bewertungen.','st.kindUnknown':'Ohne Typ','st.chartPts':'Bewertung(en)','st.chartPtsTip':'μ = Mittelwert, med = Median — auf der 0–30-Punkte-Skala','st.pillEval':'bewertete Bewertungen / Einreichungen gesamt','st.codeL':'Hörverstehen','st.codeR':'Leseverstehen','st.codeS':'Schriftlicher Ausdruck (oral)','st.codeW':'Schriftlicher Ausdruck',
  'st.codeHelp':'Vorgeschlagener Klassen-Code: JJJJ/JJ-SCHULE-KLASS — z. B. 26/27-LMY-2G1 (Schuljahr, Schulcode, Klasse). Der Code steuert die Präfix-Purging im Daten-Menü.',
  'st.purge':'Nach Klassen-Präfix bereinigen','st.preview':'Vorschau','st.purgeBtn':'Bereinigen','st.export':'CSV exportieren','st.import':'CSV importieren','st.history':'📋 Verlauf',
  'conf.cancel':'Abbrechen','conf.delete':'Löschen','conf.deleteAlso':'Ihre Einreichungen & Analysen ebenfalls löschen','conf.deleteAlsoNote':'— damit werden auch die gespeicherten Dateien (Fotos, Audio, PDFs) gelöscht, die nur zu ihr/ihm gehören. Häkchen entfernen, um die Arbeit im Verlauf ohne den Namen der Schüler:in zu behalten.',
  'rep.exec':'Executive Summary','rep.attTitle':'Zertifikation LVA/LVB — Synthese auf der offiziellen Skala','rep.rec':'(KI-Empfehlung — unten editierbar)','rep.strong':'Stärken (verifiziert)','rep.areas':'Verbesserungsfelder (wiederkehrend)',
  'rep.matrix':'CEFR-Rubrik-Mapping — Proof Matrix','rep.criterion':'Kriterium','rep.suggested':'Vorgeschlagen','rep.just':'Begründung & Evidenz',
  'rep.recNote':'Alle Stufen sind Empfehlungen, die die Lehrkraft bestätigt oder ändert — die App vergibt keine Note.',
  'rep.feedback':'Feedback-Entwurf für die Schüler:in','rep.keySuccess':'★ Kernstärke:','rep.targetArea':'◎ Zielfeld:','rep.comment':'Kommentar:','rep.copy':'Kommentar kopieren','rep.print':'Drucken / PDF','rep.download':'JSON herunterladen','rep.sheetTitle':'Zertifikation — LVA/LVB','rep.sheetStudent':'Schüler:in','rep.sheetClass':'Klasse','rep.sheetAssignment':'Aufgabe','rep.sheetDate':'Datum','rep.sheetTarget':'Zielstufe','rep.sheetSig':'Unterschrift der Lehrkraft','rep.sheetNote20':'Note /20','rep.sheetNone':'—',
  'rep.unstructured':'Analyseergebnis (unstrukturiert)','rep.newAnalysis':'Neue Analyse','rep.newAnalysisHint':'KI-Bewertung für diese Leistung erneut ausführen und ihr Ergebnis ersetzen','rep.fluency':'Flüssigkeits-Metriken','rep.fluencyPill':'per lokalem ASR berechnet','rep.wpm':'Wörter / Minute','rep.words':'Wörter','rep.pauses':'Pausen ≥1,2s / ≥0,6s','rep.longest':'längste Pause','rep.hesit':'Füll-/Zöger-Token','rep.examples':'Beispiele:','rep.transcript':'Transkript','rep.thresholds':'Offizielle Schwellen (Modalität','rep.note20':'Note von 20 (Eingabe Lehrkraft)','rep.note20Mini':'Note /20:','rep.note20Title':'Note von 20 — geben Sie Ihre Note ein und prüfen Sie sie an der offiziellen Tabelle unten','rep.noteLevel':'Niveau der offiziellen Tabelle','rep.vsNote':'vs App-Niveau','rep.match':'konsistent','rep.mismatch':'abweichend','rep.noteHint':'Offizielle Tabelle als Referenz — die App berechnet die Attestierung aus der /120-Punktzahl.','rep.saveAtt':'💾 Meine Gegenangabe speichern','rep.validated':'Von der Lehrkraft validierte Bewertung','rep.saveToast':'Gegenangabe gespeichert','rep.saveErr':'Speichern fehlgeschlagen','rep.savedNote':'/20 gespeichert:',
  'rep.unmapped':'Kriterien zur Bewertung auf der A1–C2-Skala, um die Note zu finalisieren:','rep.recalc':'Stufen ändern: die Note /',
  'db.reset':'Datenbank zurückgesetzt','db.reseeded':'Rubrik(en) neu geladen','db.files':'Datei(en)','hist.empty':'Keine Einreichungen für diesen Filter.','conf.delSub':'Diese Einreichung und ihre Analysen löschen?','hist.delBtn':'Löschen',
  'purge.none':'Keine Schüler:in entspricht diesem Präfix.','purge.students':'Schüler:in(nen)','purge.conj':' und ','purge.sums':'verknüpfte Einreichung(en) würden bereinigt','purge.fate':'(das Schicksal der Einreichungen wird im Bestätigungsdialog gewählt).','purge.show':'Übereinstimmungen anzeigen','purge.subs':'Einreichung(en)',
  'rep.evalUsedFor':'Bewertungsanweisungen, die für diese Analyse verwendet wurden','rep.evalPdf':'Bewertungsanweisungen PDF','rep.ctxUsed':'Aufgabenkontext für diese Bewertung','rep.accom':'Bewertungsanpassungen der Schüler:in für diese Analyse','rep.vsTarget':'vs Ziel','rep.conf':'Konfidenz','rep.modelTime':'Modellzeit','rep.critGrid':'Kriterium (offizielle Skala)','rep.levelEdit':'Stufe (editierbar)','rep.points':'Punkte','rep.recalcTail':'und die zertifizierte Stufe sofort neu berechnet (deterministisch, offizielle Schwellen). Die Zertifikation bleibt eine Empfehlung — die Lehrkraft entscheidet.','rep.pages':' Seiten','rep.order':'Leseordnung','hist.assessedAssignment':'Bewertet in Bezug auf diese Aufgabe','hist.accomTip':'Bewertungsanpassungen für diese:n Schüler:in','rub.delCustom':'Diese individuelle Rubrik löschen?','rub.critName':'Kriteriumsname','rub.critDesc':'Deskriptor-Text, gegen den das Modell bewertet','rub.delConfirm':'Diese Rubrik löschen?','eval.btn':'📋 Kriterium für Kriterium bewerten','eval.btnAgain':'📋 Kriterium für Kriterium überarbeiten','eval.set':'GEWÄHLTE STUFE','eval.dsFull':'Vollständiger Deskriptor','eval.vs':'vs {lv}','eval.ai':'KI','eval.aiPanel':'📎 KI-Bericht','eval.evidence':'Berücksichtigte Belege','eval.fin':'— Ende der Skala —','eval.save':'💾 Speichern','eval.picked':'Stufe gewählt: {lv} · {diff} Pkt. → Gesamt {total}/120','eval.saved':'Gegenangabe gespeichert','eval.pdEmpty':'Wähle eine Stufe in dem Raster oben','eval.swipe':'← wischen, um die Stufe links oder rechts zu wählen →','eval.kbd':'← / →: Nachbarstufe wählen · 1-4: Kriterium wechseln · Esc: schließen','eval.rotate':'Drehen Sie Ihr Telefon','eval.rotateSub':'Der Bewertungsmodus nutzt Querformat, um Stufen nebeneinander zu vergleichen.','eval.total':'Gesamt','eval.pts':'Pkt.','eval.gainUp':'Um zu erreichen','eval.settleFor':'Auf Stufe {lv} beschränkt man sich auf','eval.aiNone':'Noch keine KI-Analyse','eval.exitMsg':'Sie haben ungespeicherte Änderungen in dieser Sitzung. Was möchten Sie tun?','eval.exitSave':'💾 Speichern','eval.exitDiscard':'Ohne Speichern beenden','eval.exitKeep':'Weiter bearbeiten','annot.btn':'Leistung annotieren','annot.panelTitle':'Markierung hinzufügen','annot.hintWritten':'Erstes Wort anklicken, dann letztes Wort, um einen Abschnitt zu markieren — das Foto wird darauf zugeschnitten','annot.cropSel':'Zoom auf Auswahl','annot.level':'E. Stufe','annot.note':'Notiz','annot.save':'💾 Annotation speichern','annot.clearSel':'Auswahl aufheben','annot.select':'Abschnitt auswählen…','annot.saved':'Annotation gespeichert','annot.saveErr':'Annotation konnte nicht gespeichert werden','annot.deleted':'Annotation gelöscht','annot.list':'Annotationen','annot.empty':'Noch keine Annotationen.','annot.page':'Seite','annot.noOcr':'Noch kein OCR für diese Leistung.','annot.ocr':'🔍 OCR ausführen','annot.ocrErr':'OCR fehlgeschlagen','annot.ocrRunning':'OCR läuft — die Transkription erscheint hier automatisch','rep.copyText':'📝 Transkription der Arbeit','rep.copyTextPasted':'eingefügter Text','rep.copyTextOcr':'OCR der Fotos','rep.copyTextRunning':'OCR läuft — es erscheint hier automatisch (ein paar Minuten)','rep.copyTextBtn':'🔍 OCR jetzt ausführen','annot.noPhotos':'Keine Fotos an diese Leistung angehängt','annot.noAudio':'Kein Audio an diese Leistung angehängt','annot.noSub':'Keine Analyse ausgewählt','annot.loadErr':'Leistung konnte nicht geladen werden','annot.kindWritten':'Geschriebene Leistung','annot.kindOral':'Mündliche Leistung','annot.editTitle':'Annotation bearbeiten','annot.delete':'🗑 Löschen','annot.link':'Mit Kriterium verknüpfen','annot.unlink':'Verknüpfung lösen','annot.linkedPassages':'Verknüpfte Abschnitte','annot.editTranscript':'✏️ Transkript korrigieren','annot.saveTranscript':'💾 Korrekturen speichern','annot.discardTranscript':'Korrekturen verwerfen','annot.transOrig':'Original (ASR)','annot.transCorr':'Korrigiert','annot.editTranscriptHint':'Klicke eine Zeile an, um sie zu bearbeiten, dann „Korrekturen speichern“.','annot.transSaved':'Transkriptkorrektur gespeichert','annot.transDiscarded':'Korrektur verworfen','annot.phNote':'z. B. Sehr gute Beherrschung der Argumentation hier','ph.accom':'z. B. Die Schüler:in hat Lese-Rechtschreib-Schwäche — Rechtschreibfehler nicht zu streng werten.','ph.written':'Füge hier die schriftliche Arbeit der Schüler:in ein. Wenn das Blatt handschriftlich ist, kannst du stattdessen die Seitenfotos unten anhängen — das Modell liest sie direkt.','ph.evalNotes':'z. B. Die Schüler:in muss den ironischen Ton des Textes verstanden haben. Der Schluss muss höflich sein.','ph.histClass':'z. B. 26/27-LMY','ph.asgnInstr':'z. B. Schreibe eine Rezension (250 Wörter) zum Dokumentarfilm ’The Last Horizon’.','ph.asgnDoc':'Füge das Dokument / die Fragen ein… (oder hänge unten eine Datei an)','ph.asgnEval':'Was in dieser Arbeit zu prüfen ist…','ph.purge':'z. B. 25/26 — löscht jede Schüler:in, deren Code damit beginnt','ph.fullName':'Vollständiger Name','st.noPhoto':'Kein Foto angehängt (nur Text)','st.photosN':'Foto(s), in Leseordnung','st.noLabelPhotos':'Keine {label}-Foto(s) (stattdessen den Text / PDF oben verwenden)','st.removePhoto':'Foto entfernen','st.removePage':'Seite entfernen','st.noDocAudio':'Kein Dokument-Audio (stattdessen das Textfeld oben verwenden)','st.noDocPdf':'Kein Quelldokument-PDF angehängt','st.photosImages':'Fotos müssen Bilder sein (png/jpg/webp/heic)','st.filesN':'Datei(en)','st.noInstrPdf':'Kein Auftrags-PDF angehängt','st.noEvalPdf':'Kein Prüfungsanweisungs-PDF angehängt','st.removePdf':'{label}-PDF entfernen','st.removeBtn':'Entfernen','st.noAudio':'Kein Audio (stattdessen den Text oben einfügen)','st.removeDocAudio':'Audio entfernen','st.audioPriority':'Audio hat Vorrang vor diesem PDF','an.chooseRubric':'Zuerst eine Rubrik wählen','lang.en':'Englisch','lang.fr':'Französisch','lang.es':'Spanisch','lang.de':'Deutsch','lang.label':'Sprache','a11y.close':'Schließen','a11y.zoomIn':'Hineinzoomen','a11y.zoomOut':'Herauszoomen','a11y.removePhoto':'Foto entfernen','a11y.clearSel':'Auswahl aufheben',
  'nav.jobs':'Jobs','jobs.title':'Verarbeitungs-Warteschlange','jobs.help':'Lange Verarbeitungen (Whisper-Transkription, Dokumentextraktion, KI-Analyse) laufen im Hintergrund als Jobs. Klicke auf einen laufenden oder wartenden Job, um seinen Fortschritt live zu verfolgen.','jobs.workers':'Gleichzeitige Jobs','jobs.queued':'Wartend','jobs.running':'Läuft','jobs.all':'Alle','jobs.refresh':'Aktualisieren','jobs.type':'Typ','jobs.status':'Status','jobs.phase':'Phase','jobs.submission':'Leistung','jobs.queuedAt':'Gestartet am','jobs.duration':'Dauer','jobs.error':'Fehler','jobs.follow':'Live-Job','jobs.keepWorking':'Der Job läuft im Hintergrund weiter — du kannst weiter navigieren.','jobs.empty':'Keine Jobs für diesen Filter.','jobs.cancel':'Abbrechen','jobs.open':'▶ Folgen','jobs.close':'✕ Schließen','jobs.phase.preparing':'Vorbereitung','jobs.phase.transcribing':'Audio transkribieren (Whisper)','jobs.phase.analyzing':'KI-Analyse','jobs.phase.persisting':'Ergebnisse speichern','jobs.k.analyze':'KI-Analyse','jobs.k.evaluate':'Zuerst bewerten','jobs.k.run_ai':'KI-Wiederholung','jobs.k.reanalyze':'Neu bewerten','jobs.k.stats_ai':'KI-Einschätzung (Statistik)','jobs.st.queued':'⏳ Wartend','jobs.st.running':'▶ Läuft','jobs.st.done':'✓ Fertig','jobs.st.error':'✕ Fehler','jobs.st.cancelled':'◌ Abgebroschen','jobs.cancelledToast':'Job abgebrochen','jobs.result':'Ergebnis','jobs.qpos':'In Warteschlange Nr. {n}',
'jobs.started':'Gestartet um','jobs.finished':'Beendet um','jobs.elapsed':'Dauer','jobs.metaAnalysis':'Analyse','jobs.jsonBtn':'Ausgabe (JSON)','jobs.jsonEmpty':'Noch kein Ergebnis — der Job läuft noch.','nav.docs':'Docs','nav.menu':'Menü',
  'auth.sub':'Mehrfachnutzer · CEFR Proof Matrix','auth.username':'Benutzername','auth.password':'Passwort','auth.login':'Anmelden','auth.register':'Konto erstellen','auth.setupNote':'Erstes Konto auf diesem Server — der Benutzername wird zur Betreiber-Identität.','auth.logout':'Abmelden','auth.hint':'Nur Lehrkräfte: Ihre Schüler, Aufgaben und Bewertungen bleiben privat.',
  'roster.title':'Klasse aus Fotos importieren','roster.help':'Foto(s) der Schülerliste — Klassenname, Schule und Namen werden automatisch gelesen und vor der Erstellung geprüft.','roster.dropTitle':'Schülerliste ablegen (Fotos)','roster.dropSub':'png / jpg / webp / heic · max. 10 Fotos · oder klicken zum Durchsuchen','roster.classCode':'Klassencode (optional)','roster.extract':'Liste lesen','roster.running':'Liste wird gelesen…','roster.reviewTitle':'Extrahierte Liste prüfen','roster.reviewNote':'Namen bearbeiten, eine Zeile abhaken, um sie zu überspringen. Bestehende Schüler:innen mit gleichem Namen + Code werden aktualisiert, nicht dupliziert.','roster.firstName':'Vorname','roster.lastName':'Nachname','roster.school':'Schule','roster.commit':'{n} Schüler:innen anlegen','roster.done':'{created} angelegt, {updated} aktualisiert{skipped}. Die Klasse ist bereit.','roster.doneSkipped':' und {n} übergangen','roster.error':'Extraktion fehlgeschlagen — erneut versuchen oder CSV-Import nutzen.','roster.cancelled':'Import abgebrochen','roster.noPhotos':'Noch kein Foto gewählt','roster.tooMany':'Maximal 10 Fotos — einige entfernen','st.importPhotos':'Klasse importieren','st.importPhotosTtl':'Eine Klasse aus Fotos der Schülerliste importieren — die KI liest die Liste, Sie prüfen, dann werden die Schüler:innen angelegt',
 }
};
let LANG=(localStorage.getItem('babelgrade-lang')||'en').toLowerCase();
if(!I18N[LANG])LANG='en';
const LANG_FLAG={en:'🇬🇧',fr:'🇫🇷',es:'🇪🇸',de:'🇩🇪'};
const LANGS=['en','fr','es','de'];
function t(k){return (I18N[LANG]&&I18N[LANG][k])!=null?I18N[LANG][k]:(I18N.en[k]??k);}
/* Official LVA/LVB grid text is CONTENT, not static UI: the criterion names /
   level descriptors / gap chips live in app/rubrics.py (French-canonical) and
   are sent to the LLM verbatim + matched on by the backend + counter-proposal.
   So we translate the DISPLAY only, keyed on the exact canonical French
   string (window.BG_GRID_I18N, loaded via /static/grid-i18n.js). The maps only
   cover en/es/de; for FR the lookup misses and we return the original French,
   which is exactly what a French teacher expects. Missing file → same fallback,
   so the app degrades gracefully. */
const _GI=(window.BG_GRID_I18N||{});
/* Only langs WITH a map get translated; FR (and any unmapped lang) must keep
   the canonical French strings — falling back to the EN map here would make a
   French teacher see English grid text. */
function _gmap(which){const L=_GI[LANG];return (L&&L[which])||{};}
function gName(fr){const m=_gmap('names');return m[fr]!=null?m[fr]:fr;}
function gGrid(fr){const m=_gmap('grids');return m[fr]!=null?m[fr]:fr;}
function gDesc(fr){const m=_gmap('descs');return m[fr]!=null?m[fr]:fr;}
/* One-level descriptor translation. rubParseLevels() strips the leading "C2:"
   tag, so crit.levels[Lv] is the bare per-level segment (e.g. "comprend sans
   difficulté…"). We key `lvdescs` on that EXACT segment — identical across two
   criteria that share a level's wording, so a shared segment maps to one
   shared translation. Falls back to the original (canonical French) when the
   UI is FR, the grid is custom, or no translation is present. */
function gLevelDesc(txt){
  const t=String(txt||'');
  if(!t)return t;
  const m=_gmap('lvdescs');
  return m[t]!=null?m[t]:t;
}
function gGap(fr){const m=_gmap('gaps');return m[fr]!=null?m[fr]:fr;}
/* Canonical criterion name read from an att-table row. The visible cell shows
   gName(criterion) (translated), but the LLM mapping + counter-proposal +
   compute_attestation all key on the ORIGINAL French string, so any read-back
   that feeds a data lookup must use data-crit (canonical), not the visible
   text. Falls back to the visible text for legacy rows without the attr. */
function critKey(tr){return (tr&&tr.dataset&&tr.dataset.crit)?tr.dataset.crit
  :(tr&&tr.cells&&tr.cells[0]?tr.cells[0].textContent.trim():'');}
/* Re-translate the criterion cells of any open report (live #report and the
   history #hist-report clone) IN PLACE on a language switch. A full
   renderReport() re-render would clobber the teacher's in-progress .att-lvl
   picks, so instead we just re-point the visible cell text from the canonical
   data-crit. The att-table rows already carry data-crit; the unstructured
   Proof Matrix rows are re-built fresh on every language switch via the
   [data-i18n] pass (they're inside re-rendered cards). */
function retintReportCrit(root){
  root=root||document;
  root.querySelectorAll('.att-table tbody tr.att-main-row').forEach(tr=>{
    const cell=tr.cells&&tr.cells[0];
    if(cell)cell.textContent=gName(critKey(tr));
  });
  /* printable sheet mirror (if a print sheet is open) */
  const ps=root.querySelector('#print-root .ps-table');
  if(ps){
    ps.querySelectorAll('tbody tr').forEach(tr=>{
      const cell=tr.cells&&tr.cells[0];
      if(cell&&cell.dataset.crit)cell.textContent=gName(cell.dataset.crit);
    });
  }
}
function renderLangMenu(){
  $('#menu-lang').innerHTML=LANGS.map(l=>
    `<button class="lang-opt ${l===LANG?'on':''}" data-lang="${l}">
      <span class="flag">${LANG_FLAG[l]}</span>${t('lang.'+l)}${l===LANG?'<span class="tick">✓</span>':''}
    </button>`).join('');
}
function applyI18n(){
  document.documentElement.lang=LANG;
  $$('[data-i18n]').forEach(el=>{el.textContent=t(el.dataset.i18n);});
  /* 2026-11-25 v2: the inherited-level line is dynamic (NOT a data-i18n
     target — "Niveau cible B1 (hérité du sujet)" vs "… B2 (spécifique)"):
     re-point its two text spans in place on a language switch. */
  const lT=$('#lvl-inherit-title');if(lT)lT.textContent=t('an.targetLevel');
  const lE=$('#lvl-inherit-tail');if(lE)lE.textContent=$('#lvl-override').checked?t('an.lvlSpecificTail'):t('an.lvlInheritedTail');
  /* P0.5: labels marked data-i18n-suffix get a required-field asterisk
     re-appended after the [data-i18n] pass above rewrites their text. */
  $$('[data-i18n-suffix]').forEach(el=>{const s=document.createElement('span');s.className='req';s.setAttribute('aria-hidden','true');s.textContent='*';el.appendChild(s);});
  $$('[data-i18n-ph]').forEach(el=>{el.placeholder=t(el.dataset.i18nPh);});
  $$('[data-i18n-aria]').forEach(el=>{el.setAttribute('aria-label',t(el.dataset.i18nAria));});
  $$('[data-i18n-title]').forEach(el=>{el.setAttribute('title',t(el.dataset.i18nTitle));});
  // dynamic option labels that can't be static
  const asgnSel=$('#assignment');if(asgnSel&&asgnSel.options[0])asgnSel.options[0].textContent=t('an.newSubject');
  const stuSel=$('#student');if(stuSel&&stuSel.options[0])stuSel.options[0].textContent=t('an.none');
  const histSel=$('#hist-student');if(histSel&&histSel.options[0])histSel.options[0].textContent=t('hist.all');
  const tgtO=$('#target-override');if(tgtO&&tgtO.options[0])tgtO.options[0].textContent=t('an.noTarget');
  const tgtP=$('#target-level');if(tgtP&&tgtP.options[0])tgtP.options[0].textContent=t('an.noTargetPlain');
  /* point 14: the task target options (add-task form + save-as-task modal)
     carry the same "No target" empty label — re-point on every language switch. */
  const tT=$('#asg-target');if(tT&&tT.options[0])tT.options[0].textContent=t('an.noTarget');
  /* P0.4: rubric mode select options were hardcoded English "written"/"oral". */
  const rM=$('#r-mode');if(rM)[...rM.options].forEach(o=>{o.textContent=o.value==='written'?t('mode.written'):o.value==='oral'?t('mode.oral'):o.textContent;});
  $('#lang-flag').textContent=LANG_FLAG[LANG];
  $('#lang-tgl').title=t('lang.label');
  /* point 13: history ✕ delete buttons carry a baked title= — re-point them
     in place (the table itself is not re-rendered on a language switch). */
  $$('button[data-delsub]').forEach(b=>b.title=t('hist.delBtn'));
  /* P0.4: history kind labels are baked at fetch time (esc(r.kind) → t()
     label) — re-point them in place on a language switch: desktop table
     column 4 (when/student/class/assignment/KIND/…) + mobile hcard meta
     (rebuilt from the data-* attributes that carry the same values). */
  $$('#hist tbody tr[data-kind]').forEach(tr=>{
    const td=tr.children[4];
    if(td&&td.classList.contains('col-sec'))td.textContent=kindLabel(tr.dataset.kind);
    /* P0.4 (2026-11-29): rubric column (index 6) was re-pointed NOWHERE on a
       language switch — the grid name stayed in the fetch-time language.
       data-rubric carries the canonical name; empty rows (hist.empty) have no
       data-rubric and are skipped. */
    if(tr.dataset.rubric!=null){const rtd=tr.children[6];
      if(rtd&&rtd.classList.contains('col-sec'))rtd.textContent=gGrid(tr.dataset.rubric);}
  });
  $$('#hist-cards .hcard[data-kind]').forEach(c=>{
    const meta=c.querySelector('.hcard-meta');
    if(!meta)return;
    meta.innerHTML=`${c.dataset.student||'—'}${c.dataset.classroom?' · <span class="muted">'+c.dataset.classroom+'</span>':''}
      <span class="muted"> · ${kindLabel(c.dataset.kind)}</span> · ${c.dataset.when||''}`;
    /* mobile hcard-sub rubric tail (same gap as the desktop column above);
       skip when the row has no rubric (tail was never rendered) */
    const sub=c.querySelector('.hcard-sub');
    if(sub&&c.dataset.rubric){const i=sub.textContent.lastIndexOf(' · ');
      if(i>=0)sub.textContent=sub.textContent.slice(0,i+3)+gGrid(c.dataset.rubric);}
  });
  /* Students toggle icons: re-point the tooltips in place
     (P3.2: + the visible mobile label span via data-stlbl — short i18n key,
     the long st.<stttl> sentence stays in the tooltip) */
  $$('button[data-stttl]').forEach(b=>{
    b.title=t('st.'+b.dataset.stttl);
    const lbl=b.querySelector('.st-lbl');
    if(lbl&&b.dataset.stlbl)lbl.textContent=t('st.'+b.dataset.stlbl);
  });
  /* student-stats row button: re-point the tooltip in place */
  $$('button[data-ststats]').forEach(b=>b.title=t('st.statsTitle'));
  renderLangMenu();
  runChipSet();   /* point 9: re-paint the background-analysis chip in the new language */
  _fchipsPaint('asg');_fchipsPaint('hist');   /* 2026-11-29: filter chips bake translated labels */
  // re-render dynamic bits if present
  if(ASSIGNMENTS.length)renderAssignmentInherited();
  if(TDB){const td=$('#assignment-detail-overlay');if(!td.classList.contains('hide'))renderAssignmentDetail(TDB);}
  if($('#assignments')&&!$('#assignments').closest('.hide'))renderAssignmentsTable();
  if($('#students')&&!$('#students').closest('.hide'))renderStudentsTable();
  /* per-student Stats view: re-render the open chart view in the new language */
  if(typeof STSTATS_DATA!=='undefined'&&STSTATS_DATA
     &&$('#view-ststats')&&!$('#view-ststats').classList.contains('hide'))
    renderStudentStats(STSTATS_DATA);
  if($('#hist')&&!$('#hist').closest('.hide')&&HIST_SEL)renderHistoryDetail(Object.assign({},HIST_SEL._row,{sub:HIST_SEL._sub,aid:HIST_SEL._aid}));
  if($('#view-rubrics')&&!$('#view-rubrics').closest('.hide')){renderRubricList();renderRubricDetail();}
  /* Official grid text (criterion names / level descriptors / gap chips) is
     display-translated, not [data-i18n]-driven — re-point the visible cells of
     any open report + the eval picker's live cells in the new language. */
  retintReportCrit();
  /* Mode Évaluation overlay: its level cards show translated descriptors /
     diffs / gap chips — re-render them in the new language (2026-11-23). */
  if(typeof EVAL!=='undefined'&&EVAL&&EVAL.open)evRender();
  refreshUploadStatuses();
  refreshMFields();   /* mode-field icon labels + placeholders re-translate (defined lower in the file, but only ever CALLED from here/boot) */
  radialRefreshI18n();   /* home radial menu (2026-10-27 v3): re-render the open crowns in the new language */
  /* point 15: task editor boxes show the CURRENT file (baked text) — re-paint
     them after the static [data-i18n] pass so labels vs current-file survive. */
  if(typeof asgnEditId!=='undefined'&&asgnEditId){paintAssignmentFileCur();$('#asg-add').textContent=t('assignments.editBtn');}
  /* Mode Évaluation overlay: refresh labels if it's open */
  if(typeof EVAL!=='undefined'&&EVAL&&EVAL.open){
    try{
      $('#ev-btn-ai').textContent=t('eval.aiPanel');
      $('#ev-btn-save').textContent=t('eval.save');
      $('#ev-rot-title').textContent=t('eval.rotate');
      $('#ev-rot-sub').textContent=t('eval.rotateSub');
      if($('#ev-exitbar').classList.contains('show')){
        $('#ev-exit-msg').textContent=t('eval.exitMsg');
        $('#ev-exit-keep').textContent=t('eval.exitKeep');
        $('#ev-exit-discard').textContent=t('eval.exitDiscard');
        $('#ev-exit-save').textContent=t('eval.exitSave');
      }
      evRender();
    }catch(e){}
  }
}
/* re-render all dynamic upload statuses in the current language */
/* point 12: one compact green "✓ name" pill per attached file (the pill's ×
   removes it) instead of the old bold name + black Remove button line.
   `el` = the static status div; `text` = file description; `onRemove` = fn. */
function paintFstat(el, text, onRemove, warn){
  if(!el)return;
  if(!text){el.innerHTML='';el.classList.remove('on');el.style.display='none';return;}
  el.innerHTML=`<span class="fstat-t">✓ ${esc(text)}</span>`
    +(warn?`<span class="fstat-warn">${esc(warn)}</span>`:'')
    +`<button class="fstat-x" title="${t('st.removeBtn')}">×</button>`;
  /* (2026-10-11 fix) classList instead of className= — the mode-field engine
     statuses carry an extra .mstat class (font-size/margin) that
     className='fstat on' silently wiped. */
  el.classList.add('fstat');el.classList.add('on');
  el.style.display='inline-flex';
  const x=el.querySelector('.fstat-x');
  if(x)x.onclick=onRemove;
}
function refreshUploadStatuses(){
  /* card-3 copy photos are a mode-field engine panel (2026-11-23) — it repaints
     its own status line inside mPhotoPanel and on refreshMFields(), so no stale
     paint here (renderPageThumbs was removed with the legacy dropzone). */
  /* student-side single audio (card 3) */
  const an=$('#audio-name');
  paintFstat(an,currentAudio?`${currentAudio.name} (${(currentAudio.size/1e6).toFixed(1)} MB)`:'',
    ()=>{currentAudio=null;$('#audio-file').value='';paintFstat(an,'');});
}
function setLang(l){
  LANG=l;localStorage.setItem('babelgrade-lang',l);applyI18n();
}
/* 2026-11-30 (tibo): opening ONE header menu (language / user / Data) must
   CLOSE the other two. Previously the lang toggle only closed the Data menu
   and the user / Data toggles closed nothing, so two header menus could stay
   open at the same time. Hoisted function declaration → available to every
   handler below regardless of where the consts are defined. */
function closeOtherHdrMenus(exceptSel){
  ['#menu-lang','#user-menu','#menu-data'].forEach(sel=>{
    if(sel!==exceptSel)$(sel).classList.add('hide');
  });
}
/* flag menu: shows the ACTIVE language's flag; click to pick another */
const menuLang=$('#menu-lang');
$('#lang-tgl').addEventListener('click',e=>{
  e.stopPropagation();
  menuLang.classList.toggle('hide');
  closeOtherHdrMenus('#menu-lang');
});
menuLang.addEventListener('click',e=>{
  const b=e.target.closest('[data-lang]');if(!b)return;
  menuLang.classList.add('hide');
  if(b.dataset.lang!==LANG)setLang(b.dataset.lang);
});


function toast(msg,ms=3500){const t=$('#toast');t.innerHTML=msg;t.classList.add('show');
  clearTimeout(t._t);t._t=setTimeout(()=>t.classList.remove('show'),ms);}

/* ---------------- point 9: background analysis state (decoupled from the Analyze view) ----------------
   RUNOBJ holds the live SSE run so the teacher can navigate away (History,
   Students…) while it keeps streaming: on 'done' the report is rendered into
   #report whether or not the Analyze view is visible, the header chip flips
   to the green "done in N s" state (visible from every view) and a toast
   announces completion. 'error' does the same in red. */
const RUNOBJ={active:false,t0:null,doneAt:null,el:null,elErr:false,queuePos:null};
function fmtClock(sec){sec=Math.max(0,Math.round(sec));const m=Math.floor(sec/60),s=sec%60;
  return m+':'+String(s).padStart(2,'0');}
function runChipSet(){
  const wrap=$('#run-chip-wrap'),chip=$('#run-chip'),lab=$('#run-chip-label');
  if(!wrap||!chip)return;
  chip.classList.toggle('done',!RUNOBJ.active&&!!RUNOBJ.doneAt);
  chip.classList.toggle('err',RUNOBJ.elErr);
  chip.title=t('an.runChipTitle');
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
  RUNOBJ.queuePos=null;
  RUNOBJ._tick=setInterval(()=>{
    const c=$('#work-clock');if(c)c.textContent=fmtClock((Date.now()-RUNOBJ.t0)/1000);
    runChipShow();
  },1000);
  runChipShow();
}
function finishRunClock(ok,errMsg){
  clearInterval(RUNOBJ._tick);RUNOBJ._tick=null;
  RUNOBJ.active=false;
  if(ok){RUNOBJ.doneAt=Date.now();runChipShow();}
  else{RUNOBJ.elErr=true;runChipShow();setTimeout(runChipHide,6000);}
  const c=$('#work-clock');
  if(c&&RUNOBJ.t0)c.textContent=fmtClock(((RUNOBJ.doneAt||Date.now())-RUNOBJ.t0)/1000);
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
       then creates the subject via the shared modal. */
    if(sel&&sel.value)sel.value='';
    syncAssignmentForm();
  }
  goEvaluate();
}
/* 2026-11-30 (tibo): the header "✍️ Evaluate" button was REMOVED — the radial
   menu (home) and the tab nav are the other ways into the evaluator. */
/* ---- home radial menu (v3, 2026-10-27) ----
   Concentric SVG crowns, OPEN BY DEFAULT on home: innermost crown = the 3
   verbs (Evaluate on top / Prepare left / Analyze right); each submenu level = an OUTER crown
   confined to the selected parent's angular sector (level 1 spans 120°,
   level 2 ~40° …). Crowns are drawn in SVG <g id="rg-N"> groups, one per
   level, rebuilt when the selection changes (soft exit/enter animation).
   Interaction (ported from the axln/radial-menu-vue model, vanilla JS/SVG,
   zero deps): wheel / ←→ cycle the OUTERMOST level, Enter or click =
   execute, Esc or centre-click = close. The tree is open:
   add {sub:[…]} on any leaf to nest another level — geometry is automatic. */
const RADIAL_MENU=[
  {id:'evaluate',ico:'✍️',i18n:'home.evaluate',sub:[
    {id:'subject',ico:'📋',i18n:'home.evOnSubject',go:()=>goEvaluateSub('subject')},
    {id:'direct',ico:'✏️',i18n:'home.evDirect',go:()=>goEvaluateSub('direct')},
    {id:'history',ico:'🗂️',i18n:'home.anHistory',go:()=>navGo('history',null,{scroll:true})},
  ]},
  {id:'analyze',ico:'📊',i18n:'home.analyze',sub:[
    {id:'student',ico:'📈',i18n:'home.anStudent',go:()=>navGo('students',null,{scroll:true})},
    {id:'assignment',ico:'📊',i18n:'home.anAssignment',go:()=>navGo('assignments',null,{scroll:true})},
    {id:'rubrics',ico:'📐',i18n:'nav.rubrics',go:()=>navGo('rubrics',null,{scroll:true})},
  ]},
  {id:'prepare',ico:'📚',i18n:'home.prepare',sub:[
    {id:'class',ico:'🏫',i18n:'home.prepClass',go:()=>navGo('students',null,{scroll:true})},
    {id:'importclass',ico:'📷',i18n:'home.prepImportClass',go:()=>navGo('roster',null,{scroll:true})},
    {id:'subject',ico:'📚',i18n:'home.prepSubject',go:()=>navGo('assignments',null,{scroll:true})},
  ]},
  /* "Mode avancé" n'est PAS un secteur (tibo, 2026-10-27) : le bouton
     rectangulaire #home-advanced reste en dessous du menu, ACTIF même menu
     ouvert (z-71 > backdrop z-70). */
];
const RNS='http://www.w3.org/2000/svg',RDEG=Math.PI/180,RMAXL=3,RGAP=3; /* GAP = ° between sectors of a level */
const RST={open:false,cx:0,cy:0,sel:[0],svg:null,C:0,T:0,D:0};
function rSectorPath(ri,ro,a0,a1){
  const p=(r,a)=>[r*Math.cos(a),r*Math.sin(a)];
  const [x0,y0]=p(ro,a0),[x1,y1]=p(ro,a1),[x2,y2]=p(ri,a1),[x3,y3]=p(ri,a0);
  const big=(a1-a0)>Math.PI?1:0;
  return `M ${x0} ${y0} A ${ro} ${ro} 0 ${big} 1 ${x1} ${y1} L ${x2} ${y2} A ${ri} ${ri} 0 ${big} 0 ${x3} ${y3} Z`;
}
function rSplitSpan(a0,a1,n){
  const step=(a1-a0)/n,out=[];
  for(let i=0;i<n;i++)
    out.push([a0+step*i+(n>1?RGAP/2:0),a0+step*(i+1)-(n>1?RGAP/2:0)]);
  return out;
}
function rChain(){
  /* one entry per active level: {level, items, sel, span:[a0,a1]}; stops at
     the first selected leaf. Level 0 always spans 360° (span [-150°,210°]:
     item 0 TOP, item 1 bottom-right, item 2 bottom-left — order in
     RADIAL_MENU: Évaluer / Analyser / Préparer, tibo 2026-10-28); each
     deeper level is confined to the span of its selected parent. */
  /* 2026-10-29 (tibo): no pre-selection at level 0 either — the menu opens with
     NO verb highlighted, matching the sub-menus (sel=null until a pick). The
     chain stops at level 0, so no sub-crown appears until a verb is chosen. */
  const raw0=RST.sel[0];
  const sel0=(raw0==null)?null:Math.min(Math.max(raw0,0),RADIAL_MENU.length-1);
  const out=[{level:0,items:RADIAL_MENU,sel:sel0,span:[-150,210]}];
  let cur=sel0==null?null:RADIAL_MENU[sel0];
  while(cur&&cur.sub){
    const lvl=out.length;
    const parent=out[lvl-1];
    const raw=RST.sel[lvl];
    /* Aucun pré-selection à l'ouverture d'un sous-menu (tibo 2026-10-28) :
       sel=null tant que l'utilisateur ne choisit rien (clic ou molette).
       La chaîne s'arrête là — pas de couronne plus profonde sans sélection. */
    const sel=Number.isFinite(raw)?Math.min(raw,cur.sub.length-1):null;
    out.push({level:lvl,items:cur.sub,sel,
      span:rSplitSpan(parent.span[0],parent.span[1],parent.items.length)[parent.sel]});
    cur=sel==null?null:cur.sub[sel];
  }
  out.forEach(L=>{L.mid=(L.span[0]+L.span[1])/2;});
  RST.sel=out.map(L=>L.sel);   /* rewrites normalised state (undefined → valid values) */
  return out;
}
function rGeom(){
  const mob=window.innerWidth<480;
  const C=mob?28:34,Tmax=mob?62:84;
  /* the SVG (always sized for RMAXL levels) stays ≥8px from every viewport
     edge around the anchor point. */
  let Rmax=Math.min(RST.cx-8,window.innerWidth-RST.cx-8,RST.cy-8,window.innerHeight-RST.cy-8);
  Rmax=Math.max(96,Rmax);
  const T=Math.max(30,Math.min(Tmax,(Rmax-C-4)/RMAXL));
  const D=2*(C+RMAXL*T);
  return {C,T,D};
}
function rEnsureSvg(){
  const g=rGeom();Object.assign(RST,g);
  let svg=RST.svg;
  if(!svg){
    svg=document.createElementNS(RNS,'svg');
    svg.setAttribute('class','rsvg');
    $('#pie-stage').appendChild(svg);
    RST.svg=svg;
  }
  svg.setAttribute('width',g.D);svg.setAttribute('height',g.D);
  svg.setAttribute('viewBox',`${-g.D/2} ${-g.D/2} ${g.D} ${g.D}`);
  svg.style.left=(RST.cx-g.D/2)+'px';
  svg.style.top=(RST.cy-g.D/2)+'px';
  return svg;
}
function rLabelMetrics(text,arcLen,T,level){
  /* {lines,fs,emojiOnly}: font size fitted to the arc width available.
     The verb crown (level 0) caps at 15px; the sub-crowns (level >= 1, e.g.
     Préparer's / Analyser's items) cap smaller at 13px so long labels like
     "Classe / élèves" stay on one line instead of overflowing the sector.
     The text is only broken into 2 lines if it does NOT fit on one line at
     the chosen size (and is >12 chars). */
  const maxW=arcLen*0.92;
  let fs=Math.min(level>=1?13:15,T*0.22);
  const fitsOneLine=()=>text.length*0.58*fs<=maxW;
  let lines;
  if(text.length<=12||fitsOneLine()){
    lines=[text];
  }else{
    /* break at the space CLOSEST TO THE MIDDLE (both parts ≥2 chars) */
    let best=-1,bd=1e9;
    for(let i=0;i<text.length;i++)if(text[i]===' '){
      if(i<2||text.length-i<2)continue;
      const d=Math.abs(i-text.length/2);
      if(d<bd){bd=d;best=i;}
    }
    lines=best>0?[text.slice(0,best),text.slice(best+1)]:[text];
  }
  const est=()=>Math.max(...lines.map(l=>l.length))*0.58*fs;
  while(est()>maxW&&fs>8)fs-=0.5;
  /* A 2-line label (e.g. "Classe / élèves") would otherwise push its second
     line against/past the sector's outer arc on phones (band height T is small):
     shrink the font a hair AND shift the first line up by half a line-height so
     the 2-line block is centred within the band rather than bottom-hugging.
     lineOff (offset of the 1st baseline from the label centre y) = T*0.24 for a
     single line (unchanged), pulled up by (fs+3)/2 for two lines. */
  if(lines.length>1)fs=Math.max(9,fs*0.92);
  const lineOff=lines.length>1?T*0.24-(fs+3)*0.5:T*0.24;
  return {lines,fs,lineOff,emojiOnly:lines.length>2||est()>maxW*1.15};
}
function rBuildLevel(L,active){
  const {C,T}=RST;
  const ri=C+L.level*T,ro=C+(L.level+1)*T,rm=(ri+ro)/2;
  const g=document.createElementNS(RNS,'g');
  g.classList.add('crown');
  g.dataset.lv=L.level;
  g.style.setProperty('--lvl',L.level);
  g.dataset.key=rKey(L);
  const spans=rSplitSpan(L.span[0],L.span[1],L.items.length);
  /* Ordre DOM inversé : SVG peint dans l'ordre des enfants → le 1er segment
     (idx 0) est ajouté EN DERNIER = carte du DEVOIR du paquet ; les autres
     sont empilés sous lui et se déploient un à un (fan-out). */
  const built=[];
  L.items.forEach((it,i)=>{
    const [a0,a1]=spans[i];
    const grp=document.createElementNS(RNS,'g');
    grp.style.setProperty('--i',i);
    /* Fan-out (deck de cartes, 2026-10-28) : sous-niveaux (level>=1) la pile
       démarre au bord amont (a0) du secteur L1 parent ; le 1er sous-item sort
       de dessous l'item de niveau 1, les suivants se déplacent en sens horaire
       et apparaissent un sous l'autre (stagger --i, le 1er = carte devant).
       Level 0 : ancrage au 1er verbe. --fan = ancrage - mid(secteur), rotation
       autour du CENTRE de la roue (transform-origin centre du viewBox). */
    const anchorMid = L.level===0 ? (spans[0][0]+spans[0][1])/2 : L.span[0];
    grp.style.setProperty('--fan',(anchorMid-((a0+a1)/2))+'deg');
    grp.setAttribute('class','sector'+(i===L.sel?(active?' selected':' sel-inner'):''));
    grp.setAttribute('role','menuitem');
    grp.setAttribute('aria-label',t(it.i18n));
    grp.dataset.i18n=it.i18n;grp.dataset.idx=i;
    grp.tabIndex=(active&&i===L.sel)?0:-1;
    grp.setAttribute('aria-selected',i===L.sel?'true':'false');   /* V2-A5: per-level selection */
    grp.appendChild(Object.assign(document.createElementNS(RNS,'title'),{textContent:t(it.i18n)}));
    const p=document.createElementNS(RNS,'path');
    p.setAttribute('d',rSectorPath(ri,ro,a0*RDEG,a1*RDEG));
    grp.appendChild(p);
    const mid=(a0+a1)/2*RDEG,x=rm*Math.cos(mid),y=rm*Math.sin(mid);
    const em=document.createElementNS(RNS,'text');
    em.setAttribute('class','em');em.setAttribute('text-anchor','middle');
    em.setAttribute('x',x);em.setAttribute('y',y-T*0.14);
    em.style.fontSize=Math.max(14,Math.min(26,T*0.3))+'px';
    em.textContent=it.ico;grp.appendChild(em);
    const lm=rLabelMetrics(t(it.i18n),(a1-a0)*RDEG*rm,T,L.level);
    if(!lm.emojiOnly){
      const tx=document.createElementNS(RNS,'text');
      tx.setAttribute('class','lbl');tx.setAttribute('text-anchor','middle');
      tx.style.fontSize=lm.fs+'px';
      lm.lines.slice(0,2).forEach((ln,k)=>{
        const ts=document.createElementNS(RNS,'tspan');
        ts.setAttribute('x',x);ts.setAttribute('y',y+lm.lineOff+k*(lm.fs+3));
        ts.textContent=ln;tx.appendChild(ts);
      });
      grp.appendChild(tx);
    }
    built[i]=grp;
  });
  /* Ajout DOM : idx N-1 → 0, pour que le 1er segment (idx 0) soit le dernier
     enfant = le plus au-dessus dans le paquet. */
  for(let i=built.length-1;i>=0;i--)g.appendChild(built[i]);
  return g;
}
function rUpdateCenter(L0){
  let c=document.getElementById('pie-center');
  if(!c){
    c=document.createElementNS(RNS,'g');
    c.id='pie-center';c.setAttribute('class','center');c.setAttribute('role','button');c.setAttribute('tabindex','0');
    c.appendChild(Object.assign(document.createElementNS(RNS,'title'),{textContent:t('home.closeMenu')}));
    c.appendChild(document.createElementNS(RNS,'circle'));
    /* BabelGrade mark, shown in the empty centre (no level-0 verb selected) */
    const im=document.createElementNS(RNS,'image');
    im.id='pie-center-logo';im.setAttribute('href','/static/logo-square.svg');
    im.setAttribute('alt','');im.setAttribute('class','center-logo');
    c.appendChild(im);
    const tx=document.createElementNS(RNS,'text');
    tx.setAttribute('class','em');tx.setAttribute('text-anchor','middle');
    c.appendChild(tx);
    RST.svg.appendChild(c);
  }
  c.querySelector('title').textContent=t('home.closeMenu');
  c.querySelector('circle').setAttribute('r',RST.C-2);
  const tx=c.querySelector('text');
  tx.setAttribute('y',RST.C*0.3);
  tx.style.fontSize=Math.round(RST.C*0.78)+'px';
  const img=c.querySelector('#pie-center-logo');
  /* 2026-10-29: no pre-selected verb → the centre shows the BabelGrade mark
     (the circle is still the "close menu" control); a selected verb shows its
     glyph as before. */
  if(L0.sel!=null){
    tx.textContent=L0.items[L0.sel].ico;
    if(img)img.setAttribute('opacity','0');
    c.setAttribute('aria-label',t(L0.items[L0.sel].i18n));
  }else{
    tx.textContent='';
    if(img){
      const s=Math.round((RST.C-2)*1.7);
      img.setAttribute('width',s);img.setAttribute('height',s);
      img.setAttribute('x',-s/2);img.setAttribute('y',-s/2);
      img.setAttribute('opacity','1');
    }
    c.setAttribute('aria-label',t('home.closeMenu'));
  }
}
function rKey(L){return L.items.map(i=>i.id).join('|')+':'+L.span.map(n=>n.toFixed(1)).join(',');}
function rRender(){
  const levels=rChain();
  const svg=rEnsureSvg();
  const active=levels.length-1;
  const live=[...svg.querySelectorAll('g.crown:not([data-exit])')];
  let activeG=null;
  levels.forEach(L=>{
    const key=rKey(L);
    /* Cycle de la MÊME couronne (molette sur le niveau actif, bascule de
       verbe à même items) : mise à jour EN PLACE, pas de reconstruction,
       pas de re-déclenchement de l'animation d'entrée. */
    const existing=live.find(gel=>gel.dataset.key===key&&+gel.dataset.lv===L.level);
    if(existing){
      /* Ordre DOM inversé (idx 0 en dernier) → on lit l'index via dataset.idx. */
      existing.querySelectorAll('.sector').forEach(sec=>{
        const i=+sec.dataset.idx;
        sec.classList.toggle('selected',active===L.level&&i===L.sel);
        sec.classList.toggle('sel-inner',active!==L.level&&i===L.sel);
        sec.tabIndex=(active===L.level&&i===L.sel)?0:-1;
        /* aria-selected reflects THIS level's selection (i===L.sel) even when
           this level is not the active one (e.g. L0 verb selected, L1 active). */
        sec.setAttribute('aria-selected',i===L.sel?'true':'false');   /* V2-A5 */
      });
      if(L.level===active)activeG=existing;
      return;
    }
    /* Changement de sous-menu : l'ancienne couronne de ce niveau se referme
       en éventail (g-exit), la nouvelle s'ouvre (g-enter), en parallèle.
       L'ID stable rg-N reste sur la couronne ACTIVE (l'ancienne perd le
       sien) : #rg-N pointe toujours sur la couronne courante. */
    const old=live.find(gel=>+gel.dataset.lv===L.level);
    if(old){
      old.dataset.exit='1';
      old.removeAttribute('id');
      old.classList.remove('g-enter');
      old.classList.add('g-exit');
      old.querySelectorAll('.sector').forEach(s=>s.tabIndex=-1);
      /* retrait au terme de la sortie (dernière carte : délai max + durée) */
      const nOld=old.querySelectorAll('.sector').length;
      setTimeout(()=>old.remove(),45*(nOld-1)+300+30);
    }
    const g=rBuildLevel(L,active===L.level);
    g.setAttribute('id','rg-'+L.level);
    if(active===L.level)g.setAttribute('role','menu');   /* V2-A5 */
    g.classList.add('g-enter');
    svg.appendChild(g);
    if(L.level===active)activeG=g;
  });
  rUpdateCenter(levels[0]);
  activeG?.querySelector('.sector.selected')?.focus({preventScroll:true});
}
function openMenu(){
  /* home opens the radial menu by default (2026-10-27) */
  if(RST.open)return;
  const vh=$('#view-home');if(!vh||vh.classList.contains('hide'))return;
  const a=$('#home-anchor');if(!a)return;
  const r=a.getBoundingClientRect();
  RST.cx=r.left+r.width/2;RST.cy=r.top+r.height/2;
  RST.open=true;RST.sel=[null];   /* 2026-10-29: no pre-selected verb */
  rEnsureSvg();
  const w=$('#pie-wrap');
  w.classList.add('open');w.setAttribute('aria-hidden','false');
  $('#home-reopen').classList.add('hide');
  rRender();
  /* V2-A5: move keyboard focus into the menu (the centre is the entry point). */
  requestAnimationFrame(()=>{const cc=document.getElementById('pie-center');if(cc)cc.focus();});
}
function pieClose(){
  if(!RST.open)return;
  RST.open=false;
  const svg=RST.svg;
  if(svg){svg.classList.add('closing');setTimeout(()=>svg.remove(),190);}
  RST.svg=null;RST.sel=[null];
  const w=$('#pie-wrap');
  w.classList.remove('open');w.setAttribute('aria-hidden','true');
  $('#home-reopen').classList.remove('hide');
  /* V2-A5: keyboard focus back on the reopen pill (now visible). */
  const rp=$('#home-reopen');if(rp)rp.focus();
}
function rCycle(d){
  const levels=rChain();
  const sel0=levels[0].sel;
  const n0=levels[0].items.length;
  const active=levels.length-1;
  const sel1=(active>=1)?levels[active].sel:null;
  const sub=(sel0!=null)?RADIAL_MENU[sel0].sub:null;
  const n1=sub?sub.length:0;
  /* Navigation en CURSEUR LINÉAIRE UNIQUE (tibo 2026-11-24) : le curseur
     parcourt les feuilles dans l'ordre — verbe → ses items → verbe suivant
     + 1er item… — et rétrograde symétriquement. Cela résout le bug de
     l'ancien rCycle : une fois dans le sous-menu, les flèches cycler
     seulement les items L1 et ne montaient jamais au verbe suivant →
     on était coincé. S(v) (verbe sans item, atteint au clic) : ↓→S(v,0),
     ↑→S(v-1, dernier). Le P8 reste respecté : 1er appui = verbe +
     sous-couronne (sans item), 2e appui = 1er item. */
  if(d>=0){
    /* FORWARD : rien→S(0) ; S(v)→S(v,0) ; S(v,i)→S(v,i+1) ; au dernier
       item S(v,dernier)→S(v+1,0) (verbe suivant + 1er item). */
    if(sel0==null)       RST.sel=[0,null];
    else if(sel1==null)  RST.sel=[sel0,0];
    else if(sel1<n1-1)   RST.sel=[sel0,sel1+1];
    else                 RST.sel=[(sel0+1)%n0,0];
  }else{
    /* BACKWARD : rien→S(N-1) ; S(v)→S(v-1,dernier) ; S(v,i)→S(v,i-1) ;
       au 1er item S(v,0)→S(v-1,dernier) (verbe précédent + dernier item). */
    if(sel0==null){ RST.sel=[n0-1,null]; }
    else{
      const prev=(sel0-1+n0)%n0;
      if(sel1==null)  RST.sel=[prev,RADIAL_MENU[prev].sub.length-1];
      else if(sel1>0) RST.sel=[sel0,sel1-1];
      else            RST.sel=[prev,RADIAL_MENU[prev].sub.length-1];
    }
  }
  rRender();
}
function rPick(level,i){
  const L=rChain().find(x=>x.level===level);
  if(!L)return;
  const it=L.items[i];
  if(it.sub){RST.sel[level]=i;RST.sel=RST.sel.slice(0,level+1);rRender();}
  else{pieClose();it.go();}
}
function rExecute(){
  const levels=rChain();
  const A=levels[levels.length-1];
  if(A.sel==null)return;   /* rien de sélectionné sur le niveau actif : Enter est inerte */
  const it=A.items[A.sel];
  pieClose();
  it.go();
}
function radialRefreshI18n(){   /* called from applyI18n() when the menu is open */
  if(!(RST.open&&RST.svg))return;
  RST.svg.querySelectorAll('g[id^="rg-"]').forEach(g=>g.remove());
  const c=document.getElementById('pie-center');if(c)c.remove();
  rRender();
}
$('#pie-backdrop').addEventListener('click',pieClose);
$('#pie-wrap').addEventListener('wheel',e=>{
  if(!RST.open)return;e.preventDefault();
  rCycle(e.deltaY>0?1:-1);
},{passive:false});
document.addEventListener('keydown',e=>{
  if(!RST.open)return;
  if(e.key==='Escape'){e.preventDefault();pieClose();}
  else if(e.key==='ArrowRight'||e.key==='ArrowDown'){e.preventDefault();rCycle(1);}
  else if(e.key==='ArrowLeft'||e.key==='ArrowUp'){e.preventDefault();rCycle(-1);}
  else if(e.key==='Enter'||e.key===' '){e.preventDefault();rExecute();}
});
$('#pie-stage').addEventListener('click',e=>{
  if(!RST.open)return;
  const sec=e.target.closest('.sector');
  if(sec){
    const g=sec.closest('g.crown');
    rPick(+g.dataset.lv,+sec.dataset.idx);
    return;
  }
  if(e.target.closest('#pie-center'))pieClose();
});
let rResizeT;
window.addEventListener('resize',()=>{
  if(!RST.open)return;clearTimeout(rResizeT);
  rResizeT=setTimeout(()=>{
    if(!RST.open)return;
    /* Re-measure the anchor: #home-center's height is vh-based, so a viewport
       resize MOVES the anchor — re-centre on it (same as openMenu) before
       the re-render, else the crowns stay stuck on the old centre. */
    const a=$('#home-anchor');
    if(a){const r=a.getBoundingClientRect();RST.cx=r.left+r.width/2;RST.cy=r.top+r.height/2;}
    RST.svg.remove();RST.svg=null;
    rRender();
  },150);
});
$('#home-advanced').addEventListener('click',()=>navGo('assignments',null,{scroll:true}));
$('#hdr-home').addEventListener('click',()=>navGo('home',null,{scroll:true}));
$('#home-reopen').addEventListener('click',openMenu);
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
    throw new Error(msg||('HTTP '+r.status));}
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
  for(const classe of ['premiere','terminale'])for(const track of ['LVA','LVB']){
    const key=modalite+'|'+classe+'|'+track;
    if(window.__NB[key])continue;
    try{window.__NB[key]=await api(`/api/note-bands?modalite=${modalite}&classe=${classe}&track=${track}`);}catch(e){}
  }
}
/* bands are on the printed 0–20 note scale; find the band containing a note
   (notes may carry halves, e.g. 5.5 — round to the nearest integer band). */
function note20BandLevel(nb,note){
  if(!nb||!(nb.bands||[]).length||note==null||isNaN(note))return null;
  const v=Math.round(+note);
  for(const b of nb.bands){
    if(v<(b.from!=null?b.from:0))continue;
    if(b.to!=null && v>b.to)continue;
    return {level:b.label,b};
  }
  return {level:'?',b:nb.bands[nb.bands.length-1]};
}
function attRecompute(breakdown,modalite){
  const th=(ATT_THRESH[modalite]||ATT_THRESH.expression);
  const order=[...CEFR_ORDER];
  let score=0,unmapped=[];
  (breakdown||[]).forEach(b=>{
    const lv=(b.level_norm||b.level||'').trim();
    if(PTS[lv]!=null) score+=PTS[lv]; else unmapped.push(b.criterion||'?');
  });
  let att='—';
  if(unmapped.length===0) for(const L of order.reverse()) if(score>=th[L]){att=L;break;}
  return {score,att,unmapped};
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
  // 1) score + level + unmapped from the live level selects
  // (point 5: only .att-main-row rows hold a .att-lvl; the inline
  //  .att-detail-row evidence rows are filtered out)
  const rows=[...card.querySelectorAll('.att-table tbody tr.att-main-row')].map(tr=>{
    const sel=tr.querySelector('.att-lvl'),pts=tr.querySelector('.att-pts'),
          pill=tr.querySelector('.att-lvl-pill');
    const lv=sel?sel.value:'';
    if(pts)pts.textContent=(PTS[lv]!=null)?PTS[lv]:'—';
    // P2 mobile: the tappable pill mirrors the select (hidden on mobile),
    // so any edit — select, sheet, eval mode — keeps both in sync.
    if(pill)pill.innerHTML=(lv?levelPill(lv):'<span class="muted">—</span>')+'<span class="lv-tap">✎</span>';
    return {level_norm:lv,criterion:critKey(tr)};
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
  if(warnEl){
    if(r.unmapped.length){warnEl.style.display='';warnEl.textContent=t('rep.unmapped')+r.unmapped.join(', ');}
    else warnEl.style.display='none';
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
    const on=note!=null&&note>=b.from&&note<(b.to!=null?b.to+1:Infinity);
    const lbl=b.label?esc(b.label):'—';
    const star=b.verified?'':'*';
    return `<span class="n20-chip${on?' on':''}" title="${fmt(b)} ${esc(t('rub.convPts'))}"><span class="rng">${fmt(b)}</span><b class="lvl">${lbl}${star}</b></span>`;
  }).join('');
  if(bb)bb.innerHTML=`<div class="n20-chips"><span class="muted" style="font-size:11.5px;margin:0 0 4px">${t('rub.convPts')}</span><div class="n20-chips-row">${cells}</div></div>`;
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
/* ---------------- nav (back-button aware, 2026-10-12) ----------------
   Every app screen owns a history entry (hash #assignments, #history/42,
   #evaluator, #students/7 …) so the BROWSER back/forward button walks the
   app's screen stack instead of leaving the app. Rules:
   - navGo()        = programmatic navigation → pushState (or replace/shortcuts)
   - closeXxx()     = close a pushed screen  → replaceState the stack top
   - popstate       = user back/forward      → apply event.state, never push
   - hashchange     = user typed a hash      → parse, apply, never push
   NAV_HISTORY mirrors the browser's in-app entries (boot entry = index 0). */
function isNavView(v){return v==='home'||v==='assignments'||v==='history'||v==='rubrics'||v==='students'||v==='jobs';}
function navHashOf(e){return '#'+e.view+(e.sub!=null?'/'+e.sub:'');}
function navEntriesEqual(a,b){return a&&b&&a.view===b.view&&String(a.sub??'')===String(b.sub??'');}
let NAV_HISTORY=[];
let _navFromPop=false;    // popstate handled the transition; skip the matching hashchange
let _navReconcilePending=false; // set by back/forward so loadHistory reconciles the detail

function navApplyView(view,sub,opts){
  opts=opts||{};
  /* 2026-11-29: leaving the roster import page via ANY navigation (nav bar,
     radial, back) aborts the in-flight extraction — the old modal closed the
     same way. An already-extracted draft is kept for re-entry (no cancel). */
  if(view!=='roster'&&!$('#view-roster').classList.contains('hide'))_rosterAbort();
  document.body.classList.remove('home-active');   /* home-only header trims; home branch re-adds */
  pieClose();   /* radial v3: the home radial menu never overlays another view
                    (the home branch below re-opens it via rAF after layout). */
  if(view==='home'){
    /* home = the simplified start screen (boot default, 2026-10-27): not a nav
       tab, like the evaluator — no .on highlight, no loader. The tab bar
       itself is hidden here too (the ONLY minimal-chrome screen).
       2026-10-27 radial v3: the radial menu OPENS BY DEFAULT on home
       (rAF so the anchor's layout is settled first). */
    pieClose();
    $$('.wrap > section').forEach(v=>v.classList.add('hide'));
    $('#view-home').classList.remove('hide');
    document.body.classList.add('home-active');   /* header trims (no Evaluate / no Data) — home only */
    $$('#nav button').forEach(x=>x.classList.remove('on'));
    $('#nav').classList.add('hide');
    $('#hdr-home').classList.add('hide');   /* the "◂ Simplified" button is meaningless ON home */
    refreshTblWraps();
    window.scrollTo({top:0});
    requestAnimationFrame(openMenu);
    requestAnimationFrame(syncHdrH);   /* M4: home trims the header → re-measure */
    return;
  }
  if(view==='evaluator'){_evaluatorEnter();requestAnimationFrame(syncHdrH);return;}
  /* roster import (2026-11-29: modal -> page): like the evaluator, an
     action view with the global header; _rosterEnter owns the section swap. */
  if(view==='roster'){_rosterEnter();requestAnimationFrame(syncHdrH);return;}
  /* ststats: with a pending id, open that student's charts; without one, keep
     whatever is cached, else go home. openStudentStats() does the section
     swap itself (hides all .wrap sections) — same contract as the history
     loaders below. (BUG 2026-10-15: this used to `return` early expecting the
     CALLER of navGo to open the view — but the row click and back/forward
     only go through navApplyView, so the 📈 button was a no-op: hash
     updated, view never shown.) */
  if(view==='ststats'){if(sub!=null)openStudentStats(sub);else _ststatsEnter();return;}
  if(!isNavView(view))return;
  sub=null;                            // sub only makes sense for evaluator/ststats
  const sec=$('#view-'+view);if(!sec)return;
  $$('.wrap > section').forEach(v=>v.classList.add('hide'));
  sec.classList.remove('hide');
  $('#nav').classList.remove('hide');
  $('#hdr-home').classList.remove('hide');
  $$('#nav button').forEach(x=>x.classList.toggle('on',x.dataset.view===view));
  if(view==='history'){if(opts.reload!==false){_navReconcilePending=true;loadHistory();}}
  else if(view==='students')loadStudents();
  else if(view==='rubrics')loadRubricList();
  else if(view==='assignments')loadAssignments();
  else if(view==='jobs')loadJobs();
  refreshTblWraps();
  requestAnimationFrame(syncHdrH);   /* M4: re-measure header height after the view swap */
}
/* 2026-10-14 P0: entry not found in the in-app stack = the user TYPED the
   hash in the address bar (or opened it in a new tab): adopt it as the new
   "home" for browser back (stack top replaced, not pushed) and open the sub. */
function _navTypedTo(entry){
  if(!entry||!entry.view)return;
  if(!isNavView(entry.view)&&!['evaluator','ststats','roster'].includes(entry.view))return;
  if(entry.view==='home'){
    /* typed #home = go to the simplified start screen (replaces the top). */
    NAV_HISTORY[NAV_HISTORY.length-1]={view:'home',sub:null};
    history.replaceState({view:'home',sub:null},null,'#home');
    navApplyView('home');
    return;
  }
  if(entry.view==='roster'){
    /* the import page is an action view: adopt it as the stack top. */
    NAV_HISTORY[NAV_HISTORY.length-1]={view:'roster',sub:null};
    history.replaceState({view:'roster',sub:null},null,'#roster');
    navApplyView('roster');
    return;
  }
  const wantSub=entry.view==='history'||entry.view==='ststats'?entry.sub:null;
  if(entry.view==='evaluator'){
    NAV_HISTORY[NAV_HISTORY.length-1]={view:'evaluator',sub:null};
    history.replaceState({view:'evaluator',sub:null},null,'#evaluator');
    navApplyView('evaluator');   /* V3 fix 2026-11-24: navApplyView calls pieClose()
      — the old direct _evaluatorEnter() left the home radial menu OPEN over the
      evaluator (backdrop intercepted every click, P1 wizard test). */
    return;
  }
  if(entry.view==='ststats'){
    /* openStudentStats hides all sections + shows its own; back lands on
       the students list (same as a row click, minus the push).
       V3 fix 2026-11-24: pieClose() up front — the old direct openStudentStats()
       left the home radial menu OPEN over the stats view (typed #ststats/189).
       The stack entry stays {students} on purpose: back = the students list. */
    NAV_HISTORY[NAV_HISTORY.length-1]={view:'students',sub:null};
    history.replaceState({view:'ststats',sub:wantSub},null,navHashOf({view:'ststats',sub:wantSub}));
    pieClose();
    if(wantSub!=null)openStudentStats(wantSub);else _ststatsEnter();
    return;
  }
  if(entry.view==='history'&&wantSub!=null)_histPendingAid=+wantSub; // BEFORE navGo: loadHistory() opens it
  /* navGo(replace) swaps the stack top → {view,sub}, replaces the hash and
     runs navApplyView (loadHistory picks _histPendingAid up and clicks the
     row, which early-returns from navGo since cur==target — no double push).
     Unknown sub (bad id): loadHistory finds no row → lands on the list. */
  navGo(entry.view,wantSub,{replace:true});
}
function _evaluatorEnter(){
  /* the evaluator is an ACTION, not a collection: it is no longer a nav tab */
  $$('.wrap > section').forEach(v=>v.classList.add('hide'));
  $('#view-analyze').classList.remove('hide');
  /* round 4: re-entry = form mode again → the sticky plan + mobile CTA band
     come back (a live report inside the view had un-stickened them). */
  $('#view-analyze').classList.remove('report-open');
  $('#nav').classList.remove('hide');
  $('#hdr-home').classList.remove('hide');
  $$('#nav button').forEach(x=>x.classList.remove('on'));
  refreshTblWraps();
  window.scrollTo({top:0});
  wizInit();   /* P1.1: rebind stepper + sync after (re)entry */
}
function _ststatsEnter(){
  /* student stats without a pending id: keep whatever is cached, else go home */
  if(typeof STSTATS_DATA!=='undefined'&&STSTATS_DATA&&STSTATS_SID!=null){
    $$('.wrap > section').forEach(v=>v.classList.add('hide'));
    $('#view-ststats').classList.remove('hide');
    $$('#nav button').forEach(x=>x.classList.toggle('on',x.dataset.view==='students'));
    refreshTblWraps();
  }else $('#nav button[data-view="students"]').click();
}
/* programmatic navigation. opts: {replace, scroll, reload}.
   reload:false = the caller already rendered the list; skip loadHistory(). */
function navGo(view,sub,opts){
  opts=opts||{};
  if(view!=='history'&&view!=='ststats')sub=null;
  const cur=NAV_HISTORY[NAV_HISTORY.length-1];
  if(navEntriesEqual(cur,{view,sub})){if(opts.scroll)window.scrollTo({top:0});return;}
  const target={view,sub};
  /* nearest equal entry ABOVE the top: back-to-same-screen — pop back to it
     (replaceState fires no events → no races with the in-flight flow). */
  let i=NAV_HISTORY.length-2;
  while(i>=0&&!navEntriesEqual(NAV_HISTORY[i],target))i--;
  if(i>=0&&!opts.replace){
    const keep=NAV_HISTORY.slice(0,i+1);
    NAV_HISTORY=keep;
    history.replaceState(target,null,navHashOf(target));
    navApplyView(view,sub,opts);
    if(opts.scroll)window.scrollTo({top:0});
    return;
  }
  const h=navHashOf(target);
  if(opts.replace){
    NAV_HISTORY[NAV_HISTORY.length-1]=target;
    history.replaceState(target,null,h);
    navApplyView(view,sub,opts);
  }else{
    NAV_HISTORY.push(target);
    history.pushState(target,null,h);
    navApplyView(view,sub,opts);
  }
  if(opts.scroll)window.scrollTo({top:0});
}
/* user pressed back/forward (popstate) OR typed a hash (hashchange):
   apply the target entry, trim the forward branch. NEVER pushes. */
function _navUserTo(entry){
  if(!entry||!entry.view)return;
  if(!isNavView(entry.view)&&!['evaluator','ststats','roster'].includes(entry.view))return;
  let i=NAV_HISTORY.length-1;
  while(i>=0&&!navEntriesEqual(NAV_HISTORY[i],entry))i--;
  if(i<0){_navTypedTo(entry);return;}   // 2026-10-14 P0: not in stack = typed address
  NAV_HISTORY=NAV_HISTORY.slice(0,i+1);
  navApplyView(entry.view,entry.sub);
}
function _navParseHash(){
  const m=location.hash.replace(/^#/,'');if(!m)return null;
  const [v,s]=m.split('/');
  const okV=isNavView(v)||['evaluator','ststats','roster'].includes(v);
  if(!okV)return null;
  const entry={view:v,sub:(v==='history'||v==='ststats')?(s||null):null};
  return entry;
}
window.addEventListener('popstate',e=>{
  /* Mode Évaluation is a screen-level overlay: a browser back/forward while it
     is open must NOT navigate the app behind it — the old behaviour let the
     detail close underneath and stranded the overlay on top ("the X seems to
     go back", tibo 2026-10-15). Re-push the current entry to consume the
     press (pushState fires no events, so hash + screen stay in sync): clean
     session → the press closed the overlay (it was the top step); dirty
     session → it shows the exit bar (save / discard / keep). */
  if(EVAL&&EVAL.open){
    const top=NAV_HISTORY[NAV_HISTORY.length-1]||{view:'history',sub:null};
    history.pushState(top,null,navHashOf(top));
    if(evDirty()){EVAL.exitPending=true;evExitBar(true);}
    else evalClose();
    return;
  }
  /* only APP entries (an object with .view) are real back/forward moves.
     2026-10-14 P0 root cause: Chromium fires a popstate with state=null
     BEFORE the hashchange when the user TYPED a hash in the address bar —
     the old code applied a default {assignments} entry there and set the
     flag that swallowed the hashchange, so typed deep links did nothing.
     Null state = leave the navigation to the hashchange handler. */
  if(!e.state||!e.state.view)return;
  _navFromPop=true;
  _navUserTo(e.state);
});
window.addEventListener('hashchange',()=>{
  const fromPop=_navFromPop;_navFromPop=false;
  /* empty hash (cleared) falls back to home, the boot default (2026-10-27) */
  const e=_navParseHash()||{view:'home',sub:null};
  /* back/forward: the popstate handler already applied the entry — skip the
     double apply when the stack top matches the hash. Typed address-bar
     hashes fall through and navigate (in-stack trim, or _navTypedTo). */
  if(fromPop&&navEntriesEqual(NAV_HISTORY[NAV_HISTORY.length-1],e))return;
  _navUserTo(e);
});
$('#nav').addEventListener('click',e=>{
  const b=e.target.closest('button[data-view]');if(!b)return;
  navGo(b.dataset.view,null,{scroll:true});
  navSheetClose();   /* 2026-11-29: picking a destination closes the sheet */
});
/* 2026-11-29 (tibo): mobile ☰ button + bottom sheet replaces the 93px band.
   Desktop (≥761px) the FAB/backdrop are display:none, so these are inert
   there. #nav.open = sheet visible; #nav-sheet-bd = dimmer. The .on class is
   the active view (already set by navApplyView). */
function navSheetOpen(){
  if(matchMedia('(max-width:760px)').matches===false)return;
  const bd=$('#nav-sheet-bd');
  $('#nav').classList.add('open');
  if(bd)bd.classList.add('show');
  const fab=$('#nav-fab');if(fab)fab.setAttribute('aria-expanded','true');
  const c=$('#nav-sheet-close');if(c)c.focus();
}
function navSheetClose(){
  const bd=$('#nav-sheet-bd');
  $('#nav').classList.remove('open');
  if(bd)bd.classList.remove('show');
  const fab=$('#nav-fab');if(fab)fab.setAttribute('aria-expanded','false');
}
(function initNavSheet(){
  const fab=$('#nav-fab');if(!fab)return;
  fab.addEventListener('click',()=>{
    if($('#nav').classList.contains('open'))navSheetClose();else navSheetOpen();
  });
  const bd=$('#nav-sheet-bd');if(bd)bd.addEventListener('click',navSheetClose);
  const c=$('#nav-sheet-close');if(c)c.addEventListener('click',navSheetClose);
  document.addEventListener('keydown',e=>{
    if(e.key==='Escape'&&$('#nav').classList.contains('open'))navSheetClose();
  });
})();

/* keep the Evaluations detail open/closed in lock-step with the stack top.
   Run after the history list is (re)rendered: top.sub==null → the detail is
   closed; top.sub=<aid> → the detail for that analysis is open. This is what
   makes browser back/forward land correctly on the list or on the detail. */
function navReconcileHistoryDetail(){
  const top=NAV_HISTORY[NAV_HISTORY.length-1];
  if(!top||top.view!=='history')return;
  /* top.sub is the ANALYSIS id; the open detail is keyed by HIST_SEL._aid */
  const openAid=HIST_SEL?HIST_SEL._aid:null;
  if(top.sub==null){
    if(openAid)_closeHistDetail();          // landed on the list → close detail
  }else if(String(openAid)!==String(top.sub)){
    /* landed on a specific detail (deep link / back/forward): open it the
       same way a row click does. */
    const el=document.querySelector(`#hist [data-aid="${top.sub}"]`)
      ||document.querySelector(`#hist-cards [data-aid="${top.sub}"]`);
    if(el)el.click();
  }
}

/* ---------------- confirm dialog (delete / purge, cascade checkbox) --- */
function confirmDialog({title,msg,okLabel='Delete',cascade=true}){
  return new Promise(resolve=>{
    _confirmResolve=resolve;
    $('#confirm-title').textContent=title;
    $('#confirm-msg').textContent=msg;
    $('#confirm-ok').textContent=okLabel;
    $('#confirm-cascade').checked=cascade;
    $('#confirm-overlay').classList.remove('hide');
    $('#confirm-cascade').focus();
  });
}
function confirmCascade(){return $('#confirm-cascade').checked;}
function _closeConfirm(v){
  $('#confirm-overlay').classList.add('hide');
  const r=_confirmResolve;_confirmResolve=null;
  if(r)r(v);
}
$('#confirm-cancel').onclick=()=>_closeConfirm(false);
$('#confirm-ok').onclick=()=>_closeConfirm(true);
$('#confirm-overlay').addEventListener('click',e=>{
  if(e.target===e.currentTarget)_closeConfirm(false);});
document.addEventListener('keydown',e=>{
  if(e.key==='Escape'&&!$('#confirm-overlay').classList.contains('hide'))_closeConfirm(false);});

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
  if(act==='export'){window.open('/api/students/csv','_blank');return;}
  if(act==='import'){$('#menu-import-file').click();return;}
  if(act==='purge'){openStudentPurge();return;}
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
/* ---- Roster photo import (2026-11-08): one modal, 3 steps
   (upload -> extracting (SSE follow of the roster_import job) -> review ->
   commit). Mirrors the stat-ai follow pattern: POST enqueues, then
   GET /api/jobs/{id}/events until done; the DRAFT is re-fetched from
   GET /api/students/import-photos/{id} (single source of truth: the job
   row's result). NOTHING is created until the teacher commits. */
const ROSTER={files:[],jobId:null,ctrl:null,draft:null};
function rosterSetStep(n){
  ['roster-step-upload','roster-step-run','roster-step-review'].forEach((id,i)=>{
    $('#'+id).classList.toggle('hide',i+1!==n);});
}
/* 2026-11-29 (tibo): the import is a PROPER PAGE (#view-roster), not a modal —
   it navigates like the evaluator (navGo/navApplyView), so the global header
   (logo + language + profile) stays visible. Entry = navGo('roster');
   exit = #roster-back / browser back / any other navigation, which aborts an
   in-flight extraction (same contract as the old modal close). */
function _rosterReset(){
  ROSTER.files=[];ROSTER.jobId=null;ROSTER.draft=null;ROSTER.ctrl=null;
  $('#roster-thumbs').innerHTML='';$('#roster-classcode').value='';
  $('#roster-runbox').textContent='';
  rosterSetStep(1);
}
function _rosterEnter(){
  _rosterBackPending=false;
  /* re-entry after leaving with an extracted draft (job done — _rosterAbort
     never cancels a job whose draft is in hand): restore step 3 from the
     in-memory draft instead of re-running the extraction. */
  const restore=ROSTER.jobId!=null&&ROSTER.draft!=null;
  if(!restore)_rosterReset();
  $$('.wrap > section').forEach(v=>v.classList.add('hide'));
  $('#view-roster').classList.remove('hide');
  $('#nav').classList.remove('hide');
  $('#hdr-home').classList.remove('hide');
  $$('#nav button').forEach(x=>x.classList.remove('on'));
  refreshTblWraps();
  window.scrollTo({top:0});
  if(restore){rosterRenderDraft(ROSTER.draft);rosterSetStep(3);}
}
/* Abort the in-flight extraction (SSE stream + the roster_import job) without
   navigating. A draft already in hand (step 3) is NEVER cancelled. */
function _rosterAbort(){
  if(ROSTER.ctrl){try{ROSTER.ctrl.abort()}catch(_){}}
  ROSTER.ctrl=null;
  if(ROSTER.jobId!=null&&ROSTER.draft==null)
    api('/api/jobs/'+ROSTER.jobId+'/cancel',{method:'POST'}).catch(()=>{});
  ROSTER.jobId=null;
}
let _rosterBackPending=false;
function closeRosterView(){
  /* return from the page: abort, then the REAL browser back (lands on
     whatever view we came from: the home radial or the Students list). */
  if(_rosterBackPending)return;
  _rosterBackPending=true;
  _rosterAbort();
  if(NAV_HISTORY.length<=1){navGo('home',{replace:true});return;}
  history.back();
}
$('#s-import-photos').onclick=()=>navGo('roster',null,{scroll:true});
$('#roster-back').onclick=closeRosterView;
$('#roster-back2').onclick=closeRosterView;
document.addEventListener('keydown',e=>{
  if(e.key==='Escape'&&!$('#view-roster').classList.contains('hide'))closeRosterView();});
/* photo picker + drag&drop */
$('#roster-drop').onclick=()=>$('#roster-file').click();
['dragover','dragenter'].forEach(ev=>$('#roster-drop').addEventListener(ev,e=>{
  e.preventDefault();$('#roster-drop').classList.add('over');}));
['dragleave','drop'].forEach(ev=>$('#roster-drop').addEventListener(ev,e=>{
  e.preventDefault();$('#roster-drop').classList.remove('over');}));
$('#roster-drop').addEventListener('drop',e=>{
  rosterAddFiles([...(e.dataTransfer?.files||[])].filter(f=>f.type.startsWith('image/')));});
$('#roster-file').onchange=()=>{
  rosterAddFiles([...$('#roster-file').files]);$('#roster-file').value='';};
function rosterAddFiles(files){
  for(const f of files){
    if(ROSTER.files.length>=10){toast('⚠ '+t('roster.tooMany'));break;}
    ROSTER.files.push(f);
  }
  renderRosterThumbs();
}
function renderRosterThumbs(){
  const box=$('#roster-thumbs');box.innerHTML='';
  ROSTER.files.forEach((f,i)=>{
    const d=document.createElement('div');d.className='r-photo';
    d.innerHTML=`<img alt="" src="${URL.createObjectURL(f)}"><button type="button" class="r-photo-x" title="✕" aria-label="${esc(t('a11y.removePhoto'))}">×</</button>`;
    d.querySelector('.r-photo-x').onclick=()=>{ROSTER.files.splice(i,1);renderRosterThumbs();};
    box.appendChild(d);
  });
}
/* step 1 -> 2: enqueue the extraction job, then follow its SSE */
$('#roster-go').onclick=async()=>{
  if(!ROSTER.files.length){toast('⚠ '+t('roster.noPhotos'));return;}
  const fd=new FormData();
  ROSTER.files.forEach(f=>fd.append('photos',f));
  fd.append('class_code',$('#roster-classcode').value.trim());
  fd.append('ui_language',LANG);
  try{
    const h=await api('/api/students/import-photos',{method:'POST',body:fd});
    ROSTER.jobId=h.job_id;rosterSetStep(2);rosterFollow(h.job_id);
  }catch(e){toast('⚠ '+e.message);}
};
function rosterFollow(jobId){
  const ctrl=new AbortController();ROSTER.ctrl=ctrl;
  const box=$('#roster-runbox');
  box.textContent='… ';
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
          if(ev==='token'){box.textContent+=d.t;box.scrollTop=box.scrollHeight;}
          else if(ev==='done'||ev==='cancelled'||ev==='error'){
            ROSTER.ctrl=null;
            if(ev==='done')rosterLoadDraft(jobId);
            else if(ev==='cancelled'){rosterSetStep(1);toast(t('roster.cancelled'));}
            else{rosterSetStep(1);toast('⚠ '+(d.error||t('roster.error')));}
            return;
          }
        }
        step();}).catch(e=>{
          if(e.name!=='AbortError'){box.textContent='✕ '+e.message;}
        });})();
    })
    .catch(e=>{if(e.name!=='AbortError')box.textContent='✕ '+e.message;});
}
$('#roster-cancel').onclick=()=>{
  if(ROSTER.jobId!=null)api('/api/jobs/'+ROSTER.jobId+'/cancel',{method:'POST'}).catch(()=>{});};
/* step 2 -> 3: fetch the draft (job result) and render the editable table */
async function rosterLoadDraft(jobId){
  try{
    const r=await api('/api/students/import-photos/'+jobId);
    if(!r.draft){toast('⚠ '+t('roster.error'));rosterSetStep(1);return;}
    ROSTER.draft=r.draft;
    rosterRenderDraft(r.draft);
    rosterSetStep(3);
  }catch(e){toast('⚠ '+e.message);rosterSetStep(1);}
}
function rosterRenderDraft(d){
  $('#roster-school').value=d.school_name||'';
  $('#roster-classroom').value=d.class_code_hint||'';
  const tb=$('#roster-tbody');tb.innerHTML='';
  d.students.forEach((s,i)=>{
    const tr=document.createElement('tr');
    tr.innerHTML=`<td><input type="checkbox" checked data-ri="${i}"></td>
        <td><input type="text" data-rf="${i}" value=""></td>
        <td><input type="text" data-rl="${i}" value=""></td>`;
    tr.querySelector('[data-rf]').value=s.first_name||'';
    tr.querySelector('[data-rl]').value=s.last_name||'';
    tr.querySelector('input[type=checkbox]').onchange=e=>tr.classList.toggle('off',!e.target.checked);
    tb.appendChild(tr);
  });
  const w=d.warnings||[];
  $('#roster-warns').innerHTML=w.length
    ? w.map(x=>`⚠ ${esc(x)}`).join('<br>') : '';
  rosterUpdateCommit();
}
function rosterUpdateCommit(){
  const n=[...$('#roster-tbody').querySelectorAll('input[type=checkbox]')]
    .filter(c=>c.checked).length;
  $('#roster-commit').textContent=t('roster.commit').replace('{n}',n);
  $('#roster-commit').disabled=n===0;
}
$('#roster-tbody').addEventListener('input',rosterUpdateCommit);
$('#roster-tbody').addEventListener('change',rosterUpdateCommit);
/* step 3 -> commit: upsert the reviewed roster, then back to the list */
$('#roster-commit').onclick=async()=>{
  const rows=[...$('#roster-tbody').querySelectorAll('tr')].map(tr=>({
    first_name:tr.querySelector('[data-rf]').value.trim(),
    last_name:tr.querySelector('[data-rl]').value.trim(),
    include:tr.querySelector('input[type=checkbox]').checked}));
  const body={school_name:$('#roster-school').value.trim(),
    classroom:$('#roster-classroom').value.trim(),students:rows};
  $('#roster-commit').disabled=true;
  try{
    const r=await api(`/api/students/import-photos/${ROSTER.jobId}/commit`,
      {method:'POST',body:JSON.stringify(body)});
    const sk=r.skipped&&r.skipped.length
      ? t('roster.doneSkipped').replace('{n}',r.skipped.length):'';
    toast('✓ '+t('roster.done').replace('{created}',r.created)
      .replace('{updated}',r.updated).replace('{skipped}',sk),6000);
    ROSTER.jobId=null;ROSTER.draft=null;closeRosterView();
    loadStudents();
  }catch(e){toast('⚠ '+e.message);$('#roster-commit').disabled=false;}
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
const ASG_TYPEVAL={skill:'',kind:''};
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
    return `<tr>
      <td><b>${esc(x.name)}</b>${x.description?` <span class="muted">— ${esc(x.description)}</span>`:''}</td>
      <td>${x.target_level?levelPill(x.target_level):'<span class="muted">—</span>'}</td>
      <td style="white-space:nowrap">${typeCell}</td>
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
  }).join('')||`<tr><td colspan="7" class="muted">${ASSIGNMENTS.length?t('asgn.emptyFiltered'):t('assignments.empty')}</td></tr>`;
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
    :[$('#hist-title'),$('#hist-classroom'),$('#hist-student'),$('#hist-assignment')];
  const c=fields.filter(f=>(f.value||'').trim()!=='').length;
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
    :{box:$('#hist-chips'),fields:[
        {id:'#hist-title',key:'h.title'},
        {id:'#hist-classroom',key:'hist.classroom'},
        {id:'#hist-student',key:'hist.student'},
        {id:'#hist-assignment',key:'hist.assignment'}]};
  const items=spec.fields.map(f=>{
    const el=$(f.id);if(!el)return null;
    const v=(el.value||'').trim();if(!v)return null;
    const disp=(el.tagName==='SELECT')
      ?((el.options[el.selectedIndex]&&el.options[el.selectedIndex].text)||v)
      :v;
    return `<button class="fchip" data-fchip="${f.id}" `
      +`title="${esc(t('fchip.clear').replace('{k}',t(f.key)))}" `
      +`aria-label="${esc(t('fchip.clear').replace('{k}',t(f.key)))}">`
      +`<span class="fchip-l">${esc(t(f.key))}:</span> `
      +`<span class="fchip-v">${esc(disp)}</span> `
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
    el.value='';
    if(view==='asg')renderAssignmentsTable();else loadHistory();
  });
}
_fchipClear('#asg-chips','asg');
_fchipClear('#hist-chips','hist');
_ftlPaint('asg');_ftlPaint('hist');
$('#asg-filter-tgl').onclick=()=>{$('#asg-filters').classList.toggle('hide');_ftlPaint('asg');};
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
  const media=[];
  if(x.instruction_pdf_name)media.push(x.instruction_pdf_name);
  if(x.document_pdf_name)media.push(x.document_pdf_name);
  (x.document_pdf_page_names||[]).forEach(p=>media.push(p));
  (x.instruction_photo_names||[]).forEach(p=>media.push(p));
  (x.document_photo_names||[]).forEach(p=>media.push(p));
  if(x.eval_notes_pdf_name)media.push(x.eval_notes_pdf_name);
  if(x.document_audio_name)media.push(x.document_audio_name);
  if(media.length)body+=`<div class="m-row"><b>Files</b><div style="display:flex;flex-wrap:wrap;gap:8px">${
    media.map(p=>p.endsWith('.mp3')||p.endsWith('.ogg')||p.endsWith('.wav')||p.endsWith('.m4a')||p.endsWith('.aac')||p.endsWith('.flac')
      ?`<a class="res" href="/api/files/${p}" target="_blank" rel="noopener">🎧 ${esc(p)}</a>`
      :`<a href="/api/files/${p}" target="_blank" rel="noopener"><img src="/api/files/${p}" style="width:110px;height:84px;object-fit:cover;border:1px solid var(--line);border-radius:6px;display:block"></a>`
    ).join('')}</div></div>`;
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
}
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
function closeAssignmentDetail(){$('#assignment-detail-overlay').classList.add('hide');TDB=null;}
/* assignment editor modal (create / edit) — shared by "New task", the ✎ row button
   and the "Edit" button inside the details modal */
function openAssignmentEditor(id){
  const ov=$('#assignment-edit-overlay');
  const setv=(sel,val)=>{const el=$(sel);if(el)el.value=val;};
  let instr='',doc='',evaln='';
  if(id!=null){
    const x=ASSIGNMENTS.find(z=>String(z.id)===String(id));
    if(!x)return;
    asgnEditId=x.id;
    $('#asg-name').value=x.name||'';
    $('#asg-target').value=x.target_level||'';
    ASG_TYPEVAL.skill=x.skill||'';
    ASG_TYPEVAL.kind=x.kind||'';
    instr=x.instruction||'';doc=x.document_text||'';evaln=x.eval_notes||'';
    resetAssignmentFileUI();assignmentFileboxesFromAssignment(x);
    $('#asg-edit-note').classList.remove('hide');
    $('#asg-add').textContent=t('assignments.editBtn');
    $('#asg-edit-title').textContent=t('assignments.editTitle');
  }else{
    asgnEditId=null;
    $('#asg-name').value='';$('#asg-target').value='';
    ASG_TYPEVAL.skill='';ASG_TYPEVAL.kind='';
    resetAssignmentFileUI();
    $('#asg-edit-note').classList.add('hide');
    $('#asg-add').textContent=t('assignments.addBtn');
    $('#asg-edit-title').textContent=t('assignments.add');
  }
  /* the mode-field engine created #asg-instruction/#asg-doc/#asg-eval inside
     resetAssignmentFileUI() (via renderEvalMField) — set the text now. */
  setv('#asg-instruction',instr);setv('#asg-doc',doc);setv('#asg-eval',evaln);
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

/* assignments view: add / update
   Point 15 (2026-10-04): in edit mode the fileboxes are NOT locked — each box
   shows the task's CURRENT file (if any) with a × to remove it; dropping a
   new file replaces it. asgnFiles.cur = stored filenames (edit mode only),
   asgnFiles.rm = boxes whose current file was removed by ×. */
const asgnFiles={instrPdf:null,instrPhotos:[],docPdf:null,docAudio:null,docPhotos:[],evalPdf:null,
  cur:{instrPdf:'',instrPhotos:[],docPdf:'',docAudio:'',docPhotos:[],evalPdf:''},rm:{}};
const TBOX_MAP={  // box id -> (asgnFiles store, multipart part, rm flag)
  'asgbox-instr-pdf':['instrPdf','instruction_pdf','rm_instr_pdf'],
  'asgbox-instr-photos':['instrPhotos','instruction_photos','rm_instr_photos'],
  'asgbox-doc-pdf':['docPdf','doc_pdf','rm_doc_pdf'],
  'asgbox-doc-audio':['docAudio','doc_audio','rm_doc_audio'],
  'asgbox-doc-photos':['docPhotos','doc_photos','rm_doc_photos'],
  'asgbox-eval-pdf':['evalPdf','eval_notes_pdf','rm_eval_pdf']
};
/* NOTE: the old .filebox UI (paintAssignmentFileBox) was replaced by the
   mode-field engine panels (2026-10-11); the box ids above are kept ONLY as
   stable keys for asgnFiles.rm + the rm_* multipart flags. */
function paintAssignmentFileCur(){
  /* the mode-field engine panels paint their own "current file" state
     (mPhotoPanel / mSinglePanel read asgnFiles.cur) — re-render in place. */
  if(typeof renderEvalMField==='function')renderEvalMField();
}
function resetAssignmentFileUI(){
  Object.entries(asgnFiles).forEach(([k])=>{
    if(k==='cur'||k==='rm')return;
    asgnFiles[k]=k.endsWith('Pdf')||k==='docAudio'?null:[];
  });
  asgnFiles.cur={instrPdf:'',instrPhotos:[],docPdf:'',docAudio:'',docPhotos:[],evalPdf:''};
  asgnFiles.rm={};
  ['asg-instruction','asg-doc','asg-eval'].forEach(id=>{const el=$('#'+id);if(el)el.value='';});
  if(typeof renderEvalMField==='function')renderEvalMField();
}
/* point 15: paint each task box's CURRENT file (edit mode) from the task row */
function assignmentFileboxesFromAssignment(x){
  asgnFiles.cur={instrPdf:x.instruction_pdf_name||'',
    instrPhotos:x.instruction_photo_names||[],
    docPdf:x.document_pdf_name||'',
    docAudio:x.document_audio_name||'',
    docPhotos:x.document_photo_names||[],
    evalPdf:x.eval_notes_pdf_name||''};
  asgnFiles.rm={};
  paintAssignmentFileCur();
}
$('#asg-add').onclick=async()=>{
  const name=$('#asg-name').value.trim();
  if(!name)return;
  const editingId=asgnEditId;
  const val=id=>{const el=$('#'+id);return el?el.value.trim():'';};
  const fields={name,
    description:'',
    target_level:$('#asg-target').value||'',
    skill:ASG_TYPEVAL.skill||'',
    kind:ASG_TYPEVAL.kind||'',
    instruction:val('asg-instruction'),
    doc_text:val('asg-doc'),
    eval_notes:val('asg-eval')};
  try{
    if(asgnEditId){
      const fd=new FormData();
      Object.entries(fields).forEach(([k,v])=>fd.append(k,v));
      Object.entries(TBOX_MAP).forEach(([id,[,part,rm]])=>{
        const store=TBOX_MAP[id][0];
        const pending=asgnFiles[store];
        const hasPending=pending&&(Array.isArray(pending)?pending.length:!!pending);
        if(hasPending)(Array.isArray(pending)?pending:[pending]).forEach(f=>fd.append(part,f));
        else if(asgnFiles.rm[id]&&!hasPending)fd.append(rm,'true');  // × pressed, no new file
      });
      await api('/api/assignments/'+asgnEditId,{method:'PUT',body:fd});
      asgnEditId=null;$('#asg-add').textContent=t('assignments.addBtn');
      $('#asg-name').value='';$('#asg-target').value='';
      ASG_TYPEVAL.skill='';ASG_TYPEVAL.kind='';
      ['asg-instruction','asg-doc','asg-eval'].forEach(id=>{const el=$('#'+id);if(el)el.value='';});
      resetAssignmentFileUI();$('#asg-edit-note').classList.add('hide');
      toast('✓');
    }else{
      const fd=new FormData();
      Object.entries(fields).forEach(([k,v])=>fd.append(k,v));
      if(asgnFiles.instrPdf)fd.append('instruction_pdf',asgnFiles.instrPdf);
      asgnFiles.instrPhotos.forEach(f=>fd.append('instruction_photos',f));
      if(asgnFiles.docPdf)fd.append('doc_pdf',asgnFiles.docPdf);
      if(asgnFiles.docAudio)fd.append('doc_audio',asgnFiles.docAudio);
      asgnFiles.docPhotos.forEach(f=>fd.append('doc_photos',f));
      if(asgnFiles.evalPdf)fd.append('eval_notes_pdf',asgnFiles.evalPdf);
      const x=await api('/api/assignments',{method:'POST',body:fd});
      $('#asg-name').value='';$('#asg-target').value='';
      ASG_TYPEVAL.skill='';ASG_TYPEVAL.kind='';
      ['asg-instruction','asg-doc','asg-eval'].forEach(id=>{const el=$('#'+id);if(el)el.value='';});
      resetAssignmentFileUI();
      /* await the list refresh BEFORE pointing #assignment at the new row:
         loadAssignments rebuilds the select's options, so setting .value on
         the stale (pre-create) option set silently no-ops. */
      await loadAssignments();loadHistory();closeAssignmentEditor();
      /* new assignment -> straight into the evaluator with it selected */
      $('#assignment').value=String(x.id);syncAssignmentForm();
      goEvaluate();
      return;
    }
    loadAssignments();loadHistory();closeAssignmentEditor();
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
const WIZ_PANELS=['#what-panel','#who-panel','#work-panel','#settings-panel'];
/* 2026-11-28 round 2 (mobile feedback): the open step may now be 0 (every
   panel closed — the chevron is a true toggle), step 1 counts as filled
   when the ad-hoc subject title is entered (Direct mode), and the CTA band
   below the accordion stays hidden (.cta-waiting) until all 4 steps are
   filled. The persisted open step is the ONLY source of truth for which
   panel is open — wizSync no longer force-reopens it (that was the chevron
   bug: every scroll/resize tick re-opened the persisted step). */
function wizStep(){const n=parseInt(localStorage.getItem('babelgrade-wiz-step'),10);
  return(n>=0&&n<=4)?n:1;}
function wizSaveStep(n){try{localStorage.setItem('babelgrade-wiz-step',String(n));}catch(_){}}
function wizFilled(){
  /* Filled = an input that actually feeds the analysis:
     1 a subject selected ("Nouveau sujet" = empty = NOT filled) ·
     2 student or target · 3 work (text/photo or audio) · 4 grid. */
  return[
    $('#assignment').value!=='',
    $('#student').value!==''||effectiveTarget()!=='',
    KIND==='oral'?!!currentAudio:($('#written-text').value.trim()!==''||currenasgnFiles.length>0||!!currentCopyPdf),
    !!$('#rubric').value,
  ];
}
function wizOpen(n,scroll){
  if(n<0)n=0;if(n>4)n=4;   /* n=0 = every panel closed */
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
  const n=wizStep();
  const filled=wizFilled();
  $$('.acc-item').forEach((it,i)=>{
    const on=(i+1)===n;
    it.classList.toggle('open',on);
    it.classList.toggle('cur',on);
    it.classList.toggle('done',filled[i]);
    const hd=it.querySelector('.acc-hd');if(hd)hd.setAttribute('aria-expanded',on?'true':'false');
    const hint=it.querySelector('[data-wz-hint]');
    if(hint)hint.textContent=on?t('wz.of').replace('{a}',String(i+1)).replace('{b}','4'):'';
  });
  /* the CTA band is only useful once the 4 steps are filled — hidden while
     not (.cta-waiting). The run guards stay authoritative either way. */
  const bar=$('#view-analyze .card.an-actions');
  if(bar)bar.classList.toggle('cta-waiting',!filled.every(Boolean));
}
function wizInit(){
  /* accordion headers: click is a TOGGLE (2026-11-28 round 2) — clicking the
     open step closes it (n=0); clicking a closed step opens it. The header
     listeners are delegated, so they survive mode-field re-renders. */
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
    if($('#student').value===''){
      const c=$('#who-panel');c.classList.remove('req-flash');void c.offsetWidth;c.classList.add('req-flash');
      toast(t('an.student'));return;
    }
    wizOpen(3,true);
  };
  $('#work-panel .wz-next').onclick=()=>{
    if(!wizFilled()[2]){
      const c=$('#work-panel');c.classList.remove('req-flash');void c.offsetWidth;c.classList.add('req-flash');
      toast(t(KIND==='oral'?'an.missingAudio':'an.missingWorkWritten'));return;
    }
    wizOpen(4,true);
  };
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
     blocking call. The backend still runs the orientation fix (EXIF +
     deskew) at SUBMIT time, so an unrotated photo is corrected before the
     LLM reads it anyway. Photos that are clearly wrong can be rotated
     manually in the lightbox (↻ 90° steps). */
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
   prev / next / rotate-90°. SELECTION ITSELF IS INSTANT (no blocking
   call) — the user ROTATES A WRONG PHOTO MANUALLY here when needed.
   Each stored File carries `_rot` (0..3, ×90° clockwise applied) and
   `_raw` (the original pixels): every rotation re-renders from the
   ORIGINAL pixels with the total angle, so repeated rotations never
   accumulate JPEG re-encode loss. The backend still runs its EXIF +
   deskew normalization at SUBMIT time as a last-line safety net. */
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
  LBdrag={sx:e.clientX,sy:e.clientY,x0:LBC.x0,y0:LBC.y0,w:LBC.x1-LBC.x0,h:LBC.y1-LBC.y0};
  document.addEventListener('mousemove',lbCropDrag);
  document.addEventListener('mouseup',lbCropDragEnd,{once:true});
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
function lbCropDragEnd(){document.removeEventListener('mousemove',lbCropDrag);LBdrag=null;}
function lbCropStartResize(e){
  if(e.target.classList.contains('lb-ch')===false)return;
  LBresize={ch:e.target.dataset.ch,x0:LBC.x0,y0:LBC.y0,x1:LBC.x1,y1:LBC.y1};
  document.addEventListener('mousemove',lbCropResize);
  document.addEventListener('mouseup',lbCropResizeEnd,{once:true});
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
function lbCropResizeEnd(){document.removeEventListener('mousemove',lbCropResize);LBresize=null;}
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
  frame.addEventListener('mousedown',lbCropStartDrag);
  $$('#lb-croplay .lb-ch').forEach(h=>h.addEventListener('mousedown',lbCropStartResize));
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
  /* card 4 "evaluation settings": what to check in THIS work (text or PDF) */
  renderMField($('#mfield-eval'),{
    id:'eval',labelKey:'an.evalNotes',modes:['text','pdf'],
    textId:'eval-notes',phKey:'ph.evalNotes',rows:3,
    pdfInput:'evalpdf-file',pdfLabel:'an.evalPdf',
    getPDF:()=>currentEvalPdf,setPDF:f=>currentEvalPdf=f,
  });
}
/* "Nouveau sujet" editor fields (assignment-edit modal). Same engine, same
   state store (asgnFiles) + rm flags as the old fileboxes: a new file
   REPLACES the stored one, × REMOVE marks rm_<slot> (edit mode only). */
function renderEvalMField(){
  const rm=m=>{if(m==='photo')asgnFiles.rm['asgbox-instr-photos']=true;
    else if(m==='pdf')asgnFiles.rm['asgbox-instr-pdf']=true;
    else if(m==='text')asgnFiles.rm['asgbox-instr-pdf']=false;};
  renderMField($('#asgmf-instr'),{
    id:'asginstr',labelKey:'assignments.instruction',modes:['photo','pdf','text'],
    textId:'asg-instruction',phKey:'ph.asgnInstr',
    photoInput:'asg-instr-photos',photoLabel:'assignments.instrPhotos',
    pdfInput:'asg-instr-pdf',pdfLabel:'assignments.instrPdf',
    getPhotos:()=>asgnFiles.instrPhotos,setPhotos:a=>asgnFiles.instrPhotos=a,
    getPDF:()=>asgnFiles.instrPdf,setPDF:f=>asgnFiles.instrPdf=f,
    curCount:()=>asgnFiles.cur.instrPhotos.length,
    curName:()=>asgnFiles.cur.instrPdf,
    onClear:rm,
  });
  const rmD=m=>{if(m==='photo')asgnFiles.rm['asgbox-doc-photos']=true;
    else if(m==='pdf')asgnFiles.rm['asgbox-doc-pdf']=true;
    else if(m==='audio')asgnFiles.rm['asgbox-doc-audio']=true;};
  renderMField($('#asgmf-doc'),{
    id:'asgdoc',labelKey:'assignments.doc',modes:['photo','pdf','audio','text'],
    textId:'asg-doc',phKey:'ph.asgnDoc',
    photoInput:'asg-doc-photos',photoLabel:'assignments.docPhotos',
    pdfInput:'asg-doc-pdf',pdfLabel:'assignments.docPdf',
    audioInput:'asg-doc-audio',audioLabel:'assignments.docAudio',
    getPhotos:()=>asgnFiles.docPhotos,setPhotos:a=>asgnFiles.docPhotos=a,
    getPDF:()=>asgnFiles.docPdf,setPDF:f=>asgnFiles.docPdf=f,
    getAudio:()=>asgnFiles.docAudio,setAudio:f=>asgnFiles.docAudio=f,
    curCount:()=>asgnFiles.cur.docPhotos.length,
    curName:()=>asgnFiles.cur.docPdf||asgnFiles.cur.docAudio,
    onClear:rmD,
  });
  renderMField($('#asgmf-eval'),{
    id:'asgeval',labelKey:'assignments.eval',modes:['pdf','text'],
    textId:'asg-eval',phKey:'ph.asgnEval',
    /* (2026-10-11 fix) no `prefill` here: on first render #asg-eval does not
       exist yet (the engine creates it below) — reading its .value crashed
       the whole boot (applyI18n→refreshMFields→renderEvalMField, unhandled
       rejection). The value is preserved across re-renders by renderMField's
       _lastText capture instead. */
    pdfInput:'asg-eval-pdf',pdfLabel:'assignments.evalPdf',
    getPDF:()=>asgnFiles.evalPdf,setPDF:f=>asgnFiles.evalPdf=f,
    curName:()=>asgnFiles.cur.evalPdf,
    onClear:m=>{if(m==='pdf')asgnFiles.rm['asgbox-eval-pdf']=true;},
  });
  /* the engine's textarea inputs need to exist before first paint */
  ['asg-instruction','asg-doc','asg-eval'].forEach(id=>{
    if(!$('#'+id)){
      const ta=document.createElement('textarea');ta.id=id;ta.rows=3;
      ta.style.cssText='width:100%;box-sizing:border-box';
      const host=$(id==='asg-instruction'?'#asgmf-instr':id==='asg-doc'?'#asgmf-doc':'#asgmf-eval');
      if(host)host.appendChild(ta);
    }
  });
}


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
  if(typeof renderEvalMField==='function')renderEvalMField();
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
  if(!rubric)return _reqFlash('#settings-panel','an.chooseRubric');
  /* 2026-11-30 (tibo): the ad-hoc/Direct variant was REMOVED — a subject is now
     REQUIRED (the instruction + document come from the subject row). If none is
     selected, flash step 1 and ask the teacher to create/pick one. */
  if(!selectedAssignment())return _reqFlash('#what-panel','an.pickSubject');
  const fd=new FormData();
  fd.append('kind',KIND);fd.append('rubric_id',rubric);
  fd.append('student_id',$('#student').value||'0');
  fd.append('assignment_id',$('#assignment').value||'0');
  fd.append('language',$('#language').value||'en');
  fd.append('ui_language',LANG);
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
  fd.append('eval_notes',$('#eval-notes').value);
  if(currentEvalPdf)fd.append('eval_notes_pdf',currentEvalPdf);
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
          if(report){renderReport(report);showEvalNotesCard();showAssignmentContextCard();}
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
/* point 9: header chip → back to the Analyze view; work-card back button */
$('#run-chip').addEventListener('click',goEvaluate);
$('#work-back').addEventListener('click',()=>{$('#nav').querySelector('button[data-view="history"]').click();});

/* ---------------- report rendering ---------------- */
function showEvalNotesCard(){
  const R=$('#report');if(!R)return;
  const notes=($('#eval-notes').value||'').trim();
  if(!notes&&!currentEvalPdf)return;
  let card=`<div class="card"><h2>${esc(t('rep.evalUsedFor'))}</h2>`;
  if(notes)card+=`<pre style="white-space:pre-wrap;font-size:14px;margin:0 0 8px">${esc(notes)}</pre>`;
  if(currentEvalPdf)card+=`<div><b>${t('rep.evalPdf')}</b> <span class="muted">${esc(currentEvalPdf.name)}</span></div>`;
  card+=`</div>`;
  R.insertAdjacentHTML('afterbegin',card);
}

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
function copyTextCardHtml(ct,sid){
  if(!sid||!ct)return'';
  const open=(ct.mode==='running'||ct.mode==='none');
  let body='';
  if(ct.mode==='ocr'||ct.mode==='text'){
    const src=ct.mode==='ocr'?t('rep.copyTextOcr'):t('rep.copyTextPasted');
    body=`<div class="copytext-box">${esc(ct.text||'')}</div>`;
    return `<div class="card copytext-card" data-cts="${sid}" data-ct="${ct.mode}">
      <details>
        <summary>${t('rep.copyText')} <span class="pill">${src}</span></summary>
        <div style="margin-top:8px">${body}</div>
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
        card.outerHTML=copyTextCardHtml({mode:'ocr',text:ctTextOfOcr(r.ocr)},sid);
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
  if(!d.parsed||!P){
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
    return;
  }
  const sp=(P.strong_points||[]).map(s=>`
    <li><b>${esc(s.type||'')}</b> ${levelPill(s.level)} ${esc(s.note||'')}
    <div class="quotes"><ul><li>"${esc(s.quote||'')}"</li></ul></div></li>`).join('');
  /* point 5: shared evidence-quote renderer (timestamp prefix highlighted).
     The matrix table and the attestation inline expansion both use it. */
  const fmtQuote=e=>{
    const m=String(e||'').match(/^\[(\d+:?\d*)\]/);
    return m?`<li><span class="ts">[${m[1]}</span> ${esc(String(e).slice(6))}</li>`
            :`<li>"${esc(e)}"</li>`;
  };
  const ai=(P.areas_for_improvement||[]).map(a=>`
    <li><b>${esc(a.domain||'')}</b> — ${esc(a.pattern||'')}
    <div class="quotes"><ul>${(a.evidence||[]).map(fmtQuote).join('')}</ul></div></li>`).join('');
  const rm=(P.rubric_mapping||[]).map(m=>`
    <tr><td><b>${esc(gName(m.criterion||''))}</b></td>
      <td>${levelPill(m.suggested_level)}</td>
      <td>${esc(m.justification||'')}
      <div class="quotes"><ul>${(m.evidence||[]).map(fmtQuote).join('')}</ul></div></td></tr>`).join('');
  const fb=P.student_feedback||{};
  const fl=d.fluency;
  const att=d.attestation;
  const attHTML = (att)=>{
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
        ${ev.length?`<div class="quotes"><ul>${ev.map(fmtQuote).join('')}</ul></div>`:''}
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
          <td><b class="att-pts">${PTS[sel]!=null?PTS[sel]:'—'}</b></td></tr>
        ${det.html}`;}).join('')}
      </tbody>
    </table></div>
    ${init.unmapped.length?`<div class="warn att-unmapped">${t('rep.unmapped')} ${init.unmapped.map(esc).join(', ')}</div>`:`<div class="warn att-unmapped" style="display:none"></div>`}
    <p class="muted" style="margin:0 0 8px;font-size:12.5px">${t('rep.thresholds')} ${esc(att.modalite)}) : ${thNote}</p>
    <details class="note20-fold"${n20open}>
      <summary><span>${t('rep.note20Title')}</span></summary>
      <div class="card note20-card" style="background:transparent">
      <div class="row" style="gap:14px;flex-wrap:wrap;align-items:center">
        <label style="font-size:13px">${t('rub.convClass')}
          <select class="n20-classe"><option value="premiere" ${d.note20&&d.note20.classe==='premiere'?'selected':''}>Première</option><option value="terminale" ${d.note20&&d.note20.classe==='terminale'?'selected':''}>Terminale</option></select></label>
        <label style="font-size:13px">${t('rub.convTrack')}
          <select class="n20-track"><option value="LVA" ${d.note20&&d.note20.track==='LVA'?'selected':''}>LVA</option><option value="LVB" ${d.note20&&d.note20.track==='LVB'?'selected':''}>LVB</option></select></label>
        <label style="font-size:14px;font-weight:600">${t('rep.note20')}
          <input class="n20-in" type="number" min="0" max="45" step="0.5" placeholder="0–20" value="${(d.note20&&d.note20.note!=null?d.note20.note:'')}" style="width:96px;font-size:16px;font-weight:700;padding:6px 8px"></label>
        <div class="n20-res" style="font-size:14px"></div>
      </div>
      <div class="n20-meta" style="font-size:12.5px;margin:10px 0 4px"></div>
      <div class="n20-bands" style="margin:6px 0 0"></div>
      <p class="muted" style="margin:8px 0 0;font-size:12px">${t('rep.noteHint')}</p>
      </div>
    </details>
    <p class="muted" style="margin-top:8px">${t('rep.recalc')}${att.score_max} ${t('rep.recalcTail')}</p>
    ${(d.id && !d.validated)
      ? `<button class="btn" id="att-save" style="margin-top:10px">${t('rep.saveAtt')}</button>`
      : (d.validated
        ? `<p style="margin-top:10px"><span class="pill" style="background:var(--ok);color:#fff">${t('rep.validated')}${d.note20&&d.note20.note!=null?' · '+esc(t('rep.savedNote'))+' <b>'+d.note20.note+'</b>':''}</span></p>`
        : '')}
    ${(d.id && d.rubric_id)?`<button class="btn" id="att-eval" style="margin-top:10px;margin-left:10px">${d.validated?t('eval.btnAgain'):t('eval.btn')}</button>`:''}
  </div>`;
  };
  /* point 4: the exec summary card is hidden when it has nothing to say —
     empty summary + no warnings + no overall level + no timing. */
  /* point 11: the strong-points / areas row only renders when at least one
     side has content — an empty card with "None recorded." reads like a bug.
     The feedback card is hidden when the model produced nothing; the
     actions (copy/print/download) live in their own card so the print
     button (point 10) stays reachable even without feedback.
     (NOTE: kept OUTSIDE the big R.innerHTML template literal below — a
     block comment INSIDE a backtick string is rendered as visible text, not
     a comment, which is what leaked "None recorded." into every report.) */
  const execContent=!!(P.executive_summary||'')||(d.warnings||[]).length>0||!!P.overall_level||d.elapsed_s!=null;
  R.innerHTML=`
  ${execContent?`
  <div class="card" id="report-top">
    <div style="display:flex;align-items:center;gap:12px;flex-wrap:wrap">
      <h2 style="margin:0">${t('rep.exec')}</h2>
      ${levelPill(P.overall_level)}
      ${(P.versus_target&&P.versus_target!=='n/a')
        ? `<span class="vt ${P.versus_target}" title="${esc(t('tip.vsTarget'))}">${t('rep.vsTarget')}: ${esc(P.versus_target)}</span>`:''}
      ${(P.confidence&&P.confidence!=='n/a')
        ? `<span class="pill">${t('rep.conf')}: ${esc(P.confidence)}</span>`:''}
      ${d.elapsed_s!=null?`<span class="pill">${t('rep.modelTime')} ${d.elapsed_s}s</span>`:''}
    </div>
    ${(P.executive_summary||'')?`<p style="margin-top:10px">${esc(P.executive_summary)}</p>`:''}
    ${(d.warnings||[]).map(w=>`<div class="warn">${esc(w)}</div>`).join('')}
  </div>`:''}
  ${att?attHTML(att):''}
  ${(d.id && d.rubric_id)?`<div class="ai-banner-card" data-aid="${d.id}"></div>`:''}
  ${fl?`<div class="card"><h2>${t('rep.fluency')} <span class="pill">${t('rep.fluencyPill')}</span></h2>
    <div class="kv">
      <div class="box"><b>${fl.wpm}</b><span>${t('rep.wpm')}</span></div>
      <div class="box"><b>${fl.word_count}</b><span>${t('rep.words')}</span></div>
      <div class="box"><b>${fl.notable_pause_count}/${fl.pause_count_total}</b><span>${t('rep.pauses')}</span></div>
      <div class="box"><b>${fl.longest_pause_s}s</b><span>${t('rep.longest')}</span></div>
      <div class="box"><b>${fl.hesitation_count}</b><span>${t('rep.hesit')}</span></div>
    </div>
    ${fl.hesitation_examples?.length?`<p class="muted">${t('rep.examples')} ${fl.hesitation_examples.map(esc).join(' · ')}</p>`:''}
    <p class="muted">${esc(fl.note)}</p>
  </div>`:''}
  ${d.transcript?`<div class="card"><details open>
  <summary>${t('rep.transcript')} <span class="pill">${esc(d.transcript.language||'')}</span> <span class="pill">${fmtTs(d.transcript.duration_s||0)}</span></summary>
  <div class="transcript" style="margin-top:8px">${(d.transcript.segments||[]).map(s=>
    `<div class="line"><span class="ts">[${fmtTs(s.start)} → ${fmtTs(s.end)}]</span>${esc(s.text)}</div>`).join('')}</div>
  </details></div>`:''}
  ${copyTextCardHtml(d.copy_text,d.submission_id)}
  ${sp||ai?`<div class="row">
    ${sp?`<div class="card" style="flex:1"><h3 style="margin-top:0">${t('rep.strong')}</h3><ul class="quotes">${sp}</ul></div>`:''}
    ${ai?`<div class="card" style="flex:1"><h3 style="margin-top:0">${t('rep.areas')}</h3><ul class="quotes">${ai}</ul></div>`:''}
  </div>`:''}
  ${!att?`  <div class="card"><h2>${t('rep.matrix')}</h2>
    <table><thead><tr><th style="width:22%" scope="col">${t('rep.criterion')}</th><th style="width:12%" scope="col">${t('rep.suggested')}</th><th scope="col">${t('rep.just')}</th></tr></thead>
    <tbody>${rm}</tbody></table>
    <p class="muted" style="margin-top:8px">${t('rep.recNote')}</p>
  </div>`:''}
  ${(fb.key_success||fb.target_area||fb.comment)?`<div class="card"><div class="feedback">
    <h4>${t('rep.feedback')}</h4>
    ${fb.key_success?`<p><b>${t('rep.keySuccess')}</b> ${esc(fb.key_success)}</p>`:''}
    ${fb.target_area?`<p><b>${t('rep.targetArea')}</b> ${esc(fb.target_area)}</p>`:''}
    ${fb.comment?`<p style="margin:${(fb.key_success||fb.target_area)?'12px 0 0':'0'}"><b>${t('rep.comment')}</b> ${esc(fb.comment)}</p>`:''}
  </div></div>`:''}
  <div class="card actions-card">
  <div class="actions">
    ${d.id?`<button class="btn" data-annot-open="1">✏️ ${t('annot.btn')}</button>`:''}
    <button class="btn" id="copy-fb">${t('rep.copy')}</button>
    <button class="btn ghost" onclick="window.print()">${t('rep.print')}</button>
    <button class="btn ghost" onclick="downloadReport()">${t('rep.download')}</button>
  </div></div>`;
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
  card.querySelectorAll('tr.att-main-row').forEach(tr=>{
    const sel=tr.querySelector('.att-lvl');
    if(sel) levels[critKey(tr)]=sel.value;
  });
  const scope=(btn.closest('#hist-report')||btn.closest('#report')||document);
  const n20el=scope.querySelector('.note20-card');
  const inp=n20el?n20el.querySelector('.n20-in'):null;
  const noteVal=inp?inp.value.trim():'';
  const body={levels};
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
   (score + level + /20 reference table + comparison) from the live DOM. */
document.addEventListener('change', function(e){
  const lvl=e.target.closest&&e.target.closest('.att-lvl');
  if(lvl){ const card=lvl.closest('.att-card'); if(card)attPaintReport(card); return; }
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
  if(e.target.classList&&e.target.classList.contains('n20-in')){
    const card=e.target.closest('.att-card'); if(card)attPaintReport(card);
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
/* Evaluate first: create the skeleton evaluation (no LLM), then open the report.
   The report's AI banner is where the teacher optionally runs the AI after. */
$('#run-eval').onclick=async()=>{
  const rubric=$('#rubric').value;
  if(!rubric)return _reqFlash('#settings-panel','an.chooseRubric');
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
  fd.append('ui_language',LANG);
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
  fd.append('eval_notes',$('#eval-notes').value);
  if(currentEvalPdf)fd.append('eval_notes_pdf',currentEvalPdf);
  currentInstrPhotos.forEach(f=>fd.append('instruction_photos',f));
  currentDocPhotos.forEach(f=>fd.append('doc_photos',f));
  if(KIND==='written')currenasgnFiles.forEach(f=>fd.append('images',f));
  if(KIND==='oral')fd.append('audio',currentAudio);
  $('#run-eval').disabled=true;$('#work').classList.remove('hide');$('#report').innerHTML='';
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
            renderReport(report);showEvalNotesCard();showAssignmentContextCard();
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


/* ---------------- history ---------------- */
function fillHistStudentSelect(){
  return api('/api/students').then(list=>{
    const sel=$('#hist-student'), keep=_histPendingStudent||sel.value;
    sel.innerHTML=`<option value="">${t('hist.all')}</option>`+list.map(s=>
      `<option value="${s.id}">${esc(s.name)}${s.classroom?' · '+esc(s.classroom):''}</option>`).join('');
    if(keep && list.some(s=>String(s.id)===keep)) sel.value=keep;
    _histPendingStudent='';
  });
}
/* point 11 (2026-10-10): assignment filter select (options from the cached
   ASSIGNMENTS list; rebuilt on every loadHistory so renamed/new assignments
   appear). keep = pending deep-link value from the Assignments tab. */
function fillHistAssignmentSelect(){
  const sel=$('#hist-assignment'), keep=_histPendingAssignment||sel.value;
  sel.innerHTML=`<option value="">${t('asgn.all')}</option>`+ASSIGNMENTS.map(a=>
    `<option value="${a.id}">${esc(a.name)}${a.target_level?' · '+esc(a.target_level):''}</option>`).join('');
  if(keep && ASSIGNMENTS.some(a=>String(a.id)===String(keep))) sel.value=keep;
  _histPendingAssignment='';
}
function histUrl(){
  const p=new URLSearchParams({limit:'200'});
  const st=$('#hist-student').value, cl=$('#hist-classroom').value.trim(),
        ti=$('#hist-title').value.trim(), asg=$('#hist-assignment').value;
  if(st)p.set('student_id',st);
  if(cl)p.set('classroom_prefix',cl);
  if(ti)p.set('title',ti);   /* backend substring filter on sub.title */
  if(asg)p.set('assignment_id',asg);
  return '/api/analyses?'+p;
}
async function loadHistory(){
  await fillHistStudentSelect();
  fillHistAssignmentSelect();
  const rows=await api(histUrl());
  const whenOf=r=>esc((r.created_at||'').slice(0,16).replace('T',' '));
  /* point 8: smart display title — legacy rows whose backend title is a
     placeholder ("written submission" / "oral submission" / "(transcribed from…)")
     render as "Student · Task · date" instead (the backend backfills real
     values at startup; this covers the moment before the first restart). */
  const LEGACY_T=/^(written|oral) submission$|^\(transcribed from |^\(from /;
  const histTitle=r=>{
    const t=(r.title||'').trim();
    if(t&&!LEGACY_T.test(t))return esc(t);
    /* mirror the backend _default_title(): "Student · Task · dd/mm/yyyy" */
    const d=(r.created_at||'');
    const parts=[
      (r.student_name&&r.student_name!=='—')?r.student_name:null,
      r.assignment_name||null,
      d?d.slice(8,10)+'/'+d.slice(5,7)+'/'+d.slice(0,4):null,
    ].filter(Boolean);
    return parts.length?parts.map(esc).join(' · '):'—';
  };
  const badgesOf=r=>{
    let out='';
    if(r.analysis_id&&r.validated_at)out+=`<span class="pill vbadge" title="${esc(t('rep.validated'))}">✓ ${esc(t('hist.valid'))}</span> `;
    let n20=null;try{n20=r.note20_json?JSON.parse(r.note20_json):null}catch(e){}
    if(n20&&n20.note!=null)out+=`<span class="pill n20badge" title="${esc(t('rep.note20'))}">${n20.note}/20</span>`;
    if(r.analysis_id&&r.status==='teacher'&&!r.ai_mode)out+=`<span class="hist-badge-teacher" title="${esc(t('hist.noAi'))}">✍️</span>`;
    else if(r.analysis_id&&r.ai_mode)out+=`<span class="hist-badge-ai" title="${esc(t('hist.ai'))}">🤖</span>`;
    return out;
  };
  const selOf=r=>HIST_SEL&&String(HIST_SEL._sub)===String(r.id);
  const dataAttrs=r=>`data-sub="${r.id}" data-aid="${r.analysis_id||''}" data-kind="${r.kind}"
        data-title="${histTitle(r)}" data-student="${esc(r.student_name||'—')}"
        data-classroom="${esc(r.classroom||'')}" data-assignment="${esc(r.assignment_name||'')}"
        data-rubric="${esc(r.rubric_name||'')}" data-level="${esc(r.overall_level||'')}"
        data-target="${esc(r.target_level||'')}"
        data-when="${whenOf(r)}"`;
  const cnt=$('#hist-count');
  if(cnt)cnt.textContent=`${rows.length} ${t('hist.countUnit')}`;
  $('#hist tbody').innerHTML=rows.map(r=>{
    const sel=selOf(r);
    return `
    <tr style="cursor:pointer" tabindex="0" role="button" aria-selected="${sel}"
        ${dataAttrs(r)} class="${sel?'sel':''}">
    <td class="muted col-sec">${whenOf(r)}</td>
    <td>${esc(r.student_name||'—')}</td>
    <td class="muted col-sec">${esc(r.classroom||'')}</td>
    <td class="muted">${r.assignment_name?esc(r.assignment_name):'<span class="muted">'+t('hist.adhoc')+'</span>'}</td>
    <td class="col-sec">${kindLabel(r.kind)}</td>
    <td>${histTitle(r)}</td>
    <td class="muted col-sec">${esc(gGrid(r.rubric_name||''))}</td>
    <td>${r.analysis_id?levelPill(r.overall_level):'—'} ${badgesOf(r)}</td>
    <td><button class="btn delsub" data-delsub="${r.id}" style="padding:4px 10px" title="${t('hist.delBtn')}">✕</button></td>
    </tr>`;}).join('')||'<tr><td colspan="9" class="muted">'+t('hist.empty')+'</td></tr>';
  // mobile: stacked cards (1 submission = 1 card), same data-* contract as the rows
  $('#hist-cards').innerHTML=rows.map(r=>{
    const sel=selOf(r);
    return `
    <div class="hcard ${sel?'sel':''}" tabindex="0" role="button" aria-selected="${sel}" ${dataAttrs(r)}>
      <div class="hcard-top">
        <b>${histTitle(r)}</b>
        ${r.analysis_id?levelPill(r.overall_level):'<span class="muted">—</span>'}
        ${badgesOf(r)}
        <button class="btn delsub" data-delsub="${r.id}" style="padding:4px 10px" title="${t('hist.delBtn')}">✕</button>
      </div>
      <div class="hcard-meta">
        ${esc(r.student_name||'—')}${r.classroom?' · <span class="muted">'+esc(r.classroom)+'</span>':''}
        <span class="muted"> · ${kindLabel(r.kind)}</span> · ${whenOf(r)}
      </div>
      <div class="hcard-sub muted">${r.assignment_name?'📋 '+esc(r.assignment_name):'📋 '+t('hist.adhoc')}${r.rubric_name?' · '+esc(gGrid(r.rubric_name)):''}</div>
    </div>`;}).join('')||'<div class="card muted">'+t('hist.empty')+'</div>';
  /* open a specific analysis on demand (deep link from the Jobs view) */
  if(_histPendingAid!=null){
    const aid=_histPendingAid;_histPendingAid=null;
    const hit=rows.find(r=>String(r.analysis_id)===String(aid));
    if(hit){
      const el=document.querySelector(`#hist [data-aid="${aid}"]`)||document.querySelector(`#hist-cards [data-aid="${aid}"]`);
      if(el){el.scrollIntoView({behavior:'smooth',block:'center'});el.click();}
    }
  }
  /* back/forward (browser) re-renders the list through loadHistory — reconcile
     the detail open/closed state with where the stack top points (list vs a
     specific analysis). A direct row click already set the state itself. */
  if(_navReconcilePending){_navReconcilePending=false;navReconcileHistoryDetail();}
  _ftlPaint('hist');
}
$('#hist-student').addEventListener('change',loadHistory);
/* point 11: assignment filter select + chip (chip click = clear the filter) */
$('#hist-assignment').addEventListener('change',()=>{loadHistory();});
$('#hist-classroom').addEventListener('input',()=>{clearTimeout(_histDebounce);_histDebounce=setTimeout(loadHistory,350);});
$('#hist-title').addEventListener('input',()=>{clearTimeout(_histDebounce);_histDebounce=setTimeout(loadHistory,350);});
$('#hist-clear').onclick=()=>{$('#hist-student').value='';$('#hist-classroom').value='';$('#hist-title').value='';$('#hist-assignment').value='';loadHistory();};
/* point 3: back to the list (the detail owns the view while a row is open) */
$('#hist-back').onclick=()=>_closeHistDetail();
/* Esc closes the open history detail (tibo ask 2026-10-04, pt 14) — registered
   once at boot, guarded so it never fires when no detail is open. ALSO guarded
   against the Mode Évaluation overlay (fullscreen, opened from the attestation
   card): while it's up, Esc belongs to its exit bar, not to the detail — the
   eval keydown handler is what manages that (2026-10-10: Esc in eval closed
   the history detail underneath AND showed the exit bar over an empty
   #hist-report). */
document.addEventListener('keydown',e=>{
  if(e.key==='Escape'&&$('#view-history').classList.contains('detail-open')
     &&$('#eval').hidden)_closeHistDetail();
});
function _setHistSel(tr){
  HIST_SEL=tr?{
    _sub:tr.dataset.sub,_aid:tr.dataset.aid,
    _row:{title:tr.dataset.title,student:tr.dataset.student,classroom:tr.dataset.classroom,
          assignment:tr.dataset.assignment,rubric:tr.dataset.rubric,level:tr.dataset.level,
          target:tr.dataset.target,when:tr.dataset.when}
  }:null;
  $$('#hist-body [data-sub]').forEach(x=>{
    x.classList.toggle('sel',tr&&x.dataset.sub===tr.dataset.sub);
    x.setAttribute('aria-selected',tr&&x===tr?'true':'false');});
  // point 3: the detail owns the view while a row is open — the list collapses
  // to the filter band; #hist-close / #hist-back bring the list back
  $('#view-history').classList.toggle('detail-open',!!tr);
}
function _closeHistDetail(){
  _setHistSel(null);
  $('#hist-report').innerHTML='';
  /* back-button: the detail was a pushed screen (#hist/aid). Replacing the
     stack top with the plain list keeps browser stack == app stack without
     emitting an async history event that could race other navGo calls. */
  const top=NAV_HISTORY[NAV_HISTORY.length-1];
  if(top&&top.view==='history'&&top.sub!=null){
    NAV_HISTORY[NAV_HISTORY.length-1]={view:'history',sub:null};
    
    history.replaceState(null,'','#history');
  }
}
$('#hist-body').addEventListener('click',async e=>{
  // the attestation save button is handled by the document-level delegation
  // (attSaveDelegated) — don't let its click bubble into the row logic
  // (which would close+reopen the detail and double-fetch).
  if(e.target.closest('#att-save')||e.target.closest('#att-eval'))return;
  const del=e.target.dataset.delsub;
  if(del){e.stopPropagation();
    if(confirm(t('conf.delSub'))){
      await api('/api/submissions/'+del,{method:'DELETE'});
      if(HIST_SEL&&String(HIST_SEL._sub)===del)_closeHistDetail();
      loadHistory();}
    return;}
  const item=e.target.closest('[data-sub]');if(!item)return;
  // toggle: clicking the selected item closes the detail
  if(HIST_SEL&&HIST_SEL._sub===item.dataset.sub){_closeHistDetail();return;}
  _setHistSel(item);
  /* detail = pushed screen; back → list. reload:false: opening/closing a
     detail must not re-render the whole list (only back/forward reconciles). */
  navGo('history',item.dataset.aid||null,{reload:false});
  await renderHistoryDetail(item.dataset);
});
/* keyboard: Enter/Space on a focused row/card opens it */
$('#hist-body').addEventListener('keydown',e=>{
  if((e.key==='Enter'||e.key===' ')&&e.target.matches('[data-sub]')){
    e.preventDefault();e.target.click();}
});
/* copy-text basis for the HISTORY detail flow: the submission row `s`
   (fetched above) already carries ocr + payload_meta + payload_path; the
   `.ocr` endpoint adds the queued/running flag of the auto-OCR job. */
async function histCopyTextOf(s,subId){
  if(!s||!subId||s.kind!=='written')return null;
  if((s.payload_meta&&s.payload_meta.page_paths||[]).length){
    let ocrSt=null;try{ocrSt=await api(`/api/submissions/${subId}.ocr`);}catch(e){}
    if(ocrSt&&ocrSt.ocr&&ocrSt.ocr.pages)return {mode:'ocr',text:ctTextOfOcr(ocrSt.ocr)};
    if(ocrSt&&ocrSt.running)return {mode:'running',job_id:ocrSt.job_id};
    return {mode:'none'};
  }
  const txt=(s.payload_path||'').trim();
  return txt?{mode:'text',text:txt}:null;
}
async function renderHistoryDetail(ds){
  const sub=ds.sub,aid=ds.aid,meta=ds._row||{title:ds.title,student:ds.student,classroom:ds.classroom,
    assignment:ds.assignment,rubric:ds.rubric,level:ds.level,when:ds.when};
  $('#hist-report').innerHTML=`<div class="card muted">${t('hist.loading')}</div>`;
  let html='';
  // submission payload (text / transcript)
  let s=null;
  try{s=await api('/api/submissions/'+sub);}catch(e){}
  if(s){
    const pills=[];
    if(s.assignment_name)pills.push(`<span class="pill soft" title="${t('hist.assessedAssignment')}">📋 ${t('hist.assignmentPill')}: ${esc(s.assignment_name)}</span>`);
    if(s.rubric_name||meta.rubric)pills.push(`<span class="pill">${t('hist.rubricPill')}: ${esc(gGrid(s.rubric_name||meta.rubric||''))}</span>`);
    pills.push(`<span class="pill">${t('hist.target')}: ${s.target_level?levelPill(s.target_level):'<span class="muted">—</span>'}</span>`);
    if(s.accommodations)pills.push(`<span class="pill" title="${t('hist.accomTip')}">⚖️ ${esc(s.accommodations)}</span>`);
    html+=`<div class="card" style="border:2px solid var(--acc)">`;
    // detail header (P0: make the "this updates the detail below" obvious)
    html+=`<div class="detail-head ess">
      <h2>${esc(meta.title||s.title||'—')}</h2>
      <span class="pill">${esc(meta.student)}</span>
      ${meta.classroom?`<span class="pill muted">${esc(meta.classroom)}</span>`:''}
      <span class="pill muted">${esc(meta.when)}</span>
      ${pills.join('')}
      ${meta.level?`<span class="pill" title="${esc(t('tip.result'))}">${t('rep.levelLbl')} ${levelPill(meta.level)}</span>`:''}
      <button class="btn sm ghost x" id="hist-close">${t('hist.close')}</button>
    </div>`;
    if(s.kind==='written'&&s.payload_path&&s.payload_path!=='')
      html+=`<h3>${t('hist.studentText')}</h3><pre style="white-space:pre-wrap;font-size:14px">${esc(s.payload_path)}</pre>`;
    if(s.kind==='oral'&&s.payload_path)
      html+=`<h3>${t('hist.transcript')}</h3><pre style="white-space:pre-wrap;font-size:14px">${esc(s.payload_path)}</pre>`;
    const ctx=s.context||null;
    if(ctx&&(ctx.instruction||ctx.document_text||ctx.document_pdf_name
             ||(ctx.instruction_photo_names||[]).length||
             (ctx.document_photo_names||[]).length)){
      html+=`<h3 style="margin-top:16px">${t('hist.assignmentCtx')}</h3>`;
      if(ctx.instruction){
        const pdfNote=ctx.instruction_pdf_name?` <span class="muted">(${t('hist.from')} <a href="/api/files/${ctx.instruction_pdf_name}" target="_blank" rel="noopener">${esc(ctx.instruction_pdf_name)}</a>)</span>`:'';
        html+=`<div style="margin-bottom:10px"><b>${t('hist.instruction')}</b>${pdfNote}<pre style="white-space:pre-wrap;font-size:14px;margin:4px 0 0">${esc(ctx.instruction)}</pre></div>`;
      }
      if(ctx.document_text){
        let srcLabel='text', extraTag='';
        if(ctx.document_source==='audio'&&ctx.document_audio_name){
          srcLabel='audio';
          extraTag=` · <a href="/api/files/${ctx.document_audio_name}" target="_blank" rel="noopener">${t('hist.listen')}</a>`;
        } else if(ctx.document_source==='pdf'&&ctx.document_pdf_name){
          srcLabel='PDF';
          extraTag=` · <a href="/api/files/${ctx.document_pdf_name}" target="_blank" rel="noopener">${t('hist.downloadPdf')}</a>`;
        }
        html+=`<div><b>${t('hist.doc')}</b> <span class="muted">(${t('hist.from')} ${srcLabel}${extraTag})</span><details style="margin-top:4px"><summary style="cursor:pointer;color:var(--acc)">${t('hist.showDoc')} (${ctx.document_text.length})</summary><pre style="white-space:pre-wrap;font-size:14px;margin:6px 0 0">${esc(ctx.document_text)}</pre></details></div>`;
      } else if(ctx.document_pdf_name){
        html+=`<div><b>${t('hist.doc')}</b> <span class="muted">(${t('hist.scanned')})</span> · <a href="/api/files/${ctx.document_pdf_name}" target="_blank" rel="noopener">${t('hist.downloadPdf')}</a></div>`;
      }
      const ctxPhotos=(names)=>names&&names.length?`<div style="display:flex;flex-wrap:wrap;gap:8px;margin-top:4px">${names.map((p,i)=>`<a href="/api/files/${p}" target="_blank" rel="noopener"><img src="/api/files/${p}" style="width:110px;height:84px;object-fit:cover;border:1px solid var(--line);border-radius:6px;display:block"><span style="font-size:10px;color:var(--muted)">${i+1}</span></a>`).join('')}</div>`:'';
      if(ctx.instruction_photo_names)
        html+=`<div style="margin-top:8px"><b>${t('hist.instrPhotos')}</b> <span class="muted">(${t('hist.readBy')})</span>${ctxPhotos(ctx.instruction_photo_names)}</div>`;
      if(ctx.document_photo_names)
        html+=`<div style="margin-top:8px"><b>${t('hist.docPhotos')}</b> <span class="muted">(${t('hist.readBy')})</span>${ctxPhotos(ctx.document_photo_names)}</div>`;
    }
    const en=s.eval_notes||null;
    if(en&&(en.text||en.pdf_name)){
      html+=`<h3 style="margin-top:16px">${t('hist.evalInstr')}</h3>`;
      if(en.text)html+=`<pre style="white-space:pre-wrap;font-size:14px;margin:0 0 8px">${esc(en.text)}</pre>`;
      if(en.pdf_name)html+=`<div><b>${t('hist.evalInstr')} — PDF</b> <span class="muted">${esc(en.pdf_name)}${en.pdf_page_count?` · ${en.pdf_page_count}`:''}</span> · <a href="/api/files/${en.pdf_name}" target="_blank" rel="noopener">${t('hist.download')}</a></div>`;
    }
    const pages=(s.payload_meta&&s.payload_meta.page_paths)||[];
    if(pages.length)
      html+=`<h3 style="margin-top:16px">${t('hist.copyPhotos')} (${pages.length}${pages.length>1?t('rep.pages'):''}, ${t('rep.order')})</h3>
        <div style="display:flex;flex-wrap:wrap;gap:8px">
        ${pages.map((p,i)=>`<a href="/api/files/${p}" target="_blank" rel="noopener">
          <img src="/api/files/${p}" style="width:120px;height:100px;object-fit:cover;border:1px solid var(--line);border-radius:6px;display:block">
          <span style="font-size:11px;color:var(--muted)">${t('hist.page')} ${i+1}</span></a>`).join('')}
        </div>`;
    html+=`</div>`; // close the bordered detail card
  }
  if(aid){
    try{
      const a=await api('/api/analyses/'+aid);
      const ct=await histCopyTextOf(s,sub);
      // add "vs target" chip to the header if we have it
      if(a.matrix&&a.matrix.versus_target&&a.matrix.versus_target!=='n/a'){
        const vs=`<span class="vt ${a.matrix.versus_target}" title="${esc(t('tip.vsTarget'))}">${t('rep.vsTarget')}: ${esc(a.matrix.versus_target)}</span>`;
        const head=$('#hist-report .detail-head');
        if(head){const x=head.querySelector('.x');if(x)head.insertBefore(vs,x);}
      }
      renderReport({id:aid,data:a.matrix,ai_data:a.ai_matrix||null,aiMode:a.ai_mode||null,aiAt:a.ai_at||null,
        submission_id:a.submission_id||sub,copy_text:ct,
        parsed:!!a.matrix,raw:a.raw_markdown,warnings:[],
        fluency:a.fluency||null,transcript:a.transcript||null,attestation:a.attestation||null,
        validated:!!a.validated,note20:a.note20||null,rubric_id:a.rubric_id||null},'#hist-report');
      html+=$('#hist-report').innerHTML;
    }catch(e){html+='<div class="card muted">'+t('hist.loadFail')+'</div>';}
  } else html+='<div class="card muted">'+t('hist.noAnalysis')+'</div>';
  $('#hist-report').innerHTML=html;
  const closeBtn=$('#hist-close');
  if(closeBtn)closeBtn.onclick=_closeHistDetail;
  window.__last=window.__last||{d:null,P:null};
  /* the re-serialisation above cloned the report DOM — the copy-text
     poller started inside renderReport() now references detached nodes and
     stopped (document.contains guard). Restart it on the fresh tree. */
  if(window.__last&&window.__last.d&&window.__last.d.copy_text&&window.__last.d.copy_text.mode==='running'){
    const _c=$('#hist-report').querySelector(`.copytext-card[data-cts="${window.__last.d.submission_id}"]`);
    if(_c)copyTextPoll(_c);
  }
  /* P2: the reserialization above replaces the attestation card's .att-lvl
     selects (server values) but the pills / score / /20 band still reflect
     the PRE-save live state (or the init values). Re-paint the card from the
     live DOM so the mobile level pills match the selects. attPaintReport is
     async (note-bands fetch) — fire-and-forget is fine, it re-queries the DOM
     after its await. */
  const _attCard=$('#hist-report .att-card');
  if(_attCard)attPaintReport($('#hist-report'));
  // P0: scroll the detail into view so the update is obvious
  $('#hist-report').scrollIntoView({behavior:'smooth',block:'start'});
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
  const mk=(Lv,pos)=>{
    if(!Lv||PTS[Lv]==null)
      return '<div class="ev-col empty" data-pos="'+pos+'"><div class="fin">'+esc(t('eval.fin'))+'</div></div>';
    const pts=PTS[Lv];
    const ai=(EVAL.ai[name]||{}).ai;
    /* point 6: descriptor diff vs the entered (centre) level. The side column
       shows what it ADDS (green) and what it LACKS vs the centre (red struck),
       so the B1/B2 boundary is legible at a glance. */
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
    return '<div class="ev-col '+(pos==='center'?'center':'side')+'" data-pos="'+pos+'" data-lv="'+Lv+'">'
      +'<div class="top"><span class="lv">'+Lv+'</span>'
      +'<span style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;justify-content:flex-end">'
      +aiBadge+badgeSet+gapChip+deltaChip
      +'<span class="pts"><b>'+pts+'</b> '+t('eval.pts')+'</span></span></div>'
      +'<div class="desc">'+desc+'</div></div>';
  };
  /* mobile/3-col: [below | entered | above]. Wide desktop: the whole scale,
     one card per level, entered level in place (pos 'center' → accent ring).
     Native portrait (V4.1): one criterion + the 6 levels in a 3x2 grid +
     the entered level's descriptor below. pos stays 'left'/'right' of the
     entered level so the gap-chip up/down semantics (and any test relying on
     data-pos) keep working. */
  const mode=evMode();
  $('#eval').classList.toggle('ev-port',mode==='port');
  if(mode==='port'){
    /* V4.1 native portrait: the grid is the level picker (each button is a
       data-pick choice handled by the boot-time delegated click), the compact
       panel below shows the ENTERED level's descriptor, and (2026-11-27 round 2)
       a SECOND card spends the freed vertical room: a green → row = what this
       level GAINS to reach the level above, a red ← row = what it DROPS to fall
       back a level (the rubric's short up/down gap phrases, translated). */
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
    $('#ev-cols').innerHTML='<div class="ev-port-grid">'+grid+'</div>'
      +'<div class="ev-port-desc">'+desc+'</div>'+(gain||'');
  } else {
    $('#ev-cols').innerHTML = evWide()
      ?CEFR_ORDER.map(Lv=>{
          const p=i<0?'right':(CEFR_ORDER.indexOf(Lv)>i?'right':'left');
          return mk(Lv, Lv===L?'center':p);
        }).join('')
      :mk(i>0?CEFR_ORDER[i-1]:null,'left')+mk(L||'','center')+mk(i<5?CEFR_ORDER[i+1]:null,'right');
  }
  $('#ev-chips').innerHTML=EVAL.rows.map((r,j)=>
    '<button class="ev-chip'+(j===EVAL.cur?' on':'')+'" data-evcrit="'+j+'" title="'+esc(gName(r.name))+'">'
    +'<span class="c-top"><span>'+(j+1)+'/'+EVAL.rows.length+'</span><span class="c-lvl">'
    +(EVAL.chosen[j]||'—')+'</span></span>'
    +'<span class="c-name">'+esc(gName(r.name))+'</span></button>').join('');
  _evWasMode=evMode();   /* the DOM now reflects this mode */
  evSyncAiBtn();          /* 2026-11-27 (round 2): grey the AI-report button when there's no prior AI analysis */
  /* AI bottom-sheet content (kept open state) */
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
function renderJobs(){
  const c=JOBS.counts||{};
  $('#jobs-counts').innerHTML=`⏳ ${c.queued||0} · ▶ ${c.running||0} · ✓ ${c.done||0}${c.error?' · ✕ '+c.error:''}`;
  $$('#view-jobs [data-jfilter]').forEach(b=>b.classList.toggle('on',b.dataset.jfilter===JOBS.filter));
  const rows=JOBS.list.filter(j=>!JOBS.filter||j.status===JOBS.filter);
  const tb=$('#jobs tbody');
  if(!rows.length){tb.innerHTML=`<tr><td colspan="9" class="muted" style="padding:10px">${esc(t('jobs.empty'))}</td></tr>`;refreshTblWraps();return;}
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
      <td class="muted" style="font-size:12.5px;max-width:180px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${esc(j.error||'')}">${esc((j.error||'').slice(0,80))}</td>
      <td style="white-space:nowrap">${active
        ?`<button class="btn sm" data-jfollow="${j.id}" title="${esc(t('jobs.open'))}">${esc(t('jobs.open'))}</button>
          <button class="btn ghost sm" data-jcancel="${j.id}" title="${esc(t('jobs.cancel'))}">✕</button>`
        :`<button class="btn sm ghost" data-jfollow="${j.id}" title="${esc(t('jobs.open'))}">▶</button>`
          +(j.analysis_id?`<button class="btn ghost sm" data-jopen="${j.analysis_id}" title="${esc(t('jobs.result'))}">📋</button>`:'')}</td>
    </tr>`;}).join('');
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
              renderReport(report,'#job-follow-report');
              loadHistory();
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
$('#jobs').addEventListener('click',async e=>{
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
  anns.forEach(a=>{const s=a.span||{};const sl=s.start_line||0,el=s.end_line!=null?s.end_line:sl;for(let i=sl;i<=el;i++)annLines.add(i);});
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
    const annsL=anns.filter(a=>{
      const s=a.span||{};const sl=s.start_line||0,el=s.end_line!=null?s.end_line:sl;
      return ln.i>=sl&&ln.i<=el;});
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
  /* covered line range: the word span's owning lines (mirrors the server's
     start_line/end_line derivation) */
  let lo=null,hi=null;
  if(ANNOT.wsel&&ANNOT._wlineOf){
    lo=ANNOT._wlineOf[ANNOT.wsel.i0];hi=ANNOT._wlineOf[ANNOT.wsel.i1];
  }
  const inSel=i=>lo!=null&&i>=lo&&i<=hi;
  $$('#an-phwrap .ph-box').forEach(b=>{
    const i=+b.dataset.line;
    const sel=inSel(i);
    const peek=!!(ANNOT._peekLine!=null&&i===ANNOT._peekLine);
    b.classList.toggle('on',sel);
    b.classList.toggle('peek',peek&&!sel);
  });
  anCropPhoto(lo,hi);
}
/* (re)build the crop masks for the covered line range [lo,hi] (null = no
   selection -> full photo). The mask host is a position:relative div that
   wraps the <img> so percentages map to the image pixels, NOT the column. */
function anCropPhoto(lo,hi){
  const wrap=$('#an-phwrap');if(!wrap)return;
  const img=$('#an-phimg');if(!img)return;
  /* always rebuild (cheap: a handful of divs) so page/selection changes
     never leave stale masks behind. The <img> may currently live INSIDE the
     old .an-croph — re-parent it back to the wrap first, otherwise removing
     the wrapper would delete the image with it. */
  const stale=wrap.querySelector('.an-croph');
  if(stale){wrap.insertBefore(img,stale);stale.remove();}
  if(lo==null)return;
  const lines=anPageLines();
  const covered=[];
  for(let i=lo;i<=hi;i++){const ln=lines.find(l=>l.i===i);if(ln&&Array.isArray(ln.box)&&ln.box.length===4)covered.push(ln.box);}
  if(!covered.length)return;
  /* margins in 0..1000 space (~ a few px on real pages) */
  const MX=20,MY=45;
  const x0=Math.max(0,Math.min(...covered.map(b=>b[0]))-MX);
  const x1=Math.min(1000,Math.max(...covered.map(b=>b[2]))+MX);
  const y0=Math.max(0,Math.min(...covered.map(b=>b[1]))-MY);
  const y1=Math.min(1000,Math.max(...covered.map(b=>b[3]))+MY);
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

/* ---------------- boot ---------------- */
/* bootApp = the pre-multi-user boot body: only runs AFTER the auth gate
   proves a session (authBoot above). */
async function bootApp(){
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

