(function(){
  const META = /*META*/{};
  const APP = 'deck-' + (META.id || 'deck');
  const cfg = el => { const s = el.querySelector(':scope > script.cfg'); try{ return s ? JSON.parse(s.textContent) : {}; }catch(e){ return {}; } };
  const qs = new URLSearchParams(location.search);
  const MODE = qs.has('presenter') ? 'presenter' : qs.has('embed') ? 'embed' : 'audience';
  /* host mode (?host): the deck runs inside Teams Presenter, in a sandboxed iframe, and talks to it with
     postMessage {hd:1, t:...} (docs/contrato-interacciones.md, section 4). The host provides presenter view and notes. */
  const HOST = qs.has('host') && window.parent !== window;
  /* ?host&view: what each attendee sees on the Teams stage. It paints what the host sends and sends only `ready`;
     no trainer controls, no keyboard or pointer input, no local sync. */
  const VIEW = HOST && qs.has('view') && !qs.has('embed');
  const toHost = m => { if(VIEW && m.t!=='ready') return; if(HOST){ try{ parent.postMessage(Object.assign({hd:1}, m), '*'); }catch(e){} } };
  if(HOST) document.documentElement.classList.add('host');
  if(VIEW){ document.documentElement.classList.add('view');
    ['keydown','keyup','keypress','click','dblclick','pointerdown','pointerup','mousedown','mouseup','touchstart','touchend','wheel','contextmenu','submit']
      .forEach(ev=>addEventListener(ev, e=>{ e.stopImmediatePropagation(); if(e.cancelable && ev!=='wheel') e.preventDefault(); }, {capture:true, passive:false})); }
  document.documentElement.classList.add(MODE); if(qs.has('live')) document.documentElement.classList.add('live');
  const BASE = location.href.split(/[?#]/)[0];
  const slides = [...document.querySelectorAll('.slide')];
  const N = slides.length;
  const stepsOf = el => [...el.querySelectorAll('.step')];
  let cur = 0, st = 0;
  /* ---------- languages ---------- */
  const SRC = META.lang || 'en';
  const I18N = /*I18N*/{};
  const LANGS = [SRC].concat(Object.keys(I18N));
  const UI = META.ui || {};   // engine texts (written in English) in the source language, e.g. a Spanish course
  const REV = {}; for(const l in I18N){ for(const k in I18N[l]) REV[I18N[l][k]] = k; } for(const k in UI) REV[UI[k]] = k;
  const store = {get:k=>{try{return localStorage.getItem(k)}catch(e){return null}}, set:(k,v)=>{try{localStorage.setItem(k,v)}catch(e){}}};
  let LANG = LANGS.includes(store.get('deck-lang')) ? store.get('deck-lang') : SRC;
  const t = s => LANG===SRC ? (UI[s] ?? s) : !I18N[LANG] ? s : (I18N[LANG][s] ?? s);
  if(document.documentElement.dataset.learner) document.documentElement.classList.add('learner');
  const LEARNER = document.documentElement.classList.contains('learner');
  function translateDom(){
    const w=document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT); const nodes=[]; while(w.nextNode()) nodes.push(w.currentNode);
    nodes.forEach(n=>{ const p=n.parentNode; if(!p || p.nodeName==='SCRIPT' || p.nodeName==='STYLE') return;
      if(n.__en===undefined){ const k=n.nodeValue.trim(); n.__en = (k && REV[k]) ? n.nodeValue.replace(k, REV[k]) : n.nodeValue; }
      const raw=n.__en, k=raw.trim(); if(!k) return; const tr = t(k); n.nodeValue = tr===k ? raw : raw.replace(k, tr); });
    document.querySelectorAll('[placeholder]').forEach(x=>{ if(!x.dataset.phEn) x.dataset.phEn=x.getAttribute('placeholder'); x.setAttribute('placeholder', t(x.dataset.phEn)); });
    document.querySelectorAll('[aria-label]').forEach(x=>{ if(!x.dataset.alEn) x.dataset.alEn=x.getAttribute('aria-label'); x.setAttribute('aria-label', t(x.dataset.alEn)); });
    document.querySelectorAll('[title]').forEach(x=>{ if(!x.dataset.tiEn) x.dataset.tiEn=x.getAttribute('title'); x.setAttribute('title', t(x.dataset.tiEn)); });
  }
  const langHooks=[];
  function setLang(l, silent){
    if(!LANGS.includes(l)) return; LANG=l; store.set('deck-lang', l); document.documentElement.lang=l;
    translateDom(); slides.forEach(s=>s._relang && s._relang());
    document.querySelectorAll('.lang-btn').forEach(b=>b.textContent = LANGS.map(x=>x.toUpperCase()).join(' / ').replace(l.toUpperCase(), '['+l.toUpperCase()+']'));
    langHooks.forEach(f=>f()); if(!silent) langOut(l);
  }
  let langOut = ()=>{};
  const nextLang = ()=> LANGS[(LANGS.indexOf(LANG)+1)%LANGS.length];

  /* ---------- accessible mode ---------- */
  function setA11y(on, silent){ document.documentElement.classList.toggle('a11y', on); store.set('deck-a11y', on?'1':'0');
    document.querySelectorAll('.a11y-btn').forEach(b=>b.classList.toggle('on',on)); a11yHooks.forEach(f=>f()); if(!silent) a11yOut(on); }
  const a11yHooks=[];
  let a11yOut = ()=>{};

  /* ---------- scaling ---------- */
  const deck = document.getElementById('deck');
  function fit(){ const r=document.getElementById('stage').getBoundingClientRect(); const s = Math.min(r.width/1280, r.height/720); deck.style.transform = 'translate(-50%,-50%) scale('+s+')'; }   // centred explicitly: grid centring is “safe” and pinned big decks to the corner
  addEventListener('resize', fit); fit();

  /* ---------- hooks (slide-specific behaviour) ---------- */
  /* Interactions are "actions": the audience window applies them and mirrors them to the presenter view.
     A click in the presenter's current-slide preview is sent to the audience window, which applies it and echoes it back. */
  const LIVE = MODE==='embed' && qs.has('live');
  function act(el, a){
    const i = slides.indexOf(el);
    if(VIEW) return;
    if(el.classList.contains('live') && !(a.timer || a.reveal!==undefined)) return;   // results come from the voting server
    if(MODE==='audience'){ el._apply(a); bus({t:'act', i, a}, pWin); toHost({t:'act', i, a}); }
    else if(LIVE){ try{ parent.postMessage({app:APP, t:'act-up', i, a}, '*'); }catch(e){} }
  }
  const onKey = (node, fn) => node.addEventListener('keydown', e=>{ if(e.key==='Enter'){ e.stopPropagation(); fn(); }});
  /* ---------- live questions (poll, quiz, scale, word-cloud, open-question): shared pieces ----------
     Offline the trainer enters answers read from the chat; with a host (Teams Presenter) {set:{...}} brings live results. */
  const pct = (n, tot) => tot ? Math.round(100*n/tot) : 0;
  const sum = arr => arr.reduce((x,y)=>x+y, 0);
  function pollFoot(el){
    const tot=el.querySelector('.ptot b'), rb=el.querySelector('.preset'), tb=el.querySelector('.ptimer');
    if(rb) rb.addEventListener('click', ()=>act(el,{reset:1}));
    const T = tb ? +tb.dataset.s : 0; let tm=null, left=T;
    const paintT = ()=>{ if(!tb) return; tb.querySelector('.tt').textContent=left; tb.classList.toggle('run', !!tm); tb.classList.toggle('done', !tm && left===0); };
    if(tb) tb.addEventListener('click', ()=>act(el,{timer: tm ? 'stop' : 'start'}));
    return {
      total: n=>{ if(tot) tot.textContent=n; },
      timer: k=>{ if(!tb) return; clearInterval(tm); tm=null;
        if(k==='start'){ if(!left) left=T; tm=setInterval(()=>{ left=Math.max(0,left-1); if(!left){ clearInterval(tm); tm=null; } paintT(); }, 1000); }
        if(k==='reset') left=T; paintT(); }
    };
  }
  function bars(el, quiz){
    const C=cfg(el), opts=[...el.querySelectorAll('.popt')], foot=pollFoot(el), right=el.querySelector('.pright');
    let counts=opts.map(()=>0), revealed=false, pick=-1;
    function paint(){ const tot=sum(counts), mx=Math.max(...counts);
      opts.forEach((o,k)=>{ const p=pct(counts[k],tot); o.style.setProperty('--p', p+'%'); o.querySelector('.ct b').textContent=counts[k]; o.querySelector('.ct small').textContent=p+'%';
        o.classList.toggle('top', mx>0 && counts[k]===mx); o.classList.toggle('pick', k===pick); o.classList.toggle('ok', !!quiz && k===C.correct); });
      foot.total(tot); el.classList.toggle('revealed', revealed);
      if(right) right.textContent = revealed && tot ? pct(counts[C.correct],tot)+'% '+t('correct') : ''; }
    el._counts = ()=>counts; el._revealed = ()=>revealed;
    el._apply = a => {
      if(a.reset){ counts=counts.map(()=>0); revealed=false; pick=-1; foot.timer('reset'); }
      if(a.k!==undefined && a.d) counts[a.k]=Math.max(0, counts[a.k]+a.d);
      if(a.pick!==undefined){ pick=a.pick; if(quiz && !(LEARNER && C.test==='pre')) revealed=true;   // the initial test keeps its answers for the final one
        if(quiz && LEARNER) dispatchEvent(new CustomEvent('deck:answer', {detail:{slide:slides.indexOf(el), id:C.pollId, test:C.test||'', pick:a.pick, correct:a.pick===C.correct}})); }
      if(a.reveal!==undefined) revealed=!!a.reveal;
      if(a.set){ if(a.set.counts) counts=opts.map((_,k)=>+a.set.counts[k]||0); if(quiz && a.set.status==='closed' && a.set.correct!==undefined) revealed=true; if(a.set.status==='open') revealed=false; }
      if(a.timer) foot.timer(a.timer);
      paint(); };
    el._relang = paint;
    opts.forEach((o,k)=>{
      o.addEventListener('click', e=>act(el, LEARNER ? {pick:k} : {k, d:e.shiftKey?-1:1}));
      o.addEventListener('keydown', e=>{ if(e.key==='-'||e.key==='Backspace'){ e.preventDefault(); e.stopPropagation(); if(!LEARNER) act(el,{k, d:-1}); } }); });
    const rv=el.querySelector('.preveal'); if(rv) rv.addEventListener('click', ()=>act(el,{reveal: !revealed}));
    paint();
  }
  function entries(el, onAdd){
    const form=el.querySelector('.padd'); if(!form) return; const inp=form.querySelector('input');
    form.addEventListener('submit', e=>{ e.preventDefault(); const v=inp.value.trim(); if(v) onAdd(v); inp.value=''; inp.focus(); });
  }
  const hooks = {
    quiz(el){
      const r = el.querySelector('input[type=range]');
      const set = v => { r.value=v; el.style.setProperty('--g', v+'%'); el.querySelectorAll('.gv').forEach(x=>x.textContent=v); };
      el._apply = a => set(a.v);
      r.addEventListener('input', ()=>{ if(MODE==='audience') act(el,{v:+r.value}); else act(el,{v:+r.value}); }); set(r.value);
    },
    explore(el){
      const tabs=[...el.querySelectorAll('.x-tab')], panels=[...el.querySelectorAll('.x-panel')];
      el._apply = a => { tabs.forEach((x,k)=>x.setAttribute('aria-selected', k===a.k?'true':'false')); panels.forEach((x,k)=>x.classList.toggle('on', k===a.k)); };
      tabs.forEach((x,k)=>x.addEventListener('click', ()=>act(el,{k})));     // a button: Enter and Space click it
    },
    domains(el){
      const grid = el.querySelector('.grid'), qs4=[...el.querySelectorAll('.q4')];
      el._apply = a => { const q=qs4[a.n]; const open = !q.classList.contains('open'); qs4.forEach(x=>x.classList.remove('open')); q.classList.toggle('open', open); grid.classList.toggle('focus', open); };
      qs4.forEach((q,n)=>{ const t=()=>act(el,{n}); q.addEventListener('click', t); onKey(q,t); });
    },
    emotions(el){
      const bs=[...el.querySelectorAll('.emo')];
      el._apply = a => { const b=bs[a.n], n=b.querySelector('.n'); const v=Math.max(0,(+n.textContent)+a.d); n.textContent=v; b.classList.toggle('has', v>0); n.classList.remove('bump'); void n.offsetWidth; n.classList.add('bump'); };
      bs.forEach((b,n)=> b.addEventListener('click', e=>act(el,{n, d:e.shiftKey?-1:1})));
    },
    flip(el){
      const cs=[...el.querySelectorAll('.card')];
      el._apply = a => cs[a.n].classList.toggle('flip');
      cs.forEach((c,n)=>{ const t=()=>act(el,{n}); c.addEventListener('click',t); onKey(c,t); });
    },
    gross(el){
      const strats = el.querySelector('.strats'), ss=[...el.querySelectorAll('.stage')];
      el._apply = a => { const s=ss[a.n]; const on = !s.classList.contains('sel'); ss.forEach(x=>x.classList.remove('sel')); s.classList.toggle('sel', on);
          strats.classList.toggle('hl', on); el.querySelectorAll('.st').forEach(c=>c.classList.toggle('lit', on && c.dataset.k===s.dataset.k)); };
      ss.forEach((s,n)=>{ const t=()=>act(el,{n}); s.addEventListener('click', t); onKey(s,t); });
    },
    breath(el){
      const halo = el.querySelector('.halo'), core = el.querySelector('.core'), ph = el.querySelector('.phase'), ct = el.querySelector('.count'), rn = el.querySelector('.rn'), btn = el.querySelector('.go'), rows = el.querySelectorAll('.box div');
      const C = cfg(el), SEC = C.seconds || 4, ROUNDS = C.rounds || 4;
      const P = [['Breathe in',1],['Hold',1],['Breathe out',.55],['Hold',.55]];
      let timer=null;
      const scale = s => { halo.style.setProperty('--s', s); core.style.setProperty('--s', s); };
      let msgK=null, phK=null;
      const say=(a,b)=>{ msgK=[a,b]; ph.textContent=t(a); ct.textContent=t(b); };
      function stop(msg){ clearInterval(timer); timer=null; phK=null; btn.textContent=t('▶ Start'); rows.forEach(r=>r.classList.remove('cur')); if(msg) say(msg[0],msg[1]); scale(.55); }
      function start(){
        let k=0; const total=SEC*4*ROUNDS; btn.textContent=t('■ Stop');
        const tick=()=>{ if(k>=total){ stop(['Well done','Notice how you feel right now']); rn.textContent=ROUNDS+' / '+ROUNDS; return; }
          const p=Math.floor(k/SEC)%4, sec=SEC-(k%SEC); phK=P[p][0]; ph.textContent=t(phK); ct.textContent=sec; rn.textContent=(Math.floor(k/(SEC*4))+1)+' / '+ROUNDS;
          if(k%SEC===0){ scale(P[p][1]); rows.forEach((r,i)=>r.classList.toggle('cur', i===p)); } k++; };
        tick(); timer=setInterval(tick,1000);
      }
      el._apply = () => timer ? stop(['Paused','Click start to begin again']) : start();
      btn.addEventListener('click', ()=>act(el,{}));
      el._leave = ()=>{ if(timer) stop(['Ready?','Click start, then follow the circle']); };
      el._relang = ()=>{ btn.textContent = timer ? t('■ Stop') : t('▶ Start'); if(phK) ph.textContent=t(phK); else if(msgK) say(msgK[0], msgK[1]); };
    },
    wheel(el){
      const svg = el.querySelector('svg.wheel'), named = el.querySelector('.named'), NS='http://www.w3.org/2000/svg';
      const W = (cfg(el).groups||[]).map(g=>[g.name, g.color, g.words]);
      const HUB = cfg(el).hub || ['How do','you feel?'];
      const cx=300, cy=300, mk=(tag,attrs)=>{ const n=document.createElementNS(NS,tag); for(const k in attrs) n.setAttribute(k,attrs[k]); return n; };
      const pt=(r,a)=>[cx+r*Math.cos(a), cy+r*Math.sin(a)];
      const arc=(r0,r1,a0,a1)=>{ const [x0,y0]=pt(r1,a0),[x1,y1]=pt(r1,a1),[x2,y2]=pt(r0,a1),[x3,y3]=pt(r0,a0); const lg=(a1-a0)>Math.PI?1:0;
        return `M${x0} ${y0} A${r1} ${r1} 0 ${lg} 1 ${x1} ${y1} L${x2} ${y2} A${r0} ${r0} 0 ${lg} 0 ${x3} ${y3} Z`; };
      const counts = {}; let focus=-1; const labels=[];
      const cores=[], nus=[];
      W.forEach(([name,col,list],ci)=>{
        const SEG=2*Math.PI/W.length, a0=-Math.PI/2+ci*SEG, a1=a0+SEG;
        const g=mk('g',{class:'seg core','data-c':ci, tabindex:0, role:'button'}); g.appendChild(mk('path',{d:arc(70,170,a0,a1),fill:col}));
        const [tx,ty]=pt(122,(a0+a1)/2); const tt=mk('text',{x:tx,y:ty+6,'text-anchor':'middle'}); g.appendChild(tt); labels.push([tt,name]);
        svg.appendChild(g); cores.push(g);
        list.forEach((nm,k)=>{
          const SUB=SEG/list.length, b0=a0+k*SUB, b1=b0+SUB, mid=(b0+b1)/2, idx=nus.length;
          const s=mk('g',{class:'seg nu','data-c':ci,'data-n':idx, tabindex:0, role:'button'}); s.appendChild(mk('path',{d:arc(172,295,b0,b1),fill:col}));
          let deg=mid*180/Math.PI; const flip = deg>90 && deg<270; const [lx,ly]=pt(234,mid);
          const tx2=mk('text',{x:lx,y:ly,'text-anchor':'middle','dominant-baseline':'middle',transform:`rotate(${flip?deg+180:deg} ${lx} ${ly})`}); s.appendChild(tx2); labels.push([tx2,nm]);
          const [bx,by]=pt(282,mid); const bd=mk('g',{class:'badge',style:'display:none'}); bd.appendChild(mk('circle',{cx:bx,cy:by,r:13})); const bt=mk('text',{x:bx,y:by+4.5,'text-anchor':'middle'}); bd.appendChild(bt); s.appendChild(bd);
          s._badge=[bd,bt]; s._name=nm; s._col=col; s._core=ci;
          svg.appendChild(s); nus.push(s);
        });
      });
      const hub=mk('g',{class:'hub'}); hub.appendChild(mk('circle',{cx,cy,r:66})); const h1=mk('text',{x:cx,y:cy-4,'text-anchor':'middle'}), h2=mk('text',{x:cx,y:cy+16,'text-anchor':'middle'});
      hub.append(h1,h2); svg.appendChild(hub); labels.push([h1,HUB[0]],[h2,HUB[1]]);
      function paint(){
        el.classList.toggle('focus', focus>=0);
        [...cores,...nus].forEach(g=>g.classList.toggle('dim', focus>=0 && +g.dataset.c!==focus));
        nus.forEach((s,i)=>{ const c=counts[i]||0; s.classList.toggle('marked',c>0); s._badge[0].style.display=c?'':'none'; s._badge[1].textContent=c; });
        const list=Object.keys(counts).filter(k=>counts[k]>0).sort((a,b)=>counts[b]-counts[a]);
        named.innerHTML = list.length ? '' : '<span class="empty">'+t('Nothing yet')+'</span>';
        list.forEach(i=>{ const s=nus[i], c=document.createElement('span'); c.className='nm'; c.style.background=s._col; c.innerHTML=t(s._name)+' <b>'+counts[i]+'</b>'; named.appendChild(c); });
      }
      el._apply = a => { if(a.k==='core') focus = focus===a.n ? -1 : a.n; if(a.k==='mark'){ counts[a.n]=Math.max(0,(counts[a.n]||0)+a.d); focus=nus[a.n]._core; } if(a.k==='reset'){ for(const k in counts) delete counts[k]; focus=-1; } paint(); };
      cores.forEach((g,n)=>{ const f=()=>act(el,{k:'core',n}); g.addEventListener('click',f); onKey(g,f); });
      nus.forEach((s,n)=>{ s.addEventListener('click',e=>act(el,{k:'mark',n,d:e.shiftKey?-1:1})); onKey(s,()=>act(el,{k:'mark',n,d:1})); });
      el.querySelector('.reset').addEventListener('click',()=>act(el,{k:'reset'}));
      el._relang = ()=>{ labels.forEach(([n,k])=>n.textContent=t(k)); paint(); };
      el._relang();
    },
    body(el){
      const NS='http://www.w3.org/2000/svg', g=el.querySelector('.spots'), box=el.querySelector('.signals');
      const S=(cfg(el).points||[]).map(p=>[p.label,p.x,p.y]);
      const counts=S.map(()=>0), spots=[], rows=[];
      S.forEach(([nm,x,y],n)=>{
        const s=document.createElementNS(NS,'g'); s.setAttribute('class','spot'); s.setAttribute('tabindex','0');
        s.innerHTML=`<circle class="halo" cx="${x}" cy="${y}" r="20"/><circle class="dot" cx="${x}" cy="${y}" r="15"/><text x="${x}" y="${y+4}" text-anchor="middle"></text>`;
        g.appendChild(s); spots.push(s);
        const r=document.createElement('button'); r.className='sig'; r.innerHTML='<span></span><b>0</b>'; box.appendChild(r); rows.push(r);
        const f=e=>act(el,{n,d:e&&e.shiftKey?-1:1}); s.addEventListener('click',f); r.addEventListener('click',f); onKey(s,()=>f());
      });
      function paint(){ S.forEach((_,n)=>{ const c=counts[n]; spots[n].classList.toggle('on',c>0); spots[n].querySelector('text').textContent=c||''; rows[n].classList.toggle('on',c>0); rows[n].querySelector('b').textContent=c; }); }
      el._apply = a => { counts[a.n]=Math.max(0,counts[a.n]+a.d); paint(); };
      el._relang = ()=>{ rows.forEach((r,n)=>r.querySelector('span').textContent=t(S[n][0])); };
      el._relang(); paint();
    },
    reframe(el){
      const C=cfg(el), P=(C.thoughts||[]).map(x=>[x.react, x.reframe]);
      el._pairs=P; const r=el.querySelector('input[type=range]'), tabs=[...el.querySelectorAll('.tab')]; let tab=0;
      const set=v=>{ r.value=v; el.style.setProperty('--v', v/100); };
      function paint(){ tabs.forEach((b,i)=>b.classList.toggle('on',i===tab)); el.querySelector('.th-r').textContent=t(P[tab][0]); el.querySelector('.th-f').textContent=t(P[tab][1]);
        el.querySelector('.feel-r').textContent=t(C.reactFeel||''); el.querySelector('.feel-f').textContent=t(C.reframeFeel||''); }
      el._apply = a => { if(a.k==='v') set(a.v); if(a.k==='tab'){ tab=a.n; set(0); paint(); } };
      r.addEventListener('input',()=>act(el,{k:'v',v:+r.value}));
      tabs.forEach((b,n)=>b.addEventListener('click',()=>act(el,{k:'tab',n})));
      el._relang = paint; paint(); set(0);
    },
    pw(el){
      const segs=[...el.querySelectorAll('.seg')];
      function paint(){ const f=segs.filter(s=>s.classList.contains('fixed')).length, n=segs.length;
        el.querySelector('.mp').style.width=((n-f)/n*100)+'%'; el.querySelector('.mw').style.width=(f/n*100)+'%';
        el.querySelector('.mpn').textContent=n-f; el.querySelector('.mwn').textContent=f; }
      el._apply = a => { segs[a.n].classList.toggle('fixed'); paint(); };
      segs.forEach((s,n)=>{ const f=()=>act(el,{n}); s.addEventListener('click',f); onKey(s,f); });
      paint();
    },
    branch(el){
      const NODES=cfg(el).nodes||{};
      el._nodes=NODES; let hist=[];  // list of [nodeId, optionIndex]
      const node=el.querySelector('.node'), trail=el.querySelector('.trail');
      const curId=()=>{ let id='start'; hist.forEach(([n,o])=>{ id=NODES[n].opts[o][1]; }); return id; };
      function paint(){
        const id=curId(), N=NODES[id]; node.innerHTML='';
        if(N.end){ node.innerHTML=`<div class="end ${N.end}"><h4></h4><p></p></div><div class="lens"><b></b> <span></span></div>`;
          node.querySelector('h4').textContent=t(N.title); node.querySelector('.end p').textContent=t(N.text); node.querySelector('.lens b').textContent=t('Lesson:'); node.querySelector('.lens span').textContent=t(N.lens); }
        else { const p=document.createElement('p'); p.className='ntext'; p.textContent=t(N.text); node.appendChild(p);
          N.opts.forEach(([txt],o)=>{ const b=document.createElement('button'); b.className='opt'; b.innerHTML='<i>'+'ABC'[o]+'</i><span></span>'; b.querySelector('span').textContent=t(txt); b.addEventListener('click',()=>act(el,{k:'go',o})); node.appendChild(b); }); }
        trail.innerHTML = hist.length ? '' : '<li class="none">'+t('No decisions yet')+'</li>';
        hist.forEach(([n,o])=>{ const li=document.createElement('li'); li.textContent=t(NODES[n].opts[o][0]); trail.appendChild(li); });
      }
      el._apply = a => { if(a.k==='go'){ const id=curId(); if(!NODES[id].end) hist.push([id,a.o]); } if(a.k==='back') hist.pop(); if(a.k==='reset') hist=[]; paint(); };
      el.querySelector('.back').addEventListener('click',()=>act(el,{k:'back'}));
      el.querySelector('.restart').addEventListener('click',()=>act(el,{k:'reset'}));
      el._relang=paint; paint();
    },
    rm(el){
      const V=(cfg(el).variants||[]).map(v=>[v.message].concat(v.reactions.map(r=>[r.emoji, r.text, r.fit])));
      el._variants=V; let v=0; const stops=[...el.querySelectorAll('.stop')], people=[...el.querySelectorAll('.person')];
      function paint(){ el.style.setProperty('--v',v); stops.forEach((b,i)=>b.classList.toggle('on',i===v)); el.querySelector('.msg').textContent=t(V[v][0]);
        people.forEach((p,k)=>{ const [em,txt,fit]=V[v][k+1]; p.className='person '+fit; p.querySelector('.em').textContent=em; p.querySelector('.fit').textContent=t({good:'Fits well',ok:'Partly fits',poor:'Doesn’t fit'}[fit]); p.querySelector('.rt').textContent=t(txt);
          const r=p.querySelector('.react'); r.classList.remove('bump'); void r.offsetWidth; r.classList.add('bump'); }); }
      el._apply = a => { v=a.v; paint(); };
      stops.forEach((b,n)=>b.addEventListener('click',()=>act(el,{v:n})));
      el._relang=paint; paint();
    },
    circle(el){
      const cards=[...el.querySelectorAll('.ccard')], CX=360, CY=410;
      const SLOTS={ c:[[360,394],[360,438],[360,480]], i:[[360,250],[360,292],[360,530],[360,572]], x:[[360,158],[360,198],[360,624],[360,664]],
        t:[[790,200],[960,200],[1130,200],[790,280],[960,280],[1130,280],[790,360],[960,360],[1130,360]] };
      const zone=cards.map(()=> 't');
      function layout(){ const used={c:0,i:0,x:0,t:0};
        cards.forEach((c,n)=>{ const z=zone[n], list=SLOTS[z], k=used[z]++; const [x,y]= list[k] || [list[list.length-1][0]+ (k-list.length+1)*10, list[list.length-1][1] + (k-list.length+1)*10];
          c.style.left=x+'px'; c.style.top=y+'px'; c._zone=z; c.classList.toggle('ok', z===c.dataset.z); c.classList.toggle('ko', z!=='t' && z!==c.dataset.z); }); }
      cards.forEach(c=>{ c.style.transform='translate(-50%,-50%)'; });
      el._apply = a => { if(a.k==='reset') zone.fill('t'); else zone[a.n]=a.z; layout(); };
      el._check = on => { el.classList.toggle('check',on); layout(); };
      cards.forEach((c,n)=>{
        c.addEventListener('pointerdown',e=>{ e.preventDefault(); const r=el.getBoundingClientRect(), sc=r.width/1280; const sx=e.clientX, sy=e.clientY, l0=parseFloat(c.style.left), t0=parseFloat(c.style.top);
          c.classList.add('drag'); c.setPointerCapture(e.pointerId);
          const mv=ev=>{ c.style.left=(l0+(ev.clientX-sx)/sc)+'px'; c.style.top=(t0+(ev.clientY-sy)/sc)+'px'; };
          const up=ev=>{ c.removeEventListener('pointermove',mv); c.removeEventListener('pointerup',up); c.classList.remove('drag');
            const x=parseFloat(c.style.left), y=parseFloat(c.style.top), d=Math.hypot(x-CX,y-CY);
            const z = x>660 ? 't' : d<95 ? 'c' : d<185 ? 'i' : d<300 ? 'x' : 't';
            act(el,{n,z}); if(MODE!=='audience') setTimeout(layout,600); };
          c.addEventListener('pointermove',mv); c.addEventListener('pointerup',up); });
      });
      layout();
    },
    stress(el){
      const lamps=[...el.querySelectorAll('.lamp')], lv=[...el.querySelectorAll('.lv')]; let cur=-1;
      function paint(){ lamps.forEach((l,i)=>l.classList.toggle('on',i===cur)); lv.forEach(x=>x.classList.remove('on')); lv[cur+1].classList.add('on'); }
      el._apply = a => { cur = cur===a.n ? -1 : a.n; paint(); };
      lamps.forEach((l,n)=>l.addEventListener('click',()=>act(el,{n})));
    },
    plan(el){
      const f=[...el.querySelectorAll('[data-f]')];
      const PC=cfg(el), PT=PC.sheetTitle||'My Action Plan', KEY=APP+'-plan', LEARN=document.documentElement.classList.contains('learner');
      if(LEARN){ try{ const s=JSON.parse(localStorage.getItem(KEY)||'{}'); f.forEach(x=>{ if(s[x.dataset.f]) x.value=s[x.dataset.f]; }); }catch(e){} }
      const save=()=>{ if(!LEARN) return; const o={}; f.forEach(x=>o[x.dataset.f]=x.value); try{ localStorage.setItem(KEY, JSON.stringify(o)); }catch(e){} };
      el._apply = a => { const x=f.find(y=>y.dataset.f===a.f); if(x && x.value!==a.v) x.value=a.v; save(); };
      f.forEach(x=>x.addEventListener(x.tagName==='SELECT'?'change':'input',()=>act(el,{f:x.dataset.f,v:x.value})));
      const rows=()=>f.map(x=>[x.closest('.fld').querySelector('span').textContent, x.tagName==='SELECT' ? (x.value ? x.options[x.selectedIndex].text : '') : x.value]);
      el.querySelector('.pdf').addEventListener('click',()=>{
        const sh=document.getElementById('planSheet'); const d=new Date();
        sh.innerHTML='<h1></h1><p class="ps-sub"></p>'+rows().map(()=>'<div class="ps-row"><h3></h3><p></p></div>').join('')+'<p class="ps-foot"></p>'; sh.querySelector('.ps-foot').textContent=[META.org, META.title].filter(Boolean).join(' · ');
        sh.querySelector('h1').textContent=t(PT); sh.querySelector('.ps-sub').textContent=d.toLocaleDateString(LANG);
        rows().forEach(([q,a],i)=>{ const r=sh.querySelectorAll('.ps-row')[i]; r.querySelector('h3').textContent=q; r.querySelector('p').textContent=a||'—'; });
        document.documentElement.classList.add('print-plan'); setTimeout(()=>{ window.print(); document.documentElement.classList.remove('print-plan'); }, 50);
      });
      el.querySelector('.txt').addEventListener('click',()=>{
        const txt=t(PT)+'\n'+new Date().toLocaleDateString(LANG)+'\n\n'+rows().map(([q,a])=>q+'\n'+(a||'—')+'\n').join('\n');
        const a=document.createElement('a'); a.href=URL.createObjectURL(new Blob([txt],{type:'text/plain;charset=utf-8'})); a.download=(PC.fileName||'my-action-plan')+'.txt'; document.body.appendChild(a); a.click(); a.remove();
      });
    },
    vote(el){ bars(el, false); },
    mcq(el){ bars(el, true); },
    scale(el){
      const C=cfg(el), cols=[...el.querySelectorAll('.sv')], foot=pollFoot(el), mean=el.querySelector('.pmean b');
      let counts=cols.map(()=>0), pick=-1;
      function paint(){ const tot=sum(counts), mx=Math.max(...counts);
        cols.forEach((c,k)=>{ c.style.setProperty('--p', pct(counts[k],mx)+'%'); c.querySelector('.ct').textContent=counts[k]; c.classList.toggle('top', mx>0 && counts[k]===mx); c.classList.toggle('pick', k===pick); });
        foot.total(tot);
        if(mean) mean.textContent = tot ? (counts.reduce((acc,n,k)=>acc+n*((C.min??1)+k),0)/tot).toLocaleString(LANG,{maximumFractionDigits:1}) : '–'; }
      el._counts = ()=>counts;
      el._apply = a => {
        if(a.reset){ counts=counts.map(()=>0); pick=-1; foot.timer('reset'); }
        if(a.k!==undefined && a.d) counts[a.k]=Math.max(0, counts[a.k]+a.d);
        if(a.pick!==undefined) pick=a.pick;
        if(a.set && a.set.counts) counts=cols.map((_,k)=>+a.set.counts[k]||0);
        if(a.timer) foot.timer(a.timer);
        paint(); };
      el._relang = paint;
      cols.forEach((c,k)=>{
        c.addEventListener('click', e=>act(el, LEARNER ? {pick:k} : {k, d:e.shiftKey?-1:1}));
        c.addEventListener('keydown', e=>{ if(e.key==='-'||e.key==='Backspace'){ e.preventDefault(); e.stopPropagation(); if(!LEARNER) act(el,{k, d:-1}); } }); });
      paint();
    },
    cloud(el){
      const C=cfg(el), box=el.querySelector('.cloud'), foot=pollFoot(el), max=C.maxLength||25;
      let words={};
      const norm = w => w.trim().toLowerCase().replace(/\s+/g,' ').slice(0, max);
      function paint(){
        const list=Object.entries(words).filter(([,n])=>n>0).sort((x,y)=>y[1]-x[1] || x[0].localeCompare(y[0])).slice(0,40);
        const mx=list.length ? list[0][1] : 1, order=[];
        list.forEach((w,i)=> i%2 ? order.push(w) : order.unshift(w));   // biggest words in the middle
        box.textContent='';
        order.forEach(([w,n])=>{ const b=document.createElement('button'); b.className='wd'; b.textContent=w; b.dataset.w=w; b.dataset.n=n;
          b.style.setProperty('--w', mx>1 ? ((n-1)/(mx-1)).toFixed(2) : 0); b.setAttribute('aria-label', w+', '+n);
          b.addEventListener('click', ()=>{ if(!LEARNER) act(el,{w, d:-1}); }); box.appendChild(b); });
        foot.total(sum(Object.values(words))); }
      el._words = ()=>words;
      el._apply = a => {
        if(a.reset){ words={}; foot.timer('reset'); }
        if(a.w){ const w=norm(a.w); if(w) words[w]=Math.max(0,(words[w]||0)+(a.d||1)); }
        if(a.set && a.set.words){ words={}; a.set.words.forEach(x=>{ const w=norm(String(x.text||'')); if(w) words[w]=(words[w]||0)+(+x.n||0); }); }
        if(a.timer) foot.timer(a.timer);
        paint(); };
      entries(el, v=>act(el,{w:v, d:1}));
      paint();
    },
    openq(el){
      const C=cfg(el), wall=el.querySelector('.wall'), foot=pollFoot(el), max=C.maxLength||200;
      let ans=[];
      function paint(){ const vis=ans.filter(x=>!x.hidden); wall.textContent='';
        vis.slice(-30).reverse().forEach(x=>{ const b=document.createElement('button'); b.className='ans'; b.textContent=x.text;
          b.addEventListener('click', ()=>{ if(!LEARNER) act(el,{x:x.id}); }); wall.appendChild(b); });
        foot.total(vis.length); }
      el._answers = ()=>ans;
      el._apply = a => {
        if(a.reset){ ans=[]; foot.timer('reset'); }
        if(a.txt && !ans.some(x=>x.id===a.id)) ans.push({id:a.id, text:String(a.txt).slice(0,max), hidden:false});
        if(a.x){ const x=ans.find(y=>y.id===a.x); if(x) x.hidden=true; }
        if(a.set && a.set.answers) ans=a.set.answers.map(x=>({id:String(x.id), text:String(x.text||'').slice(0,max), hidden:!!x.hidden}));
        if(a.timer) foot.timer(a.timer);
        paint(); };
      entries(el, v=>act(el,{txt:v, id:Date.now().toString(36)+Math.random().toString(36).slice(2,6)}));
      paint();
    },
    poll(el){
      const box = el.querySelector('.qr');
      try{ const q=qrcode(0,'M'); q.addData(box.dataset.url); q.make(); box.innerHTML=q.createSvgTag({cellSize:8,margin:0,scalable:true}); const sv=box.querySelector('svg'); sv.style.width='100%'; sv.style.height='100%'; }
      catch(e){ box.innerHTML = '<div style="display:grid;place-items:center;height:100%;text-align:center;color:#4A5560">QR code</div>'; }
    }
  };
  slides.forEach(s=>{ const h=s.dataset.hook; if(h && hooks[h]) hooks[h](s); });
  /* ---------- links and videos: they open inside the deck, never in a new browser window ----------
     YouTube / Vimeo play in an overlay (youtube-nocookie, Vimeo dnt); other pages too, when the page allows
     being shown inside another (many do not: the overlay always offers «Open in browser»). Nothing external
     loads until the trainer clicks. With a host (?host) the deck only sends `media.open` and the host draws
     the viewer on every screen (docs/contrato-interacciones.md, section 4). */
  const secs = v => { if(!v) return 0; if(/^\d+$/.test(v)) return +v; const m=String(v).match(/^(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?$/); return m ? (+m[1]||0)*3600+(+m[2]||0)*60+(+m[3]||0) : 0; };
  function mediaOf(href){
    let u; try{ u=new URL(href); }catch(e){ return null; }
    if(!/^https?:$/.test(u.protocol)) return null;
    const h=u.hostname.replace(/^(www\.|m\.)/,''), p=u.pathname.split('/').filter(Boolean);
    const start=Math.min(86400, secs(u.searchParams.get('t')||u.searchParams.get('start')||(u.hash.match(/t=([\dhms]+)/)||[])[1]));
    let id=null;
    if(h==='youtu.be') id=p[0];
    else if(/^(youtube\.com|youtube-nocookie\.com)$/.test(h)) id = p[0]==='watch' ? u.searchParams.get('v') : ['embed','shorts','live','v'].includes(p[0]) ? p[1] : null;
    if(id && /^[A-Za-z0-9_-]{11}$/.test(id)) return {kind:'youtube', id, start, url:u.href,
      embed:'https://www.youtube-nocookie.com/embed/'+id+'?autoplay=1&playsinline=1&rel=0'+(start?'&start='+start:'')};
    if(h==='vimeo.com' || h==='player.vimeo.com'){ const v=p.find(x=>/^\d{1,12}$/.test(x));
      if(v) return {kind:'vimeo', id:v, start, url:u.href, embed:'https://player.vimeo.com/video/'+v+'?dnt=1&autoplay=1'+(start?'#t='+start+'s':'')}; }
    return {kind:'web', url:u.href, embed:u.href};
  }
  const mediaOv = document.createElement('div'); mediaOv.id='mediaOv'; mediaOv.hidden=true;
  mediaOv.setAttribute('role','dialog'); mediaOv.setAttribute('aria-modal','true');
  mediaOv.innerHTML='<div class="mo-bar"><span class="mo-title"></span><a class="mo-ext" target="_blank" rel="noopener noreferrer"></a><button type="button" class="mo-close"></button></div>'
    +'<div class="mo-frame"></div><p class="mo-hint"></p>';
  document.body.appendChild(mediaOv);
  let mediaBack=null;
  function closeMedia(){ if(mediaOv.hidden) return; mediaOv.querySelector('.mo-frame').textContent=''; mediaOv.hidden=true; document.documentElement.classList.remove('media-open'); if(mediaBack && mediaBack.focus) mediaBack.focus(); }
  function openMedia(href, title, ev){
    const m=mediaOf(href); if(!m) return;
    const name=String(title||'').replace(/\s+/g,' ').trim().slice(0,200);
    if(HOST){   // the host shows it on every screen; only a real click by the trainer in the shared window
      if(VIEW || MODE!=='audience' || !ev || !ev.isTrusted) return;
      toHost(Object.assign({t:'media.open', url:m.url, kind:m.kind}, m.id ? {id:m.id, start:m.start} : {}, name ? {title:name} : {}));
      return;
    }
    if(MODE!=='audience') return;   // thumbnails in the presenter view: never
    mediaBack=document.activeElement;
    mediaOv.setAttribute('aria-label', name || m.url);
    mediaOv.querySelector('.mo-title').textContent = name || (m.kind==='web' ? new URL(m.url).hostname : m.kind==='youtube' ? 'YouTube' : 'Vimeo');
    const ext=mediaOv.querySelector('.mo-ext'); ext.href=m.url; ext.textContent=t('Open in browser');
    mediaOv.querySelector('.mo-close').textContent=t('Close viewer')+' (Esc)';
    mediaOv.querySelector('.mo-hint').textContent = m.kind==='web' ? t('If the page stays blank, it does not allow being shown inside another one: open it in the browser.') : t('If the video does not play, open it in the browser.');
    const box=mediaOv.querySelector('.mo-frame'); box.textContent='';
    if(m.kind==='youtube' && location.protocol==='file:'){   // YouTube refuses to play inside a page opened as a file (error 153)
      // one click: the video opens on YouTube in a new tab (at its start second); the viewer only if the browser blocks it
      const w=window.open(m.url, '_blank'); if(w){ try{ w.opener=null; }catch(x){} return; }
      const msg=document.createElement('div'); msg.className='mo-msg';
      const p=document.createElement('p'); p.textContent=t('YouTube does not play videos inside a presentation opened as a file. Open it in the browser, or present from atrioo Live or a web address.');
      const go=document.createElement('a'); go.className='mo-go'; go.href=m.url; go.target='_blank'; go.rel='noopener noreferrer'; go.textContent=t('Watch on YouTube');
      msg.append(p, go); box.appendChild(msg); mediaOv.querySelector('.mo-hint').textContent='';
      mediaOv.hidden=false; document.documentElement.classList.add('media-open'); go.focus(); return;
    }
    const li=m.kind==='web' && META.links && META.links[m.url];   // checked when the course was converted (converter/link_check.py)
    if(li && li.embed===false){   // the site forbids being shown inside another page: its snapshot, or straight to a new tab
      const open=()=>{ const w=window.open(m.url, '_blank'); if(w){ try{ w.opener=null; }catch(x){} } return !!w; };
      if(!li.image && open()) return;
      const msg=document.createElement('div'); msg.className='mo-msg'+(li.image?' mo-snap':'');
      if(li.image){
        const img=document.createElement('img'); img.src=li.image; img.alt=t('Snapshot of the page')+(li.title?': '+li.title:'');
        const p=document.createElement('p'); p.textContent=t('Snapshot of the page')+(li.checked?' ('+li.checked+')':'')+'. '+t('This site cannot be shown live inside the presentation.');
        msg.append(img, p);
      } else {
        const p=document.createElement('p'); p.textContent=t('This site cannot be shown live inside the presentation.'); msg.append(p);
      }
      const go=document.createElement('a'); go.className='mo-go'; go.href=m.url; go.target='_blank'; go.rel='noopener noreferrer'; go.textContent=t('Open the real page');
      msg.appendChild(go); box.appendChild(msg); mediaOv.querySelector('.mo-hint').textContent='';
      mediaOv.hidden=false; document.documentElement.classList.add('media-open'); go.focus(); return;
    }
    const f=document.createElement('iframe');
    f.src=m.embed; f.title=name || m.url; f.allow='autoplay; encrypted-media; picture-in-picture; fullscreen';
    f.allowFullscreen=true; f.referrerPolicy='strict-origin-when-cross-origin';
    if(m.kind==='web'){ f.className='web'; } if(m.kind==='web') f.setAttribute('sandbox','allow-scripts allow-same-origin allow-forms allow-popups allow-presentation');
    box.appendChild(f);
    mediaOv.hidden=false; document.documentElement.classList.add('media-open');
    mediaOv.querySelector('.mo-close').focus();
  }
  mediaOv.querySelector('.mo-close').addEventListener('click', closeMedia);
  // registered before every other key handler: while the viewer is open, keys belong to it
  // (stopping propagation keeps default actions: Tab still moves focus, Enter still presses the buttons)
  addEventListener('keydown', e=>{ if(mediaOv.hidden) return; if(e.key==='Escape') closeMedia(); e.stopImmediatePropagation(); }, true);
  document.addEventListener('click', e=>{
    const el=e.target.closest && e.target.closest('a[href], [data-media]'); if(!el || el.closest('#mediaOv')) return;
    const href=el.dataset.media || el.getAttribute('href') || ''; if(!/^https?:\/\//i.test(href)) return;
    e.preventDefault(); e.stopPropagation(); openMedia(href, el.dataset.mediaTitle || el.textContent, e);
  });
  /* auto-fit: shrink the font of .fit boxes until their content fits (generic slides fed by long PPT text);
     data-grow="32" on a box: with little text the font grows first, up to that size, the same for all such boxes of the slide */
  function fitText(){
    // steps not shown yet sit 14px lower (their entrance animation): without this, that offset reads as overflow
    document.documentElement.classList.add('fitting');
    slides.forEach(sl=>{ const boxes=sl.querySelectorAll('.fit'), ti=sl.querySelector(':scope > .title'); if(!boxes.length && !ti) return;
      const hidden = getComputedStyle(sl).display==='none'; if(hidden){ sl.style.display='block'; sl.style.visibility='hidden'; }
      // a title that wraps would run into the kicker and the content under it: smaller, down to 30px, until it fits one line
      // (still too long at 30px: it may also take the width up to the logo, down to 26px)
      if(ti){ ti.style.fontSize=''; ti.style.maxWidth=''; const cs=getComputedStyle(ti);
        if(cs.position==='absolute' && parseFloat(cs.top)<60){ const k=ti.querySelector('.kicker'), kh=k?k.offsetHeight+6:0, wraps=()=>ti.offsetHeight-kh > fs*1.12*1.5; let fs=parseFloat(cs.fontSize), n=0;
          while(wraps() && fs>30 && n++<20){ fs-=2; ti.style.fontSize=fs+'px'; }
          if(wraps()){ ti.style.maxWidth='1040px'; while(wraps() && fs>26 && n++<30){ fs-=2; ti.style.fontSize=fs+'px'; } } } }
      const over = el => el.scrollHeight>el.clientHeight+1 || el.scrollWidth>el.clientWidth+1;
      boxes.forEach(el=>el.style.fontSize='');
      const grow=[...boxes].filter(el=>el.dataset.grow);
      if(grow.length){ const max=Math.min(...grow.map(el=>+el.dataset.grow)), set=v=>grow.forEach(el=>el.style.fontSize=v?v.toFixed(1)+'px':'');
        let fs=Math.max(...grow.map(el=>parseFloat(getComputedStyle(el).fontSize))), good=0;
        while(!grow.some(over) && fs<max){ good=fs; fs=Math.min(max, fs*1.05); set(fs); }
        if(good && grow.some(over)) set(good); }
      boxes.forEach(el=>{ let fs=parseFloat(getComputedStyle(el).fontSize), n=0;
        while(over(el) && fs>12 && n++<60){ fs*=0.95; el.style.fontSize=fs.toFixed(1)+'px'; } });
      if(hidden){ sl.style.display=''; sl.style.visibility=''; } });
    document.documentElement.classList.remove('fitting');
  }
  fitText(); try{ document.fonts.ready.then(fitText); }catch(e){}
  langHooks.push(fitText); a11yHooks.push(fitText);
  setLang(LANG, true);
  if(MODE!=='presenter') setA11y(store.get('deck-a11y')==='1', true);
  /* ---------- accessibility layer ---------- */
  const live = document.createElement('div'); live.className='sr-only'; live.setAttribute('aria-live','polite'); live.setAttribute('role','status'); document.body.appendChild(live);
  let sayT=null;
  function say(msg){ if(!msg || MODE==='embed' || MODE==='presenter') return; clearTimeout(sayT); live.textContent=''; sayT=setTimeout(()=>{ live.textContent=msg; }, 60); }
  const EMO = /[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}\u{2B00}-\u{2BFF}\u{FE0F}\u{1F000}-\u{1F2FF}]/gu;
  const plain = s => (s||'').replace(EMO,'').replace(/\s+/g,' ').trim();
  const txt = (root, sel) => { const n = sel ? root.querySelector(sel) : root; if(!n) return ''; const s=(n.innerText||n.textContent||''); return plain(s.replace(/\s*\n+\s*/g,'. ')); };

  // logo: one accessible name
  document.querySelectorAll('.logo').forEach(l=>{ l.setAttribute('role','img'); l.setAttribute('aria-label', META.org || l.textContent.trim()); [...l.childNodes].forEach(c=>{ if(c.nodeType===1) c.setAttribute('aria-hidden','true'); }); });
  // decorative emoji in reactions
  document.querySelectorAll('.s-rm .em').forEach(e=>e.setAttribute('aria-hidden','true'));
  // iceberg drawing is an image with a description
  document.querySelectorAll('svg.berg').forEach(s=>s.setAttribute('role','img'));
  // slides as labelled groups
  slides.forEach(s=>{ s.setAttribute('role','group'); s.setAttribute('aria-roledescription','slide'); });

  // states + accessible names, recomputed after every interaction and language change
  function syncAria(s){
    s.querySelectorAll('.q4').forEach(q=>q.setAttribute('aria-expanded', q.classList.contains('open')));
    s.querySelectorAll('.s-resp .card').forEach(c=>c.setAttribute('aria-pressed', c.classList.contains('flip')));
    s.querySelectorAll('.stage').forEach(c=>c.setAttribute('aria-pressed', c.classList.contains('sel')));
    s.querySelectorAll('.lamp,.stop,.tab').forEach(c=>c.setAttribute('aria-pressed', c.classList.contains('on')));
    s.querySelectorAll('.s-pw .seg').forEach(c=>c.setAttribute('aria-pressed', c.classList.contains('fixed')));
    s.querySelectorAll('.emo').forEach(b=>b.setAttribute('aria-label', plain(b.firstChild ? b.childNodes[0].textContent : '')+', '+txt(b,'.n')));
    s.querySelectorAll('.s-wheel .seg').forEach(g=>{ const tx=g.querySelector(':scope > text'); const bd=g.querySelector('.badge text'); g.setAttribute('aria-label', (tx?tx.textContent:'') + (bd && bd.textContent ? ', '+bd.textContent : '')); });
    s.querySelectorAll('.s-body .spot').forEach((g,i)=>{ const row=s.querySelectorAll('.sig')[i]; if(row) g.setAttribute('aria-label', txt(row,'span')+', '+txt(row,'b')); g.setAttribute('role','button'); });
    s.querySelectorAll('.s-circle .ccard').forEach(c=>c.setAttribute('aria-label', plain(c.textContent)+' · '+zoneName(c._zone||'t')+' · '+t('press 1, 2 or 3 to place it, 0 to send it back')));
    s.querySelectorAll('button, .chip').forEach(b=>{ if(b.matches('.emo,.popt,.sv,.wd')) return; const p=plain(b.textContent); if(p && p!==b.textContent.trim() && !b.dataset.alEn) b.setAttribute('aria-label', p); });
    s.querySelectorAll('.popt').forEach(o=>{ const n=+txt(o,'.ct b')||0; o.setAttribute('aria-label', txt(o,'.lt')+'. '+txt(o,'.tx')
      + (LEARNER ? '' : ', '+n+' '+t(n===1?'vote':'votes')) + (s.classList.contains('revealed') && o.classList.contains('ok') ? ', '+t('correct answer') : ''));
      if(LEARNER) o.setAttribute('aria-pressed', o.classList.contains('pick')); });
    s.querySelectorAll('.sv').forEach(c=>{ const n=+txt(c,'.ct')||0; c.setAttribute('aria-label', txt(c,'.v') + (LEARNER ? '' : ', '+n+' '+t(n===1?'vote':'votes')));
      if(LEARNER) c.setAttribute('aria-pressed', c.classList.contains('pick')); });
    s.querySelectorAll('.wd').forEach(b=>b.setAttribute('aria-label', b.dataset.w+', '+b.dataset.n+(LEARNER?'':' · '+t('click to remove one'))));
    s.querySelectorAll('.ans').forEach(b=>{ if(!LEARNER) b.setAttribute('aria-label', plain(b.textContent)+' · '+t('click to hide')); });
  }
  function zoneName(z){ return t({c:'I control', i:'I influence', x:"I can't control", t:'Not placed yet'}[z]); }

  // what to announce after each interaction
  function describe(s, a){
    const h=s.dataset.hook;
    try{
      if(h==='quiz') return t('Group guess:')+' '+a.v+'%';
      if(h==='domains'){ const q=s.querySelectorAll('.q4')[a.n]; return q.classList.contains('open') ? txt(q,'h3')+'. '+txt(q,'.desc') : txt(q,'h3')+' '+t('closed'); }
      if(h==='emotions'){ const b=s.querySelectorAll('.emo')[a.n]; return b.getAttribute('aria-label'); }
      if(h==='flip'){ const c=s.querySelectorAll('.card')[a.n]; return c.classList.contains('flip') ? txt(c,'.letter')+': '+txt(c,'.back') : txt(c,'.front'); }
      if(h==='gross'){ const g=s.querySelectorAll('.stage')[a.n]; const lit=[...s.querySelectorAll('.st.lit b')].map(b=>plain(b.textContent)).join(', '); return txt(g,'.chev')+(lit?': '+lit:''); }
      if(h==='wheel'){ if(a.k==='reset') return t('Nothing yet'); if(a.k==='mark'){ const g=s.querySelectorAll('.s-wheel .nu')[a.n]; return g.getAttribute('aria-label'); } return s.querySelectorAll('.s-wheel .core')[a.n].getAttribute('aria-label'); }
      if(h==='body'){ const r=s.querySelectorAll('.sig')[a.n]; return txt(r,'span')+': '+txt(r,'b'); }
      if(h==='reframe'){ if(a.k==='tab') return txt(s,'.th-r'); const side=a.v>=50; if(side===s._side) return ''; s._side=side; return side ? t('Reframe')+': '+txt(s,'.th-f') : t('React')+': '+txt(s,'.th-r'); }
      if(h==='pw'){ const g=s.querySelectorAll('.s-pw .seg')[a.n]; return g.classList.contains('fixed') ? txt(g,'.w') : txt(g,'.p'); }
      if(h==='branch') return txt(s,'.node');
      if(h==='rm'){ const p=s.querySelectorAll('.person'); return txt(s,'.stop.on')+'. '+txt(p[0],'h4')+': '+txt(p[0],'.rt')+' '+txt(p[1],'h4')+': '+txt(p[1],'.rt'); }
      if(h==='circle'){ if(a.k==='reset') return ''; const c=s.querySelectorAll('.ccard')[a.n]; return plain(c.textContent)+' → '+zoneName(a.z); }
      if(h==='stress'){ const v=s.querySelector('.lv.on'); return v ? txt(v) : ''; }
      if(h==='breath') return txt(s,'.phase');
      if(h==='vote'||h==='mcq'||h==='scale'){
        if(a.reset) return t('Answers reset');
        if(a.reveal) { const o=s.querySelector('.popt.ok'); return o ? t('Correct answer:')+' '+txt(o,'.lt')+'. '+txt(o,'.tx') : ''; }
        const o=s.querySelectorAll(h==='scale'?'.sv':'.popt')[a.k!==undefined?a.k:a.pick]; return o ? o.getAttribute('aria-label') : ''; }
      if(h==='cloud') return a.reset ? t('Answers reset') : a.w ? a.w+', '+((s._words&&s._words()[a.w.trim().toLowerCase()])||0) : '';
      if(h==='openq') return a.reset ? t('Answers reset') : a.txt ? a.txt : a.x ? t('Answer hidden') : '';
    }catch(e){}
    return '';
  }
  slides.forEach(s=>{ if(!s._apply) return; const orig=s._apply; s._apply = a=>{ orig(a); syncAria(s); say(describe(s,a)); }; syncAria(s); });
  langHooks.push(()=>{ slides.forEach(syncAria); live.textContent=''; });

  // circle of control with the keyboard
  slides.filter(s=>s.dataset.hook==='circle').forEach(s=>{
    const tray=s.querySelector('.tray'); const k=document.createElement('p'); k.className='khint'; k.textContent='Keyboard: Tab to a card, then 1 = I control, 2 = I influence, 3 = I can’t control, 0 = back to the tray'; tray.appendChild(k);
    s.querySelectorAll('.ccard').forEach((c,n)=>{ c.setAttribute('tabindex','0'); c.setAttribute('role','button');
      c.addEventListener('keydown', e=>{ const z={'1':'c','2':'i','3':'x','0':'t'}[e.key]; if(z){ e.preventDefault(); e.stopPropagation(); act(s,{n,z}); } }); });
  });
  function labelSlide(i){ const s=slides[i]; s.setAttribute('aria-label', t('Slide')+' '+(i+1)+' '+t('of')+' '+N+': '+t(s.dataset.title)); }
  slides.forEach((_,i)=>labelSlide(i));
  langHooks.push(()=>slides.forEach((_,i)=>labelSlide(i)));
  /* ---------- reading mode: a linear, zoomable, screen-reader friendly version of every slide ---------- */
  const COURSE = META.title || document.title;
  const reader = document.createElement('div'); reader.id='reader'; reader.setAttribute('lang', LANG); document.body.appendChild(reader);
  const E = (tag, text, cls) => { const n=document.createElement(tag); if(text!=null) n.textContent=text; if(cls) n.className=cls; return n; };
  const list = (items, ordered) => { const l=E(ordered?'ol':'ul'); items.forEach(x=>{ const li=E('li'); if(typeof x==='string') li.textContent=x; else li.appendChild(x); l.appendChild(li); }); return l; };
  const isReading = () => document.documentElement.classList.contains('reading');

  function titleOf(s){
    const te = s.querySelector('h1, .title, .ptitle, .big'); if(!te) return {text:t(s.dataset.title), kicker:''};
    const parts = te.querySelectorAll('.w, .big > span'); const k = te.querySelector('.kicker');
    let text = parts.length ? [...parts].map(p=>plain(p.textContent)).join(' ') : plain([...te.childNodes].filter(n=>!(n.nodeType===1 && n.classList.contains('kicker'))).map(n=>n.textContent).join(' '));
    return {text, kicker: k ? plain(k.textContent) : ''};
  }

  // generic: clone the slide and flatten it
  function linear(s){
    const c = s.cloneNode(true);
    c.querySelectorAll('aside, .logo, h1, .title, .ptitle, .big, script, input, .n, .typing, .halo, .core, .ring-wrap, .qr, .reset, .mini, .go, .pbtn, .tap, .khint, .bar, .zone, .thumb, .track, .fill, .ticks, .guess-label, .panel, .rule, .badge .dot, .blob, .light, .round, .read, .strack, .rslider, .intensity, .meter, .ibar, .priv, .em, [aria-hidden="true"]').forEach(n=>n.remove());
    c.querySelectorAll('svg').forEach(sv=>{ const items=[...sv.querySelectorAll('text')].map(x=>plain(x.textContent)).filter(Boolean); if(items.length) sv.replaceWith(list([...new Set(items)])); else sv.remove(); });
    c.querySelectorAll('button').forEach(b=>{ const tx=plain(b.textContent); if(!tx){ b.remove(); return; } b.replaceWith(E('p', tx)); });
    c.querySelectorAll('*').forEach(n=>{ ['tabindex','role','id','aria-pressed','aria-expanded','aria-live','style'].forEach(a=>n.removeAttribute(a)); });
    c.querySelectorAll('img').forEach(i=>{ i.loading='lazy'; });
    const box = E('div', null, 'lin'); [...c.childNodes].forEach(n=>box.appendChild(n)); return box;
  }

  const custom = {
    explore(s){ const d=E('div'); s.querySelectorAll('.x-panel').forEach(pn=>{ const h=pn.querySelector('h3'); d.appendChild(E('h3', h?plain(h.textContent):''));
      pn.querySelectorAll('p').forEach(p=>d.appendChild(E('p', plain(p.textContent)))); const li=[...pn.querySelectorAll('li')].map(x=>plain(x.textContent)); if(li.length) d.appendChild(list(li)); }); return d; },
    video(s){ const d=E('div', null, 'lin'), b=s.querySelector('[data-media]'); if(!b) return d;
      const a=document.createElement('a'); a.href=b.dataset.media; a.textContent=t('Play video')+': '+(b.dataset.mediaTitle||b.dataset.media); const p=E('p'); p.appendChild(a); d.appendChild(p);
      const cap=s.querySelector('.vcap'); if(cap) d.appendChild(E('p', plain(cap.textContent))); return d; },
    vote(s){ const d=E('div'); d.appendChild(E('p', txt(s,'.pq'))); d.appendChild(list([...s.querySelectorAll('.popt')].map(o=>txt(o,'.lt')+'. '+txt(o,'.tx')))); return d; },
    mcq(s){ const d=custom.vote(s); const o=s.querySelectorAll('.popt')[cfg(s).correct]; if(o) d.appendChild(E('p', t('Correct answer:')+' '+txt(o,'.lt')+'. '+txt(o,'.tx'))); return d; },
    scale(s){ const d=E('div'); d.appendChild(E('p', txt(s,'.pq'))); const C=cfg(s), ends=[...s.querySelectorAll('.sends span')].map(x=>plain(x.textContent));
      d.appendChild(E('p', t('Scale')+': '+(C.min??1)+(ends[0]?' ('+ends[0]+')':'')+' – '+(C.max??5)+(ends[1]?' ('+ends[1]+')':''))); return d; },
    cloud(s){ const d=E('div'); d.appendChild(E('p', txt(s,'.pq'))); return d; },
    openq(s){ const d=E('div'); d.appendChild(E('p', txt(s,'.pq'))); return d; },
    wheel(s){ const d=E('div'); d.appendChild(E('p', txt(s,'.lead')));
      const items=[...s.querySelectorAll('.s-wheel .core')].map(core=>{ const c=core.dataset.c; const nus=[...s.querySelectorAll('.s-wheel .nu[data-c="'+c+'"] > text')].map(x=>x.textContent); return plain(core.querySelector('text').textContent)+': '+nus.join(', '); });
      d.appendChild(E('h3', t('Emotions and nuances'))); d.appendChild(list(items)); return d; },
    body(s){ const d=E('div'); d.appendChild(E('p', txt(s,'.lead'))); d.appendChild(E('h3', t('Where stress can show up'))); d.appendChild(list([...s.querySelectorAll('.sig span')].map(x=>x.textContent))); d.appendChild(E('p', txt(s,'.insight'))); return d; },
    reframe(s){ const d=E('div'); d.appendChild(E('p', txt(s,'.sit'))); const tb=E('table'); const hr=E('tr'); hr.append(E('th', t('Reactive thought')), E('th', t('Reframed thought'))); tb.appendChild(hr);
      (s._pairs||[]).forEach(([r,f])=>{ const tr=E('tr'); tr.append(E('td', t(r)), E('td', t(f))); tb.appendChild(tr); }); d.appendChild(tb); return d; },
    pw(s){ const d=E('div'); const segs=[...s.querySelectorAll('.s-pw .seg')];
      const PC=cfg(s); d.appendChild(E('h3', t(PC.beforeLabel||'Before'))); d.appendChild(E('p', segs.map(g=>plain(g.querySelector('.p').textContent)).join(' ')));
      d.appendChild(E('h3', t(PC.afterLabel||'After'))); d.appendChild(E('p', segs.map(g=>plain(g.querySelector('.w').textContent)).join(' ')));
      d.appendChild(E('p', txt(s,'.fact'))); return d; },
    branch(s){ const N=s._nodes||{}; const d=E('div','', 'tree');
      const walk=(id, seen)=>{ const n=N[id]; const box=E('div'); if(!n) return box;
        if(n.end){ box.appendChild(E('p', t('Outcome')+': '+t(n.title)+'. '+t(n.text), 'end')); box.appendChild(E('p', t('Lesson:')+' '+t(n.lens))); return box; }
        box.appendChild(E('p', t(n.text))); const ul=E('ul');
        n.opts.forEach(([o,next],k)=>{ const li=E('li'); li.appendChild(E('p', 'ABC'[k]+'. '+t(o))); if(!seen.has(next)) li.appendChild(walk(next, new Set([...seen,next]))); ul.appendChild(li); });
        box.appendChild(ul); return box; };
      d.appendChild(walk('start', new Set(['start']))); return d; },
    rm(s){ const d=E('div'); const ppl=[...s.querySelectorAll('.person')];
      d.appendChild(list(ppl.map(p=>txt(p,'h4')+': '+txt(p,'.pr'))));
      const tb=E('table'); const hr=E('tr'); hr.append(E('th', t('Style')), E('th', t(cfg(s).messageLabel||'Message')), E('th', txt(ppl[0],'h4')), E('th', txt(ppl[1],'h4'))); tb.appendChild(hr);
      const fit={good:'Fits well',ok:'Partly fits',poor:'Doesn’t fit'};
      (s._variants||[]).forEach((v,i)=>{ const tr=E('tr'); tr.append(E('td', txt(s.querySelectorAll('.stop')[i])), E('td', t(v[0])), E('td', t(fit[v[1][2]])+'. '+t(v[1][1])), E('td', t(fit[v[2][2]])+'. '+t(v[2][1]))); tb.appendChild(tr); });
      d.appendChild(tb); return d; },
    circle(s){ const d=E('div'); d.appendChild(E('h3', t('Suggested answer')));
      [['c','.r1'],['i','.r2'],['x','.r3']].forEach(([z,sel])=>{ const name=plain(s.querySelector(sel).textContent); d.appendChild(E('h4', name)); d.appendChild(list([...s.querySelectorAll('.ccard[data-z="'+z+'"]')].map(c=>plain(c.textContent)))); });
      d.appendChild(E('p', txt(s,'.remember'))); return d; },
    breath(s){ const d=E('div'); d.appendChild(list([...s.querySelectorAll('.box div')].map(r=>[...r.querySelectorAll('span')].map(x=>x.textContent).join(': ')), true)); d.appendChild(E('p', t('Repeat four rounds, about 64 seconds.'))); return d; },
    plan(s){ const d=E('div'); d.appendChild(list([...s.querySelectorAll('.fld > span')].map(x=>plain(x.textContent).replace(/^\d+\s*·\s*/,'')), true));
      const b=E('button', t('Complete your plan on the slide'), 'plan-go'); b.addEventListener('click', ()=>{ setReading(false); render(slides.indexOf(s), 0); setTimeout(()=>{ const f=s.querySelector('select, textarea'); if(f) f.focus(); }, 300); }); d.appendChild(b); return d; }
  };

  function buildReader(){
    const y = scrollY; reader.innerHTML=''; reader.setAttribute('lang', LANG);
    const bar=E('div', null, 'rbar'); bar.appendChild(E('span', t('Reading mode')+' · '+t(COURSE), 'rt'));
    const btns=E('div', null, 'rbtns');
    const back=E('button', t('Slide view')); back.addEventListener('click', ()=>setReading(false));
    const lb=E('button', '', 'lang-btn'); lb.textContent=LANGS.map(x=>x.toUpperCase()).join(' / ').replace(LANG.toUpperCase(), '['+LANG.toUpperCase()+']'); lb.addEventListener('click', ()=>setLang(nextLang()));
    const ab=E('button', t('Accessible mode'), 'a11y-btn'); ab.classList.toggle('on', document.documentElement.classList.contains('a11y')); ab.addEventListener('click', ()=>{ setA11y(!document.documentElement.classList.contains('a11y')); ab.classList.toggle('on'); });
    btns.append(back, lb, ab); bar.appendChild(btns); reader.appendChild(bar);
    const main=E('main'); main.setAttribute('id','reader-main');
    const h1=E('h1', t(COURSE)); h1.setAttribute('tabindex','-1'); h1.style.fontSize='2rem'; h1.style.marginBottom='1rem'; main.appendChild(h1);
    const toc=E('nav', null, 'toc'); toc.setAttribute('aria-label', t('Contents')); toc.appendChild(E('h2', t('Contents')));
    const tl=E('ol'); toc.appendChild(tl); main.appendChild(toc);
    slides.forEach((s,i)=>{
      const {text, kicker} = titleOf(s);
      const sec=E('section', null, 'rs'); sec.id='r-'+(i+1); sec.setAttribute('aria-labelledby', 'rh-'+(i+1));
      const h=E('h2'); h.id='rh-'+(i+1); h.appendChild(E('span', t('Slide')+' '+(i+1)+' '+t('of')+' '+N, 'rnum')); h.appendChild(document.createTextNode(text)); sec.appendChild(h);
      if(kicker) sec.appendChild(E('p', kicker));
      const body=E('div', null, 'body'); const hk=s.dataset.hook;
      body.appendChild(custom[hk] ? custom[hk](s) : linear(s)); sec.appendChild(body);
      const ex=s.querySelector('aside.explain'); if(ex){ const k=E('div', null, 'key'); k.appendChild(E('b', t('Key idea'))); k.appendChild(E('span', plain(ex.textContent))); sec.appendChild(k); }
      const g=E('button', t('View this slide'), 'goto'); g.addEventListener('click', ()=>{ setReading(false); render(i, 0); }); sec.appendChild(g);
      main.appendChild(sec);
      const a=E('a', text); a.href='#r-'+(i+1); a.addEventListener('click', e=>{ e.preventDefault(); sec.scrollIntoView(); h.setAttribute('tabindex','-1'); h.focus(); }); const li=E('li'); li.appendChild(a); tl.appendChild(li);
    });
    reader.appendChild(main); scrollTo(0, y);
  }
  function setReading(on){
    document.documentElement.classList.toggle('reading', on); store.set('deck-reading', on?'1':'0');
    document.querySelectorAll('.reader-btn').forEach(b=>b.setAttribute('aria-pressed', on));
    if(on){ buildReader(); scrollTo(0,0); const h=reader.querySelector('h1'); if(h) h.focus(); say(t('Reading mode')); }
    else { reader.innerHTML=''; fit(); say(slides[cur].getAttribute('aria-label')); }
  }
  langHooks.push(()=>{ if(isReading()) buildReader(); });

  if(MODE==='audience'){
    // buttons: help bar (trainer) and learner panel
    const hb=E('button', t('Reading mode'), 'reader-btn'); hb.addEventListener('click', ()=>setReading(true));
    const hs=E('span', null, 'k2'); const kb=E('kbd','R'); hs.append(kb, hb); document.getElementById('help').insertBefore(hs, document.getElementById('openP'));
    const lt=document.querySelector('#lpanel .ltools'); if(lt){ const lbn=E('button', t('Reading mode'), 'reader-btn'); lbn.addEventListener('click', ()=>setReading(true)); lt.insertBefore(lbn, lt.querySelector('.lang-btn')); }
    // keyboard: in reading mode, arrows scroll the page instead of changing slides
    addEventListener('keydown', e=>{
      const typing = e.target.matches && e.target.matches('textarea,select,input');
      if(isReading()){
        if(!typing){ const k=e.key.toLowerCase(); if(k==='r'||k==='escape') setReading(false); else if(k==='l') setLang(nextLang()); else if(k==='a') setA11y(!document.documentElement.classList.contains('a11y')); }
        e.stopPropagation(); return;
      }
      if(!typing && (e.key==='r'||e.key==='R')){ e.stopPropagation(); setReading(true); }
    }, true);
    if(LEARNER && store.get('deck-reading')==='1') setTimeout(()=>setReading(true), 0);
  }


  /* step side-effects that need JS */
  function onSteps(el){
    if(el.dataset.hook==='ice'){ el.querySelector('.below').classList.toggle('on', st>=1); }
    if(el.dataset.hook==='circle' && el._check){ el._check(st>=1); }
  }
  // iceberg: first → reveals the underwater layer, second shows tips
  const ice = slides.find(s=>s.dataset.hook==='ice');
  if(ice){ const g = document.createElement('i'); g.className='step ice-proxy'; g.style.display='none'; ice.querySelector('.text').prepend(g); }

  /* counters */
  function count(el){ el.querySelectorAll('[data-count]').forEach(c=>{ const to=+c.dataset.count; if(MODE==='embed'){ c.textContent=to; return; } const t0=performance.now()+300, d=1400;
    const f=now=>{ const p=Math.min(1,Math.max(0,(now-t0)/d)); c.textContent=Math.round(to*(1-Math.pow(1-p,3))); if(p<1) requestAnimationFrame(f); }; c.textContent=0; requestAnimationFrame(f); }); }

  /* ---------- navigation ---------- */
  function render(i, s, fromRemote){
    i = Math.max(0, Math.min(N-1, i));
    const changed = i!==cur || !slides[i].classList.contains('active');
    if(changed){ const old = slides[cur]; if(old && old._leave) old._leave(); slides.forEach((el,k)=>el.classList.toggle('active', k===i)); }
    cur = i; const steps = stepsOf(slides[i]); st = Math.max(0, Math.min(steps.length, s));
    steps.forEach((x,k)=>x.classList.toggle('on', k<st));
    onSteps(slides[i]);
    if(changed) count(slides[i]);
    if(changed && slides[i]._onShow) slides[i]._onShow();
    if(changed && MODE==='audience') say(slides[i].getAttribute('aria-label'));
    document.querySelector('#bar i').style.width = ((i+1)/N*100)+'%';
    if(MODE==='audience') fillDrawer();
    if(LEARNER) fillLearner();
    if(MODE==='audience'){ try{ history.replaceState(null,'','#'+(i+1)+(st?'.'+st:'')); }catch(e){} broadcast(); }
    if(MODE==='audience' && hostReady && !fromRemote && (i!==hostAt.i || st!==hostAt.s)){ hostAt={i, s:st}; toHost({t:'nav', i, s:st}); }
    if(changed) dispatchEvent(new CustomEvent('deck:slide', {detail:{i, n:N}}));   // for wrappers such as the SCORM bridge
  }
  let hostAt = {i:-1, s:-1}, hostReady = false;
  function next(){ const n = stepsOf(slides[cur]).length; if(st<n) render(cur, st+1); else if(cur<N-1) render(cur+1, 0); }
  function prev(){ if(st>0) render(cur, st-1); else if(cur>0) render(cur-1, stepsOf(slides[cur-1]).length); }
  window.deck = {go: i=>render(i, 0), get i(){ return cur; }, n: N};   // read by the SCORM bridge (build/scorm.py)

  /* ---------- presenter link (postMessage; works from file:// too) ---------- */
  let pWin = null;
  /* message bus: direct window link + BroadcastChannel + localStorage events (any one is enough) */
  const seen = new Set(); let bc=null; const handlers=[];
  try{ bc = new BroadcastChannel(APP); bc.onmessage = e=>recv(e.data, null); }catch(e){}
  addEventListener('storage', e=>{ if(e.key===APP+'-msg' && e.newValue){ try{ recv(JSON.parse(e.newValue), null); }catch(_){} } });
  function recv(d, src){ if(VIEW) return; if(!d||d.app!==APP||!d.id||seen.has(d.id)) return; seen.add(d.id); handlers.forEach(h=>h(d, src)); }
  function bus(m, target){ if(VIEW) return; const d=Object.assign({app:APP, id: Math.random().toString(36).slice(2)+Date.now()}, m);
    seen.add(d.id);
    if(target && !target.closed){ try{ target.postMessage(d,'*'); }catch(e){} }
    if(bc){ try{ bc.postMessage(d); }catch(e){} }
    try{ localStorage.setItem(APP+'-msg', JSON.stringify(d)); }catch(e){} }
  addEventListener('message', e=>recv(e.data, e.source));
  function broadcast(){ bus({t:'state', i:cur, s:st}, pWin); }
  function toast(msg){ const t=document.getElementById('toast'); t.innerHTML=msg; t.style.display='block'; clearTimeout(t._h); t._h=setTimeout(()=>t.style.display='none', 6000); }
  function openPresenter(){ if(HOST) return;
    pWin = window.open(BASE+'?presenter', 'deck-presenter', 'width=1300,height=820');
    if(!pWin){ toast(t('The browser blocked the presenter pop-up. Showing notes at the bottom instead. For Teams, download the HTML and open it locally, then press P.')); document.getElementById('drawer').classList.add('open'); }
  }

  function fillDrawer(){ const el=slides[cur]; const n=el.querySelector('aside.notes'); document.getElementById('dTitle').textContent=(cur+1)+' / '+N+' · '+t(el.dataset.title); document.getElementById('dBody').innerHTML = n ? n.innerHTML : '<p>'+t('No notes for this slide.')+'</p>'; }
  function fillLearner(){ const el=slides[cur], x=el.querySelector('aside.explain'); document.getElementById('lCount').textContent=(cur+1)+' / '+N;
    document.getElementById('lExp').innerHTML='<span class="lt"></span>'+(x?x.innerHTML:''); document.getElementById('lExp').querySelector('.lt').textContent=t(el.dataset.title); }
  function toggleDrawer(){ if(HOST) return; document.getElementById('drawer').classList.toggle('open'); }
  if(MODE==='audience'){
    document.getElementById('notesBtn').addEventListener('click', toggleDrawer);
    document.getElementById('dClose').addEventListener('click', toggleDrawer);
    handlers.push((d, src)=>{
      if(d.t==='hello'){ if(src) pWin = src; broadcast(); }
      if(d.t==='act-req' && slides[d.i] && slides[d.i]._apply){ slides[d.i]._apply(d.a); bus({t:'act', i:d.i, a:d.a}, pWin); }
      if(d.t==='cmd'){ if(d.c==='next') next(); else if(d.c==='prev') prev(); else if(d.c==='goto') render(d.i, d.s||0); }
      if(d.t==='lang') setLang(d.l, true);
      if(d.t==='a11y') setA11y(d.on, true);
    });
    addEventListener('keydown', e=>{
      if(e.target.matches('textarea,select,input')) return;
      const k=e.key;
      if(['ArrowRight','PageDown',' ','ArrowDown'].includes(k)){ e.preventDefault(); next(); }
      else if(['ArrowLeft','PageUp','ArrowUp'].includes(k)){ e.preventDefault(); prev(); }
      else if(k==='Home') render(0,0); else if(k==='End') render(N-1,0);
      else if((k==='p'||k==='P') && !LEARNER) openPresenter();
      else if((k==='n'||k==='N') && !LEARNER) toggleDrawer();
      else if(k==='l'||k==='L') setLang(nextLang());
      else if(k==='a'||k==='A') setA11y(!document.documentElement.classList.contains('a11y'));
      else if(k==='f'||k==='F'){ if(!document.fullscreenElement) document.documentElement.requestFullscreen?.(); else document.exitFullscreen?.(); }
    });
    document.getElementById('openP').addEventListener('click', openPresenter);
    langOut = l => bus({t:'lang', l}, pWin);
    a11yOut = on => bus({t:'a11y', on}, pWin);
    langHooks.push(()=>{ fillDrawer(); if(LEARNER) fillLearner(); });
    ['hLang','lLang'].forEach(id=>document.getElementById(id).addEventListener('click',()=>setLang(nextLang())));
    ['hA11y','lA11y'].forEach(id=>document.getElementById(id).addEventListener('click',()=>setA11y(!document.documentElement.classList.contains('a11y'))));
    document.getElementById('lPrev').addEventListener('click', prev); document.getElementById('lNext').addEventListener('click', next);
    setInterval(broadcast, 3000);
    const help=document.getElementById('help'); let ht=setTimeout(()=>help.classList.add('hide'), 7000);
    addEventListener('mousemove', e=>{
      // never cover a control of the slide (question footers, entry boxes) with the help bar
      if(e.target.closest && e.target.closest('.slide button, .slide input, .slide form, .slide [role=button]')){ help.classList.add('hide'); clearTimeout(ht); return; }
      if(e.clientY>innerHeight-90){ help.classList.remove('hide'); clearTimeout(ht); ht=setTimeout(()=>help.classList.add('hide'), 3000);} });
    const h = (location.hash.slice(1)||'1').split('.'); render((+h[0]||1)-1, +h[1]||0);
  }

  if(MODE==='embed'){
    addEventListener('message', e=>{ const d=e.data; if(!d||d.app!==APP) return;
      if(d.t==='show') render(d.i, d.s);
      if(d.t==='lang') setLang(d.l, true);
      if(d.t==='apply' && slides[d.i] && slides[d.i]._apply) slides[d.i]._apply(d.a); });
    if(LIVE) addEventListener('keydown', e=>{ if(e.target.matches('textarea,select,input')) return; const k=e.key;
      const c = ['ArrowRight','PageDown',' ','ArrowDown'].includes(k) ? 'next' : ['ArrowLeft','PageUp','ArrowUp'].includes(k) ? 'prev' : null;
      if(c){ e.preventDefault(); parent.postMessage({app:APP, t:'key-up', c}, '*'); } });
    render(+(qs.get('i')||0), +(qs.get('s')||0));
  }

  if(MODE==='presenter'){
    document.title = 'Presenter · ' + document.title;
    const opener = window.opener;
    const ifCur = document.getElementById('ifCur'), ifNext = document.getElementById('ifNext');
    ifCur.src = BASE+'?embed&live&i=0&s=0'; ifNext.src = BASE+'?embed&i=1&s=0';
    const status = document.getElementById('pStatus');
    const send = m => bus(m, opener);
    function fitFrames(){ document.querySelectorAll('.p-frame').forEach(f=>{ const s=f.clientWidth/1280; f.querySelector('iframe').style.transform='scale('+s+')'; }); }
    addEventListener('resize', fitFrames); new ResizeObserver(fitFrames).observe(document.getElementById('fCur')); fitFrames();
    let P={i:0,s:0};
    function show(i,s){
      P={i,s}; const el=slides[i], n=stepsOf(el).length;
      const post=(f,m)=>{ try{ f.contentWindow.postMessage(Object.assign({app:APP,t:'show'},m),'*'); }catch(e){} };
      post(ifCur,{i,s});
      const ni = s<n ? i : i+1, ns = s<n ? s+1 : 0;
      if(ni<N){ post(ifNext,{i:ni,s:ns}); document.getElementById('fNext').style.visibility='visible'; document.getElementById('pNextLbl').textContent = s<n ? t('Next: build step')+' '+(s+1)+' / '+n : t('Next:')+' '+(ni+1)+'. '+t(slides[ni].dataset.title); }
      else { document.getElementById('fNext').style.visibility='hidden'; document.getElementById('pNextLbl').textContent=t('End of deck'); }
      document.getElementById('pCurLbl').textContent = t('Current:')+' '+(i+1)+' / '+N+' · '+t(el.dataset.title);
      document.getElementById('pSteps').innerHTML = n ? Array.from({length:n},(_,k)=>'<i class="'+(k<s?'on':'')+'"></i>').join('') : '';
      const notes = el.querySelector('aside.notes'); document.getElementById('pNotes').innerHTML = notes ? notes.innerHTML : '<p style="opacity:.6">'+t('No notes for this slide.')+'</p>';
    }
    [ifCur,ifNext].forEach(f=>f.addEventListener('load', ()=>show(P.i,P.s)));
    let last=0;
    addEventListener('message', e=>{ const d=e.data; if(!d||d.app!==APP||e.source!==ifCur.contentWindow) return;
      if(d.t==='act-up') send({t:'act-req', i:d.i, a:d.a});
      if(d.t==='key-up') send({t:'cmd', c:d.c}); });
    handlers.push(d=>{ if(d.t==='act'){ try{ ifCur.contentWindow.postMessage({app:APP, t:'apply', i:d.i, a:d.a}, '*'); }catch(e){} } });
    handlers.push(d=>{ if(d.t!=='state') return; last=Date.now(); status.className='p-status ok'; status.textContent=t('Connected to audience window'); show(d.i,d.s); });
    const toFrames = m => [ifCur,ifNext].forEach(f=>{ try{ f.contentWindow.postMessage(Object.assign({app:APP},m),'*'); }catch(e){} });
    langOut = l => { send({t:'lang', l}); toFrames({t:'lang', l}); };
    handlers.push(d=>{ if(d.t==='lang'){ setLang(d.l, true); toFrames({t:'lang', l:d.l}); } if(d.t==='a11y') document.getElementById('pA11y').classList.toggle('on', d.on); });
    langHooks.push(()=>show(P.i,P.s));
    let a11yOn = store.get('deck-a11y')==='1'; document.getElementById('pA11y').classList.toggle('on', a11yOn);
    document.getElementById('pLang').onclick=()=>setLang(nextLang());
    document.getElementById('pA11y').onclick=()=>{ a11yOn=!a11yOn; document.getElementById('pA11y').classList.toggle('on', a11yOn); send({t:'a11y', on:a11yOn}); };
    addEventListener('keydown', e=>{ if(e.key==='l'||e.key==='L') setLang(nextLang()); });
    show(0,0); send({t:'hello'});
    setInterval(()=>{ if(Date.now()-last>4000){ send({t:'hello'}); } if(Date.now()-last>7000){ status.className='p-status off'; status.textContent=t('Not connected: is the presentation open in this browser?'); } }, 2000);
    document.getElementById('pNext').onclick=()=>send({t:'cmd',c:'next'});
    document.getElementById('pPrev').onclick=()=>send({t:'cmd',c:'prev'});
    addEventListener('keydown', e=>{ const k=e.key;
      if(['ArrowRight','PageDown',' ','ArrowDown'].includes(k)){ e.preventDefault(); send({t:'cmd',c:'next'}); }
      else if(['ArrowLeft','PageUp','ArrowUp'].includes(k)){ e.preventDefault(); send({t:'cmd',c:'prev'}); } });
    const TK=APP+'-timer'; let tm=null; try{ tm=JSON.parse(localStorage.getItem(TK)); }catch(e){}
    if(!tm || (tm.start && Date.now()-tm.start>12*3600e3)) tm={acc:0,start:null};
    const saveTm=()=>{ try{ localStorage.setItem(TK, JSON.stringify(tm)); }catch(e){} };
    const elapsed=()=>tm.acc+(tm.start?Date.now()-tm.start:0);
    const tb=document.getElementById('pTimer');
    const paintTb=()=>{ tb.textContent = tm.start ? t('⏸ Pause') : (elapsed()>0 ? t('▶ Resume') : t('▶ Start timer')); tb.classList.toggle('primary', !tm.start); document.getElementById('pEl').classList.toggle('stopped', !tm.start); };
    const toggleTm=()=>{ if(tm.start){ tm.acc+=Date.now()-tm.start; tm.start=null; } else tm.start=Date.now(); saveTm(); paintTb(); };
    tb.onclick=toggleTm;
    document.getElementById('pReset').onclick=()=>{ tm={acc:0,start:null}; saveTm(); paintTb(); };
    addEventListener('keydown', e=>{ if(e.key==='t'||e.key==='T') toggleTm(); });
    paintTb(); langHooks.push(paintTb);
    /* layout: compact (half screen beside Teams) or full; remembered per computer */
    const lb=document.getElementById('pLayout');
    function applyLayout(){ const pref=store.get('deck-layout'); const compact = pref ? pref==='compact' : innerWidth<1000;
      document.documentElement.classList.toggle('compact', compact); lb.textContent = compact ? t('▭ Full') : t('◧ Compact'); fitFrames(); }
    lb.onclick=()=>{ store.set('deck-layout', document.documentElement.classList.contains('compact') ? 'full' : 'compact'); applyLayout(); };
    addEventListener('resize', ()=>{ if(!store.get('deck-layout')) applyLayout(); });
    addEventListener('keydown', e=>{ if(e.key==='c'||e.key==='C') lb.click(); });
    let nfs=+(store.get('deck-nfs')||20); const setN=v=>{ nfs=Math.max(14,Math.min(36,v)); document.getElementById('pNotes').style.setProperty('--nfs', nfs+'px'); store.set('deck-nfs', nfs); };
    document.getElementById('pSmall').onclick=()=>setN(nfs-2); document.getElementById('pBig').onclick=()=>setN(nfs+2); setN(nfs);
    applyLayout();
    const pad=n=>String(n).padStart(2,'0');
    setInterval(()=>{ const s=Math.floor(elapsed()/1000); document.getElementById('pEl').textContent=(s>=3600?Math.floor(s/3600)+':':'')+pad(Math.floor(s/60)%60)+':'+pad(s%60);
      const d=new Date(); document.getElementById('pClock').textContent=pad(d.getHours())+':'+pad(d.getMinutes()); }, 500);
  }

  /* ---------- host bridge (Teams Presenter) ---------- */
  if(HOST){
    const pub = el => { const c = cfg(el); if(!c.pollId) return null; const o = Object.assign({}, c); delete o.correct; return o; };
    const manifest = () => ({ t:'ready', id:META.id||'', title:META.title||document.title, lang:LANG, langs:LANGS,
      slides: slides.map(el=>{ const n=el.querySelector('aside.notes'), q=pub(el), c=cfg(el);
        const m = { title: plain(t(el.dataset.title||'')), steps: stepsOf(el).length, notes: n ? n.innerHTML : '' };
        if(q){ m.poll = q; if(c.correct!==undefined) m.secret = {correct:c.correct}; }
        return m; }) });
    const byPoll = id => slides.find(el=>cfg(el).pollId===id);
    /* live voting (H4): open/close buttons send poll.request; poll.state paints the server's results */
    let link = null;
    const qs1 = (el, s) => el.querySelector(s);
    function paintLive(el){ const L=el._live, b=qs1(el,'.plive'); if(!b) return;
      b.classList.toggle('on', L.status==='open');
      b.textContent = L.status==='open' ? '■ '+t('Close voting') : '● '+t(L.status==='closed' ? 'Reopen voting' : 'Open voting');
      b.setAttribute('aria-pressed', L.status==='open' ? 'true' : 'false');
      const box=qs1(el,'.plink'); if(box && link){ box.querySelector('.pl-u').textContent=t('Vote at')+' '+link.voteUrl.replace(/^https?:\/\//,'');
        box.querySelector('.pl-c').textContent=t('Code')+' '+link.code; box.title=link.voteUrl;
        const f=qs1(el,'.pfoot'); if(f) box.style.maxWidth=Math.max(200, f.offsetLeft-box.offsetLeft-24)+'px'; } }   // never run under the footer
    function paintLink(el){ if(!link || !el._live) return; let box=qs1(el,'.plink');
      if(!box){ box=document.createElement('div'); box.className='plink'; box.innerHTML='<span class="pl-q" aria-hidden="true"></span><span class="pl-t"><b class="pl-c"></b><span class="pl-u"></span></span>';
        el.appendChild(box); }
      try{ const q=qrcode(0,'M'); q.addData(link.voteUrl); q.make(); box.querySelector('.pl-q').innerHTML=q.createSvgTag({cellSize:4,margin:0,scalable:true}); }catch(e){}
      el.classList.add('haslink'); paintLive(el); }
    slides.forEach(el=>{ const c=cfg(el), foot=qs1(el,'.pfoot'); if(!c.pollId || !foot || !el._apply) return;
      el._live = {status:'idle'}; el._onShow = ()=>paintLive(el);
      if(window.ResizeObserver) new ResizeObserver(()=>{ if(link && el.classList.contains('active')) paintLive(el); }).observe(foot);   // footer grows with totals, % correct, timer
      const b=document.createElement('button'); b.className='plive'; foot.insertBefore(b, qs1(foot,'.preset'));
      b.addEventListener('click', ()=>{ const q=pub(el);
        if(el._live.status==='open') toHost({t:'poll.request', pollId:c.pollId, op:'close'});
        else toHost(Object.assign({t:'poll.request', pollId:c.pollId, op:'open', poll:q}, c.correct!==undefined ? {secret:{correct:c.correct}} : {})); });
      // with server results, Reset clears the server's answers (manual tally stays local)
      el.addEventListener('click', e=>{ if(el.classList.contains('live') && e.target.closest('.preset')){ e.stopPropagation(); toHost({t:'poll.request', pollId:c.pollId, op:'reset'}); } }, true);
      paintLive(el); });
    /* vote.where {where:'meeting'}: attendees vote in Teams Presenter's meeting card, not in the chat */
    let voteWhere = null;
    function paintWhere(el){ if(voteWhere!=='meeting' || !el._live) return; let c=qs1(el,'.pwhere');
      if(!c){ c=document.createElement('span'); c.className='chip pwhere'; el.appendChild(c); }
      c.textContent='🗳 '+t('Vote in the meeting card'); el.classList.add('inmeeting'); }
    langHooks.push(()=>slides.forEach(el=>{ if(el._live){ paintLive(el); paintWhere(el); } }));
    addEventListener('message', e=>{
      if(e.source!==parent) return; const d=e.data; if(!d || d.hd!==1) return;
      if(d.t==='nav' && Number.isInteger(d.i)){ hostAt={i:d.i, s:d.s|0}; render(d.i, d.s|0, true); }
      if(d.t==='act' && slides[d.i] && slides[d.i]._apply) slides[d.i]._apply(d.a);
      if(d.t==='replay' && Array.isArray(d.acts)) d.acts.forEach(x=>{ if(slides[x.i] && slides[x.i]._apply) slides[x.i]._apply(x.a); });
      if(d.t==='lang') setLang(d.l, true);
      if(d.t==='poll.state'){ const el=byPoll(d.pollId); if(el && el._apply){ const r=d.results||{};
        if(el._live){ el._live.status = d.status==='open' || d.status==='closed' ? d.status : 'idle'; el.classList.toggle('live', el._live.status!=='idle'); el.classList.toggle('voting', d.status==='open'); paintLive(el); }
        el._apply({set:{counts:r.counts||[], words:r.words||[], answers:(r.answers||[]).filter(x=>!x.hidden), status:d.status, correct:d.correct}}); } }
      if(d.t==='vote.where' && d.where==='meeting'){ voteWhere='meeting'; slides.forEach(paintWhere); }
      if(d.t==='link' && typeof d.voteUrl==='string' && /^https?:\/\//.test(d.voteUrl)){ link={voteUrl:d.voteUrl, code:String(d.code||'')}; slides.forEach(paintLink); }
    });
    langOut = l => toHost({t:'lang', l});
    toHost(manifest()); hostAt = {i:cur, s:st}; hostReady = true;
  }
})();
