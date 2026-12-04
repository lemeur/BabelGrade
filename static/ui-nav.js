// ui-nav.js — P2.8 gen 2, Génération 2 (tâche 9, audit front 2026-12-02)
// Back-button-aware navigation (2026-10-12): navGo/navApplyView/_navUserTo
// /NAV_HISTORY, hash scheme, detail reconciler. + confirm dialog (delete /
// purge, cascade checkbox) + its wiring. Loaded between ui-radial.js and
// app.js. Load-time code is DOM-only, deferred callbacks; NAV_HISTORY and
// the _nav* flags are declared here, read later by app.js at boot — safe
// (global scope, app.js loads last).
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
