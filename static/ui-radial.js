// ui-radial.js — P2.8 gen 2, Génération 2 (tâche 9, audit front 2026-12-02)
// Home radial menu engine (v3, 2026-10-27): concentric SVG crowns, OPEN BY
// DEFAULT on #home — innermost crown = the 3 verbs, each submenu level =
// an OUTER crown confined to the selected parent's angular sector. Wheel/
// arrows move a single linear cursor; Enter executes, Esc closes.
// Loaded between ui-i18n.js and app.js. Local state (RADIAL_MENU, RST, …)
// is self-contained; all navGo()/openMenu()/… calls are runtime.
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
    /* 2026-12-06 lot D (tibo): the Évaluer sub-crown is now
       [Un travail, Par lot, Historique]. "Un travail" replaces the old
       "Sur sujet" entry (same behaviour: the classic evaluator page, the
       most recent subject pre-selected — a new subject is created from
       INSIDE the page via the "Nouveau sujet" modal, which is why the old
       separate "Nouveau sujet"/"Directe" entry is gone). "Par lot" = the
       batch session (subject + class locked, works filed without a student
       — lots A–C backend). */
    {id:'one',ico:'📄',i18n:'home.evOne',go:()=>goEvaluateSub('subject')},
    {id:'batch',ico:'📚',i18n:'home.evBatch',go:()=>goEvaluateBatch()},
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
/* ---- rotation pivot, engine-aware (2026-12-18, radial-fix) ----
   Les secteurs animent un rotate() AUTOUR DU CENTRE du menu = l'origine
   locale (0,0) (le viewBox est centré sur 0).Mais « où transform-origin
   mesure-t-il ses longueurs ? » dépend du moteur, via sa boîte de référence
   transform-box:view-box :
     - Chromium : boîte = (0,0,W,H) en coords utilisateur → l'origine `0 0`
       EST le centre du menu. `center` = (W/2,H/2) = un coin → bug d'origine :
       l'éventail pivotait à ~D/2·√2 px du moyeu (mesuré 404px).
     - Moteurs ancrant la boîte au coin min du viewBox (-D/2,-D/2) :
       `0 0` = coin haut-gauche ; le centre du menu = `center` ou
       (D/2,D/2) px.
   Plutôt que de coder en dur un cas ou l'autre (et le menu EST recentré à
   chaque resize — D change avec le viewport), on MESURE le pivot une fois
   par navigateur (rDetectOrigin) et on l'expose en --r-origin sur le SVG ;
   le CSS utilise transform-origin:var(--r-origin,0 0). */
let R_ORIGIN_MODE=null;
function rDetectOrigin(){
  if(R_ORIGIN_MODE)return R_ORIGIN_MODE;
  try{
    const svg=document.createElementNS(RNS,'svg');
    svg.setAttribute('viewBox','-100 -100 200 200');
    svg.setAttribute('width','200');svg.setAttribute('height','200');
    svg.style.cssText='position:fixed;left:-99999px;top:0;visibility:hidden';
    const g=document.createElementNS(RNS,'g');
    g.style.transformBox='view-box';g.style.transformOrigin='0 0';
    const r=document.createElementNS(RNS,'rect');
    r.setAttribute('x','40');r.setAttribute('y','-4');
    r.setAttribute('width','8');r.setAttribute('height','8');
    g.appendChild(r);svg.appendChild(g);document.body.appendChild(svg);
    const sr=svg.getBoundingClientRect();
    const b0=r.getBoundingClientRect();
    g.style.transform='rotate(180deg)';
    const b1=r.getBoundingClientRect();   /* force un reflow synchrone */
    svg.remove();
    /* pivot implicite (millieu des deux positions) en coords utilisateur
       du SVG de test (échelle 1:1, min = -100) : */
    const ux=(b0.left+b0.width/2+b1.left+b1.width/2)/2-sr.left-100;
    const uy=(b0.top+b0.height/2+b1.top+b1.height/2)/2-sr.top-100;
    /* pivot ≈ (0,0) avec origine `0 0` → moteur « zero-based » ;
       pivot ≈ (-100,-100) (coin du viewBox) → moteur « viewbox-anchored ». */
    R_ORIGIN_MODE=(Math.abs(ux)<1&&Math.abs(uy)<1)?'zero':'viewbox';
  }catch(e){R_ORIGIN_MODE='zero';}
  return R_ORIGIN_MODE;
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
  /* pivot de rotation = centre du menu, adapté au moteur (rDetectOrigin) et
     recalculé à CHAQUE rendu : D change au resize, le menu est recentré. */
  const mode=rDetectOrigin();
  svg.style.setProperty('--r-origin',mode==='viewbox'?(g.D/2)+'px '+(g.D/2)+'px':'0 0');
  return svg;
}
function rLabelMetrics(text,arcLen,T,level){
  /* {lines,fs,emojiOnly}: font size fitted to the arc width available.
     The verb crown (level 0) caps at 15px; the sub-crowns (level >= 1, e.g.
     Préparer's / Analyser's items) cap smaller at 13px so long labels like
     "Classe / élèves" stay on one line instead of overflowing the sector.
     The text is only broken into 2 lines if it does NOT fit on one line at
     the chosen size (and is >12 chars).
     2026-12-18 (radial-fix) : lisibilité — un label long (ex. « Importer une
     classe (photos) », 27 car.) ne doit JAMAIS être écrasé sous 10px : au-
     dessous, le texte est illisible (tibo, 2026-12-18). On descend le plancher
     à 9px, et si le texte ne tient toujours pas en 2 lignes on le CASSE EN 3
     lignes (le plancher de 9px tient alors dans la bande T) plutôt que de
     trahir la lisibilité. */
  const maxW=arcLen*0.92;
  let fs=Math.min(level>=1?13:15,T*0.22);
  const fitsOneLine=()=>text.length*0.58*fs<=maxW;
  /* 2026-12-18 (radial-fix) : meilleure coupure en k lignes — on teste tous
     les break points (espaces) et on garde la configuration où la ligne la
     plus longue tient le mieux dans maxW. Évite d'écraser un label long sous
     9px (illisible, tibo 2026-12-18 : « Importer une classe (photos) »). */
  const bestBreak=(k)=>{
    /* k = nombre de lignes cible (2 ou 3). Renvoie la liste de segments ou null. */
    const sp=[];
    for(let i=0;i<text.length;i++)if(text[i]===' '&&i>=2&&text.length-i>=2)sp.push(i);
    if(sp.length<k-1)return null;
    let bestSegs=null,bestScore=-1;
    /* toutes les combinaisons de k-1 coupures parmi les espaces */
    const rec=(start,depth,cur)=>{
      if(depth===k-1){
        const cuts=cur.map(i=>sp[i]);
        const segs=[];
        let prev=0;
        for(const cut of cuts){segs.push(text.slice(prev,cut));prev=cut+1;}
        segs.push(text.slice(prev));
        const longest=Math.max(...segs.map(s=>s.length));
        const score=maxW/(longest*0.58*fs);   /* >1 = ça tient */
        if(score>bestScore){bestScore=score;bestSegs=segs;}
        return;
      }
      for(let i=start;i<sp.length;i++){cur.push(i);rec(i+1,depth+1,cur);cur.pop();}
    };
    rec(0,0,[]);
    return bestSegs;
  };
  let lines;
  if(text.length<=12||fitsOneLine()){
    lines=[text];
  }else{
    /* 2 lignes d'abord ; si la plus longue ligne ne tient toujours pas à
       fs≥9, on passe à 3 lignes (police préservée) plutôt que d'écraser. */
    const two=bestBreak(2);
    if(two){
      lines=two;
      const fitsTwo=()=>Math.max(...lines.map(l=>l.length))*0.58*fs<=maxW;
      if(!fitsTwo()&&fs>=9){
        const three=bestBreak(3);
        if(three)lines=three;
      }
    }else{
      lines=[text];
    }
  }
  const est=()=>Math.max(...lines.map(l=>l.length))*0.58*fs;
  while(est()>maxW&&fs>9)fs-=0.5;
  /* A 2-line label (e.g. "Classe / élèves") would otherwise push its second
     line against/past the sector's outer arc on phones (band height T is small):
     shrink the font a hair AND shift the first line up by half a line-height so
     the 2-line block is centred within the band rather than bottom-hugging.
     lineOff (offset of the 1st baseline from the label centre y) = T*0.24 for a
     single line (unchanged), pulled up by (fs+3)/2 for two lines. */
  if(lines.length>1)fs=Math.max(9,fs*0.92);
  const lineOff=lines.length>1?T*0.24-(fs+3)*0.5:T*0.24;
  return {lines,fs,lineOff,emojiOnly:lines.length>3||est()>maxW*1.15};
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
    /* 2026-12-18 (tibo, radial-fix) : le 1er secteur (idx 0) doit être la carte du
       devant — il ne doit PAS animer de rotation, il est déjà visible au repos.
       Pour les sous-niveaux (level>=1), forcer --fan=0 pour idx 0 ; les autres
       glissent depuis leur position de pile (fan négatif = rotation horaire vers
       leur position finale). Level 0 : inchangé (le premier verbe est ancré au
       sommet, les autres tournent depuis leur empilement). */
    const fan = (L.level>=1 && i===0) ? 0 : (anchorMid-((a0+a1)/2));
    grp.style.setProperty('--fan',fan+'deg');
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
      /* 2026-12-18 (radial-fix) : jusqu'à 3 lignes (les labels longs comme
         « Importer une classe (photos) » sont coupés en 3 pour rester
         lisibles ≥9px — rLabelMetrics). Le lineOff centre le bloc dans la
         bande quel que soit le nombre de lignes. */
      lm.lines.slice(0,3).forEach((ln,k)=>{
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
      /* retrait au terme de la sortie (dernière carte : délai max + durée).
         2026-12-20 : stagger 25ms + durée 250ms (CSS g-exit accéléré). */
      const nOld=old.querySelectorAll('.sector').length;
      setTimeout(()=>old.remove(),25*(nOld-1)+250+30);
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
