import urllib.request, json, os, math
from datetime import datetime, timedelta, timezone

try:
    from motor_simulacion import MotorSimulacion
except Exception:
    MotorSimulacion = None

try:
    from futbol_forebet import actualizar_y_analizar_top10_futbol
except Exception:
    actualizar_y_analizar_top10_futbol = None

API = "f8d049f1b902fdccae3658a5be2e0fe4"
BASE = "https://api.the-odds-api.com/v4/sports"
MST = timezone(timedelta(hours=-7))
HOY = datetime.now(MST).strftime("%d/%m")

CLAVES = {
    "NBA": "basketball_nba",
    "NHL": "icehockey_nhl",
    "MLB": "baseball_mlb",
    "NFL": "americanfootball_nfl",
    "Liga MX": "soccer_mexico_ligamx",
    "Premier": "soccer_epl",
    "Premier League": "soccer_epl",
    "LaLiga": "soccer_spain_la_liga",
    "Serie A": "soccer_italy_serie_a",
    "Bundesliga": "soccer_germany_bundesliga",
    "Ligue 1": "soccer_france_ligue_one",
    "Champions League": "soccer_uefa_champs_league",
    "Eredivisie": "soccer_netherlands_eredivisie",
    "Primeira Liga": "soccer_portugal_primeira_liga",
    "Brasileirão": "soccer_brazil_campeonato",
}

US = {"NBA", "NHL", "MLB", "NFL"}
FUT = {
    "Liga MX": "soccer/mex.1",
    "Premier": "soccer/eng.1",
    "Premier League": "soccer/eng.1",
    "LaLiga": "soccer/esp.1",
    "Serie A": "soccer/ita.1",
    "Bundesliga": "soccer/ger.1",
    "Ligue 1": "soccer/fra.1",
    "Champions League": "soccer/uefa.champions",
    "Eredivisie": "soccer/ned.1",
    "Primeira Liga": "soccer/por.1",
    "Brasileirão": "soccer/bra.1",
}


def pedir(u):
    try:
        sep = "&" if "?" in u else "?"
        with urllib.request.urlopen(f"{u}{sep}apiKey={API}", timeout=15) as r:
            return json.loads(r.read())
    except Exception:
        return None


def norm(s):
    s = s.lower()
    for a, b in [
        ("á", "a"), ("é", "e"), ("í", "i"), ("ó", "o"), ("ú", "u"), ("ñ", "n"),
        ("fc", ""), ("cf", ""), ("club", ""), ("deportivo", ""), ("atletico", "atl"),
        ("real", ""), ("united", "utd"), ("city", ""),
    ]:
        s = s.replace(a, b)
    return " ".join(s.split())


def mismo(a, b):
    a, b = norm(a), norm(b)
    if a == b or a in b or b in a:
        return True
    pa, pb = set(a.split()), set(b.split())
    return bool(pa & pb)


def poisson_p(l, k):
    return (l ** k) * math.exp(-l) / math.factorial(k)


def prob_over(l, n):
    if l <= 0:
        return 0
    return round((1 - sum(poisson_p(l, k) for k in range(n + 1))) * 100)


def prob_rango(l, a, b):
    if l <= 0:
        return 0
    return round(sum(poisson_p(l, k) for k in range(a, b + 1)) * 100)


def stats_fut(ruta, n_h, n_a):
    hoy = datetime.now(MST)
    evs = []
    for d in range(1, 22):
        f = (hoy - timedelta(days=d)).strftime("%Y%m%d")
        try:
            u = f"https://site.api.espn.com/apis/site/v2/sports/{ruta}/scoreboard?dates={f}"
            with urllib.request.urlopen(u, timeout=8) as r:
                data = json.loads(r.read())
            for e in data.get("events", []):
                if e.get("status", {}).get("type", {}).get("completed"):
                    evs.append(e)
        except Exception:
            pass
        if len(evs) >= 45:
            break
    co, ta, tr = [], [], []
    for e in evs:
        comps = e.get("competitions", [{}])[0].get("competitors", [])
        noms = [c.get("team", {}).get("displayName", "") for c in comps]
        if not any(mismo(x, n_h) or mismo(x, n_a) for x in noms):
            continue
        try:
            u = f"https://site.api.espn.com/apis/site/v2/sports/{ruta}/summary?event={e['id']}"
            with urllib.request.urlopen(u, timeout=8) as r:
                s = json.loads(r.read())
        except Exception:
            continue
        dets = s.get("boxscore", {}).get("details", []) or s.get("details", [])
        c_n = sum(1 for x in dets if "corner" in str(x.get("type", "")).lower())
        y_n = sum(1 for x in dets if "yellow" in str(x.get("type", "")).lower())
        r_n = sum(1 for x in dets if "red" in str(x.get("type", "")).lower())
        if c_n:
            co.append(c_n)
        if y_n or r_n:
            ta.append(y_n)
            tr.append(r_n)
    return {
        "co": round(sum(co) / len(co), 1) if co else None,
        "ta": round(sum(ta) / len(ta), 1) if ta else None,
        "tr": round(sum(tr) / len(tr), 1) if tr else None,
    }


with open("sitio/equipos.json", encoding="utf-8") as f:
    eq_full = json.load(f)

# Ejecutar motor Forebet para las Top 10 Ligas de Fútbol y enriquecer equipos.json
forebet_data = {"partidos": [], "top10": [], "ligas": []}
if actualizar_y_analizar_top10_futbol is not None:
    try:
        forebet_data = actualizar_y_analizar_top10_futbol(eq_full)
        with open("sitio/equipos.json", "w", encoding="utf-8") as f:
            json.dump(eq_full, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print("Aviso Forebet:", e)

eq = eq_full["leagues"]
for l in eq:
    eq[l]["next"] = [g for g in eq[l]["next"] if g["time"][:5] == HOY]

with open("sitio/equipos.html", encoding="utf-8") as f:
    eh = f.read()
i = eh.find("const DATA = ") + len("const DATA = ")
j = eh.find(";\n", i)
eh = eh[:i] + json.dumps(eq, ensure_ascii=False) + eh[j:]
with open("sitio/equipos.html", "w", encoding="utf-8") as f:
    f.write(eh)

for l in list(eq):
    if l not in CLAVES:
        del eq[l]

# Guardar snapshot previo para comparar línea de apertura vs cierre
prev_lines = {}
if os.path.exists("sitio/data.json"):
    try:
        with open("sitio/data.json", encoding="utf-8") as f:
            old_data = json.load(f)
        for lg_old, obj_old in old_data.get("leagues", {}).items():
            for gm_old in obj_old.get("games", []):
                key_g = f"{lg_old}|{gm_old.get('home')}|{gm_old.get('away')}"
                prev_lines[key_g] = {"sp": gm_old.get("sp"), "tot": gm_old.get("tot")}
    except Exception:
        pass

act = pedir(BASE)
act_k = {x["key"] for x in act} if act else set(CLAVES.values())
cards, total = [], 0

for liga, d in eq.items():
    if liga in FUT:
        # Las Top 10 ligas de fútbol ahora se muestran en la sección Forebet dedicada
        continue
    if not d["next"]:
        continue
    cl = CLAVES[liga]
    ev = pedir(f"{BASE}/{cl}/odds?regions=us,eu&markets=h2h,spreads,totals&oddsFormat=decimal") if cl in act_k else None
    ev = ev or []
    for g in d["next"]:
        th, ta = d["teams"][g["home"]], d["teams"][g["away"]]
        if len(th["log"]) < 3 or len(ta["log"]) < 3:
            continue
        nh, na = th["name"], ta["name"]
        m = next((x for x in ev if mismo(x["home_team"], nh) and mismo(x["away_team"], na)), None)
        mh = ma = mx = sp = tot = None
        if m:
            for b in m["bookmakers"]:
                for mk in b["markets"]:
                    if mk["key"] == "h2h" and not mh:
                        for o in mk["outcomes"]:
                            if mismo(o["name"], nh):
                                mh = o["price"]
                            elif mismo(o["name"], na):
                                ma = o["price"]
                            else:
                                mx = o["price"]
                    elif mk["key"] == "spreads" and sp is None:
                        for o in mk["outcomes"]:
                            if mismo(o["name"], nh):
                                sp = o["point"]
                    elif mk["key"] == "totals" and tot is None:
                        tot = mk["outcomes"][0]["point"]
        fh = sum(x["f"] for x in th["log"]) / len(th["log"])
        ch = sum(x["a"] for x in th["log"]) / len(th["log"])
        fa = sum(x["f"] for x in ta["log"]) / len(ta["log"])
        ca = sum(x["a"] for x in ta["log"]) / len(ta["log"])
        eh_p = round((fh + ca) / 2, 1)
        ea_p = round((fa + ch) / 2, 1)
        etot = round(eh_p + ea_p, 1)
        dif = round(eh_p - ea_p, 1)

        if liga in US:
            cands = []
            if mh and ma:
                ph = max(0.05, min(0.95, 0.5 + dif * 0.045))
                pa = 1 - ph
                cands += [
                    (f"Gana {g['home']}", mh, round(ph * 100), f"{g['home']} {eh_p} vs {g['away']} {ea_p}"),
                    (f"Gana {g['away']}", ma, round(pa * 100), f"{g['away']} {ea_p} vs {g['home']} {eh_p}"),
                ]
            if sp is not None:
                p = max(0.05, min(0.95, 0.5 + (dif + sp) * 0.045))
                if p >= 0.5:
                    cands.append((f"{g['home']} {sp:+g}", 1.91, round(p * 100), f"Diferencia esperada {dif:+.1f} vs hándicap {sp:+g}"))
                else:
                    cands.append((f"{g['away']} {-sp:+g}", 1.91, round((1 - p) * 100), f"Diferencia esperada {-dif:+.1f} vs hándicap {-sp:+g}"))
            if tot is not None:
                p = max(0.05, min(0.95, 0.5 + (etot - tot) * 0.03))
                if p >= 0.5:
                    cands.append((f"Más de {tot}", 1.91, round(p * 100), f"Total esperado {etot} vs línea {tot}"))
                else:
                    cands.append((f"Menos de {tot}", 1.91, round((1 - p) * 100), f"Total esperado {etot} vs línea {tot}"))
            if not cands:
                gan = g["home"] if dif >= 0 else g["away"]
                p = min(85, round((0.5 + abs(dif) * 0.045) * 100))
                cands.append((f"Gana {gan}", None, p, f"Proyección {eh_p} - {ea_p}"))
        else:
            cands = [(f"Gana {g['home']}", mh, 55, "Base")]

        best = max(cands, key=lambda x: x[2] * (x[1] or 1.85))
        pick, momio, prob, razon = best
        v = round((prob / 100) * momio, 2) if momio else round(prob / 55, 2)
        total += 1
        cards.append((v, liga, g["time"], g["home"], g["away"], nh, na, eh_p, ea_p, sp, tot, mh, ma, mx, pick, momio, prob, razon, None))

cards.sort(reverse=True)

# Integración con MotorSimulacion para NBA / Player Props Top 10
top10_props_html = ""
if MotorSimulacion is not None:
    try:
        motor = MotorSimulacion(n_sims=5000)
        if os.path.exists("sitio/data.json"):
            with open("sitio/data.json", encoding="utf-8") as f:
                data_json = json.load(f)
            data_json = motor.enriquecer_data_json(data_json, eq_full, prev_lines)
            with open("sitio/data.json", "w", encoding="utf-8") as f:
                json.dump(data_json, f, ensure_ascii=False, indent=2)
            top10 = data_json.get("top10_picks", [])
            if top10:
                filas = []
                for idx, pk in enumerate(top10, 1):
                    side_esp = "MÁS" if pk["side"] == "OVER" else "MENOS"
                    mkt_esp = {"PTS": "Puntos", "REB": "Rebotes", "AST": "Asistencias", "PRA": "Pts+Reb+Ast"}.get(pk["market"], pk["market"])
                    alertas = " ".join(pk.get("flags", []))
                    filas.append(f"""
                    <div class="card" style="border-left:4px solid #00e676">
                      <div class="top"><span class="liga">#{idx} TOP PICK · {pk['matchup']}</span><span>Momio {pk['odds']}</span></div>
                      <div class="partido">{pk['player']} ({pk['team']}) — {side_esp} {pk['line']} {mkt_esp}</div>
                      <div class="sub">Proyección Monte Carlo: {pk['proj']} | Prob: {pk['prob_est']}% vs Implícita: {pk['prob_imp']}%</div>
                      <div class="pick"><span class="p">Edge +{pk['edge']}% · Kelly {pk['kelly_pct']}%</span><span class="prob">{pk['prob_est']}%</span></div>
                      <div class="razon">{alertas}</div>
                    </div>""")
                top10_props_html = f'<h2 style="font-size:15px;color:#00e676;margin:16px 0 8px">🔥 Top 10 Player Props NBA (Simulación Monte Carlo)</h2>' + "".join(filas)
    except Exception as e:
        print("Aviso MotorSimulacion:", e)

# Construcción de tarjetas HTML para deportes US
body = []
for v, liga, tm, ha, aa, nh, na, eh_p, ea_p, sp, tot, mh, ma, mx, pick, momio, prob, razon, st in cards:
    extra = []
    if sp is not None:
        extra.append(f"Hándicap {ha} {sp:+g}")
    if tot is not None:
        extra.append(f"Línea {tot}")
    if mh and ma:
        extra.append(f"Momios {mh} / {ma}")
    mtxt = f" · Momio {momio}" if momio else ""
    body.append(f"""<div class="card">
<div class="top"><span class="liga">{liga}</span><span>{tm}</span></div>
<div class="partido">{nh} vs {na}</div>
<div class="sub">Proyección: {ha} {eh_p} - {aa} {ea_p}{' · ' + ' · '.join(extra) if extra else ''}</div>
<div class="pick"><span class="p">{pick}{mtxt}</span><span class="prob">{prob}%</span></div>
<div class="razon">{razon}</div>
</div>""")

# Construcción de sección Forebet Top 10 Ligas de Fútbol
fb_partidos = forebet_data.get("partidos", [])
fb_top10 = forebet_data.get("top10", [])
fb_ligas = forebet_data.get("ligas", [])

ligas_opts = '<option value="ALL">Todas las Top 10 Ligas</option>' + "".join(
    f'<option value="{lg}">{lg}</option>' for lg in fb_ligas
)

top10_fut_cards = []
for idx, fp in enumerate(fb_top10, 1):
    pr = fp["pred"]
    hm = fp["home"]
    aw = fp["away"]
    tag_dia = "HOY" if fp["es_hoy"] else fp["time"][:5]
    top10_fut_cards.append(f"""
    <div class="card" style="border-left:4px solid #38bdf8">
      <div class="top">
        <span class="liga">#{idx} · {fp['liga']} ({tag_dia})</span>
        <span>{fp['time']} · Momio {fp['mejor_momio']}</span>
      </div>
      <div class="partido">{hm['name']} vs {aw['name']}</div>
      <div class="sub">1X2: <b>{pr['p1']}%</b> | <b>{pr['px']}%</b> | <b>{pr['p2']}%</b> · Marcador Exacto: <b>{pr['exact_score']}</b> ({pr['exact_prob']}%) · xG: {pr['xg_total']}</div>
      <div class="pick">
        <span class="p">⚽ {fp['mejor_apuesta']}</span>
        <span class="prob">{fp['mejor_prob']}% · Edge +{fp['edge']}%</span>
      </div>
      <div class="razon" data-kelly="{fp['kelly_pct']}">
        Stake sugerido (0.25x Kelly): <b class="stake-mxn">$0 MXN</b> ({fp['kelly_pct']}% bankroll) · {pr['pick_ou']} ({pr['prob_ou']}%) · Ambos anotan: {pr['pick_btts']} ({pr['btts_yes']}%)
      </div>
    </div>""")

forebet_rows = []
for idx, fp in enumerate(fb_partidos):
    pr = fp["pred"]
    hm = fp["home"]
    aw = fp["away"]
    forma_h = "".join(
        f'<span class="f-badge f-{r}">{r}</span>' for r in hm["forma"]
    ) or '<span class="f-badge">-</span>'
    forma_a = "".join(
        f'<span class="f-badge f-{r}">{r}</span>' for r in aw["forma"]
    ) or '<span class="f-badge">-</span>'

    bajas_h = ", ".join(fp["bajas"]["home"][:3]) if fp["bajas"]["home"] else "Sin bajas clave reportadas"
    bajas_a = ", ".join(fp["bajas"]["away"][:3]) if fp["bajas"]["away"] else "Sin bajas clave reportadas"
    top3_txt = " · ".join(f"{sc} ({pb}%)" for sc, pb in pr["top3_scores"])
    momios_txt = (
        f"1: {fp['momios']['1'] or '-'} | X: {fp['momios']['X'] or '-'} | 2: {fp['momios']['2'] or '-'}"
    )

    forebet_rows.append(f"""
    <div class="fb-card" data-liga="{fp['liga']}" data-hoy="{'1' if fp['es_hoy'] else '0'}">
      <div class="fb-head">
        <span><b>{fp['liga']}</b> · {fp['pais']}</span>
        <span>{fp['time']} MST</span>
      </div>
      <div class="fb-match">
        <div class="fb-team">
          <div class="t-name">#{hm['pos']} {hm['name']} <span class="t-rec">({hm['record']} · {hm['ppg']} PPG)</span></div>
          <div class="t-form">{forma_h}</div>
        </div>
        <div class="fb-score-box">
          <div class="fb-exact">{pr['exact_score']}</div>
          <div class="fb-xg">xG {pr['xg_home']} - {pr['xg_away']}</div>
        </div>
        <div class="fb-team" style="text-align:right">
          <div class="t-name"><span class="t-rec">({aw['record']} · {aw['ppg']} PPG)</span> {aw['name']} #{aw['pos']}</div>
          <div class="t-form" style="justify-content:flex-end">{forma_a}</div>
        </div>
      </div>

      <div class="fb-probs">
        <div class="pb-item {'pb-win' if pr['p1']>=pr['px'] and pr['p1']>=pr['p2'] else ''}"><span>1 (Local)</span><b>{pr['p1']}%</b></div>
        <div class="pb-item {'pb-win' if pr['px']>pr['p1'] and pr['px']>pr['p2'] else ''}"><span>X (Empate)</span><b>{pr['px']}%</b></div>
        <div class="pb-item {'pb-win' if pr['p2']>pr['p1'] and pr['p2']>=pr['px'] else ''}"><span>2 (Visita)</span><b>{pr['p2']}%</b></div>
        <div class="pb-item pb-pick"><span>Pronóstico</span><b>{pr['pick_1x2']} ({pr['prob_pick']}%)</b></div>
      </div>

      <div class="fb-markets">
        <span><b>{pr['pick_ou']}</b> ({pr['prob_ou']}%)</span>
        <span>Ambos Anotan: <b>{pr['pick_btts']}</b> ({pr['btts_yes']}%)</span>
        <span>Doble Op: <b>1X {pr['p1x']}%</b> / <b>X2 {pr['px2']}%</b></span>
      </div>

      <details class="fb-details">
        <summary>Ver ficha de equipos, marcadores exactos y análisis Forebet</summary>
        <div class="fb-grid">
          <div>
            <b>{hm['name']} (Local)</b><br>
            Goles casa: {hm['home_gf']} GF / {hm['home_ga']} GC · Portería a cero: {hm['cs_pct']}% · Over 2.5: {hm['ov25_pct']}% · BTTS: {hm['btts_pct']}%<br>
            <span style="color:#fca5a5">Bajas: {bajas_h}</span>
          </div>
          <div>
            <b>{aw['name']} (Visita)</b><br>
            Goles visita: {aw['away_gf']} GF / {aw['away_ga']} GC · Portería a cero: {aw['cs_pct']}% · Over 2.5: {aw['ov25_pct']}% · BTTS: {aw['btts_pct']}%<br>
            <span style="color:#fca5a5">Bajas: {bajas_a}</span>
          </div>
        </div>
        <div class="fb-extra">
          Top 3 Marcadores: <b>{top3_txt}</b> · Córners est: ~{fp['corners_est']} · Tarjetas est: ~{fp['cards_est']} · Momios 1X2: {momios_txt}
        </div>
      </details>
    </div>""")

forebet_section_html = f"""
<div class="fb-panel">
  <div class="fb-panel-header">
    <div>
      <h2 style="font-size:16px;color:#38bdf8;margin:0">⚽ Centro Forebet · Top 10 Ligas de Fútbol</h2>
      <div class="sub" style="margin:2px 0 0">Modelo Poisson Bivariado + Dixon-Coles + 10,000 Simulaciones Monte Carlo · {len(fb_partidos)} partidos analizados</div>
    </div>
    <div class="fb-controls">
      <label style="font-size:11px;color:#94a3b8">Bankroll MXN:
        <input id="bankrollInput" type="number" value="1000" min="50" step="50" style="width:78px;background:#0f172a;color:#fff;border:1px solid #334155;border-radius:6px;padding:4px 6px;font-size:12px">
      </label>
      <select id="filtroFecha" style="background:#0f172a;color:#fff;border:1px solid #334155;border-radius:6px;padding:4px 8px;font-size:12px">
        <option value="ALL">Hoy + Próximos 3 días</option>
        <option value="HOY">Solo Hoy ({HOY})</option>
      </select>
      <select id="filtroLiga" style="background:#0f172a;color:#fff;border:1px solid #334155;border-radius:6px;padding:4px 8px;font-size:12px">
        {ligas_opts}
      </select>
    </div>
  </div>

  {('<h3 style="font-size:14px;color:#38bdf8;margin:12px 0 6px">🏆 Top 10 Picks de Fútbol (Mayor Probabilidad + Edge)</h3>' + ''.join(top10_fut_cards)) if top10_fut_cards else ''}

  <h3 style="font-size:14px;color:#e2e8f0;margin:14px 0 6px">📊 Pronósticos por Partido (1X2 · Marcador Exacto · O/U 2.5 · BTTS)</h3>
  <div id="listaForebet">
    {''.join(forebet_rows) if forebet_rows else '<div class="vacio">No hay partidos programados en las próximas 72 horas.</div>'}
  </div>
</div>
"""

html = f"""<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Picks de hoy · PropLab & Forebet</title>
<style>
body{{font-family:system-ui,sans-serif;background:#0b1220;color:#e5e7eb;margin:0;padding:16px}}
.wrap{{max-width:860px;margin:auto}}
h1{{font-size:20px;margin:0 0 4px}}
.sub{{color:#94a3b8;font-size:13px;margin-bottom:10px}}
.nav{{display:flex;gap:10px;margin-bottom:14px;flex-wrap:wrap}}
.nav a{{color:#93c5fd;text-decoration:none;font-size:13px;background:#1e293b;padding:6px 12px;border-radius:8px}}
.card{{background:#111827;border:1px solid #1f2937;border-radius:12px;padding:14px;margin-bottom:10px}}
.top{{display:flex;justify-content:space-between;font-size:12px;color:#94a3b8;margin-bottom:4px}}
.liga{{color:#60a5fa;font-weight:600}}
.partido{{font-size:16px;font-weight:700;margin-bottom:4px}}
.pick{{display:flex;justify-content:space-between;align-items:center;background:#0f172a;padding:8px 12px;border-radius:8px;margin-top:8px}}
.p{{color:#34d399;font-weight:700;font-size:15px}}
.prob{{background:#1e3a8a;color:#bfdbfe;padding:3px 9px;border-radius:999px;font-size:12px;font-weight:700}}
.razon{{font-size:12px;color:#cbd5e1;margin-top:6px}}
.vacio{{text-align:center;color:#94a3b8;padding:30px 10px}}
.fb-panel{{background:#0f172a;border:1px solid #1e293b;border-radius:14px;padding:14px;margin-bottom:18px}}
.fb-panel-header{{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;border-bottom:1px solid #1e293b;padding-bottom:10px}}
.fb-controls{{display:flex;gap:8px;flex-wrap:wrap;align-items:center}}
.fb-card{{background:#111827;border:1px solid #1f2937;border-radius:12px;padding:12px;margin-bottom:10px}}
.fb-head{{display:flex;justify-content:space-between;font-size:11px;color:#94a3b8;margin-bottom:6px}}
.fb-match{{display:grid;grid-template-columns:1fr auto 1fr;gap:10px;align-items:center}}
.t-name{{font-size:14px;font-weight:700;color:#f8fafc}}
.t-rec{{font-size:11px;font-weight:400;color:#94a3b8}}
.t-form{{display:flex;gap:3px;margin-top:4px}}
.f-badge{{font-size:10px;font-weight:700;padding:1px 5px;border-radius:4px;background:#334155;color:#fff}}
.f-G{{background:#16a34a}}
.f-E{{background:#ca8a04}}
.f-P{{background:#dc2626}}
.fb-score-box{{text-align:center;background:#0b1220;border:1px solid #1e293b;border-radius:8px;padding:5px 10px}}
.fb-exact{{font-size:16px;font-weight:800;color:#38bdf8}}
.fb-xg{{font-size:11px;color:#94a3b8}}
.fb-probs{{display:grid;grid-template-columns:repeat(4,1fr);gap:6px;margin-top:10px}}
.pb-item{{background:#0b1220;border:1px solid #1e293b;border-radius:8px;padding:6px;text-align:center;font-size:12px}}
.pb-item span{{display:block;font-size:10px;color:#94a3b8}}
.pb-win{{border-color:#2563eb;background:#172554}}
.pb-pick{{border-color:#059669;background:#064e3b;color:#a7f3d0}}
.fb-markets{{display:flex;justify-content:space-between;flex-wrap:wrap;gap:8px;font-size:12px;color:#cbd5e1;margin-top:8px;padding-top:8px;border-top:1px dashed #1f2937}}
.fb-details{{margin-top:8px;font-size:12px;color:#cbd5e1}}
.fb-details summary{{cursor:pointer;color:#60a5fa;font-weight:600;font-size:12px}}
.fb-grid{{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:8px;background:#0b1220;padding:8px;border-radius:8px}}
.fb-extra{{margin-top:6px;font-size:11px;color:#94a3b8}}
@media(max-width:600px){{.fb-match{{grid-template-columns:1fr}}.fb-probs{{grid-template-columns:repeat(2,1fr)}}.fb-grid{{grid-template-columns:1fr}}}}
</style></head>
<body><div class="wrap">
<h1>Picks de hoy · PropLab & Forebet</h1>
<div class="sub">{HOY} · {len(fb_partidos)} partidos Top 10 Fútbol · {total} partidos otros deportes (Hora Hermosillo)</div>
<div class="nav"><a href="index.html">Inicio</a><a href="equipos.html">Equipos (10 Ligas + US)</a></div>
{forebet_section_html}
{top10_props_html}
{('<h2 style="font-size:15px;color:#60a5fa;margin:16px 0 8px">🏀🏈⚾ Otros Deportes de Hoy</h2>' + ''.join(body)) if body else ''}
</div>
<script>
const selLiga = document.getElementById('filtroLiga');
const selFecha = document.getElementById('filtroFecha');
const inpBank = document.getElementById('bankrollInput');

function filtrarForebet() {{
  const lg = selLiga.value;
  const fc = selFecha.value;
  document.querySelectorAll('.fb-card').forEach(c => {{
    const okLiga = (lg === 'ALL' || c.dataset.liga === lg);
    const okFecha = (fc === 'ALL' || c.dataset.hoy === '1');
    c.style.display = (okLiga && okFecha) ? 'block' : 'none';
  }});
}}

function actualizarKellyMXN() {{
  const bank = Math.max(0, parseFloat(inpBank.value) || 1000);
  document.querySelectorAll('[data-kelly]').forEach(el => {{
    const pct = parseFloat(el.dataset.kelly) || 0;
    const mxn = Math.round((bank * pct) / 100);
    const span = el.querySelector('.stake-mxn');
    if (span) span.textContent = '$' + mxn.toLocaleString('es-MX') + ' MXN';
  }});
}}

selLiga.addEventListener('change', filtrarForebet);
selFecha.addEventListener('change', filtrarForebet);
inpBank.addEventListener('input', actualizarKellyMXN);
actualizarKellyMXN();
</script>
<script src="extras.js"></script><script>if("serviceWorker"in navigator)navigator.serviceWorker.register("sw.js")</script>
</body></html>"""

with open("sitio/picks.html", "w", encoding="utf-8") as f:
    f.write(html)
print("OK picks.html (Forebet Top 10 Ligas + NBA):", len(fb_partidos), "partidos futbol,", total, "otros")