// ui-history.js — P2.8 gen 2, Génération 2 (tâche 9, audit front 2026-12-02)
// Evaluations history: list + filters + detail (open/closed detail in
// lock-step with the nav stack top, back/forward reconciliation). Loaded
// between ui-roster.js and app.js.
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
  /* 2026-12-06 lot E: the awaiting-matching pool filter (no student yet). */
  if($('#hist-unmatched').checked)p.set('unmatched','1');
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
  /* 2026-12-06 lot E: awaiting-matching badge + AI result + controls. Shown
     ONLY on a work without a student yet (r.unmatched). Three states:
     "suggested" (AI picked a roster student) -> proposal line + ✓ Confirm /
     ↪ Change; "unknown" (2026-12-10: AI read a name NOT in the class) ->
     "{n} identified, not in the class" + ↪ Resolve (opens the modal with the
     name pre-filled + an "Add this student" button); "unmatched" -> "student
     not identified" + ↪ Change. Both Change/Resolve open the SAME
     pick-the-student modal (searchable datalist input — tibo 2026-12-10).
     Rendered in the Level cell (desktop) and the card top (mobile). */
  const matchBlock=r=>{
    if(!r.unmatched||r.student_id||r.student_id===0)return'';
    const m=r.student_match||{};
    let line='';
    if(m.status==='suggested'){
      const st=(typeof STUDENTS!=='undefined')?STUDENTS.find(x=>String(x.id)===String(m.suggested_student_id)):null;
      const nm=st?st.name:(m.candidate_name||'');
      if(nm){
        const conf=Math.round((m.confidence||0)*100);
        const ev=m.evidence||'';
        line=`<span class="match-suggest">🤖 ${esc(t('hist.matchSuggest').replace('{n}',esc(nm)).replace('{c}',conf+'%').replace('{ev}',esc(ev)))}</span>`;
      }
    } else if(m.status==='unknown'&&m.candidate_name){
      line=`<span class="match-unknown">🔎 ${esc(t('hist.matchUnknown').replace('{n}',esc(m.candidate_name)))}</span>`;
    } else {
      line=`<span class="match-unknown muted">${esc(t('hist.matchUnidentified'))}</span>`;
    }
    const canConfirm=m.status==='suggested'&&m.suggested_student_id;
    return `<span class="match-await" title="${esc(t('hist.matchNoneHelp'))}">👤? ${esc(t('hist.matchAwait'))}</span>`
      +line
      +`<div class="match-btns">`
      +(canConfirm
        ?`<button class="btn sm" data-match-confirm="${r.id}" title="${esc(t('hist.matchConfirm'))}">✓ ${esc(t('hist.matchConfirm'))}</button>`
        :`<button class="btn sm ghost" data-match-change="${r.id}" title="${esc(t('hist.matchChange'))}">↪ ${esc(t('hist.matchChange'))}</button>`)
      +`</div>`;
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
    <td>${r.analysis_id?levelPill(r.overall_level):'—'} ${badgesOf(r)}${matchBlock(r)}</td>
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
      ${matchBlock(r)}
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
/* 2026-12-06 lot E: awaiting-matching filter toggle */
$('#hist-unmatched').addEventListener('change',loadHistory);
$('#hist-clear').onclick=()=>{$('#hist-student').value='';$('#hist-classroom').value='';$('#hist-title').value='';$('#hist-assignment').value='';$('#hist-unmatched').checked=false;loadHistory();};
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
  // to the filter band; #hist-back brings the list back
  $('#view-history').classList.toggle('detail-open',!!tr);
  /* tibo ask 2026-12-19: when a detail is open, the top title becomes
     "Évaluation · <data-title>" (singular + the row's full title, which
     already reads "student · assignment · date"). */
  const titleEl=$('#hist-title-main');
  if(titleEl){
    if(tr){
      const parts=[t('hist.b2').split(' ')[0]]; // "Évaluation" (first word)
      if(tr.dataset.title)parts.push(tr.dataset.title);
      titleEl.textContent=parts.join(' · ');
    }else{
      titleEl.textContent=t('hist.title');
    }
  }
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
/* ---------------- 2026-12-06 lot E / 2026-12-10: awaiting-matching controls
   ✓ Confirm applies the AI suggestion directly (no modal); ↪ Change opens the
   pick-the-student modal — now a SEARCHABLE input (datalist autocomplete over
   the class roster, tibo 2026-12-10: "saisie avec auto-complétion"). The AI
   result drives the banner: "suggested" -> "AI suggests {n} ({c}) — {ev}" +
   input pre-filled (the teacher can still pick another student); "unknown"
   -> "{n} identified but not in the class" + input pre-filled + an "Add this
   student" button (creates the student in the class, then binds in one
   teacher action); "unmatched" -> "student not identified" + empty input.
   Confirming binds via PUT /match (matched_by:"teacher"). The submission is
   re-fetched on demand so the audit shown is authoritative + owner-scoped. */
let _match={sub:null,cls:'',m:null,sel:null};
function _matchClose(){
  _match={sub:null,cls:'',m:null,sel:null};
  const o=$('#match-overlay');if(o)o.classList.add('hide');
  const i=$('#match-stu-input');if(i)i.value='';
  const l=$('#match-stu-list');if(l){l.innerHTML='';l.classList.add('hide');}
  const b=$('#match-ai-banner');if(b){b.classList.add('hide');b.innerHTML='';}
  const ar=$('#match-add-row');if(ar)ar.classList.add('hide');
  const c=$('#match-confirm');if(c)c.disabled=true;
  const e=$('#match-modal-empty');if(e){e.classList.add('hide');e.textContent='';}
}
/* Name match helper: exact (case/whitespace-insensitive), then
   accent-insensitive (mirrors the backend matcher's _norm). */
function _matchByName(list,name){
  const q=(name||'').trim();
  if(!q)return null;
  const norm=s=>{try{return s.normalize('NFKD').replace(/\p{M}/gu,'');}catch(_){return s;}};
  const lq=q.toLowerCase(),lqn=norm(q).toLowerCase();
  for(const s of list){
    const sn=s.name||'';
    if(sn.toLowerCase()===lq||norm(sn).toLowerCase()===lqn)return s;
  }
  return null;
}
function _matchPaintBanner(){
  const b=$('#match-ai-banner');if(!b)return;
  const m=_match.m||{};
  if(m.status==='suggested'){
    const st=(typeof STUDENTS!=='undefined')?STUDENTS.find(x=>String(x.id)===String(m.suggested_student_id)):null;
    const nm=st?st.name:(m.candidate_name||'');
    if(nm){
      const conf=Math.round((m.confidence||0)*100);
      b.innerHTML=`🤖 ${esc(t('hist.matchSuggest').replace('{n}',esc(nm)).replace('{c}',conf+'%').replace('{ev}',esc(m.evidence||'')))}<br>`
        +`<span class="muted" style="font-size:12px">${esc(t('hist.matchChangeNote'))}</span>`;
      b.classList.remove('hide');
      return;
    }
  }
  if(m.status==='unknown'&&m.candidate_name){
    b.innerHTML=`🔎 ${esc(t('hist.matchUnknown').replace('{n}',esc(m.candidate_name)))}`;
    b.classList.remove('hide');
    const ar=$('#match-add-row');if(ar)ar.classList.remove('hide');
    return;
  }
  b.innerHTML=`⚪ ${esc(t('hist.matchUnidentified'))}`;
  b.classList.remove('hide');
}
/* 2026-12-11 (tibo): the pick-the-student input became a real FILTERED
   DROPDOWN — the <datalist> behaved as a plain text box (no pickable list,
   no reliable filtering across browsers). The class roster is now rendered
   as #match-stu-list (<ul role=listbox>): every keystroke narrows it, the
   first match is highlighted, ArrowDown/Enter (or a click) picks it into
   the input, and Esc hides the list. _matchPickRoster caches the roster;
   _matchPickFilter re-renders the visible rows + highlights row 0; the
   _matchSyncSel() call after picking still gates ✓ Confirm exactly as
   before (the input value is the SELECTION). */
function _matchPickRoster(all){_match.roster=all||[];_matchPickFilter();}
function _matchPickFilter(){
  const list=$('#match-stu-list'),input=$('#match-stu-input');
  if(!list||!input)return;
  const q=((input.value||'').trim().toLowerCase());
  const norm=s=>{try{return s.normalize('NFKD').replace(/\p{M}/gu,'').toLowerCase();}catch(_){return s.toLowerCase();}};
  const rows=(_match.roster||[]).filter(s=>{
    const n=(s.name||'');
    return !q||n.toLowerCase().includes(q)||norm(n).includes(norm(q));
  });
  list.innerHTML=rows.map((s,i)=>
    `<li role="option" data-i="${i}" data-id="${s.id}" data-name="${esc(s.name)}"`
    +(i===0?' class="hi"':'')+`>${esc(s.name)}</li>`).join('');
  list.classList.toggle('hide',!rows.length);
}
function _matchPickCommit(li){
  const input=$('#match-stu-input');if(!input||!li)return;
  input.value=li.dataset.name||'';
  $('#match-stu-list').classList.add('hide');
  _matchSyncSel();   /* re-validate + gate Confirm on the picked name */
}
async function _matchLoad(subId){
  const s=await api('/api/submissions/'+subId);
  const m=s.student_match||{};
  _match={sub:subId,cls:s.classroom||'',m:m,sel:null};
  /* 2026-12-06 lot E: refresh the roster — the boot-time STUDENTS cache can
     predate students the teacher just added (e.g. a fresh class import), and
     the class filter must run against the CURRENT roster, not a stale one. */
  await loadStudents();
  const list=(typeof STUDENTS!=='undefined')?STUDENTS:[];
  const inCls=list.filter(x=>x.classroom===_match.cls);
  const all=inCls.length?inCls:list;   /* fall back to the full roster */
  /* 2026-12-11 (tibo): the roster now renders in the FILTERED DROPDOWN list
     (#match-stu-list <ul> — the old <datalist> only autocompleted a text box
     and never showed a pickable list on some browsers). */
  _matchPickRoster(all);
  const em=$('#match-modal-empty');
  _match._emptyRoster=!all.length;
  em.textContent=t('hist.matchEmpty');
  em.classList.toggle('hide',!!all.length);
  const input=$('#match-stu-input');
  input.value='';
  /* pre-fill from the AI result: the raw "unknown" name OR the suggested
     roster student (the teacher may still pick someone else). */
  if(m.status==='unknown'&&m.candidate_name)input.value=m.candidate_name;
  else if(m.suggested_student_id){
    const st=all.find(x=>String(x.id)===String(m.suggested_student_id))
      ||list.find(x=>String(x.id)===String(m.suggested_student_id));
    if(st)input.value=st.name;
  }
  _matchPaintBanner();
  _matchSyncSel(all);
  if(input.value)input.focus();
}
/* The input value is the SELECTION: Confirm is enabled only when it resolves
   to a known student of the class. Free text (or the "unknown" name) leaves
   it disabled — the "unknown" name routes to "Add this student". */
function _matchSyncSel(all){
  /* 2026-12-11: the class-filtered roster is cached by _matchPickRoster —
     use it (it also keeps the "fall back to the full roster" rule of
     _matchLoad instead of re-filtering STUDENTS by class alone). */
  all=all||_match.roster||((typeof STUDENTS!=='undefined')?STUDENTS.filter(x=>x.classroom===_match.cls):[]);
  const v=(($('#match-stu-input')||{}).value||'').trim();
  const st=_matchByName(all,v);
  _match.sel=st?st.id:null;
  $('#match-confirm').disabled=!st;
  const em=$('#match-modal-empty');
  if(v&&!st&&!( _match.m&&_match.m.status==='unknown')){
    em.textContent=t('hist.matchNotInClass');
    em.classList.remove('hide');
  } else em.classList.toggle('hide',!!_match._emptyRoster);
}
async function matchApply(studentId){
  const subId=_match.sub,cls=_match.cls;_matchClose();
  try{
    await api('/api/submissions/'+subId+'/match',{method:'PUT',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({student_id:Number(studentId),classroom:cls||undefined})});
    toast('✓ '+t('hist.matchBindOk'));
  }catch{
    toast(t('hist.matchBindErr'),6000);
    return;
  }
  if(HIST_SEL&&String(HIST_SEL._sub)===String(subId))_closeHistDetail();
  loadHistory();
}
/* 2026-12-10: "Add this student to the class" — creates the student from the
   pre-filled name (the AI's off-roster reading) in the filed class, then
   binds the work to the NEW student in one teacher action. */
async function matchAddIdentified(){
  const name=(($('#match-stu-input')||{}).value||'').trim();
  if(!name||!_match.sub)return;
  const subId=_match.sub,cls=_match.cls;
  try{
    const st=await api('/api/students',{method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({name:name,classroom:cls})});
    await loadStudents();   /* keep the roster cache fresh for the bind */
    _match={sub:subId,cls:cls,m:null,sel:st.id};
    await matchApply(st.id);
  }catch(err){
    toast(esc(err.message||t('hist.matchBindErr')),6000);
  }
}
/* ✓ Confirm: apply the AI suggestion directly (no modal). */
async function matchConfirm(subId){
  try{
    const s=await api('/api/submissions/'+subId);
    const m=s.student_match||{};
    if(m.suggested_student_id){_match.sub=subId;_match.cls=s.classroom||'';
      _match.m=m;_match.sel=m.suggested_student_id;
      await matchApply(m.suggested_student_id);return;}
    matchChange(subId);   /* no suggestion to confirm → open the picker */
  }catch(err){toast(esc(err.message),6000);}
}
/* ↪ Change (or resolve of an unknown/unmatched work): open the picker modal. */
async function matchChange(subId){
  try{
    await _matchLoad(subId);
    $('#match-overlay').classList.remove('hide');
  }catch(err){toast(esc(err.message),6000);}
}
$('#match-confirm').onclick=()=>{_match.sel&&matchApply(_match.sel);};
$('#match-add-stu').onclick=matchAddIdentified;
$('#match-cancel').onclick=_matchClose;
$('#match-overlay').addEventListener('click',e=>{
  if(e.target===e.currentTarget)_matchClose();});
document.addEventListener('keydown',e=>{
  if(e.key==='Escape'&&!$('#match-overlay').classList.contains('hide'))_matchClose();});
/* searchable student input: re-validate on every keystroke (autocomplete) */
$('#match-stu-input').addEventListener('input',()=>{_matchSyncSel();_matchPickFilter();});
/* 2026-12-11: dropdown keyboard — Enter picks the highlighted row (the first
   match), ArrowDown keeps focus in the input (the list has no focusable
   items; the highlight stays on row 0), Esc hides the list. Clicking a row
   picks it; a click OUTSIDE the picker hides it. */
$('#match-stu-input').addEventListener('keydown',e=>{
  const list=$('#match-stu-list');
  if(e.key==='Enter'){
    const li=list&&!list.classList.contains('hide')?list.querySelector('li'):null;
    if(li){e.preventDefault();_matchPickCommit(li);}
  }
  else if(e.key==='Escape'){
    /* first Esc closes the list (keeps the modal open); a second Esc — with
       the list already hidden — bubbles up to the modal's Esc handler. */
    if(!list.classList.contains('hide'))e.stopPropagation();
    list.classList.add('hide');}
  else if(e.key==='ArrowDown'){e.preventDefault();}
});
$('#match-stu-list').addEventListener('click',e=>{
  const li=e.target.closest('li');
  if(li)_matchPickCommit(li);
});
/* 2026-12-11 (tibo, bug 2): the box is a DROPDOWN, not just a search field.
   Once the list closed (outside tap / Esc / a pick), an EMPTY box offered no
   way back to the scrollable class list — it re-opened on the NEXT keystroke
   only, and nothing signalled that it was a dropdown. Re-opening now happens
   on FOCUS: tapping/clicking the box (or the ▾ chevron) re-renders + shows
   the rows for the current text. */
$('#match-stu-input').addEventListener('focus',()=>{
  const list=$('#match-stu-list');
  if(!list||!((_match.roster||[]).length))return;
  _matchPickFilter();   /* rows for the current box text (re-opens on tap) */
  list.classList.remove('hide');
});
/* the ▾ chevron toggles the list: tap it while open = close, while closed
   = focus the box (whose focus listener re-opens the list) — a big,
   touch-friendly affordance that the plain input never had. */
$('#match-stu-toggle').addEventListener('click',e=>{
  e.stopPropagation();
  const list=$('#match-stu-list');if(!list)return;
  if(list.classList.contains('hide'))$('#match-stu-input').focus();
  else list.classList.add('hide');
});
document.addEventListener('click',e=>{
  const p=$('#match-stu-list'),w=p&&p.closest('.match-picker');
  if(!p||p.classList.contains('hide')||!w)return;
  if(!w.contains(e.target))p.classList.add('hide');
});
$('#hist-body').addEventListener('click',async e=>{
  // the attestation save button is handled by the document-level delegation
  // (attSaveDelegated) — don't let its click bubble into the row logic
  // (which would close+reopen the detail and double-fetch).
  if(e.target.closest('#att-save')||e.target.closest('#att-eval'))return;
  /* 2026-12-06 lot E: ✓ Confirm / ↪ Change are row-level actions, NOT "open
     the detail" — stop propagation so a click on them never toggles the
     detail. Confirm applies the AI suggestion; Change opens the modal. */
  const cm=e.target.closest('[data-match-confirm]');
  if(cm){e.stopPropagation();matchConfirm(cm.dataset.matchConfirm);return;}
  const ch=e.target.closest('[data-match-change]');
  if(ch){e.stopPropagation();matchChange(ch.dataset.matchChange);return;}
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
    if(ocrSt&&ocrSt.ocr&&ocrSt.ocr.pages)return window.ctOcrPayload?ctOcrPayload(ocrSt.ocr):{mode:'ocr',text:ctTextOfOcr(ocrSt.ocr)};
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
  /* copy-text basis fetched ONCE here (block 1 renders it; the report pass
     below runs with copy_text:null so renderReport doesn't double-render the
     card in block 2). */
  const ct=await histCopyTextOf(s,sub);
  /* the analysis row is fetched ONCE here and shared by the header (vs-target
     chip) and blocks 2-3. */
  let a=null;
  if(aid){try{a=await api('/api/analyses/'+aid);}catch(e){}}
  if(s){
    const pills=[];
    if(s.assignment_name)pills.push(`<span class="pill soft" title="${t('hist.assessedAssignment')}">📋 ${t('hist.assignmentPill')}: ${esc(s.assignment_name)}</span>`);
    if(s.rubric_name||meta.rubric)pills.push(`<span class="pill">${t('hist.rubricPill')}: ${esc(gGrid(s.rubric_name||meta.rubric||''))}</span>`);
    pills.push(`<span class="pill">${t('hist.target')}: ${s.target_level?levelPill(s.target_level):'<span class="muted">—</span>'}</span>`);
    if(s.accommodations)pills.push(`<span class="pill" title="${t('hist.accomTip')}">⚖️ ${esc(s.accommodations)}</span>`);
    /* vs-target chip from the stored matrix (was a post-hoc DOM insert in the
       old layout; now baked into the header pills). */
    if(a&&a.matrix&&a.matrix.versus_target&&a.matrix.versus_target!=='n/a')
      pills.push(`<span class="vt ${a.matrix.versus_target}" title="${esc(t('tip.vsTarget'))}">${t('rep.vsTarget')}: ${esc(a.matrix.versus_target)}</span>`);
    
    // ===== BLOCK 1: STUDENT WORK (collapsible) =====
    html+=`<details class="card hd-work" style="border:2px solid var(--acc)">`;
    html+=`<summary style="cursor:pointer;list-style:none;display:flex;align-items:center;gap:12px;padding:10px 0;font-weight:600">
      <span class="hd-chev">▸</span>
      <span style="flex:1">${t('hist.b1')}</span>
    </summary>`;
    html+=`<div class="detail-head ess" style="margin-top:10px">
      <h2>${esc(meta.title||s.title||'—')}</h2>
      <span class="pill">${esc(meta.student)}</span>
      ${meta.classroom?`<span class="pill muted">${esc(meta.classroom)}</span>`:''}
      <span class="pill muted">${esc(meta.when)}</span>
      ${pills.join('')}
      ${meta.level?`<span class="pill" title="${esc(t('tip.result'))}">${t('rep.levelLbl')} ${levelPill(meta.level)}</span>`:''}
    </div>`;
    
    // Student text / transcript
    if(s.kind==='written'&&s.payload_path&&s.payload_path!=='')
      html+=`<h3>${t('hist.studentText')}</h3><pre style="white-space:pre-wrap;font-size:14px">${esc(s.payload_path)}</pre>`;
    if(s.kind==='oral'&&s.payload_path)
      html+=`<h3>${t('hist.transcript')}</h3><pre style="white-space:pre-wrap;font-size:14px">${esc(s.payload_path)}</pre>`;
    
    // Copy transcription card (OCR) — moved from renderReport into BLOCK 1
    if(ct)html+=copyTextCardHtml(ct,sub);
    
    // Assignment context (nested collapsible)
    const ctx=s.context||null;
    if(ctx&&(ctx.instruction||ctx.document_text||ctx.document_pdf_name
             ||(ctx.instruction_photo_names||[]).length||
             (ctx.document_photo_names||[]).length)){
      html+=`<details style="margin-top:16px"><summary style="cursor:pointer;color:var(--acc);font-weight:600">${t('hist.assignmentCtx')}</summary>`;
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
      html+=`</details>`;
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
    html+=`</details>`; // close BLOCK 1
    /* injection hits render OUTSIDE the collapsed block 1 — a security
       warning must never hide behind a chevron. */
    const injHits=(s.payload_meta&&s.payload_meta.injection_hits)||[];
    if(injHits.length)
      html+=`<div class="warn" style="margin-top:12px">⚠ ${t('hist.injectionWarn')} : ${injHits.map(x=>esc(x)).join(' · ')}</div>`;
  }
  
  if(aid){
    if(a){
      // ===== BLOCK 2: LEVEL EVALUATION (open by default) =====
      html+=`<details class="card hd-level" open style="margin-top:16px">`;
      html+=`<summary style="cursor:pointer;list-style:none;display:flex;align-items:center;gap:12px;padding:10px 0;font-weight:600">
        <span class="hd-chev">▸</span>
        <span style="flex:1">${t('hist.b2')}</span>
      </summary>`;
      
      // Executive summary + attestation via renderReport (extracted fragments)
      // report_lang: feeds the exec-card "Rapport en …" pill AND the translate
      // modal's source-language pre-check (feat-eval-language 2026-12-29).
      renderReport({id:aid,data:a.matrix,ai_data:a.ai_matrix||null,aiMode:a.ai_mode||null,aiAt:a.ai_at||null,
        submission_id:a.submission_id||sub,copy_text:null,
        parsed:!!a.matrix,raw:a.raw_markdown,warnings:[],
        fluency:a.fluency||null,transcript:a.transcript||null,attestation:a.attestation||null,
        validated:!!a.validated,note20:a.note20||null,rubric_id:a.rubric_id||null,
        report_lang:a.report_lang||null},'#hist-report');
      
      // Extract exec + att cards from the rendered report
      const tmpDiv=document.createElement('div');
      tmpDiv.innerHTML=$('#hist-report').innerHTML;
      const execCard=tmpDiv.querySelector('#report-top');
      const attCard=tmpDiv.querySelector('.att-card');
      if(execCard)html+=execCard.outerHTML;
      if(attCard)html+=attCard.outerHTML;
      
      // Annotate button (was in renderActionsCard, lost in 3-block reorganisation)
      // + Translate (feat-eval-language 2026-12-29): same button as the live
      // report's actions card — the document-level [data-translate] delegation
      // (app.js TR.open) picks it up here via the #hist-report root.
      // + Feedback report (feat/feedback-report-pdf 2026-12-30): same button as
      // renderActionsCard — the document-level [data-fr-open] delegation
      // (app.js FR.open) picks it up here via the #hist-report root.
      if(aid)html+=`<div class="actions" style="margin-top:12px"><button class="btn" data-annot-open="1">✏️ ${t('annot.btn')}</button>`+
        `<button class="btn" data-fr-open="${aid}">📄 ${esc(t('rep.frBtn'))}</button>`+
        `<button class="btn ghost" data-translate="${aid}" title="${esc(t('rep.translateHint'))}">${t('rep.translate')}</button></div>`;
      
      html+=`</details>`; // close BLOCK 2
      
      // ===== BLOCK 3: AI ANALYSIS (closed by default) =====
      html+=`<details class="card hd-ai" style="margin-top:16px">`;
      html+=`<summary style="cursor:pointer;list-style:none;display:flex;align-items:center;gap:12px;padding:10px 0;font-weight:600">
        <span class="hd-chev">▸</span>
        <span style="flex:1">${t('hist.b3')}</span>
      </summary>`;
      
      // AI feedback + strengths/areas
      const fb=((a.ai_matrix||{}).student_feedback)||{};
      if(fb.key_success||fb.target_area||fb.comment){
        html+=`<div class="card" style="margin:10px 0"><div class="feedback">
          <h4>${t('rep.feedback')}</h4>
          ${fb.key_success?`<p><b>${t('rep.keySuccess')}</b> ${esc(fb.key_success)}</p>`:''}
          ${fb.target_area?`<p><b>${t('rep.targetArea')}</b> ${esc(fb.target_area)}</p>`:''}
          ${fb.comment?`<p style="margin:${(fb.key_success||fb.target_area)?'12px 0 0':'0'}"><b>${t('rep.comment')}</b> ${esc(fb.comment)}</p>`:''}
        </div></div>`;
      }
      
      // Strong points + areas for improvement
      const P=a.matrix||{};
      const sp=(P.strong_points||[]).map(s=>`
        <li><b>${esc(s.type||'')}</b> ${levelPill(s.level)} ${esc(s.note||'')}
        <div class="quotes"><ul><li>"${esc(s.quote||'')}"</li></ul></div></li>`).join('');
      const ai=(P.areas_for_improvement||[]).map(a=>`
        <li><b>${esc(a.domain||'')}</b> — ${esc(a.pattern||'')}
        <div class="quotes"><ul>${(a.evidence||[]).map(repQuote).join('')}</ul></div></li>`).join('');
      if(sp||ai){
        html+=`<div class="row" style="margin:10px 0">
          ${sp?`<div class="card" style="flex:1"><h3 style="margin-top:0">${t('rep.strong')}</h3><ul class="quotes">${sp}</ul></div>`:''}
          ${ai?`<div class="card" style="flex:1"><h3 style="margin-top:0">${t('rep.areas')}</h3><ul class="quotes">${ai}</ul></div>`:''}
        </div>`;
      }
      
      // New AI analysis button (re-runs the AI; replaces the opinion)
      if(aid)
        html+=`<div style="margin:10px 0"><button class="btn ai" id="hd-ai-run">${esc(t('ai.run'))}</button></div>`;
      
      html+=`</details>`; // close BLOCK 3
      
    }else{
      html+='<div class="card muted">'+t('hist.loadFail')+'</div>';
    }
  } else html+='<div class="card muted">'+t('hist.noAnalysis')+'</div>';
  
  $('#hist-report').innerHTML=html;
  const closeBtn=$('#hist-close');
  if(closeBtn)closeBtn.onclick=_closeHistDetail;
  /* block 3 "New AI analysis": re-run the grading AI (blind mode by default)
     via the same job pipeline as the live banner. */
  const aiRunBtn=$('#hist-report #hd-ai-run');
  if(aiRunBtn&&aid)aiRunBtn.onclick=()=>startRunAi(aid,'hist');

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
  /* tibo ask 2026-12-19: NO auto-scroll on detail open — the title row stays
     at the top; the teacher scrolls down to the blocks themselves. The old
     scrollIntoView jumped past the title straight to the open block 2. */
}
