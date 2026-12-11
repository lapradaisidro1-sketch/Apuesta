/* PropLab extras: boleto guardado, Top 10 del día, semáforo, historial de picks y app instalable.
   Usa las globales de index.html (state, find, analyze, hit, windowOf...). Todo se guarda en este navegador. */
(()=>{
const LS=(k,v)=>{try{if(v===undefined)return JSON.parse(localStorage.getItem('pl_'+k));localStorage.setItem('pl_'+k,JSON.stringify(v))}catch(e){return null}};
const hoyTx=new Intl.DateTimeFormat('es-MX',{day:'2-digit',month:'2-digit',timeZone:'America/Hermosillo'}).format(new Date());
const hoyISO=new Intl.DateTimeFormat('en-CA',{timeZone:'America/Hermosillo'}).format(new Date());
const fechaJuego=p=>{const[d,m]=p.time.slice(0,5).split('/'),y=+hoyISO.slice(0,4);return`${+m<+hoyISO.slice(5,7)-6?y+1:y}-${m}-${d}`};
const ok=k=>{try{const p=find(k.id);return !!p&&p.props.some(x=>x.m===k.m)}catch(e){return false}};
let ready=false,V='top';const saved=LS('slip');

/* --- Boleto guardado --- */
const corr=()=>{const gm=state.slip.map(k=>{try{return match(find(k.id))}catch(e){return''}});
 document.querySelectorAll('#slip .pick').forEach((el,i)=>{if(gm.filter(x=>x===gm[i]).length>1)el.style.borderLeft='4px solid var(--r)'});
 if(gm.some((x,i)=>gm.indexOf(x)!==i))$('slip').insertAdjacentHTML('beforeend','<p class="r">⚠ Hay picks del mismo partido (marcados en rojo): no son independientes, así que el momio y el valor esperado del parlay son solo aproximados y muchas casas no permiten combinarlos.</p>')};
const slip0=slip;window.slip=function(){slip0();corr();if(ready)LS('slip',state.slip);
 if(state.slip.length)$('slip').insertAdjacentHTML('beforeend','<div class="acts"><button data-x="save">📒 Registrar en historial</button></div>')};

/* --- Historial: se califica solo con los partidos reales de data.json --- */
const hist=()=>LS('hist')||[];
function registrar(){const H=hist();for(const k of state.slip){const p=find(k.id),pr=p.props.find(x=>x.m===k.m),a=analyze(p,pr,k.line,k.side),d=fechaJuego(p);
 if(H.some(h=>h.id===k.id&&h.m===k.m&&h.date===d))continue;
 H.push({id:k.id,name:p.name,m:k.m,side:k.side,line:k.line,odds:a.odds.o,prob:+a.prob.toFixed(3),date:d,opp:p.opp,res:null})}LS('hist',H)}
function calificar(){const H=hist();let ch=false;for(const h of H){if(h.res)continue;let p;try{p=find(h.id)}catch(e){}if(!p)continue;
 const g=p.log.find(x=>x.opp===h.opp&&Math.abs(Date.parse(x.date)-Date.parse(h.date))<=1.5*864e5);if(!g)continue;
 const v=g[h.m];h.v=v;h.res=v===h.line?'P':(h.side==='over'?v>h.line:v<h.line)?'W':'L';
 h.val=h.res==='W'?(decimal(h.odds)-1)*100:h.res==='L'?-100:0;ch=true}if(ch)LS('hist',H)}

/* --- Vistas --- */
const rows=(lgs,hoy)=>lgs.flatMap(lg=>dataService.getLeague(lg).players.filter(p=>!hoy||p.time.slice(0,5)===hoyTx)
 .flatMap(p=>p.props.map(pr=>{const side=bestSide(p,pr);return{p,pr,side,a:analyze(p,pr,pr.line,side)}})));
const tabs=()=>`<div class="row">${[['top','⭐ Mejor del día'],['sem','🚦 Semáforo'],['hist','📒 Historial']].map(([k,t])=>`<button data-x="${k}" class="${V===k?'on':''}">${t}</button>`).join('')}<button data-x="close">✕ Cerrar</button></div>`;
function top(){const ok=x=>season(x.p).length>=10&&x.a.edge<30;let r=rows(['NBA','NFL'],true).filter(ok),aviso='';
 if(!r.length){r=rows(['NBA','NFL'],false).filter(ok);aviso='<p class="mu">Hoy no hay partidos: se muestran los próximos días.</p>'}
 r=r.sort((x,y)=>!!y.pr.book-!!x.pr.book||y.a.edge-x.a.edge).slice(0,10);
 const mv=(pr,side)=>{const m=pr.mov,b=pr.base||pr;return!m?'':m.line!==pr.line?`<div class="r">↕ Línea ${m.line} → ${pr.line} desde la apertura</div>`:m[side]!==b[side]?`<div class="r">↕ Momio ${fmtO(m[side])} → ${fmtO(b[side])} desde la apertura</div>`:''};
 const les=(p,m)=>(p.imp||[]).filter(i=>i.out&&i.d[m]).map(i=>`<div class="mu">🩹 Sin ${esc(i.name)} (fuera hoy): ${f1(i.d[m][1])} vs ${f1(i.d[m][0])} con él, ${i.n} juegos.</div>`).join('');
 return`<h3 style="margin:12px 0 2px">Top 10 del día</h3><p class="mu" style="margin:0">Primero los de momio real, luego por ventaja del modelo (mínimo 10 juegos). Es una estimación, no una garantía.</p>${aviso}`+
 (r.map(({p,pr,side,a})=>{const h=hit(p.log.slice(0,10),pr.m,pr.line,side);
  return`<article class="card" style="margin-top:8px"><b>${esc(p.name)}</b> <span class="mu">${p.team} · ${match(p)} · ${p.time}</span>
  <p style="margin:6px 0"><b class="${side==='over'?'g':'r'}">${sideTx(side)} ${pr.line}</b> ${NAMES[pr.m]} <b>${fmtO(a.odds.o)}</b> <span class="mu">${pr.best?'mejor: '+esc(pr.best[side])+' ('+esc(pr.book)+')':pr.book?'real · '+esc(pr.book):'momio supuesto'}</span> · <span class="${a.edge>0?'g':'r'}">Ventaja ${sign(a.edge)}</span></p>
  <p class="mu" style="margin:0 0 6px">Proyecto ${f1(a.proj.value)}; lo cumplió ${h.h} de ${h.n} en sus últimos 10.</p>${mv(pr,side)}${les(p,pr.m)}
  <div class="acts"><button data-open="${p.id}|${pr.m}|${side}">Análisis</button><button data-add="${p.id}|${pr.m}|${side}|${pr.line}">+ Boleto</button></div></article>`}).join('')||'<div class="card">No hay picks.</div>')}
function sem(){const cel=h=>h.pct===null?'<span class="cell">—</span>':`<span class="cell ${h.pct>=60?'hi':h.pct<=40?'lo':''}">${h.pct}%</span>`;
 const W=['5','10','20','season'],r=rows([state.lg],false).filter(x=>state.mkt==='all'||x.pr.m===state.mkt)
  .map(x=>({...x,h:W.map(w=>hit(windowOf(x.p,w),x.pr.m,x.pr.line,x.side))})).sort((x,y)=>(y.h[1].pct??-1)-(x.h[1].pct??-1)).slice(0,60);
 return`<div class="row" style="margin-top:8px">${['NBA','NFL'].map(l=>`<button data-lg="${l}" class="${state.lg===l?'on':''}">${l}</button>`).join('')}</div>
 <div class="row">${['all',...MKTS[state.lg]].map(k=>`<button data-mkt="${k}" class="${state.mkt===k?'on':''}">${k==='all'?'Todos':NAMES[k]}</button>`).join('')}</div>
 <p class="mu">Cuántas veces cumplió su mejor lado. Verde ≥60%, rojo ≤40%.</p>
 <div class="xr mu"><span style="flex:1">Jugador</span><span class="cell" style="background:none">L5</span><span class="cell" style="background:none">L10</span><span class="cell" style="background:none">L20</span><span class="cell" style="background:none">Temp.</span></div>`+
 (r.map(({p,pr,side,h})=>`<div class="xr"><div style="flex:1;min-width:0"><button data-open="${p.id}|${pr.m}|${side}" style="border:0;background:none;padding:0;text-align:left;font-weight:700">${esc(p.name)}</button><div class="mu">${sideTx(side)} ${pr.line} ${NAMES[pr.m]}</div></div>${h.map(cel).join('')}</div>`).join('')||'<div class="card">Sin datos.</div>')}
function his0(){const H=hist(),G=H.filter(h=>h.res),W=G.filter(h=>h.res==='W').length,L=G.filter(h=>h.res==='L').length,tot=G.reduce((a,h)=>a+h.val,0);
 if(!H.length)return'<div class="card" style="margin-top:12px">Aún no hay picks. Agrega picks al boleto y toca «Registrar en historial». Se califican solos cuando el partido ya aparece en los datos.</div>';
 let c=0;const pts=G.map(h=>c+=h.val),mx=Math.max(100,...pts.map(Math.abs)),n=Math.max(pts.length,2),
 svg=pts.length?`<svg viewBox="0 0 300 70" style="width:100%"><line x1="0" x2="300" y1="35" y2="35" stroke="var(--mu)" stroke-dasharray="3 3"/><polyline fill="none" stroke="var(--${tot>=0?'g':'r'})" stroke-width="2" points="${pts.map((v,i)=>`${i*300/(n-1)},${35-v/mx*32}`).join(' ')}"/></svg>`:'';
 const ms=[...new Set(G.map(h=>h.m))].map(m=>{const g=G.filter(h=>h.m===m&&h.res!=='P'),w=g.filter(h=>h.res==='W').length,mod=mean(g.map(h=>h.prob))*100,real=g.length?w/g.length*100:0;return{m,n:g.length,mod,real}}).filter(x=>x.n).sort((a,b)=>(a.real-a.mod)-(b.real-b.mod));
 return`<h3 style="margin:12px 0 6px">Historial</h3><section class="card"><div class="kv"><div><span class="mu">Récord</span><b>${W}-${L}</b></div><div><span class="mu">Acierto</span><b>${W+L?Math.round(W/(W+L)*100):0}%</b></div><div><span class="mu">Ganancia ($100 c/u)</span><b class="${tot>=0?'g':'r'}">${tot>=0?'+':'-'}$${Math.abs(Math.round(tot))}</b></div></div>${svg}<div class="mu">Acumulado apostando $100 fijos por pick. ${H.length-G.length} pendientes.</div></section>
 ${ms.length?`<section class="card" style="margin-top:8px"><b>Dónde falla el modelo</b><table><tr><th>Mercado</th><th>Picks</th><th>Modelo</th><th>Real</th></tr>${ms.map(x=>`<tr><td>${NAMES[x.m]}</td><td>${x.n}</td><td>${Math.round(x.mod)}%</td><td class="${x.real<x.mod-8?'r':x.real>x.mod+8?'g':''}">${Math.round(x.real)}%</td></tr>`).join('')}</table><div class="mu">Si «Real» queda muy abajo de «Modelo», ese mercado está sobreestimado. Con pocos picks no concluye nada.</div></section>`:''}
 <section class="card" style="margin-top:8px">${H.slice().reverse().slice(0,40).map(h=>`<div class="xr"><div>${h.res==='W'?'✅':h.res==='L'?'❌':h.res==='P'?'➖':'⏳'} ${esc(h.name)}<div class="mu">${sideTx(h.side)} ${h.line} ${NAMES[h.m]} · ${fmtO(h.odds)} · ${h.date.slice(5)}${h.res?' · salió '+h.v:''}</div></div><b class="${h.val>0?'g':h.val<0?'r':'mu'}">${h.res?(h.val>=0?'+':'-')+'$'+Math.abs(Math.round(h.val)):''}</b></div>`).join('')}</section>
 <div class="acts"><button data-x="clear">Borrar historial</button></div>`}
let BT=null;
function prueba(){if(!BT){const T=[0,5,10];BT=T.map(()=>({n:0,h:0}));
 for(const lg of['NBA','NFL'])for(const p of dataService.getLeague(lg).players)for(const pr of p.props)for(let i=0;i<8&&i<p.log.length;i++){
  const g=p.log[i];if(!g.cur)continue;const q={...p,log:p.log.slice(i+1),home:g.home,opp:g.opp,dvp:{},pace:1},s=q.log.filter(x=>x.cur);if(s.length<5)continue;
  const line=Math.floor((mean(s.slice(0,10).map(x=>x[pr.m]))+mean(s.map(x=>x[pr.m])))/2)+.5,pj=projection(q,pr.m),po=clamp(probOver(pj.value,pj.sd,line,pr.m)),side=po>=.5?'over':'under',edge=((side==='over'?po:1-po)-.5238)*100;
  if(g[pr.m]===line)continue;const w=side==='over'?g[pr.m]>line:g[pr.m]<line;T.forEach((t,k)=>{if(edge>=t){BT[k].n++;BT[k].h+=w}})}}
 return`<section class="card" style="margin-top:12px"><b>Prueba del modelo con partidos pasados</b><p class="mu" style="margin:4px 0">Para cada juego reciente, el modelo solo usó lo anterior a ese juego. Línea de referencia propia (no de una casa); para ganar a -110 hace falta acertar 52.4%.</p><table><tr><th>Ventaja del modelo</th><th>Picks</th><th>Acierto</th></tr>${[0,5,10].map((t,k)=>{const b=BT[k],p=b.n?b.h/b.n*100:0;return`<tr><td>≥ ${t}%</td><td>${b.n}</td><td class="${b.n<30?'':p>=52.4?'g':'r'}">${b.n?Math.round(p)+'%':'—'}</td></tr>`}).join('')}</table><div class="mu">Si el acierto no sube cuando sube la ventaja, la «ventaja» es ruido.</div></section>`}
const sync=()=>`<section class="card" style="margin-top:8px"><b>Pasar el historial a otro dispositivo</b><div class="acts"><button data-x="exp">Copiar</button><button data-x="imp">Pegar</button></div></section>`;
const his=()=>his0()+prueba()+sync();
function show(v){V=v;$('xp').hidden=false;$('xc').innerHTML=tabs()+({top,sem,hist:his}[v])()}

/* --- Comparar casas: usa el mejor momio de cada lado entre las casas con la misma línea --- */
function mejores(){for(const lg of['NBA','NFL'])for(const p of dataService.getLeague(lg).players)for(const pr of p.props){
 const b=(pr.books||[]).filter(x=>x.line===pr.line);if(b.length<2)continue;
 const bo=b.reduce((a,x)=>x.over>a.over?x:a),bu=b.reduce((a,x)=>x.under>a.under?x:a);
 pr.base={over:pr.over,under:pr.under};pr.over=bo.over;pr.under=bu.under;pr.best={over:bo.book,under:bu.book};pr.book='mejor de '+b.length+' casas'}}

/* --- Montaje --- */
document.body.insertAdjacentHTML('beforeend','<style>#xp{position:fixed;inset:0;background:var(--bg);z-index:3;overflow:auto;padding:12px 0 140px}#xp[hidden]{display:none}.xr{display:flex;align-items:center;gap:6px;border-bottom:1px solid var(--ln);padding:8px 0}.cell{display:inline-block;min-width:46px;text-align:center;border-radius:6px;padding:2px 4px;font-weight:700;background:var(--ln);flex:none}.cell.hi{background:var(--g);color:var(--bg)}.cell.lo{background:var(--r);color:var(--bg)}</style><div id="xp" hidden><div class="wrap" id="xc"></div></div>');
$('mkts').insertAdjacentHTML('afterend','<div class="row"><button data-x="top">⭐ Mejor del día</button><button data-x="sem">🚦 Semáforo</button><button data-x="hist">📒 Historial</button></div>');
document.addEventListener('click',e=>{const b=e.target.closest('button'),d=b&&b.dataset.x;
 if(d==='close')$('xp').hidden=true;else if(d==='save'){registrar();show('hist')}
 else if(d==='exp'){const t=JSON.stringify(hist());(navigator.clipboard?navigator.clipboard.writeText(t):Promise.reject()).then(()=>alert('Historial copiado. Pégalo en el otro dispositivo con «Pegar».')).catch(()=>prompt('Copia este texto:',t))}
 else if(d==='imp'){try{const n=JSON.parse(prompt('Pega aquí el historial copiado'));const H=hist();for(const h of n)if(!H.some(x=>x.id===h.id&&x.m===h.m&&x.date===h.date))H.push(h);LS('hist',H);calificar()}catch(e){alert('Texto no válido')}show('hist')}
 else if(d==='clear'){if(confirm('¿Borrar todo el historial?'))LS('hist',[]);show('hist')}
 else if(d)show(d);else if(!$('xp').hidden)show(V)});
const t0=Date.now(),iv=setInterval(()=>{if(!['NBA','NFL'].some(l=>dataService.getLeague(l).players.length)&&Date.now()-t0<15000)return;
 clearInterval(iv);ready=true;mejores();if(Array.isArray(saved))state.slip=saved.filter(ok);calificar();all();show('top')},150);
if('serviceWorker' in navigator)navigator.serviceWorker.register('sw.js').catch(()=>{});
})();
