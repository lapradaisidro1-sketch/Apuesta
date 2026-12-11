"""Va al final: crea sitio/picks.html, actualiza index.html y equipos.html con PropAnalytix + 10k sim + Forebet Top 10 Fútbol."""
import json, math, html, os, sys, unicodedata, urllib.request, datetime as dt

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    from motor_simulacion import ejecutar_simulacion_proplab
except ImportError:
    ejecutar_simulacion_proplab = None

try:
    from futbol_forebet import actualizar_y_analizar_top10_futbol, TOP_10_LIGAS
except ImportError:
    actualizar_y_analizar_top10_futbol = None
    TOP_10_LIGAS = []

TOP10_FUT_NOMBRES = {x[0] for x in TOP_10_LIGAS}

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
    if liga == "NHL":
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
CASAS = ["draftkings", "fanduel", "betmgm", "coderemx", "strendus", "pinnacle", "bovada", "bet365", "caliente"]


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
        res = pedir(f"{BASE}/{deporte}/odds?markets=h2h,totals")
        print(f"[PropLine US] {liga}: {len(res)} eventos")
        return res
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
        return None, "<br><small>Sin momio disponible para este partido.</small>"
    bks_list = ev.get("bookmakers", [])
    bks_map = {b["key"]: b for b in bks_list}
    casas_ord = [bks_map[k] for k in CASAS if k in bks_map] + [b for b in bks_list if b["key"] not in CASAS]
    res = {}
    resumen_corto = []
    lado, p = max((("home", pl), ("draw", em), ("away", pv)), key=lambda t: t[1])
    for c in casas_ord:
        for m in c.get("markets", []):
            if m.get("suspended_at") or m.get("line_type", "main") != "main" or m.get("team"):
                continue
            for o in m.get("outcomes", []):
                precio, punto = o.get("price"), o.get("point")
                if not precio:
                    continue
                if m["key"] == "h2h" and o.get("side") == lado and (liga not in FUT or len(m["outcomes"]) == 3):
                    if "h2h" not in res:
                        res["h2h"] = f"Ganador en {e(c['title'])}: {valor(p, precio)}"
                        resumen_corto.append(f"ML {precio:+.0f} ({c['title']})")
                if m["key"] == "totals" and o.get("name") == "Over" and punto and punto % 1 == .5:
                    if liga in USA and USA[liga][2]:
                        sd = 18 if liga == "NBA" else 13.5
                        po = .5 - .5 * math.erf((punto - x - y) / (sd * math.sqrt(2)))
                    else:
                        po = mas(x + y, punto)
                    if "tot" not in res:
                        res["tot"] = f"Más de {punto} en {e(c['title'])}: {valor(po, precio)}"
                        resumen_corto.append(f"O {punto} ({precio:+.0f})")
    chip = " · ".join(resumen_corto) if resumen_corto else None
    detalle = "<br>" + "<br>".join(res.values()) if res else "<br><small>Sin momio de tus casas.</small>"
    return chip, detalle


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

    bloque_sim = ""
    if sim:
        bloque_sim += (
            f"<div class='pa-sim-box'><b>Marcador pronosticado (10,000 sim.): {e(marcador_texto)}</b> · "
            f"Pace: <b>{sim['pace']} pos.</b> · Blowout: <b>{sim['riesgo_blowout']} ({sim.get('blowout_pct', 0)}%)</b></div>"
        )
        if sim.get("jugadores_impacto"):
            items_imp = "".join(
                f"<li><b>{e(j['nombre'])}:</b> {e(j['resumen'])}"
                + (f" <span class='pa-warn'>({e(' '.join(j['rumbo']))})</span>" if j.get("rumbo") else "")
                + "</li>"
                for j in sim["jugadores_impacto"][:5]
            )
            bloque_sim += f"<div style='margin-top:8px'><b>Impacto por bajas y cambio de rumbo en jugadores:</b><ul class='pa-list'>{items_imp}</ul></div>"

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
    chip_momio, detalle_momio = comparar(liga, g, h, a, x, y, pl, em, pv, eventos)
    extra += detalle_momio
    badge_momio = f"<div style='margin-top:5px'><span class='pa-chip g'>💵 {e(chip_momio)}</span></div>" if chip_momio else ""

    return prob, (
        f"<details data-l='{liga}' data-sec='us' class='pa-card'><summary>"
        f"<div class='pa-row-top'><span class='pa-badge'>{liga} · {e(g['time'][6:])}</span>"
        f"<span class='pa-grade'>{conf}</span></div>"
        f"<div class='pa-match'>{e(a['name'])} @ {e(h['name'])}</div>"
        f"<div class='pa-score-line'><b>{e(marcador_texto)}</b> · Ganador: <b>{e(quien)} {prob:.0%}</b></div>"
        f"{badge_momio}"
        f"</summary><p>{txt}{bajas}</p>{bloque_sim}<p class='pa-extra'>{extra}</p></details>"
    )


PA_THEME_CSS = """
<style id="pa-style">
:root{
  --pa-bg:#090D16;--pa-card:#131B2E;--pa-card2:#182238;--pa-border:#23304A;
  --pa-text:#F1F5F9;--pa-muted:#94A3B8;--pa-green:#10B981;--pa-green-bg:#064E3B;
  --pa-red:#F43F5E;--pa-cyan:#38BDF8;--pa-amber:#F59E0B;--pa-amber-bg:#451A03;
}
body.pa-light{
  --pa-bg:#F5F7FB;--pa-card:#FFFFFF;--pa-card2:#EEF2F7;--pa-border:#DCE3EE;
  --pa-text:#0F172A;--pa-muted:#475569;--pa-green:#0A8F4E;--pa-green-bg:#DCFCE7;
  --pa-red:#D13438;--pa-cyan:#0284C7;--pa-amber:#B45309;--pa-amber-bg:#FEF3C7;
}
body{background:var(--pa-bg)!important;color:var(--pa-text)!important;padding-bottom:135px!important}
.card,details,.pa-card,.pa-box{background:var(--pa-card)!important;border:1px solid var(--pa-border)!important;color:var(--pa-text)!important;border-radius:16px!important;box-shadow:0 6px 20px rgba(0,0,0,.22)!important}
button,select,input{background:var(--pa-card2)!important;color:var(--pa-text)!important;border:1px solid var(--pa-border)!important;border-radius:10px!important}
button.on{background:var(--pa-green)!important;color:#04130A!important;border-color:var(--pa-green)!important;font-weight:700!important}
small,.mu{color:var(--pa-muted)!important}
b{color:var(--pa-green)}
.r{color:var(--pa-red)!important}
#nav{position:fixed;left:0;right:0;bottom:0;z-index:20;display:flex;background:var(--pa-card);border-top:1px solid var(--pa-border);padding-bottom:env(safe-area-inset-bottom);backdrop-filter:blur(12px)}
#nav a{flex:1;text-align:center;padding:13px 0;color:var(--pa-muted);text-decoration:none;font:600 13px system-ui;letter-spacing:.2px}
#nav a.active{color:var(--pa-green)}
#fab{bottom:70px!important;background:var(--pa-green)!important;color:#04130A!important;font-weight:700!important}
#slip{bottom:120px!important;background:var(--pa-card)!important;border:1px solid var(--pa-border)!important;color:var(--pa-text)!important}
.pa-topbar{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:10px}
.pa-brand{display:flex;align-items:center;gap:8px;font-weight:800;font-size:18px;letter-spacing:-.3px}
.pa-dot{width:8px;height:8px;border-radius:50%;background:var(--pa-green);box-shadow:0 0 8px var(--pa-green)}
.pa-kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:6px;margin:8px 0 10px}
.pa-kpi{background:var(--pa-card);border:1px solid var(--pa-border);border-radius:12px;padding:7px 8px;text-align:center}
.pa-kpi span{display:block;font-size:10px;color:var(--pa-muted);text-transform:uppercase;letter-spacing:.4px}
.pa-kpi strong{font-size:14px;color:var(--pa-text)}
.pa-slate{display:flex;gap:6px;overflow-x:auto;padding:4px 0 8px;scrollbar-width:none}
.pa-slate::-webkit-scrollbar{display:none}
.pa-slate button{white-space:nowrap;font-size:12px;padding:6px 10px;border-radius:999px!important}
.pa-splits{display:grid;grid-template-columns:repeat(5,1fr);gap:4px;margin:8px 0;background:var(--pa-card2);padding:6px;border-radius:10px;border:1px solid var(--pa-border)}
.pa-sp{text-align:center;font-size:11px}
.pa-sp span{display:block;color:var(--pa-muted);font-size:10px}
.pa-sp b{font-size:12px}
.pa-chips{display:flex;flex-wrap:wrap;gap:5px;margin:7px 0}
.pa-chip{font-size:11px;padding:3px 8px;border-radius:7px;background:var(--pa-card2);border:1px solid var(--pa-border);color:var(--pa-text)}
.pa-chip.g{background:var(--pa-green-bg);color:var(--pa-green);border-color:var(--pa-green);font-weight:700}
.pa-chip.c{color:var(--pa-cyan);border-color:#1E3A5F}
.pa-chip.a{background:var(--pa-amber-bg);color:var(--pa-amber);border-color:#78350F}
.pa-sim-box{background:var(--pa-card2);border-left:3px solid var(--pa-cyan);padding:8px 10px;border-radius:8px;margin-top:8px;font-size:13px}
.pa-warn{color:var(--pa-amber)}
.pa-list{margin:6px 0;padding-left:18px;font-size:13px}
.pa-row-top{display:flex;justify-content:space-between;align-items:center;margin-bottom:4px}
.pa-badge{font-size:11px;color:var(--pa-cyan);font-weight:600}
.pa-grade{font-size:11px;padding:2px 8px;border-radius:999px;background:var(--pa-green-bg);color:var(--pa-green);font-weight:700}
.pa-match{font-size:16px;font-weight:700;margin:2px 0}
.pa-score-line{font-size:13px;color:var(--pa-muted)}
/* Estilos Forebet Top 10 Ligas */
.fb-match{display:grid;grid-template-columns:1fr auto 1fr;gap:8px;align-items:center;margin:6px 0}
.fb-team{font-size:14px;font-weight:700}
.fb-rec{font-size:11px;font-weight:400;color:var(--pa-muted)}
.fb-form{display:flex;gap:3px;margin-top:4px}
.f-b{font-size:10px;font-weight:700;padding:1px 5px;border-radius:4px;background:var(--pa-card2);color:var(--pa-text)}
.f-G{background:#16A34A;color:#fff}
.f-E{background:#CA8A04;color:#fff}
.f-P{background:#DC2626;color:#fff}
.fb-score-box{text-align:center;background:var(--pa-card2);border:1px solid var(--pa-border);border-radius:10px;padding:5px 10px}
.fb-exact{font-size:16px;font-weight:800;color:var(--pa-cyan)}
.fb-xg{font-size:10px;color:var(--pa-muted)}
.fb-probs{display:grid;grid-template-columns:repeat(4,1fr);gap:5px;margin-top:8px}
.pb-it{background:var(--pa-card2);border:1px solid var(--pa-border);border-radius:9px;padding:6px 4px;text-align:center;font-size:12px}
.pb-it span{display:block;font-size:10px;color:var(--pa-muted)}
.pb-win{border-color:var(--pa-cyan)!important}
.pb-pick{background:var(--pa-green-bg)!important;border-color:var(--pa-green)!important;color:var(--pa-green)!important}
.fb-mkts{display:flex;justify-content:space-between;flex-wrap:wrap;gap:6px;font-size:12px;margin-top:8px;padding-top:8px;border-top:1px dashed var(--pa-border)}
.fb-odds-bar{display:flex;flex-wrap:wrap;gap:6px;margin-top:7px;font-size:11px}
.fb-grid{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-top:8px;background:var(--pa-card2);padding:8px;border-radius:10px;font-size:12px}
@media(max-width:560px){.fb-match{grid-template-columns:1fr}.fb-probs{grid-template-columns:repeat(2,1fr)}.fb-grid{grid-template-columns:1fr}}
</style>
"""

PA_THEME_JS = """
<script>
function togglePaTheme(){
  const b=document.body;
  const light=b.classList.toggle('pa-light');
  localStorage.setItem('proplab_theme',light?'light':'dark');
  const btn=document.getElementById('pa-theme-btn');
  if(btn)btn.textContent=light?'🌙 Oscuro':'☀️ Claro';
}
(function(){
  if(localStorage.getItem('proplab_theme')==='light')document.body.classList.add('pa-light');
})();
</script>
"""

NAV = (PA_THEME_CSS +
       '<nav id="nav"><a href="index.html">🔥 Props</a><a href="picks.html">⭐ Top Picks</a><a href="equipos.html">🛡️ Equipos</a></nav>'
       + PA_THEME_JS)


CORTO = r"""const HOYTX=new Intl.DateTimeFormat('es-MX',{day:'2-digit',month:'2-digit',timeZone:'America/Hermosillo'}).format(new Date());
function paHitPct(arr,m,line,side){
  const v=arr.filter(g=>g[m]!=null);
  if(!v.length)return '—';
  const ok=v.filter(g=>side==='over'?g[m]>line:g[m]<line).length;
  return Math.round((ok/v.length)*100)+'%';
}
function paDvpRank(p,m){
  const list=(typeof D!=='undefined'&&D[state.lg])?D[state.lg]:[];
  if(!list.length||!p.dvp||!p.dvp[m])return '';
  const map={};
  for(const pl of list){if(pl.pos===p.pos&&pl.dvp&&pl.dvp[m])map[pl.opp]=pl.dvp[m].allowed;}
  const vals=Object.entries(map).sort((a,b)=>b[1]-a[1]);
  const idx=vals.findIndex(x=>x[0]===p.opp);
  return idx>=0?`DvP #${idx+1}/${vals.length}`:'';
}
function paEnsureHeader(){
  if(document.getElementById('pa-hud'))return;
  const top=document.querySelector('header')||document.body.firstElementChild;
  if(!top)return;
  const hud=document.createElement('div');
  hud.id='pa-hud';
  const bk=localStorage.getItem('proplab_bk_mxn')||'1000';
  hud.innerHTML=`
    <div class="pa-topbar">
      <div class="pa-brand"><span class="pa-dot"></span>PropLab <small style="font-size:11px;color:var(--pa-cyan)">PRO · 10K SIM</small></div>
      <div style="display:flex;gap:6px;align-items:center">
        <a href="picks.html" style="text-decoration:none;background:var(--pa-green-bg);color:var(--pa-green);padding:5px 10px;border-radius:9px;font-size:12px;font-weight:700">⭐ Top 10 & Fútbol</a>
        <button id="pa-theme-btn" onclick="togglePaTheme()" style="padding:5px 9px;font-size:12px">${localStorage.getItem('proplab_theme')==='light'?'🌙 Oscuro':'☀️ Claro'}</button>
      </div>
    </div>
    <div class="pa-kpis">
      <div class="pa-kpi"><span>Props</span><strong id="kpi-props">—</strong></div>
      <div class="pa-kpi"><span>+EV Plays</span><strong id="kpi-ev" style="color:var(--pa-green)">—</strong></div>
      <div class="pa-kpi"><span>Mejor Edge</span><strong id="kpi-best" style="color:var(--pa-cyan)">—</strong></div>
      <div class="pa-kpi"><span>Bankroll</span><strong>$${bk}</strong></div>
    </div>
    <div class="pa-slate" id="pa-slate"></div>`;
  top.parentNode.insertBefore(hud,top);
}
function paUpdateHud(list){
  paEnsureHeader();
  const games=new Set();
  let evCnt=0,bestEdge=0;
  for(const pl of list){
    if(state.hoy&&pl.time.slice(0,5)!==HOYTX)continue;
    const match=pl.home?`${pl.opp} @ ${pl.team}`:`${pl.team} @ ${pl.opp}`;
    games.add(match+'|'+pl.time.slice(6));
    for(const pr of pl.props){
      const ed=pr.sim?pr.sim.edge:0;
      if(ed>0)evCnt++;
      if(ed>bestEdge)bestEdge=ed;
    }
  }
  const kp=document.getElementById('kpi-props');if(kp)kp.textContent=list.length;
  const ke=document.getElementById('kpi-ev');if(ke)ke.textContent=evCnt;
  const kb=document.getElementById('kpi-best');if(kb)kb.textContent=bestEdge>0?'+'+bestEdge.toFixed(1)+'%':'—';
  const sl=document.getElementById('pa-slate');
  if(sl){
    const cur=state.paGame||'';
    let h=`<button class="${!cur?'on':''}" onclick="state.paGame='';render()">Todos los juegos</button>`;
    for(const g of games){
      const [m,hr]=g.split('|');
      h+=`<button class="${cur===m?'on':''}" onclick="state.paGame='${m}';render()">${m} · ${hr}</button>`;
    }
    sl.innerHTML=h;
  }
}
function corto(p,pr,side,a){
 const m=pr.m,d=p.dvp[m],l=season(p).filter(g=>g.home===p.home),u=mean(p.log.slice(0,5).map(g=>g[m]));
 const h2h=p.log.filter(g=>g.opp===p.opp);
 const s=pr.sim;
 const bk=parseFloat(localStorage.getItem('proplab_bk_mxn')||'1000')||1000;
 const kMxn=s?Math.round((s.kelly_pct/100)*bk):0;
 const dvpRk=paDvpRank(p,m);
 const splits=`<div class="pa-splits">
   <div class="pa-sp"><span>L5</span><b>${paHitPct(p.log.slice(0,5),m,pr.line,side)}</b></div>
   <div class="pa-sp"><span>L10</span><b>${paHitPct(p.log.slice(0,10),m,pr.line,side)}</b></div>
   <div class="pa-sp"><span>L20</span><b>${paHitPct(p.log.slice(0,20),m,pr.line,side)}</b></div>
   <div class="pa-sp"><span>H2H</span><b>${paHitPct(h2h,m,pr.line,side)}</b></div>
   <div class="pa-sp"><span>Temp</span><b>${paHitPct(season(p),m,pr.line,side)}</b></div>
 </div>`;
 const chips=s?`<div class="pa-chips">
   <span class="pa-chip g">Grado ${s.grado}</span>
   <span class="pa-chip c">Sim 10k: ${s.proy} (${s.prob}%)</span>
   <span class="pa-chip">Justo: ${s.fair_odds>0?'+':''}${s.fair_odds}</span>
   <span class="pa-chip">P10–P90: ${s.p10} / ${s.p50} / ${s.p90}</span>
   ${s.racha>=2?`<span class="pa-chip g">🔥 Racha ${s.racha}</span>`:''}
   <span class="pa-chip">Consist: ${s.consistencia}</span>
   ${dvpRk?`<span class="pa-chip c">${dvpRk}</span>`:''}
   ${kMxn>0?`<span class="pa-chip g">Kelly $${kMxn} MXN</span>`:''}
 </div>`:'';
 const b=(p.sim&&p.sim.bajas_equipo&&p.sim.bajas_equipo.length)?`<div class="pa-sim-box" style="margin-top:6px"><span class="pa-warn">⚡ Ajuste bajas:</span> ${esc(p.sim.resumen_baja)}</div>`:'';
 return splits+chips+`${p.inj?'<b class="r">⚠ '+esc(p.inj)+'.</b> ':''}Proy. modelo <b>${f1(a.proj.value)}</b> ${NAMES[m]} (línea ${pr.line}). L5 prom: <b>${f1(u)}</b>. `+
 (d?`${p.opp} permite ${f1(d.allowed)} a ${p.pos} (prom. ${f1(d.avg)}). `:'')+
 (l.length?`${p.home?'Local':'Visita'}: ${f1(mean(l.map(g=>g[m])))}. `:'')+b}
"""


RELATO = r"""<section class="card"><b>Análisis PropAnalytix + Simulación (10,000 escenarios)</b><p>${(()=>{
const u=mean(p.log.slice(0,5).map(g=>g[m])),h=hit(p.log.slice(0,10),m,c.line,c.side),t=season(p).filter(g=>g.home===p.home);
const prObj=(p.props||[]).find(x=>x.m===m&&x.line===c.line);
const s=prObj&&prObj.sim?prObj.sim:null;
const distTxt=s?`<br><b>Distribución Monte Carlo:</b> Piso (P10) <b>${s.p10}</b> · Mediana (P50) <b>${s.p50}</b> · Techo (P90) <b>${s.p90}</b> · Momio justo <b>${s.fair_odds>0?'+':''}${s.fair_odds}</b> (Grado <b>${s.grado}</b>).`:'';
const simTxt=p.sim?`<br><b>Contexto y bajas:</b> ${esc(p.sim.resumen_baja)} (Pace: ${p.sim.pace} pos., Blowout: ${p.sim.blowout_pct||0}%). `+(p.sim.cambios_rumbo&&p.sim.cambios_rumbo.length?`<span class="pa-warn"><b>Cambio de rumbo:</b> ${esc(p.sim.cambios_rumbo.join(' '))}</span>`:''):'';
return `${p.inj?'<b class="r">Ojo: reporte médico: '+esc(p.inj)+'.</b> ':''}${esc(p.name)} promedia ${f1(u)} en sus últimos 5 y cumplió "${sideTx(c.side)} ${c.line}" en ${h.h} de ${h.n}. `+
(t.length?`${p.home?'En casa':'De visita'} promedia ${f1(mean(t.map(g=>g[m])))}. `:'')+
(d?`${p.opp} permite ${d.allowed>d.avg*1.05?'más':d.allowed<d.avg*.95?'menos':'casi lo mismo'} que el promedio a su posición. `:'')+
`Proyección base: ${f1(a.proj.value)}, probabilidad ${f1(a.prob*100)}%. `+
(a.prob>=.6?'Ventaja estadística sólida.':a.prob>=.5?'Ventaja moderada: gestionar stake con Kelly.':'Sin ventaja clara.')+distTxt+simTxt})()}</p></section>
 """


EQUIPOS = [
    ("['Liga MX','Premier','LaLiga']", "['Liga MX','Premier','Premier League','LaLiga','Serie A','Bundesliga','Ligue 1','Champions League','Eredivisie','Primeira Liga','Brasileirão']"),
    ("function render(){", r"""const HOYTX=new Intl.DateTimeFormat('es-MX',{day:'2-digit',month:'2-digit',timeZone:'America/Hermosillo'}).format(new Date());
const cuadro=k=>k?`<div class="pa-sim-box" style="margin:8px 0"><b>Marcador pronosticado: ${esc(k.marcador_texto||('Ganador: '+k.quien))} (${k.quien} ${k.prob}%)</b> · Confianza ${k.conf}${k.pace?' · Pace: '+k.pace+' pos.':''}<br>${esc(k.porque)}</div>`:'<div class="mu">Sin muestra para elegir ganador.</div>';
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
    ("D=j;", "D=j;for(const l of Object.values(D.leagues))l.next=l.next.filter(p=>p.time.slice(0,5)===HOYTX);\n S.lg=Object.keys(D.leagues).find(k=>D.leagues[k].next.length)||S.lg;\n"),
    ('<div class="row" id="lg">', '<div class="pa-topbar"><div class="pa-brand"><span class="pa-dot"></span>PropLab Equipos</div><button id="pa-theme-btn" onclick="togglePaTheme()" style="padding:5px 9px;font-size:12px">☀️ Claro</button></div><p class="mu">Partidos de hoy (US + Top 10 Ligas Fútbol). Marcador y % ganador por simulación (10,000 escenarios). Solo +18.</p><div class="row" id="lg">'),
]


def render_top10_props_html(top10):
    if not top10:
        return ""
    items = ""
    for idx, pk in enumerate(top10, 1):
        rumbo = f"<div class='pa-warn' style='font-size:12px;margin-top:4px'>⚠ {e(' '.join(pk['cambios_rumbo']))}</div>" if pk.get("cambios_rumbo") else ""
        tag_real = "<span class='pa-chip g'>Momio Real</span>" if pk.get("es_real") else "<span class='pa-chip'>Ref. -110</span>"
        racha_txt = f"<span class='pa-chip g'>🔥 Racha {pk['racha']}</span>" if pk.get("racha", 0) >= 2 else ""
        items += (
            f"<div class='pa-box' data-sec='us' style='border-left:4px solid var(--pa-green)!important;padding:12px;margin:9px 0'>"
            f"<div class='pa-row-top'><b>#{idx} {e(pk['jugador'])} ({e(pk['equipo'])}) — {e(pk['seleccion'])} ({pk['precio']:+d})</b>"
            f"<span class='pa-grade'>Grado {e(pk.get('grado', 'A'))}</span></div>"
            f"<small>{e(pk['partido'])}</small>"
            f"<div class='pa-chips'>{tag_real}"
            f"<span class='pa-chip c'>Sim 10k: {pk['proy_sim']} (Línea {pk['linea']})</span>"
            f"<span class='pa-chip'>P10–P90: {pk.get('p10', '-')} / {pk.get('p50', '-')} / {pk.get('p90', '-')}</span>"
            f"<span class='pa-chip'>Justo: {pk.get('fair_odds', -110):+d}</span>"
            f"{racha_txt}"
            f"<span class='pa-chip g'>Prob {pk['prob_pct']}% · Edge +{pk['edge_pct']}%</span>"
            f"<span class='pa-chip g'>Kelly {pk['kelly_pct']}% (<span class='kelly-mxn' data-pct='{pk['kelly_pct']}'>${pk['kelly_mxn']} MXN</span>)</span></div>"
            f"<small>{e(pk['resumen_baja'])}</small>{rumbo}</div>"
        )
    return f"<div data-sec='us'><h2>🔥 Top 10 Player Props NBA (Edge + Probabilidad · 10k sim.)</h2>{items}</div>"


def render_forebet_html(forebet_data):
    partidos = forebet_data.get("partidos", [])
    top10 = forebet_data.get("top10", [])
    ligas = forebet_data.get("ligas", [])
    if not partidos and not ligas:
        return ""

    hoy_partidos = [p for p in partidos if p.get("es_hoy")]
    conteo_por_liga_hoy = {}
    for p in hoy_partidos:
        conteo_por_liga_hoy[p["liga"]] = conteo_por_liga_hoy.get(p["liga"], 0) + 1

    opts = '<option value="ALL">Todas las Top 10 Ligas</option>' + "".join(
        f'<option value="{e(lg)}">{e(lg)} ({conteo_por_liga_hoy.get(lg, 0)} hoy)</option>' for lg in ligas
    )

    chips_ligas_hoy = ""
    if conteo_por_liga_hoy:
        chips_ligas_hoy = "<div class='pa-chips' style='margin-top:8px'>" + "".join(
            f"<button type='button' onclick=\"seleccionarLigaFut('{e(lg)}')\" style='font-size:11px;padding:4px 8px'>{e(lg)}: <b>{cnt}</b></button>"
            for lg, cnt in conteo_por_liga_hoy.items()
        ) + "</div>"

    top10_cards = ""
    for idx, fp in enumerate(top10, 1):
        pr = fp["pred"]
        hm = fp["home"]
        aw = fp["away"]
        tag_dia = "HOY" if fp["es_hoy"] else fp["time"][:5]
        casa_txt = f" ({fp['momios']['casa']})" if fp["momios"].get("casa") else ""
        tag_m = (
            f"<span class='pa-chip g'>Momio {fp['mejor_momio']}{e(casa_txt)}</span>"
            if fp.get("es_momio_real")
            else f"<span class='pa-chip'>Cuota justa {fp['mejor_momio']}</span>"
        )
        top10_cards += (
            f"<div class='pa-box' style='border-left:4px solid var(--pa-cyan)!important;padding:12px;margin:9px 0'>"
            f"<div class='pa-row-top'><span class='pa-badge'>#{idx} · {e(fp['liga'])} ({e(tag_dia)}) · {e(fp['time'])}</span>"
            f"<span class='pa-grade'>{fp['mejor_prob']}% Prob</span></div>"
            f"<div class='pa-match'>{e(hm['name'])} vs {e(aw['name'])}</div>"
            f"<small>1X2: <b>{pr['p1']}%</b> | <b>{pr['px']}%</b> | <b>{pr['p2']}%</b> · Marcador Exacto: <b>{pr['exact_score']}</b> ({pr['exact_prob']}%) · xG: {pr['xg_total']}</small>"
            f"<div class='pa-chips'>"
            f"<span class='pa-chip g'>⚽ {e(fp['mejor_apuesta'])}</span>"
            f"{tag_m}"
            f"<span class='pa-chip c'>{pr['pick_ou']} ({pr['prob_ou']}%)</span>"
            f"<span class='pa-chip'>BTTS: {pr['pick_btts']} ({pr['btts_yes']}%)</span>"
            f"<span class='pa-chip g'>Kelly {fp['kelly_pct']}% (<span class='kelly-mxn' data-pct='{fp['kelly_pct']}'>${int(round(fp['kelly_pct']*10))} MXN</span>)</span>"
            f"</div></div>"
        )

    rows_cards = ""
    for fp in partidos:
        pr = fp["pred"]
        hm = fp["home"]
        aw = fp["away"]
        forma_h = "".join(f"<span class='f-b f-{r}'>{r}</span>" for r in hm["forma"]) or "<span class='f-b'>-</span>"
        forma_a = "".join(f"<span class='f-b f-{r}'>{r}</span>" for r in aw["forma"]) or "<span class='f-b'>-</span>"
        bajas_h = ", ".join(fp["bajas"]["home"][:3]) if fp["bajas"]["home"] else "Sin bajas clave"
        bajas_a = ", ".join(fp["bajas"]["away"][:3]) if fp["bajas"]["away"] else "Sin bajas clave"
        top3_txt = " · ".join(f"{sc} ({pb}%)" for sc, pb in pr["top3_scores"])

        st_badge = ""
        if fp.get("estado") == "in":
            st_badge = f"<span class='pa-chip a'>🔴 EN VIVO {e(fp.get('marcador_live', ''))}</span>"
        elif fp.get("estado") == "post":
            st_badge = f"<span class='pa-chip'>✅ FINAL {e(fp.get('marcador_live', ''))}</span>"

        m1, mx, m2 = fp["momios"]["1"], fp["momios"]["X"], fp["momios"]["2"]
        ov25_m, un25_m = fp["momios"].get("ov25"), fp["momios"].get("un25")
        casa_lbl = f" ({e(fp['momios']['casa'])})" if fp["momios"].get("casa") else ""
        odds_bar = ""
        if m1 or mx or m2 or ov25_m:
            odds_bar = (
                f"<div class='fb-odds-bar'>"
                f"<span class='pa-chip g'>💵 Momios{casa_lbl}: 1: <b>{m1 or '-'}</b> · X: <b>{mx or '-'}</b> · 2: <b>{m2 or '-'}</b>"
                + (f" · O2.5: <b>{ov25_m}</b> / U2.5: <b>{un25_m or '-'}</b>" if ov25_m else "")
                + "</span></div>"
            )

        rows_cards += (
            f"<div class='pa-box fb-item' data-liga='{e(fp['liga'])}' data-hoy='{'1' if fp['es_hoy'] else '0'}' style='padding:12px;margin:9px 0'>"
            f"<div class='pa-row-top'><span class='pa-badge'>{e(fp['liga'])} · {e(fp['pais'])}</span><small>{e(fp['time'])} MST</small></div>"
            f"{st_badge}"
            f"<div class='fb-match'>"
            f"<div><div class='fb-team'>#{hm['pos']} {e(hm['name'])} <span class='fb-rec'>({hm['record']} · {hm['ppg']} PPG)</span></div><div class='fb-form'>{forma_h}</div></div>"
            f"<div class='fb-score-box'><div class='fb-exact'>{pr['exact_score']}</div><div class='fb-xg'>xG {pr['xg_home']} - {pr['xg_away']}</div></div>"
            f"<div style='text-align:right'><div class='fb-team'><span class='fb-rec'>({aw['record']} · {aw['ppg']} PPG)</span> {e(aw['name'])} #{aw['pos']}</div><div class='fb-form' style='justify-content:flex-end'>{forma_a}</div></div>"
            f"</div>"
            f"{odds_bar}"
            f"<div class='fb-probs'>"
            f"<div class='pb-it {'pb-win' if pr['p1']>=pr['px'] and pr['p1']>=pr['p2'] else ''}'><span>1 (Local)</span><b>{pr['p1']}%</b></div>"
            f"<div class='pb-it {'pb-win' if pr['px']>pr['p1'] and pr['px']>pr['p2'] else ''}'><span>X (Empate)</span><b>{pr['px']}%</b></div>"
            f"<div class='pb-it {'pb-win' if pr['p2']>pr['p1'] and pr['p2']>=pr['px'] else ''}'><span>2 (Visita)</span><b>{pr['p2']}%</b></div>"
            f"<div class='pb-it pb-pick'><span>Pick 1X2</span><b>{pr['pick_1x2']} ({pr['prob_pick']}%)</b></div>"
            f"</div>"
            f"<div class='fb-mkts'>"
            f"<span><b>{pr['pick_ou']}</b> ({pr['prob_ou']}%)</span>"
            f"<span>Ambos Anotan: <b>{pr['pick_btts']}</b> ({pr['btts_yes']}%)</span>"
            f"<span>Doble Op: <b>1X {pr['p1x']}%</b> / <b>X2 {pr['px2']}%</b></span>"
            f"</div>"
            f"<details style='margin-top:8px;padding:8px!important;box-shadow:none!important'><summary><small style='color:var(--pa-cyan)!important;font-weight:600'>Ver ficha completa de equipos, marcadores exactos y bajas</small></summary>"
            f"<div class='fb-grid'>"
            f"<div><b>{e(hm['name'])} (Local)</b><br>Casa: {hm['home_gf']} GF / {hm['home_ga']} GC · Portería a cero: {hm['cs_pct']}% · Over 2.5: {hm['ov25_pct']}% · BTTS: {hm['btts_pct']}%<br><span class='pa-warn'>Bajas: {e(bajas_h)}</span></div>"
            f"<div><b>{e(aw['name'])} (Visita)</b><br>Visita: {aw['away_gf']} GF / {aw['away_ga']} GC · Portería a cero: {aw['cs_pct']}% · Over 2.5: {aw['ov25_pct']}% · BTTS: {aw['btts_pct']}%<br><span class='pa-warn'>Bajas: {e(bajas_a)}</span></div>"
            f"</div>"
            f"<div style='margin-top:6px'><small>Top 3 Marcadores: <b>{top3_txt}</b> · Córners est: ~{fp['corners_est']} · Tarjetas est: ~{fp['cards_est']}</small></div>"
            f"</details></div>"
        )

    return (
        f"<div data-sec='fut' style='margin-top:12px'>"
        f"<div class='pa-box' style='padding:12px;margin-bottom:10px'>"
        f"<div class='pa-row-top'><b>⚽ Centro Forebet · Top 10 Ligas de Fútbol</b><small><b>{len(hoy_partidos)} hoy</b> · {len(partidos)} en cartelera</small></div>"
        f"<small>Poisson Bivariado + Dixon-Coles + 10,000 Simulaciones Monte Carlo</small>"
        f"<div style='display:flex;gap:8px;flex-wrap:wrap;margin-top:8px'>"
        f"<select id='fb-fecha' onchange='filtrarFutbol()' style='padding:6px 8px;font:inherit;font-size:13px'>"
        f"<option value='ALL'>Todos ({len(partidos)}: Hoy + 3 días)</option>"
        f"<option value='HOY'>Solo Hoy ({HOY} · {len(hoy_partidos)})</option></select>"
        f"<select id='fb-liga' onchange='filtrarFutbol()' style='padding:6px 8px;font:inherit;font-size:13px'>{opts}</select>"
        f"</div>{chips_ligas_hoy}</div>"
        f"{('<h3>🏆 Top 10 Picks de Fútbol (Forebet + Edge)</h3>' + top10_cards) if top10_cards else ''}"
        f"<h3>📊 Pronósticos por Partido (1X2 · Marcador Exacto · O/U 2.5 · BTTS)</h3>"
        f"{rows_cards or '<p><small>No hay partidos programados en las próximas 72 horas.</small></p>'}"
        f"</div>"
    )


def main():
    with open("sitio/equipos.json", encoding="utf-8") as f:
        completo = json.load(f)

    forebet_data = {"partidos": [], "top10": [], "ligas": []}
    if actualizar_y_analizar_top10_futbol is not None:
        try:
            forebet_data = actualizar_y_analizar_top10_futbol(completo)
        except Exception as ex:
            print("aviso futbol_forebet:", ex)

    eq = completo["leagues"]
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

    top10_sim = ejecutar_simulacion_proplab(eq, jug, les_por_liga) if ejecutar_simulacion_proplab else []

    cuerpo, todos = "", []
    for liga, d in eq.items():
        if liga in TOP10_FUT_NOMBRES:
            continue
        les = les_por_liga.get(liga)
        tar = tarjetas(FUT[liga]) if liga in FUT else {}
        ev = momios(liga)
        cards = [c for g in d["next"] if (c := tarjeta(liga, g, d["teams"], les, tar, ev))]
        todos += cards
        if cards:
            cuerpo += f"<div data-sec='us'><h2>{liga}</h2><p><small>{historial(liga, d['teams'])}</small></p>" + "".join(c for _, c in cards) + "</div>"

    completo["leagues"] = eq
    with open("sitio/equipos.json", "w", encoding="utf-8") as f:
        json.dump(completo, f, ensure_ascii=False)

    top = "".join(c for _, c in sorted(todos, key=lambda t: -t[0])[:5])
    ligas_us = [l for l in eq if l not in TOP10_FUT_NOMBRES]
    botones = (
        "<div style='display:flex;gap:6px;flex-wrap:wrap;margin-bottom:8px'>"
        "<button id='btn-sec-all' class='on' onclick=\"verSec('ALL')\">Todo</button>"
        "<button id='btn-sec-fut' onclick=\"verSec('fut')\">⚽ Fútbol (Top 10 Ligas)</button>"
        "<button id='btn-sec-us' onclick=\"verSec('us')\">🏀 NBA / Deportes US</button>"
        + "".join(f"<button onclick=\"ver('{l}')\">{l}</button>" for l in ligas_us)
        + "</div>"
    )

    control_bk = (
        "<div class='pa-box' style='padding:10px 12px;margin:10px 0;display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap'>"
        "<div><label for='bk-mxn'><b>Bankroll (MXN):</b></label> "
        "<input id='bk-mxn' type='number' value='1000' min='50' step='50' oninput='actKelly()' "
        "style='width:105px;padding:6px 8px;font:inherit;font-weight:700'></div>"
        "<small>Kelly fraccionado 0.25x (aplica a Fútbol y NBA)</small></div>"
    )

    bloque_top10_nba = render_top10_props_html(top10_sim)
    bloque_forebet = render_forebet_html(forebet_data)

    script_ui = (
        "<script>"
        "function verSec(sec){"
        "['all','fut','us'].forEach(k=>{const b=document.getElementById('btn-sec-'+k);if(b)b.classList.toggle('on',k===sec.toLowerCase())});"
        "document.querySelectorAll('[data-sec]').forEach(el=>{el.hidden=(sec!=='ALL'&&el.dataset.sec!==sec)});"
        "document.querySelectorAll('details[data-l]').forEach(d=>{d.hidden=false});}"
        "function ver(l){verSec('us');document.querySelectorAll('details[data-l]').forEach(d=>d.hidden=l&&d.dataset.l!==l)}"
        "function seleccionarLigaFut(lg){const s=document.getElementById('fb-liga');if(s){s.value=lg;filtrarFutbol();}}"
        "function filtrarFutbol(){"
        "const lg=document.getElementById('fb-liga')?.value||'ALL';"
        "const fc=document.getElementById('fb-fecha')?.value||'ALL';"
        "document.querySelectorAll('.fb-item').forEach(el=>{"
        "const okL=(lg==='ALL'||el.dataset.liga===lg);"
        "const okF=(fc==='ALL'||el.dataset.hoy==='1');"
        "el.hidden=!(okL&&okF);});}"
        "function actKelly(){const inp=document.getElementById('bk-mxn');if(!inp)return;"
        "const bk=Math.max(0,parseFloat(inp.value)||0);localStorage.setItem('proplab_bk_mxn',bk);"
        "document.querySelectorAll('.kelly-mxn').forEach(el=>{const pct=parseFloat(el.dataset.pct)||0;"
        "el.textContent='$'+Math.round((pct/100)*bk)+' MXN'})}"
        "(function(){const inp=document.getElementById('bk-mxn'),sv=localStorage.getItem('proplab_bk_mxn');"
        "if(inp&&sv){inp.value=sv}actKelly()})();"
        "if(new Intl.DateTimeFormat('es-MX',{day:'2-digit',month:'2-digit',timeZone:'America/Hermosillo'}).format(new Date())!=='"
        f"{HOY}')document.getElementById('viejo').textContent='⚠ Aún no se actualizan los picks de hoy.'</script>"
    )

    pagina = ('<!DOCTYPE html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
              '<title>PropLab Picks & Forebet</title><style>body{font:15px/1.5 system-ui;max-width:760px;margin:auto;padding:12px}'
              'details{padding:12px;margin:10px 0}summary{cursor:pointer;list-style:none}'
              'button{font:inherit;padding:7px 11px}</style>'
              '<div class="pa-topbar"><div class="pa-brand"><span class="pa-dot"></span>PropLab Picks ' + HOY + '</div>'
              '<button id="pa-theme-btn" onclick="togglePaTheme()" style="padding:5px 9px;font-size:12px">☀️ Claro</button></div>'
              '<p><small>Análisis Forebet Top 10 Ligas + Simulación Monte Carlo 10k. Estimaciones, no garantías. Solo +18.</small></p>'
              f'<p id="viejo"></p>{control_bk}{botones}{bloque_forebet}{bloque_top10_nba}'
              f'<div data-sec="us"><h2>Los más probables (Deportes US)</h2>{top or "No hay partidos pendientes hoy."}{cuerpo}</div>'
              + script_ui + NAV)
    with open("sitio/picks.html", "w", encoding="utf-8") as f:
        f.write(pagina)
    with open("sitio/data.json", "w", encoding="utf-8") as f:
        json.dump(jug, f, ensure_ascii=False)

    with open("sitio/index.html", encoding="utf-8") as f:
        s = f.read()
    if 'id="pa-style"' not in s:
        marca = '<section class="card"><b>Defensa vs. posición</b>'
        s = s.replace(marca, RELATO + marca, 1)
        for antes, despues in (
                ('/* ========= INTERFAZ ========= */', CORTO + '/* ========= INTERFAZ ========= */'),
                ('<div class="acts"><button data-open', '<p style="margin:8px 0">${corto(p,pr,side,a)}</p><div class="acts"><button data-open'),
                ("sort:'edge',cur:null", "sort:'edge',hoy:true,paGame:'',cur:null"),
                ("for(const pr of p.props){if(",
                 "const mStr=p.home?`${p.opp} @ ${p.team}`:`${p.team} @ ${p.opp}`;\n  if(state.paGame&&mStr!==state.paGame)continue;\n  if(state.hoy&&p.time.slice(0,5)!==HOYTX)continue;\n  for(const pr of p.props){if("),
                ("const list=D[state.lg]||[];", "const list=D[state.lg]||[];paUpdateHud(list);"),
                ("$('wins').innerHTML=", "$('wins').innerHTML=`<button data-hoy=\"1\" class=\"${state.hoy?'on':''}\">Solo hoy</button>`+"),
                ("if(d.win)state.win=d.win;", "if(d.hoy)state.hoy=!state.hoy;\n if(d.win)state.win=d.win;"),
                ("'No hay resultados.'", "'No hay resultados. Toca «Solo hoy» o «Todos los juegos».'"),
                ('</body>', NAV + '</body>')):
            if antes not in s:
                print("AVISO: no se encontro", antes)
            s = s.replace(antes, despues, 1)
        s = s.replace("Prop Slip", "Mi boleto").replace("Mayor edge", "Más valor").replace("Mayor hit rate", "Más veces cumplido")
        with open("sitio/index.html", "w", encoding="utf-8") as f:
            f.write(s)

    try:
        with open("sitio/equipos.html", encoding="utf-8") as f:
            q = f.read()
        if ("<script>" in q.lower() or "<html" in q.lower()) and 'id="pa-style"' not in q:
            for antes, despues in EQUIPOS:
                if antes not in q:
                    print("AVISO equipos: no se encontro", antes)
                q = q.replace(antes, despues, 1)
            with open("sitio/equipos.html", "w", encoding="utf-8") as f:
                f.write(q + NAV)
    except OSError as ex:
        print("aviso equipos", ex)


if __name__ == "__main__":
    main()