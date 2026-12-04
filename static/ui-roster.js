// ui-roster.js — P2.8 gen 2, Génération 2 (tâche 9, audit front 2026-12-02)
// Roster photo import (2026-11-08): one modal, 3 steps. Drag/drop a class
// roster photo → LLM OCR → draft class + students → review → commit.
// Loaded between ui-nav.js and app.js.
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
