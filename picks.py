"""Va al final: crea sitio/picks.html, agrega el análisis relatado, simulación 10k y marca lesionados."""
import json, math, html, os, unicodedata, urllib.request, datetime as dt

try:
    from motor_simulacion import ejecutar_simulacion_proplab
except ImportError:
    ejecutar_simulacion_proplab = None

API = "https://site.api.espn.com/apis/site/v2/sports/{}"
FUT = {"Liga MX": "soccer/mex.1", "Premier": "soccer/eng.1", "LaLiga": "soccer/esp.1"}
USA = {"NBA": ("basketball/nba", 2.5, 12), "NFL": ("football/nfl", 1.8, 13.5), "NHL": ("hockey/nhl", .2, 0)}
HOY = dt.datetime.now(dt.timezone(dt.timedelta(hours=-7))).strftime("%d/%m")  # Sonora
e = lambda x: html.escape(str(x))
media = lambda a: sum(a) / len(a) if a else 0


def bajar(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.load(r)


def pois(mu, n=25):
    p = [math.exp(-mu)]
    for k in range(1, n):
        p.append(p[-1] * mu / k)
    return p


def mas(mu, linea):
    return 1 - sum(pois(mu)[:int(linea) + 1])


def modelo(liga, h, a):
    """h y a: partidos previos (recientes primero). Devuelve esperados y probabilidades."""
    h, a = h[:15], a[:15]
    x = (media([j["f"] for j in h]) + media([j["a"] for j in a])) / 2
    y = (media([j["f"] for j in a]) + media([j["a"] for j in h])) / 2
    if liga in USA and USA[liga][2]:
        _, loc, sd = USA[liga]
        x, y = x + loc / 2, y - loc / 2
        pl = .5 + .5 * math.erf((x - y) / (sd * math.sqrt(2)))
        return x, y, pl, 0, 1 - pl
    if liga in FUT:
        x, y = x * 1.1, y * .9
    else:
        x, y = x + .1, y - .1
    px, py = pois(max(x, .05)), pois(max(y, .05))
    g = sum(px[i] * py[k] for i in range(25) for k in range(i))
    em = sum(px[i] * py[i] for i in range(25))
    p = 1 - g - em
    if liga == "NHL":  # no hay empate: se reparte (tiempo extra)
        g, p, em = g + em / 2, p + em / 2, 0
    return x, y, g, em, p


def historial(liga, equipos):
    """Prueba el modelo en partidos pasados usando solo datos anteriores a cada uno."""
    ok = n = 0
    for abbr, t in equipos.items():
        for i, j in enumerate(t["log"][:12]):
            if not j["home"] or j["opp"] not in equipos:
                continue
            h = t["log"][i + 1:]
            a = [k for k in equipos[j["opp"]]["log"] if k["d"] < j["d"]]
            if len(h) < 5 or len(a) < 5:
                continue
            _, _, g, em, p = modelo(liga, h, a)
            pred = max((g, 1), (em, 0), (p, -1))[1]
            ok += pred == (j["f"] > j["a"]) - (j["f"] < j["a"])
            n += 1
    return f"Prueba en {n} partidos pasados: acertó el ganador en {ok / n:.0%}." if n else "Sin historial suficiente."


def lesiones(ruta):
    try:
        d = bajar(API.format(ruta) + "/injuries")
        return {t["displayName"]: [(i["athlete"]["displayName"], i.get("status", "")) for i in t["injuries"]]
                for t in d["injuries"]}
    except Exception as ex:
        print("aviso lesiones", ruta, ex)
        return None


def tarjetas(ruta):
    """{equipo: [(amarillas+rojas del partido, hubo roja)]} de los últimos 4 meses."""
    res, hoy = {}, dt.date.today()
    for atras in range(4):
        m = hoy.year * 12 + hoy.month - 1 - atras
        try:
            d = bajar(API.format(ruta) + f"/scoreboard?dates={m // 12}{m % 12 + 1:02d}&limit=1000")
        except Exception as ex:
            print("aviso tarjetas", ex)
            continue
        for ev in d.get("events", []):
            c = ev["competitions"][0]
            if not ev["status"]["type"].get("completed") or "details" not in c:
                continue
            det = c["details"]
            total = sum(bool(x.get("yellowCard")) + bool(x.get("redCard")) for x in det)
            roja = any(x.get("redCard") for x in det)
            for q in c["competitors"]:
                res.setdefault(q["team"].get("abbreviation"), []).append((total, roja))
    return res


BASE = "https://api.prop-line.com/v1/sports"
CLAVES = {"Premier": "soccer_epl", "LaLiga": "soccer_la_liga", "NBA": "basketball_nba",
          "NFL": "football_nfl", "NHL": "hockey_nhl"}
CASAS = ["draftkings", "fanduel", "betmgm", "coderemx", "strendus", "pinnacle", "bovada"]


def momios(liga):
    """Una sola petición por liga: ganador y total de todos los partidos."""
    clave = os.environ.get("PROPLINE_API_KEY", "").strip()
    if not clave:
        return []
    def pedir(url):
        req = urllib.request.Request(url, headers={"X-API-Key": clave, "User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=40) as r:
            return json.load(r)
    try:
        deporte = CLAVES.get(liga) or next(x["key"] for x in pedir(BASE)
                                           if x["title"].lower().replace(" ", "") in ("ligamx", "mexicoligamx"))
        return pedir(f"{BASE}/{deporte}/odds?markets=h2h,totals")
    except Exception as ex:
        print("aviso momios", liga, repr(ex))
        return []


def palabras(n):
    t = unicodedata.normalize("NFKD", n).encode("ascii", "ignore").decode().lower()
    return {w for w in t.split() if len(w) > 2} - {"club", "city", "united", "real", "new", "los", "san", "atletico"}


def valor(p, precio):
    dec = 1 + (precio / 100 if precio > 0 else 100 / -precio)
    ev = p * dec - 1
    nota = ("diferencia muy grande, desconfía del modelo" if ev > .15
            else "hay valor según el modelo" if ev > 0 else "sin valor")
    return f"{precio:+.0f} · modelo {p:.0%} vs momio {1 / dec:.0%} · {nota}"


def comparar(liga, g, h, a, x, y, pl, em, pv, eventos):
    dia = lambda ev: dt.datetime.fromisoformat(ev["commence_time"].replace("Z", "+00:00")).astimezone(
        dt.timezone(dt.timedelta(hours=-7))).strftime("%d/%m")
    ev = next((v for v in eventos if dia(v) == g["time"][:5] and palabras(v["home_team"]) & palabras(h["name"])
               and palabras(v["away_team"]) & palabras(a["name"])), None)
    if not ev:
        return "<br><small>Sin momio disponible para este partido.</small>"
    casas = {b["key"]: b for b in ev.get("bookmakers", [])}
    res = {}
    lado, p = max((("home", pl), ("draw", em), ("away", pv)), key=lambda t: t[1])
    for c in (casas[k] for k in CASAS if k in casas):
        for m in c.get("markets", []):
            if m.get("suspended_at") or m.get("line_type", "main") != "main" or m.get("team"):
                continue
            for o in m.get("outcomes", []):
                precio, punto = o.get("price"), o.get("point")
                if not precio:
                    continue
                if m["key"] == "h2h" and o.get("side") == lado and (liga not in FUT or len(m["outcomes"]) == 3):
                    res.setdefault("h2h", f"Ganador en {e(c['title'])}: {valor(p, precio)}")
                if m["key"] == "totals" and o.get("name") == "Over" and punto and punto % 1 == .5:
                    if liga in USA and USA[liga][2]:
                        sd = 18 if liga == "NBA" else 13.5
                        po = .5 - .5 * math.erf((punto - x - y) / (sd * math.sqrt(2)))
                    else:
                        po = mas(x + y, punto)
                    res.setdefault("tot", f"Más de {punto} en {e(c['title'])}: {valor(po, precio)}")
    return "<br>" + "<br>".join(res.values()) if res else "<br><small>Sin momio de tus casas.</small>"


def forma(t):
    return " ".join("G" if j["f"] > j["a"] else "P" if j["f"] < j["a"] else "E" for j in t["log"][:5])


def razones(liga, h, a, quien):
    u = "goles" if liga in FUT or liga == "NHL" else "puntos"
    out = []
    for t, local in ((h, True), (a, False)):
        r = t["log"][:10]
        sede = [j for j in t["log"] if j["home"] == local][:10]
        g = sum(j["f"] > j["a"] for j in sede)
        out.append(f"{t['name']} anota {media([j['f'] for j in r]):.1f} y recibe {media([j['a'] for j in r]):.1f} {u} "
                   f"(últimos {len(r)}); {'en casa' if local else 'de visita'} ganó {g} de {len(sede)}.")
        dias = (dt.datetime.now(dt.timezone(dt.timedelta(hours=-7))).date() - dt.date.fromisoformat(t["log"][0]["d"])).days
        if dias == 1:
            out.append(f"Ojo: {t['name']} jugó ayer y puede llegar cansado.")
    prev = [j for j in h["log"] if j["opp"] == a.get("ab")][:5]
    if prev:
        out.append(f"Entre ellos: {h['name']} ganó {sum(j['f'] > j['a'] for j in prev)} de {len(prev)}.")
    return " ".join(out)


def tarjeta(liga, g, T, les, tar, eventos):
    h, a = T.get(g["home"]), T.get(g["away"])
    if not h or not a or len(h["log"]) < 5 or len(a["log"]) < 5:
        return None
    x, y, pl, em, pv = modelo(liga, h["log"], a["log"])
    sim = g.get("sim")
    if sim:
        x_int, y_int = sim["marcador_h"], sim["marcador_a"]
        marcador_texto = sim["marcador_texto"]
        pl, pv = sim["prob_h"] / 100.0, sim["prob_a"] / 100.0
    else:
        x_int, y_int = round(x), round(y)
        if x_int == y_int and liga in USA:
            x_int += 1
        marcador_texto = f"{h['name']} {x_int} contra {a['name']} {y_int}"

    prob, quien = max((pl, h["name"]), (em, "Empate"), (pv, a["name"]))
    conf = "Alta" if prob >= .68 else "Media" if prob >= .56 else "Baja"
    a["ab"] = g["away"]
    porque = razones(liga, h, a, quien)
    bajas = ""
    if les is not None:
        for t in (h, a):
            fuera = [n for n, s in les.get(t["name"], []) if s.lower() in ("out", "injured reserve")]
            bajas += f"<br>Fuera en {e(t['name'])}: {e(', '.join(fuera[:6]) or 'ninguno reportado')}"
            if len(fuera) >= 3 and conf == "Alta":
                conf = "Media"
    else:
        bajas = "<br>Sin datos de lesionados: revisa las alineaciones."

    # Bloque de ritmo (Pace), posesiones e impacto de bajas en jugadores clave
    bloque_sim = ""
    if sim:
        bloque_sim += (
            f"<br><b>Marcador pronosticado (10,000 sim.): {e(marcador_texto)}</b> · "
            f"Ritmo proyectado: {sim['pace']} posesiones · Riesgo de paliza (blowout): {sim['riesgo_blowout']}."
        )
        if sim.get("jugadores_impacto"):
            items_imp = "".join(
                f"<li><b>{e(j['nombre'])}:</b> {e(j['resumen'])}"
                + (f" <i>({e(' '.join(j['rumbo']))})</i>" if j.get("rumbo") else "")
                + "</li>"
                for j in sim["jugadores_impacto"][:5]
            )
            bloque_sim += f"<br><b>Impacto por bajas y cambio de rumbo en jugadores:</b><ul style='margin:6px 0;padding-left:18px'>{items_imp}</ul>"

    g["pick"] = {
        "quien": quien,
        "prob": round(prob * 100),
        "conf": conf,
        "total": round(x_int + y_int, 1),
        "x": x_int,
        "y": y_int,
        "marcador_texto": marcador_texto,
        "pace": sim["pace"] if sim else None,
        "porque": (
            f"Marcador pronosticado: {marcador_texto}. "
            + ("Partido muy parejo, no lo forzaría. " if conf == "Baja" else f"Me inclino por {quien} ({prob:.0%}). ")
            + porque + bajas.replace("<br>", " ")
        ),
    }

    txt = (f"{e(porque)} {e(h['name'])} (local) llega {forma(h)} y {e(a['name'])} {forma(a)}. "
           f"Predicción de marcador: <b>{e(marcador_texto)}</b>. "
           + ("Es un partido muy parejo, yo no lo forzaría." if conf == "Baja"
              else f"La ventaja se inclina a {e(quien)}."))
    extra = f"Total esperado: {x_int + y_int}"
    if liga in FUT:
        t = x + y
        extra = "".join(f"Más de {l}: {mas(t, l):.0%} · Menos: {1 - mas(t, l):.0%}<br>" for l in (1.5, 2.5, 3.5))
        extra += f"Ambos anotan: {(1 - math.exp(-x)) * (1 - math.exp(-y)):.0%}<br>"
        hc = [j for j in h["log"][:10] if "c" in j]
        ac = [j for j in a["log"][:10] if "c" in j]
        if hc and ac:
            c = media([j["c"] + j["ca"] for j in hc + ac])
            extra += f"Córners esperados: {c:.1f} · Más de 9.5: {mas(c, 9.5):.0%}<br>"
        k = tar.get(g["home"], [])[:10] + tar.get(g["away"], [])[:10]
        if k:
            m = media([v for v, _ in k])
            extra += (f"Tarjetas esperadas: {m:.1f} · Más de 4.5: {mas(m, 4.5):.0%}<br>"
                      f"Partidos recientes con roja: {media([r for _, r in k]):.0%}")
    extra += comparar(liga, g, h, a, x, y, pl, em, pv, eventos)
    return prob, (f"<details data-l='{liga}'><summary><small>{liga} · {e(g['time'][6:])}</small><br>{e(a['name'])} @ {e(h['name'])}<br>"
                  f"<b>{e(marcador_texto)}</b> · Ganador: <b>{e(quien)} {prob:.0%}</b> · Confianza {conf}</summary>"
                  f"<p>{txt}{bajas}{bloque_sim}</p><p>{extra}</p></details>")


NAV = ('<style>#nav{position:fixed;left:0;right:0;bottom:0;z-index:4;display:flex;background:#fff;border-top:1px solid #E3E8F0;'
       'padding-bottom:env(safe-area-inset-bottom)}#nav a{flex:1;text-align:center;padding:15px 0;color:#111827;text-decoration:none;font:600 15px system-ui}'
       'body{padding-bottom:130px!important}#fab{bottom:68px!important}#slip{bottom:118px!important}</style>'
       '<nav id="nav"><a href="index.html">👤 Jugadores</a><a href="picks.html">⭐ Picks de hoy</a><a href="equipos.html">🛡️ Equipos</a></nav>')

CORTO = r"""const HOYTX=new Intl.DateTimeFormat('es-MX',{day:'2-digit',month:'2-digit',timeZone:'America/Hermosillo'}).format(new Date());
function corto(p,pr,side,a){
 const m=pr.m,d=p.dvp[m],l=season(p).filter(g=>g.home===p.home),u=mean(p.log.slice(0,5).map(g=>g[m]));
 const s=pr.sim?` | Sim 10k: <b>${pr.sim.proy}</b> (${pr.sim.prob}%, Edge ${pr.sim.edge>0?'+':''}${pr.sim.edge}%)`:'';
 const b=(p.sim&&p.sim.bajas_equipo&&p.sim.bajas_equipo.length)?` <span style="color:#7A5200">[${esc(p.sim.resumen_baja)}]</span>`:'';
 return `${p.inj?'<b class="r">⚠ '+esc(p.inj)+'.</b> ':''}Proyecto <b>${f1(a.proj.value)}</b> ${NAMES[m]} (línea ${pr.line})${s}. Últimos 5: ${f1(u)}. `+
 (d?`${p.opp} permite ${f1(d.allowed)} a ${p.pos} (promedio ${f1(d.avg)}). `:'')+
 (l.length?`${p.home?'En casa':'De visita'}: ${f1(mean(l.map(g=>g[m])))}. `:'')+
 (a.prob<.55?'Ventaja muy chica, cuidado.':`El modelo le da ${f1(a.prob*100)}% a ${sideTx(side).toLowerCase()}.`)+b}
"""


RELATO = r"""<section class="card"><b>Análisis del modelo y simulación (10,000 escenarios)</b><p>${(()=>{
const u=mean(p.log.slice(0,5).map(g=>g[m])),h=hit(p.log.slice(0,10),m,c.line,c.side),t=season(p).filter(g=>g.home===p.home);
const simTxt=p.sim?`<br><b>Contexto y bajas:</b> ${esc(p.sim.resumen_baja)} (Ritmo del juego: ${p.sim.pace} pos.). `+(p.sim.cambios_rumbo&&p.sim.cambios_rumbo.length?`<b>Cambio de rumbo:</b> ${esc(p.sim.cambios_rumbo.join(' '))}`:''):'';
return `${p.inj?'<b class="r">Ojo: reporte médico: '+esc(p.inj)+'.</b> ':''}${esc(p.name)} promedia ${f1(u)} en sus últimos 5 y cumplió "${sideTx(c.side)} ${c.line}" en ${h.h} de ${h.n}. `+
(t.length?`${p.home?'En casa':'De visita'} promedia ${f1(mean(t.map(g=>g[m])))}. `:'')+
(d?`${p.opp} permite ${d.allowed>d.avg*1.05?'más':d.allowed<d.avg*.95?'menos':'casi lo mismo'} que el promedio a su posición. `:'')+
`Mi proyección es ${f1(a.proj.value)}, con ${f1(a.prob*100)}% para este lado. `+
(a.prob>=.6?'Veo argumentos a favor.':a.prob>=.5?'Ventaja mínima: yo tendría cautela.':'Yo no tomaría este lado.')+simTxt})()}</p></section>
 """


def claro(s):
    for a, b in (("#0B0E14", "#F5F7FB"), ("#151A24", "#FFFFFF"), ("#232A3B", "#E3E8F0"), ("#8b95a9", "#5B6478"),
                 ("#00E676", "#0A8F4E"), ("#FF5252", "#D13438"), ("#fff", "#111827"), ("#04130a", "#ffffff"),
                 ("#210404", "#ffffff"), ("#3a2a00", "#FFF4D6"), ("#ffd166", "#7A5200"), ("color-scheme:dark", "color-scheme:light"),
                 ("Prop Slip", "Mi boleto"), ("Mayor edge", "Más valor"), ("Mayor hit rate", "Más veces cumplido"),
                 ("Edge ", "Ventaja "), (">Edge<", ">Ventaja<"), ("'L5'", "'Últimos 5'"), ("'L10'", "'Últimos 10'"),
                 ("'L20'", "'Últimos 20'"), ("'H2H'", "'Entre ellos'")):
        s = s.replace(a, b)
    return s


EQUIPOS = [
    ("function render(){", r"""const HOYTX=new Intl.DateTimeFormat('es-MX',{day:'2-digit',month:'2-digit',timeZone:'America/Hermosillo'}).format(new Date());
const cuadro=k=>k?`<div style="margin:8px 0;padding:10px;border-radius:10px;background:#EEF8F2"><b>Marcador pronosticado: ${esc(k.marcador_texto||('Ganador: '+k.quien))} (${k.quien} ${k.prob}%)</b> · Confianza ${k.conf}${k.pace?' · Ritmo: '+k.pace+' pos.':''}<br>${esc(k.porque)}</div>`:'<div class="mu">Sin muestra para elegir ganador.</div>';
function porque(t,p){const l=values(games(t.team,t.team===p.home?p.away:p.home),t.m),k=p.pick;
 let s=`Se cumplió en ${t.r.h} de ${t.r.n}; promedio ${f1(mean(l.map(x=>x.v)))} contra línea ${t.line}.`;
 if(k){const v=t.m==='total'?k.total:t.m==='team'?(t.team===p.home?k.x:k.y):null;
  if(v!==null)s+=` El modelo espera ${v}: ${(v>t.line)===(t.side==='over')?'✅ lo apoya':'⚠ lo contradice'}.`}
 return `<div class="mu">${s}</div>`}
function render(){"""),
    ("${tag(t.r)}</div>`", "${tag(t.r)}${porque(t,p)}</div>`"),
    ('(Sonora)</div>', '(Sonora)</div>${cuadro(p.pick)}'),
    ('${own?\'\':`<div class="card">Combinado', '${cuadro(p.pick)}\n ${own?\'\':`<div class="card">Combinado'),
    ('No hay partidos en los próximos días.', 'No quedan partidos de esta liga hoy. Revisa otra liga.'),
    ("D=j;\n", "D=j;for(const l of Object.values(D.leagues))l.next=l.next.filter(p=>p.time.slice(0,5)===HOYTX);\n S.lg=Object.keys(D.leagues).find(k=>D.leagues[k].next.length)||S.lg;\n"),
    ('<div class="row" id="lg">', '<p class="mu">Partidos de hoy. El marcador y % del ganador son de simulación (10,000 escenarios); las tendencias muestran lo que ya pasó, no garantizan nada. Solo +18.</p><div class="row" id="lg">'),
]


def render_top10_html(top10):
    if not top10:
        return ""
    items = ""
    for idx, pk in enumerate(top10, 1):
        rumbo = f"<br><small style='color:#7A5200'>⚠ {e(' '.join(pk['cambios_rumbo']))}</small>" if pk.get("cambios_rumbo") else ""
        items += (
            f"<div style='background:#fff;border:1px solid #E3E8F0;border-left:4px solid #0A8F4E;"
            f"border-radius:12px;padding:11px;margin:8px 0'>"
            f"<b>#{idx} {e(pk['jugador'])} ({e(pk['equipo'])}) — {e(pk['seleccion'])} ({pk['precio']:+.0f})</b><br>"
            f"<small>{e(pk['partido'])} · Proy. Simulada: <b>{pk['proy_sim']}</b> vs Línea {pk['linea']} · "
            f"<b>Prob: {pk['prob_pct']}% · Edge: +{pk['edge_pct']}%</b></small><br>"
            f"<small style='color:#111827'>{e(pk['resumen_baja'])}</small>{rumbo}</div>"
        )
    return f"<h2>🔥 Top 10 Mejores Apuestas (Edge + Probabilidad · 10k sim.)</h2>{items}"


def main():
    with open("sitio/equipos.json", encoding="utf-8") as f:
        eq = json.load(f)["leagues"]
    with open("sitio/data.json", encoding="utf-8") as f:
        jug = json.load(f)

    les_por_liga = {}
    for liga, d in eq.items():
        les = lesiones(USA[liga][0]) if liga in USA else None
        les_por_liga[liga] = les
        if les:
            rep = {n: s for v in les.values() for n, s in v}
            for p in jug.get(liga, []):
                if p["name"] in rep:
                    p["inj"] = rep[p["name"]]
            for p in jug.get(liga, []):
                for i in p.get("imp", []):
                    i["out"] = rep.get(i["name"], "").lower() in ("out", "injured reserve")
        d["next"] = [g for g in d["next"] if g["time"][:5] == HOY]

    # Ejecutar simulación de 10,000 escenarios, Pace, redistribución por bajas y Top 10
    top10_sim = ejecutar_simulacion_proplab(eq, jug, les_por_liga) if ejecutar_simulacion_proplab else []

    cuerpo, todos = "", []
    for liga, d in eq.items():
        les = les_por_liga.get(liga)
        tar = tarjetas(FUT[liga]) if liga in FUT else {}
        ev = momios(liga)
        cards = [c for g in d["next"] if (c := tarjeta(liga, g, d["teams"], les, tar, ev))]
        todos += cards
        if cards:
            cuerpo += f"<h2>{liga}</h2><p><small>{historial(liga, d['teams'])}</small></p>" + "".join(c for _, c in cards)

    with open("sitio/equipos.json", encoding="utf-8") as f:
        completo = json.load(f)
    completo["leagues"] = eq
    with open("sitio/equipos.json", "w", encoding="utf-8") as f:
        json.dump(completo, f, ensure_ascii=False)

    top = "".join(c for _, c in sorted(todos, key=lambda t: -t[0])[:5])
    botones = "".join(f"<button onclick=\"ver('{l}')\">{l or 'Todas'}</button> " for l in ["", *eq])
    bloque_top10 = render_top10_html(top10_sim)

    pagina = ('<!DOCTYPE html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
              '<title>PropLab Picks</title><style>body{background:#F5F7FB;color:#111827;font:15px/1.5 system-ui;max-width:700px;margin:auto;padding:12px}'
              'details{background:#fff;border:1px solid #E3E8F0;box-shadow:0 2px 8px #0000000d;border-radius:14px;padding:12px;margin:10px 0}summary{cursor:pointer}b{color:#0A8F4E}small{color:#5B6478}'
              'button{font:inherit;color:#111827;background:#fff;border:1px solid #E3E8F0;border-radius:9px;padding:7px 11px;margin-bottom:6px}</style>'
              f'<h1>Picks de hoy {HOY}</h1><p><small>Toca un partido para ver el marcador pronosticado, ritmo e impacto de bajas. Estimaciones, no garantías. Solo +18.</small></p>'
              f'<p id="viejo"></p>{botones}{bloque_top10}<h2>Los más probables</h2>{top or "No hay partidos pendientes hoy."}{cuerpo}'
              "<script>function ver(l){document.querySelectorAll('details').forEach(d=>d.hidden=l&&d.dataset.l!==l)}"
              "if(new Intl.DateTimeFormat('es-MX',{day:'2-digit',month:'2-digit',timeZone:'America/Hermosillo'}).format(new Date())!=='"
              f"{HOY}')document.getElementById('viejo').textContent='⚠ Aún no se actualizan los picks de hoy.'</script>" + NAV)
    with open("sitio/picks.html", "w", encoding="utf-8") as f:
        f.write(pagina)
    with open("sitio/data.json", "w", encoding="utf-8") as f:
        json.dump(jug, f, ensure_ascii=False)
    with open("sitio/index.html", encoding="utf-8") as f:
        s = f.read()
    marca = '<section class="card"><b>Defensa vs. posición</b>'
    s = s.replace(marca, RELATO + marca, 1)
    s = s.replace('<span id="leagues"', '<a href="picks.html" style="color:var(--g)">Picks ★</a><span id="leagues"', 1)
    for antes, despues in (
            ('/* ========= INTERFAZ ========= */', CORTO + '/* ========= INTERFAZ ========= */'),
            ('<div class="acts"><button data-open', '<p style="margin:8px 0">${corto(p,pr,side,a)}</p><div class="acts"><button data-open'),
            ("sort:'edge',cur:null", "sort:'edge',hoy:true,cur:null"),
            ("for(const pr of p.props){if(", "if(state.hoy&&p.time.slice(0,5)!==HOYTX)continue;\n  for(const pr of p.props){if("),
            ("$('wins').innerHTML=", "$('wins').innerHTML=`<button data-hoy=\"1\" class=\"${state.hoy?'on':''}\">Solo hoy</button>`+"),
            ("if(d.win)state.win=d.win;", "if(d.hoy)state.hoy=!state.hoy;\n if(d.win)state.win=d.win;"),
            ("'No hay resultados.'", "'No hay resultados. Toca «Solo hoy» para ver los próximos días.'"),
            ('</body>', NAV + '</body>')):
        if antes not in s:
            print("AVISO: no se encontro", antes)
        s = s.replace(antes, despues, 1)
    s = claro(s.replace(NAV, "")).replace("</body>", NAV + "</body>")
    with open("sitio/index.html", "w", encoding="utf-8") as f:
        f.write(s)
    try:
        with open("sitio/equipos.html", encoding="utf-8") as f:
            q = f.read()
        for antes, despues in EQUIPOS:
            if antes not in q:
                print("AVISO equipos: no se encontro", antes)
            q = q.replace(antes, despues, 1)
        with open("sitio/equipos.html", "w", encoding="utf-8") as f:
            f.write(claro(q) + NAV)
    except OSError as ex:
        print("aviso equipos", ex)


if __name__ == "__main__":
    main()
