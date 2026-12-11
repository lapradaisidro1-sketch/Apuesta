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
 if(gm.some((x,i)=>gm.indexOf(x)!==i))$('slip').insertAdjacentHTML('beforeend','<p class="r">Hay picks del mismo partido (marcados en rojo): no son independientes, así que el momio y el valor esperado del parlay son solo aproximados y muchas casas no permiten combinarlos.</p>')};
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
 <section class="card" style="margin-top:8px">${H.slice().reverse().slice(0,40).map(h=>`<div class="xr"><div>${h.res==='W'?'<b class="g">Ganó</b>':h.res==='L'?'<b class="r">Perdió</b>':h.res==='P'?'<b>Empate</b>':'<span class="mu">Pendiente</span>'} ${esc(h.name)}<div class="mu">${sideTx(h.side)} ${h.line} ${NAMES[h.m]} · ${fmtO(h.odds)} · ${h.date.slice(5)}${h.res?' · salió '+h.v:''}</div></div><b class="${h.val>0?'g':h.val<0?'r':'mu'}">${h.res?(h.val>=0?'+':'-')+'$'+Math.abs(Math.round(h.val)):''}</b></div>`).join('')}</section>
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
function show(){U.tab='picks';paint()}

const U={tab:'inicio',view:'lista'};
const pc=h=>h.pct===null?'—':h.pct+'%',cl=h=>h.pct===null?'':h.pct>=70?'g':h.pct<=30?'r':'',bl=(t,h)=>`<div class="bl"><span>${t}</span><b class="${cl(h)}">${pc(h)}</b></div>`;
const mv=(pr,side)=>{const m=pr.mov,b=pr.base||pr;return!m?'':m.line!==pr.line?`<div class="bl"><span>Línea ${m.line} → ${pr.line} desde la apertura</span><b class="r">Movió</b></div>`:m[side]!==b[side]?`<div class="bl"><span>Momio ${fmtO(m[side])} → ${fmtO(b[side])} desde la apertura</span><b class="r">Movió</b></div>`:''};
const les=(p,m)=>(p.imp||[]).filter(i=>i.out&&i.d[m]).map(i=>`<div class="bl"><span>Sin ${esc(i.name)} (fuera): ${f1(i.d[m][1])} vs ${f1(i.d[m][0])} con él, ${i.n} juegos</span><b class="r">Baja</b></div>`).join('');
function fila({p,pr,side,a}){const m=pr.m,H=(g)=>hit(g,m,pr.line,side),h10=H(p.log.slice(0,10)),h5=H(p.log.slice(0,5)),hh=H(p.log.filter(g=>g.opp===p.opp)),hl=H(season(p).filter(g=>g.home===p.home));
 return`<div class="pr" data-go="${p.id}|${m}|${side}"><i class="tm">${esc(p.team)}</i><div class="t"><b>${esc(p.name)} <span class="mu">${p.home?'vs':'@'} ${esc(p.opp)}</span></b><span>${sideTx(side)} ${pr.line} ${NAMES[m]}</span>
 <div style="margin-top:5px">${bl(`Cumplió ${h10.h} de sus últimos ${h10.n} partidos`,h10)}${bl(`${h5.h} de sus últimos ${h5.n}`,h5)}${hh.n?bl(`${hh.h} de ${hh.n} partidos vs ${esc(p.opp)}`,hh):''}${hl.n?bl(`${hl.h} de ${hl.n} ${p.home?'en casa':'de visita'}`,hl):''}${mv(pr,side)}${les(p,m)}</div></div>
 <div class="o"><b>${fmtO(a.odds.o)}</b><i class="bk ${pr.book?'on':''}" title="${pr.book?esc(pr.book):'momio supuesto'}"></i><span class="${a.edge>0?'g':'r'}">${sign(a.edge)}</span><button data-add="${p.id}|${m}|${side}|${pr.line}" aria-label="Agregar al boleto">+</button></div></div>`}
const pref=(x,y)=>!!y.pr.book-!!x.pr.book||y.a.edge-x.a.edge;
function inicio(){let hoy=true,r=rows(['NBA','NFL'],true);if(!r.length){hoy=false;r=rows(['NBA','NFL'],false)}
 const pool=r.filter(x=>season(x.p).length>=10&&x.a.edge<30).map(x=>({...x,h5:hit(x.p.log.slice(0,5),x.pr.m,x.pr.line,x.side),hh:hit(x.p.log.filter(g=>g.opp===x.p.opp),x.pr.m,x.pr.line,x.side)})).sort(pref);
 const juegos=[...new Set(r.map(x=>match(x.p)+'|'+x.p.time))].slice(0,16),
 cs=(t,f,k)=>{const l=pool.filter(f).slice(0,5);return l.length?`<div class="cs"><h4>${t}</h4>${l.map(x=>`<div class="bl" data-go="${x.p.id}|${x.pr.m}|${x.side}" style="cursor:pointer"><span>${esc(x.p.name)}: ${sideTx(x.side)} ${x.pr.line} ${NAMES[x.pr.m]}</span><b class="g">${x[k].h}/${x[k].n}</b></div>`).join('')}</div>`:''};
 return`<div class="bar"><b>PropLab</b><span class="mu">${hoy?'Partidos de hoy':'Próximos partidos'}</span></div><div class="strip">${juegos.map(j=>{const[m,t]=j.split('|');return`<div class="mt"><b>${esc(m)}</b><span>${esc(t)}</span></div>`}).join('')||'<span class="mu">Sin partidos.</span>'}</div>
 <h3>Tendencias de hoy</h3>${pool.slice(0,10).map(fila).join('')||'<div class="vac">Sin picks con muestra suficiente.</div>'}
 <h3>Cheatsheets</h3><div class="strip">${cs('Forma reciente: 5 de 5',x=>x.h5.n>=5&&x.h5.pct===100,'h5')+cs('Contra este rival: 100%',x=>x.hh.n>=3&&x.hh.pct===100,'hh')||'<span class="mu">Sin coincidencias hoy.</span>'}</div>
 <p class="mu pad" style="margin-top:14px">Estimaciones del modelo, no garantías. Solo +18.</p>`}
function lista(){const q=(state.q||'').toLowerCase();
 return rows([state.lg],false).filter(x=>(state.mkt==='all'||x.pr.m===state.mkt)&&(!q||`${x.p.name} ${x.p.team} ${x.p.opp}`.toLowerCase().includes(q))).sort(pref).slice(0,50).map(fila).join('')||'<div class="vac">No hay resultados.</div>'}
function tend(){const ch=(k,t,a)=>`<button data-${k}="${a}" class="${(k==='x'?U.view==='v'+a:k==='lg'?state.lg===a:state.mkt===a)?'on':''}">${t}</button>`;
 return`<div class="bar"><b>Tendencias</b></div><div class="chips"><button data-x="v:lista" class="${U.view==='lista'?'on':''}">Lista</button><button data-x="v:sem" class="${U.view==='sem'?'on':''}">Semáforo</button></div>`+(U.view==='sem'?sem():
 `<div class="chips">${['NBA','NFL'].map(l=>ch('lg',l,l)).join('')}</div><div class="chips">${['all',...MKTS[state.lg]].map(k=>ch('mkt',k==='all'?'Todos':NAMES[k],k)).join('')}</div><input id="uq" class="bq" placeholder="Buscar jugador o equipo" value="${esc(state.q)}"><div id="ul">${lista()}</div>`)}
function picks(){return`<div class="bar"><b>Mis picks</b></div><div class="pad">${$('slip').innerHTML.replace(/^<b>.*?<\/b>/,'')}</div><div class="pad">${his()}</div>`}
function ligas(){return`<div class="bar"><b>Ligas</b></div>${['NBA','NFL'].map(l=>`<button class="lk" data-lg="${l}" data-tab="tend"><span><b>${l}</b><i class="mu">${dataService.getLeague(l).players.length} jugadores con partido próximo</i></span><span>›</span></button>`).join('')}
 <a class="lk" href="picks.html"><span><b>Picks de hoy</b><i class="mu">Ganador por partido, fútbol y más</i></span><span>›</span></a><a class="lk" href="equipos.html"><span><b>Equipos</b><i class="mu">Tendencias por equipo</i></span><span>›</span></a><p class="mu pad">${esc($('status').textContent)}</p>`}
const ICON={inicio:'M3 11l9-8 9 8v9a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z',tend:'M3 17l6-6 4 4 8-8M15 7h6v6',picks:'M8 6h12M8 12h12M8 18h12M3.5 6l1 1 2-2M3.5 12l1 1 2-2M3.5 18l1 1 2-2',ligas:'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18'};
function paint(){const c=$('xc');if(!c)return;try{c.innerHTML=({inicio,tend,picks,ligas}[U.tab])()}catch(e){c.innerHTML='<div class="vac">Error: '+esc(e.message)+'</div>'}
 $('tb').innerHTML=[['inicio','Inicio'],['tend','Tendencias'],['picks','Mis picks'],['ligas','Ligas']].map(([k,t])=>`<button data-tab="${k}" class="${U.tab===k?'on':''}"><svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="${ICON[k]}"/></svg><span>${t}${k==='picks'&&state.slip.length?' ('+state.slip.length+')':''}</span></button>`).join('')}
window.all=function(){if(state.cur)detail();slip();paint()};

/* --- Comparar casas: usa el mejor momio de cada lado entre las casas con la misma línea --- */
function mejores(){for(const lg of['NBA','NFL'])for(const p of dataService.getLeague(lg).players)for(const pr of p.props){
 const b=(pr.books||[]).filter(x=>x.line===pr.line);if(b.length<2)continue;
 const bo=b.reduce((a,x)=>x.over>a.over?x:a),bu=b.reduce((a,x)=>x.under>a.under?x:a);
 pr.base={over:pr.over,under:pr.under};pr.over=bo.over;pr.under=bu.under;pr.best={over:bo.book,under:bu.book};pr.book='mejor de '+b.length+' casas'}}

/* --- Montaje --- */
const st=document.createElement('style');st.textContent=`
:root{--bg:#0e1014;--card:#171a20;--ln:#252932;--tx:#eceef1;--mu:#868c97;--g:#3ccf7a;--r:#f2555a;color-scheme:dark}
body{background:var(--bg);color:var(--tx);font:14px/1.4 -apple-system,system-ui,sans-serif;padding:0!important}
header,main,.demo,#fab,#slip,#nav{display:none!important}
button,input{background:var(--card);color:var(--tx);border:1px solid var(--ln);border-radius:8px;padding:6px 12px;font:inherit}
button.on{background:var(--tx);color:var(--bg);border-color:var(--tx);font-weight:600}
#xp{position:fixed;inset:0;z-index:3;background:var(--bg);overflow:auto;padding-bottom:calc(76px + env(safe-area-inset-bottom))}#xc{max-width:760px;margin:auto}
.bar{display:flex;justify-content:space-between;align-items:baseline;padding:calc(14px + env(safe-area-inset-top)) 14px 8px}.bar b{font-size:20px;letter-spacing:-.2px}
.chips,.strip{display:flex;gap:6px;overflow-x:auto;padding:4px 14px}.chips>*,.strip>*{flex:none}.chips button{border-radius:99px;padding:5px 13px;font-size:13px}
h3{font-size:15px;margin:18px 14px 6px}.pad{padding:0 14px}.vac{padding:30px 14px;color:var(--mu);text-align:center}
.pr{display:flex;gap:11px;padding:13px 14px;border-bottom:1px solid var(--ln);cursor:pointer}
.tm{flex:none;width:36px;height:36px;border-radius:50%;background:var(--ln);display:grid;place-items:center;font:700 10px system-ui}
.t{flex:1;min-width:0}.t>b{display:block;font-size:14px}.t>span{color:var(--mu);font-size:12.5px}
.bl{display:flex;justify-content:space-between;gap:8px;font-size:11.5px;color:var(--mu);padding:1.5px 0}.bl b{color:var(--tx);font-weight:600}.bl b.g{color:var(--g)}.bl b.r{color:var(--r)}
.o{display:flex;flex-direction:column;align-items:flex-end;gap:3px}.o b{font-size:16px}.o span{font-size:11.5px}.o button{padding:2px 10px;font-size:15px;line-height:1.2}
.bk{width:9px;height:9px;border-radius:2px;background:var(--ln)}.bk.on{background:#f5c842}
.mt{background:var(--card);border:1px solid var(--ln);border-radius:10px;padding:8px 12px;min-width:130px}.mt b{display:block;font-size:13px}.mt span{color:var(--mu);font-size:11.5px}
.cs{background:var(--card);border:1px solid var(--ln);border-radius:12px;padding:10px 12px;min-width:270px}.cs h4{margin:0 0 6px;font-size:13px}
.lk{display:flex;justify-content:space-between;align-items:center;width:100%;padding:14px;border:0;border-bottom:1px solid var(--ln);border-radius:0;background:none;color:var(--tx);text-decoration:none;text-align:left}.lk i{display:block;font-style:normal;font-size:12px}
.bq{width:calc(100% - 28px);margin:6px 14px}.card{border-radius:10px}
#tb{position:fixed;left:0;right:0;bottom:0;z-index:4;display:flex;background:var(--bg);border-top:1px solid var(--ln);padding-bottom:env(safe-area-inset-bottom)}
#tb button{flex:1;display:flex;flex-direction:column;align-items:center;gap:2px;border:0;border-radius:0;background:none!important;color:var(--mu)!important;font:600 10px system-ui;padding:9px 0 7px}#tb button.on{color:var(--tx)!important}
svg text{fill:var(--mu)!important}svg line{stroke:var(--tx)!important}.badge.hi{background:var(--g);color:#06140c}.badge.lo{background:var(--r);color:#190405}`;document.head.appendChild(st);
document.body.insertAdjacentHTML('beforeend','<div id="xp"><div id="xc"></div></div><nav id="tb"></nav>');
const tc=document.querySelector('meta[name=theme-color]');if(tc)tc.content='#0e1014';paint();
document.addEventListener('click',e=>{const t=e.target,b=t.closest('button'),d=b&&b.dataset.x,tb=t.closest('[data-tab]'),go=t.closest('[data-go]');
 if(tb){U.tab=tb.dataset.tab;$('xp').scrollTop=0;paint();return}
 if(go&&!b){const[id,m,side]=go.dataset.go.split('|');state.cur={id,m,side,line:find(id).props.find(x=>x.m===m).line};$('modal').hidden=false;$('modal').scrollTop=0;all();return}
 if(d&&d.startsWith('v:')){U.view=d.slice(2);paint();return}
 if(d==='save'){registrar();show('hist')}
 else if(d==='exp'){const t=JSON.stringify(hist());(navigator.clipboard?navigator.clipboard.writeText(t):Promise.reject()).then(()=>alert('Historial copiado. Pégalo en el otro dispositivo con «Pegar».')).catch(()=>prompt('Copia este texto:',t))}
 else if(d==='imp'){try{const n=JSON.parse(prompt('Pega aquí el historial copiado'));const H=hist();for(const h of n)if(!H.some(x=>x.id===h.id&&x.m===h.m&&x.date===h.date))H.push(h);LS('hist',H);calificar()}catch(e){alert('Texto no válido')}show('hist')}
 else if(d==='clear'){if(confirm('¿Borrar todo el historial?'))LS('hist',[]);show('hist')}
 });
document.addEventListener('input',e=>{if(e.target.id==='uq'){state.q=e.target.value;$('ul').innerHTML=lista()}});
const t0=Date.now(),iv=setInterval(()=>{if(!['NBA','NFL'].some(l=>dataService.getLeague(l).players.length)&&Date.now()-t0<15000)return;
 clearInterval(iv);ready=true;mejores();if(Array.isArray(saved))state.slip=saved.filter(ok);calificar();all()},150);
if('serviceWorker' in navigator)navigator.serviceWorker.register('sw.js').catch(()=>{});
})();
