"""PropLab · Plataforma Unificada (NBA · NHL · NFL · Solo Partidos del Día MST)."""
import json, math, html, os, sys, time, traceback, unicodedata, urllib.request, urllib.error, datetime as dt

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    from motor_simulacion import ejecutar_simulacion_proplab
except Exception as ex:
    print("aviso import motor_simulacion:", ex)
    ejecutar_simulacion_proplab = None

DEPORTES = ("NBA", "NHL", "NFL")
ICONOS = {"NBA": "🏀", "NHL": "🏒", "NFL": "🏈"}
USA = {
    "NBA": ("basketball/nba", 2.5, 12.0),
    "NHL": ("hockey/nhl", 0.2, 0.0),
    "NFL": ("football/nfl", 1.8, 13.5),
}
CLAVES_ODDS = {
    "NBA": "basketball_nba",
    "NHL": "hockey_nhl",
    "NFL": "football_nfl",
}
CASAS = ["draftkings", "fanduel", "betmgm", "pinnacle", "bovada", "bet365", "caliente", "coderemx"]

API_ESPN = "https://site.api.espn.com/apis/site/v2/sports/{}"
BASE_ODDS = "https://api.prop-line.com/v1/sports"
CACHE_ODDS_PATH = "sitio/.cache_odds_us.json"
HISTORIAL_PATH = "sitio/historial.json"

MST = dt.timezone(dt.timedelta(hours=-7))
AHORA_MST = dt.datetime.now(MST)
HOY = AHORA_MST.strftime("%d/%m")
HOY_ISO = AHORA_MST.strftime("%Y-%m-%d")
ACTUALIZADO_TXT = AHORA_MST.strftime("%d/%m %H:%M MST")

e = lambda x: html.escape(str(x if x is not None else ""))
media = lambda a: sum(a) / len(a) if a else 0.0


def num(val, default=0.0):
    try:
        return float(val) if val is not None else float(default)
    except (TypeError, ValueError):
        return float(default)


def es_hoy(time_str):
    s = str(time_str or "").strip()
    return s[:5] == HOY or s[:10] == HOY_ISO


def bajar(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=35) as r:
        return json.load(r)


def pois(mu, n=20):
    p = [math.exp(-mu)]
    for k in range(1, n):
        p.append(p[-1] * mu / k)
    return p


def mas(mu, linea):
    return 1.0 - sum(pois(mu)[:int(linea) + 1])


def modelo_partido(liga, h, a):
    h, a = h[:15], a[:15]
    x = (media([num(j.get("f")) for j in h]) + media([num(j.get("a")) for j in a])) / 2.0
    y = (media([num(j.get("f")) for j in a]) + media([num(j.get("a")) for j in h])) / 2.0
    _, loc, sd = USA[liga]
    if sd > 0:
        x, y = x + loc / 2.0, y - loc / 2.0
        pl = 0.5 + 0.5 * math.erf((x - y) / (sd * math.sqrt(2)))
        return x, y, pl, 1.0 - pl
    x, y = max(0.5, x + 0.1), max(0.5, y - 0.1)
    px, py = pois(x), pois(y)
    g = sum(px[i] * py[k] for i in range(20) for k in range(i))
    em = sum(px[i] * py[i] for i in range(20))
    p = 1.0 - g - em
    return x, y, g + em / 2.0, p + em / 2.0


def lesiones(ruta):
    try:
        d = bajar(API_ESPN.format(ruta) + "/injuries")
        return {
            t["displayName"]: [(i["athlete"]["displayName"], i.get("status", "")) for i in t.get("injuries", [])]
            for t in d.get("injuries", [])
        }
    except Exception as ex:
        print("aviso lesiones", ruta, ex)
        return {}


def _momios_espn(liga):
    ruta = USA[liga][0]
    fecha_espn = AHORA_MST.strftime("%Y%m%d")
    eventos_norm = []
    try:
        d = bajar(f"{API_ESPN.format(ruta)}/scoreboard?dates={fecha_espn}")
        for ev in d.get("events", []):
            comp = (ev.get("competitions") or [{}])[0]
            comps = comp.get("competitors", [])
            home_c = next((x for x in comps if x.get("homeAway") == "home"), {})
            away_c = next((x for x in comps if x.get("homeAway") == "away"), {})
            h_name = home_c.get("team", {}).get("displayName", "")
            a_name = away_c.get("team", {}).get("displayName", "")
            odds_list = comp.get("odds") or []
            if not h_name or not a_name or not odds_list:
                continue
            od = odds_list[0]
            prov = od.get("provider", {}).get("name", "ESPN BET")
            h_ml = od.get("homeTeamOdds", {}).get("moneyLine")
            a_ml = od.get("awayTeamOdds", {}).get("moneyLine")
            ou = od.get("overUnder")
            ou_price = od.get("overOdds") or -110
            mkts = []
            if h_ml is not None and a_ml is not None:
                mkts.append({
                    "key": "h2h",
                    "outcomes": [
                        {"side": "home", "price": float(h_ml)},
                        {"side": "away", "price": float(a_ml)},
                    ],
                })
            if ou is not None:
                mkts.append({
                    "key": "totals",
                    "outcomes": [
                        {"name": "Over", "point": float(ou), "price": float(ou_price)},
                    ],
                })
            if mkts:
                eventos_norm.append({
                    "commence_time": ev.get("date", ""),
                    "home_team": h_name,
                    "away_team": a_name,
                    "bookmakers": [{"key": "espn", "title": prov, "markets": mkts}],
                })
    except Exception as ex:
        print("aviso momios espn", liga, repr(ex))
    return eventos_norm


def momios(liga):
    clave = os.environ.get("PROPLINE_API_KEY", "").strip()
    if liga not in CLAVES_ODDS:
        return []

    ahora = time.time()
    cache = {}
    try:
        if os.path.exists(CACHE_ODDS_PATH):
            with open(CACHE_ODDS_PATH, encoding="utf-8") as f:
                cache = json.load(f)
            entry = cache.get(liga)
            if isinstance(entry, dict) and (ahora - entry.get("ts", 0)) < 1500 and isinstance(entry.get("data"), list) and entry["data"]:
                return entry["data"]
    except Exception:
        cache = {}

    data = []
    if clave:
        try:
            time.sleep(0.45)
            req = urllib.request.Request(
                f"{BASE_ODDS}/{CLAVES_ODDS[liga]}/odds?markets=h2h,totals",
                headers={"X-API-Key": clave, "User-Agent": "Mozilla/5.0"},
            )
            with urllib.request.urlopen(req, timeout=30) as r:
                rem = r.headers.get("X-Daily-Remaining") or r.headers.get("RateLimit-Remaining")
                if rem is not None:
                    print(f"[PropLine {liga}] Cuota restante: {rem}")
                res = json.load(r)
                if isinstance(res, list) and res:
                    data = res
        except Exception as ex:
            print("aviso PropLine (usando respaldo ESPN):", liga, repr(ex))

    if not data:
        data = _momios_espn(liga)

    if data:
        try:
            cache[liga] = {"ts": ahora, "data": data}
            os.makedirs(os.path.dirname(CACHE_ODDS_PATH), exist_ok=True)
            with open(CACHE_ODDS_PATH, "w", encoding="utf-8") as f:
                json.dump(cache, f, ensure_ascii=False)
        except Exception:
            pass
    return data


def palabras(n):
    t = unicodedata.normalize("NFKD", str(n or "")).encode("ascii", "ignore").decode().lower()
    return {w for w in t.split() if len(w) > 2} - {"club", "city", "united", "new", "los", "san"}


def comparar_momios(liga, g, h, a, x, y, pl, pv, eventos):
    dia_ev = lambda ev: dt.datetime.fromisoformat(ev["commence_time"].replace("Z", "+00:00")).astimezone(MST).strftime("%d/%m")
    ev = next((
        v for v in eventos
        if dia_ev(v) == str(g.get("time", ""))[:5]
        and palabras(v.get("home_team")) & palabras(h.get("name"))
        and palabras(v.get("away_team")) & palabras(a.get("name"))
    ), None)
    if not ev:
        return None, None, "Sin cuota real publicada aún para este partido."

    bks_list = ev.get("bookmakers", [])
    bks_map = {b["key"]: b for b in bks_list}
    casas_ord = [bks_map[k] for k in CASAS if k in bks_map] + [b for b in bks_list if b["key"] not in CASAS]
    lado, p = ("home", pl) if pl >= pv else ("away", pv)
    res, chips, ml_precio = [], [], None

    for c in casas_ord:
        for m in c.get("markets", []):
            if m.get("suspended_at") or m.get("line_type", "main") != "main" or m.get("team"):
                continue
            for o in m.get("outcomes", []):
                precio = num(o.get("price"), 0)
                punto = o.get("point")
                if not precio:
                    continue
                if m["key"] == "h2h" and o.get("side") == lado and ml_precio is None:
                    dec = 1 + (precio / 100 if precio > 0 else 100 / -precio)
                    ev_pct = (p * dec - 1) * 100
                    ml_precio = precio
                    chips.append(f"ML {precio:+.0f} ({c['title']})")
                    res.append(f"Ganador ({e(c['title'])}): {precio:+.0f} (cuota {dec:.2f}) · Modelo {p:.0%} vs Mercado {1/dec:.0%} · EV {ev_pct:+.1f}%")
                if m["key"] == "totals" and o.get("name") == "Over" and punto and len(res) < 2:
                    punto_f = num(punto, 0)
                    sd = 18.0 if liga == "NBA" else 13.5
                    po = (0.5 - 0.5 * math.erf((punto_f - x - y) / (sd * math.sqrt(2)))) if USA[liga][2] > 0 else mas(x + y, punto_f)
                    dec = 1 + (precio / 100 if precio > 0 else 100 / -precio)
                    ev_pct = (po * dec - 1) * 100
                    chips.append(f"O {punto_f} ({precio:+.0f})")
                    res.append(f"Over {punto_f} ({e(c['title'])}): {precio:+.0f} (cuota {dec:.2f}) · Modelo {po:.0%} vs Mercado {1/dec:.0%} · EV {ev_pct:+.1f}%")

    return (" · ".join(chips) if chips else None), ml_precio, ("<br>".join(res) if res else "Sin líneas principales disponibles.")


def forma_badges(t):
    return "".join(
        f"<span class='f-b f-{'G' if num(j.get('f')) > num(j.get('a')) else 'P'}'>"
        f"{'G' if num(j.get('f')) > num(j.get('a')) else 'P'}</span>"
        for j in t.get("log", [])[:5]
    )


def analizar_contexto(h, a):
    notas = []
    for t, es_loc in ((h, True), (a, False)):
        r = t.get("log", [])[:10]
        sede = [j for j in t.get("log", []) if j.get("home") == es_loc][:10]
        g = sum(num(j.get("f")) > num(j.get("a")) for j in sede)
        notas.append(
            f"{t['name']} promedia {media([num(j.get('f')) for j in r]):.1f} a favor y "
            f"{media([num(j.get('a')) for j in r]):.1f} en contra (L{len(r)}, {'local' if es_loc else 'visita'} {g}-{len(sede)-g})."
        )
        try:
            dias = (AHORA_MST.date() - dt.date.fromisoformat(str(t["log"][0]["d"])[:10])).days
            if dias == 1:
                notas.append(f"Fatiga: {t['name']} jugó ayer (back-to-back).")
        except Exception:
            pass
    prev = [j for j in h.get("log", []) if j.get("opp") == a.get("ab")][:5]
    if prev:
        notas.append(f"H2H reciente: {h['name']} ganó {sum(num(j.get('f')) > num(j.get('a')) for j in prev)} de {len(prev)}.")
    return " ".join(notas)


def construir_tarjeta_partido(liga, g, T, les, eventos):
    h, a = T.get(g.get("home")), T.get(g.get("away"))
    if not isinstance(h, dict) or not isinstance(a, dict) or len(h.get("log", [])) < 4 or len(a.get("log", [])) < 4:
        return None

    x, y, pl, pv = modelo_partido(liga, h["log"], a["log"])
    sim = g.get("sim") if isinstance(g.get("sim"), dict) else None
    if sim:
        x_int = int(num(sim.get("marcador_h"), round(x)))
        y_int = int(num(sim.get("marcador_a"), round(y)))
        marcador_texto = sim.get("marcador_texto") or f"{h['name']} {x_int} - {a['name']} {y_int}"
        pl = num(sim.get("prob_h"), pl * 100) / 100.0
        pv = num(sim.get("prob_a"), pv * 100) / 100.0
    else:
        x_int, y_int = round(x), round(y)
        if x_int == y_int:
            x_int += 1
        marcador_texto = f"{h['name']} {x_int} - {a['name']} {y_int}"

    prob, quien = (pl, h["name"]) if pl >= pv else (pv, a["name"])
    conf = "Alta confianza" if prob >= 0.65 else "Confianza media" if prob >= 0.56 else "Confianza baja"
    grade_cls = "pa-grade" if conf == "Alta confianza" else "pa-grade med"
    a["ab"] = g.get("away")
    contexto = analizar_contexto(h, a)

    bajas_txt = []
    for t in (h, a):
        fuera = [n for n, s in les.get(t["name"], []) if str(s).lower() in ("out", "injured reserve")]
        if fuera:
            bajas_txt.append(f"<b>{e(t['name'])}:</b> {e(', '.join(fuera[:5]))}")
        if len(fuera) >= 3 and conf == "Alta confianza":
            conf = "Confianza media"
    bajas_html = " · ".join(bajas_txt) if bajas_txt else "Sin bajas mayores reportadas"

    bloque_sim = ""
    if sim:
        parciales = sim.get("cuartos") or sim.get("periodos") or []
        par_str = " · ".join(str(p) for p in parciales)
        tot_p = num(sim.get("total_proy"), x_int + y_int)
        spr_p = num(sim.get("spread_proy"), x_int - y_int)
        bloque_sim += (
            f"<div class='pa-sim-box'><b>Proyección 10,000 simulaciones: {e(marcador_texto)}</b> · "
            f"Total: <b>{tot_p}</b> · Hándicap: <b>{spr_p:+.1f}</b>"
            + (f"<br><small>{e(par_str)}</small>" if par_str else "")
            + "</div>"
        )
        if sim.get("jugadores_impacto"):
            items_imp = "".join(
                f"<li><b>{e(j.get('nombre', ''))}:</b> {e(j.get('resumen', ''))}"
                + (f" <span class='pa-warn'>({e(' '.join(j['rumbo']))})</span>" if j.get("rumbo") else "")
                + "</li>"
                for j in sim["jugadores_impacto"][:5] if isinstance(j, dict)
            )
            bloque_sim += f"<div style='margin-top:8px'><small><b>Ajuste de rotación por bajas:</b></small><ul class='pa-list'>{items_imp}</ul></div>"

    g["pick"] = {
        "quien": quien,
        "prob": round(prob * 100),
        "conf": conf,
        "total": round(x_int + y_int, 1),
        "x": x_int,
        "y": y_int,
        "marcador_texto": marcador_texto,
        "pace": sim.get("pace") if sim else None,
        "porque": f"Marcador proyectado: {marcador_texto} ({quien} {prob:.0%}). {contexto}",
    }

    chip_momio, ml_precio, detalle_momio = comparar_momios(liga, g, h, a, x, y, pl, pv, eventos)
    badge_momio = f"<span class='pa-chip g'>💵 {e(chip_momio)}</span>" if chip_momio else ""

    pick_equipo = None
    if prob >= 0.56:
        cuota_dec = round(1 + (ml_precio / 100 if ml_precio > 0 else 100 / -ml_precio), 2) if (ml_precio and ml_precio != 0) else None
        cuota_justa = round(1.0 / max(0.05, prob), 2)
        ev_pct = round(((prob * cuota_dec) - 1.0) * 100.0, 1) if cuota_dec else round((prob - 0.53) * 45.0, 1)
        if ev_pct > 1.0:
            pick_equipo = {
                "deporte": liga,
                "tipo": "Equipo",
                "lado_ou": "SIDE",
                "partido": f"{a['name']} @ {h['name']}",
                "hora": str(g.get("time", ""))[6:] + " MST",
                "mercado": "Ganador / Moneyline",
                "seleccion": f"{quien} a ganar",
                "linea": "ML",
                "cuota_dec": cuota_dec,
                "cuota_justa": cuota_justa,
                "prob_pct": round(prob * 100, 1),
                "edge_pct": ev_pct,
                "confianza": conf if cuota_dec else "Confianza media",
                "kelly_pct": round(min(4.0, max(0.5, ev_pct * 0.25)), 2),
                "riesgos": "Lesiones de última hora" + ("" if cuota_dec else " · Sin cuota real publicada"),
                "justificacion": f"Marcador proyectado {marcador_texto}. {contexto}",
            }

    hora_txt = str(g.get("time", ""))[6:]
    search_txt = f"{liga} {a['name']} {h['name']} {quien}".lower()
    html_card = (
        f"<details data-l='{liga}' data-search='{e(search_txt)}' class='pa-card game-card'><summary>"
        f"<div class='pa-row-top'><span class='pa-badge'>{ICONOS[liga]} {liga} · {e(hora_txt)} MST</span>"
        f"<span class='{grade_cls}'>{conf}</span></div>"
        f"<div class='pa-match-grid'>"
        f"<div><div class='pa-team'>{e(a['name'])} <small>(Visita)</small></div><div class='pa-form'>{forma_badges(a)}</div></div>"
        f"<div class='pa-score-box'><div class='pa-score-num'>{y_int} - {x_int}</div><div class='pa-score-sub'>Total {x_int + y_int}</div></div>"
        f"<div style='text-align:right'><div class='pa-team'><small>(Local)</small> {e(h['name'])}</div><div class='pa-form' style='justify-content:flex-end'>{forma_badges(h)}</div></div>"
        f"</div>"
        f"<div class='pa-chips'><span class='pa-chip c'>Pick: {e(quien)} ({prob:.0%})</span>{badge_momio}</div>"
        f"</summary>"
        f"<div class='pa-detail'>"
        f"<p style='margin:6px 0'>{e(contexto)}</p>"
        f"<p style='margin:6px 0'><small><b>Bajas:</b> {bajas_html}</small></p>"
        f"{bloque_sim}"
        f"<div style='margin-top:8px'><small>{detalle_momio}</small></div>"
        f"</div></details>"
    )
    return prob, html_card, pick_equipo


# ==============================================================================
# HISTORIAL Y RENDIMIENTO AUTOMÁTICO (sitio/historial.json)
# ==============================================================================

def _cargar_historial():
    try:
        if os.path.exists(HISTORIAL_PATH):
            with open(HISTORIAL_PATH, encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict) and isinstance(data.get("picks"), list):
                    return data
    except Exception as ex:
        print("aviso cargar historial:", ex)
    return {"picks": [], "actualizado": ACTUALIZADO_TXT}


def _actualizar_historial(picks_hoy, eq_data, jug_data):
    hist = _cargar_historial()
    registros = hist.setdefault("picks", [])
    existentes = {r["id"]: r for r in registros if isinstance(r, dict) and "id" in r}

    resultados_eq = {}
    for lg, d in eq_data.items():
        teams_d = d.get("teams", {}) if isinstance(d, dict) else {}
        for ab, t in teams_d.items():
            if not isinstance(t, dict):
                continue
            for j in t.get("log", [])[:5]:
                if isinstance(j, dict) and j.get("home"):
                    opp_obj = teams_d.get(j.get("opp"))
                    opp_name = opp_obj.get("name", j.get("opp", "")) if isinstance(opp_obj, dict) else str(j.get("opp", ""))
                    clave_p = f"{str(t.get('name', '')).lower()}|{str(opp_name).lower()}|{j.get('d', '')}"
                    resultados_eq[clave_p] = (int(num(j.get("f"))), int(num(j.get("a"))), t.get("name", ""), opp_name)

    resultados_jug = {}
    for lg, plist in jug_data.items():
        if not isinstance(plist, list):
            continue
        for p in plist:
            if not isinstance(p, dict):
                continue
            pname = str(p.get("name", "")).lower()
            for j in p.get("log", [])[:3]:
                if isinstance(j, dict):
                    resultados_jug[(pname, j.get("d", ""))] = j

    for r in registros:
        if not isinstance(r, dict) or r.get("estado") != "PENDIENTE":
            continue
        fecha_r = r.get("fecha", "")
        if not fecha_r or fecha_r >= HOY_ISO:
            continue

        if r.get("tipo") == "Jugador" and r.get("jugador"):
            jlog = resultados_jug.get((str(r["jugador"]).lower(), fecha_r))
            m_key = str(r.get("mercado", "")).lower()
            if isinstance(jlog, dict) and m_key in jlog and jlog[m_key] is not None:
                val_real = num(jlog[m_key], 0.0)
                linea = num(r.get("linea"), 0.0)
                if val_real == linea:
                    r["estado"] = "ANULADO"
                elif (r.get("lado_ou") == "OVER" and val_real > linea) or (r.get("lado_ou") == "UNDER" and val_real < linea):
                    r["estado"] = "ACERTADO"
                else:
                    r["estado"] = "FALLADO"
                r["resultado_real"] = f"{val_real} {r.get('mercado')}"
        else:
            p_lower = str(r.get("partido", "")).lower()
            for (h_low, a_low, d_str), (fh, fa, h_nom, a_nom) in resultados_eq.items():
                if d_str == fecha_r and (h_low[:6] in p_lower and a_low[:6] in p_lower):
                    sel = str(r.get("seleccion", "")).lower()
                    if h_low[:6] in sel:
                        r["estado"] = "ACERTADO" if fh > fa else "FALLADO"
                    elif a_low[:6] in sel:
                        r["estado"] = "ACERTADO" if fa > fh else "FALLADO"
                    if r["estado"] != "PENDIENTE":
                        r["resultado_real"] = f"{a_nom} {fa} - {fh} {h_nom}"
                    break

    for pk in picks_hoy:
        if not isinstance(pk, dict) or pk.get("confianza") not in ("Alta confianza", "Confianza media"):
            continue
        pid = f"{HOY_ISO}|{pk.get('deporte', '')}|{pk.get('partido', '')}|{pk.get('seleccion', '')}"
        if pid not in existentes:
            prob_val = num(pk.get("prob_pct"), 50.0)
            c_justa = num(pk.get("cuota_justa"), round(100.0 / max(5.0, prob_val), 2))
            c_dec = num(pk.get("cuota_dec"), 0.0)
            registros.append({
                "id": pid,
                "fecha": HOY_ISO,
                "deporte": pk.get("deporte", ""),
                "tipo": pk.get("tipo", "Equipo"),
                "lado_ou": pk.get("lado_ou", "SIDE"),
                "jugador": pk.get("jugador", ""),
                "partido": pk.get("partido", ""),
                "mercado": pk.get("mercado", ""),
                "seleccion": pk.get("seleccion", ""),
                "linea": pk.get("linea", ""),
                "cuota": c_dec if c_dec > 1.0 else c_justa,
                "prob_est": prob_val,
                "ev": num(pk.get("edge_pct"), 0.0),
                "estado": "PENDIENTE",
                "resultado_real": "",
            })

    hist["picks"] = registros[-400:]
    hist["actualizado"] = ACTUALIZADO_TXT
    try:
        os.makedirs(os.path.dirname(HISTORIAL_PATH), exist_ok=True)
        with open(HISTORIAL_PATH, "w", encoding="utf-8") as f:
            json.dump(hist, f, ensure_ascii=False, indent=2)
    except Exception as ex:
        print("aviso guardar historial:", ex)

    evaluados = [r for r in registros if isinstance(r, dict) and r.get("estado") in ("ACERTADO", "FALLADO")]
    acertados = [r for r in evaluados if r.get("estado") == "ACERTADO"]
    pendientes = [r for r in registros if isinstance(r, dict) and r.get("estado") == "PENDIENTE"]

    n_eval = len(evaluados)
    win_rate = round((len(acertados) / n_eval) * 100.0, 1) if n_eval else None
    unidades = sum((num(r.get("cuota"), 1.91) - 1.0) if r["estado"] == "ACERTADO" else -1.0 for r in evaluados)
    roi = round((unidades / n_eval) * 100.0, 1) if n_eval else None

    por_deporte = {}
    for r in evaluados:
        dp = r.get("deporte", "Otro")
        st = por_deporte.setdefault(dp, {"ok": 0, "tot": 0, "u": 0.0})
        st["tot"] += 1
        if r["estado"] == "ACERTADO":
            st["ok"] += 1
            st["u"] += num(r.get("cuota"), 1.91) - 1.0
        else:
            st["u"] -= 1.0

    return {
        "registros": list(reversed(registros[-60:])),
        "n_eval": n_eval,
        "n_pend": len(pendientes),
        "win_rate": win_rate,
        "roi": roi,
        "por_deporte": por_deporte,
    }


# ==============================================================================
# ESTILOS Y NAVEGACIÓN MINIMALISTA (DARK / LIGHT)
# ==============================================================================

PA_THEME_CSS = """
<style id="pa-style">
:root{
  --pa-bg:#080C15;--pa-card:#111827;--pa-card2:#192336;--pa-border:#25334D;
  --pa-text:#F8FAFC;--pa-muted:#94A3B8;--pa-green:#10B981;--pa-green-bg:#064E3B;
  --pa-red:#F43F5E;--pa-cyan:#38BDF8;--pa-amber:#F59E0B;--pa-amber-bg:#451A03;
}
body.pa-light{
  --pa-bg:#F4F6FA;--pa-card:#FFFFFF;--pa-card2:#EDF2F7;--pa-border:#D6E0EC;
  --pa-text:#0F172A;--pa-muted:#475569;--pa-green:#059669;--pa-green-bg:#D1FAE5;
  --pa-red:#E11D48;--pa-cyan:#0284C7;--pa-amber:#B45309;--pa-amber-bg:#FEF3C7;
}
*{box-sizing:border-box}
body{background:var(--pa-bg)!important;color:var(--pa-text)!important;font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif!important;padding-bottom:130px!important;line-height:1.45}
.card,details,.pa-card,.pa-box{background:var(--pa-card)!important;border:1px solid var(--pa-border)!important;color:var(--pa-text)!important;border-radius:14px!important;box-shadow:0 4px 14px rgba(0,0,0,.18)!important}
button,select,input{background:var(--pa-card2)!important;color:var(--pa-text)!important;border:1px solid var(--pa-border)!important;border-radius:10px!important;font:inherit}
button{cursor:pointer}
button.on{background:var(--pa-green)!important;color:#03140C!important;border-color:var(--pa-green)!important;font-weight:700!important}
small,.mu{color:var(--pa-muted)!important}
b{color:var(--pa-green)}
.r{color:var(--pa-red)!important}

#nav{position:fixed;left:0;right:0;bottom:0;z-index:30;display:flex;background:var(--pa-card);border-top:1px solid var(--pa-border);padding-bottom:env(safe-area-inset-bottom)}
#nav a{flex:1;text-align:center;padding:12px 4px;color:var(--pa-muted);text-decoration:none;font:600 13px system-ui;border-top:2px solid transparent}
#nav a.active{color:var(--pa-green);border-top-color:var(--pa-green);background:rgba(16,185,129,.06)}
#fab{bottom:70px!important;background:var(--pa-green)!important;color:#03140C!important;font-weight:700!important}
#slip{bottom:120px!important;background:var(--pa-card)!important;border:1px solid var(--pa-border)!important;color:var(--pa-text)!important}

.pa-topbar{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:4px 0 6px}
.pa-brand{display:flex;align-items:center;gap:8px;font-weight:800;font-size:18px;letter-spacing:-.3px}
.pa-dot{width:8px;height:8px;border-radius:50%;background:var(--pa-green);box-shadow:0 0 8px var(--pa-green)}
.pa-subbar{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:8px;font-size:12px;color:var(--pa-muted)}
.pa-kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:6px;margin:8px 0 10px}
.pa-kpi{background:var(--pa-card);border:1px solid var(--pa-border);border-radius:12px;padding:8px 6px;text-align:center}
.pa-kpi span{display:block;font-size:10px;color:var(--pa-muted);text-transform:uppercase;letter-spacing:.4px}
.pa-kpi strong{font-size:15px;color:var(--pa-text);display:block;margin-top:2px}

.pa-tabs{display:grid;grid-template-columns:repeat(3,1fr);gap:5px;background:var(--pa-card);border:1px solid var(--pa-border);padding:5px;border-radius:14px;margin:10px 0;position:sticky;top:6px;z-index:20}
.pa-tabs button{padding:9px 4px;font-size:12px;font-weight:600;border:none!important;background:transparent!important;border-radius:10px!important}
.pa-tabs button.on{background:var(--pa-green)!important;color:#03140C!important;font-weight:800!important}

.pa-panel{background:var(--pa-card);border:1px solid var(--pa-border);border-radius:14px;padding:11px;margin:10px 0}
.pa-search{width:100%;padding:8px 11px;font-size:13px;margin-bottom:8px;background:var(--pa-bg)!important}
.pa-pills{display:flex;gap:6px;overflow-x:auto;padding:2px 0;scrollbar-width:none}
.pa-pills::-webkit-scrollbar{display:none}
.pa-pills button{white-space:nowrap;font-size:12px;padding:5px 10px;border-radius:999px!important}

.pa-sec-hdr{display:flex;align-items:center;justify-content:space-between;margin:14px 2px 6px}
.pa-sec-hdr h2{margin:0;font-size:16px;font-weight:800}
.pa-row-top{display:flex;justify-content:space-between;align-items:center;margin-bottom:5px;gap:6px}
.pa-badge{font-size:11px;color:var(--pa-cyan);font-weight:700}
.pa-grade{font-size:11px;padding:2px 8px;border-radius:999px;background:var(--pa-green-bg);color:var(--pa-green);font-weight:700;white-space:nowrap}
.pa-grade.med{background:var(--pa-amber-bg);color:var(--pa-amber)}
.pa-match{font-size:15px;font-weight:800;margin:2px 0}
.pa-chips{display:flex;flex-wrap:wrap;gap:5px;margin:7px 0 2px}
.pa-chip{font-size:11px;padding:3px 8px;border-radius:7px;background:var(--pa-card2);border:1px solid var(--pa-border);color:var(--pa-text)}
.pa-chip.g{background:var(--pa-green-bg);color:var(--pa-green);border-color:var(--pa-green);font-weight:700}
.pa-chip.c{color:var(--pa-cyan);border-color:#1E3A5F}
.pa-chip.a{background:var(--pa-amber-bg);color:var(--pa-amber);border-color:#78350F}
.pa-detail{margin-top:8px;padding-top:8px;border-top:1px dashed var(--pa-border);font-size:13px}
.pa-sim-box{background:var(--pa-card2);border-left:3px solid var(--pa-cyan);padding:8px 10px;border-radius:8px;margin-top:8px;font-size:13px}
.pa-warn{color:var(--pa-amber)}
.pa-list{margin:6px 0;padding-left:18px;font-size:13px}
.pa-splits{display:grid;grid-template-columns:repeat(5,1fr);gap:4px;margin:8px 0;background:var(--pa-card2);padding:6px;border-radius:10px;border:1px solid var(--pa-border)}
.pa-sp{text-align:center;font-size:11px}
.pa-sp span{display:block;color:var(--pa-muted);font-size:10px}
.pa-sp b{font-size:12px}

.pa-match-grid{display:grid;grid-template-columns:1fr auto 1fr;gap:8px;align-items:center;margin:6px 0}
.pa-team{font-size:14px;font-weight:700}
.pa-form{display:flex;gap:3px;margin-top:4px}
.f-b{font-size:10px;font-weight:700;padding:1px 5px;border-radius:4px;background:var(--pa-card2)}
.f-G{background:#16A34A;color:#fff}
.f-P{background:#DC2626;color:#fff}
.pa-score-box{text-align:center;background:var(--pa-card2);border:1px solid var(--pa-border);border-radius:10px;padding:5px 10px;min-width:74px}
.pa-score-num{font-size:16px;font-weight:800;color:var(--pa-cyan)}
.pa-score-sub{font-size:10px;color:var(--pa-muted)}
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
  const p=location.pathname.split('/').pop()||'picks.html';
  document.querySelectorAll('#nav a').forEach(a=>{
    if(a.getAttribute('href')===p)a.classList.add('active');
  });
})();
</script>
"""

NAV = (PA_THEME_CSS +
       '<nav id="nav"><a href="picks.html">📊 Dashboard</a><a href="index.html">🔥 Props Hoy</a><a href="equipos.html">🛡️ Equipos Hoy</a></nav>'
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
      <div class="pa-brand"><span class="pa-dot"></span>PropLab Props · Hoy ${HOYTX}</div>
      <button id="pa-theme-btn" onclick="togglePaTheme()" style="padding:5px 10px;font-size:12px">${localStorage.getItem('proplab_theme')==='light'?'🌙 Oscuro':'☀️ Claro'}</button>
    </div>
    <div class="pa-kpis">
      <div class="pa-kpi"><span>Jugadores Hoy</span><strong id="kpi-props">—</strong></div>
      <div class="pa-kpi"><span>+EV Plays</span><strong id="kpi-ev" style="color:var(--pa-green)">—</strong></div>
      <div class="pa-kpi"><span>Mejor Edge</span><strong id="kpi-best" style="color:var(--pa-cyan)">—</strong></div>
      <div class="pa-kpi"><span>Bankroll</span><strong>$${bk}</strong></div>
    </div>
    <div class="pa-pills" id="pa-slate"></div>`;
  top.parentNode.insertBefore(hud,top);
}
function paUpdateHud(list){
  paEnsureHeader();
  const games=new Set();
  let evCnt=0,bestEdge=0;
  const hoyList=list.filter(pl=>String(pl.time||'').slice(0,5)===HOYTX);
  for(const pl of hoyList){
    const match=pl.home?`${pl.opp} @ ${pl.team}`:`${pl.team} @ ${pl.opp}`;
    games.add(match+'|'+String(pl.time||'').slice(6));
    for(const pr of pl.props){
      const ed=pr.sim?pr.sim.edge:0;
      if(ed>0)evCnt++;
      if(ed>bestEdge)bestEdge=ed;
    }
  }
  const kp=document.getElementById('kpi-props');if(kp)kp.textContent=hoyList.length;
  const ke=document.getElementById('kpi-ev');if(ke)ke.textContent=evCnt;
  const kb=document.getElementById('kpi-best');if(kb)kb.textContent=bestEdge>0?'+'+bestEdge.toFixed(1)+'%':'—';
  const sl=document.getElementById('pa-slate');
  if(sl){
    const cur=state.paGame||'';
    let h=`<button class="${!cur?'on':''}" onclick="state.paGame='';render()">Todos los juegos (${games.size})</button>`;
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
   <span class="pa-chip g">Grado ${s.grado} · ${s.confianza||''}</span>
   <span class="pa-chip c">Sim 10k: ${s.proy} (${s.prob}%)</span>
   <span class="pa-chip">Justo: ${s.fair_odds>0?'+':''}${s.fair_odds}</span>
   <span class="pa-chip">P10–P90: ${s.p10} / ${s.p50} / ${s.p90}</span>
   ${s.racha>=2?`<span class="pa-chip g">🔥 Racha ${s.racha}</span>`:''}
   ${dvpRk?`<span class="pa-chip c">${dvpRk}</span>`:''}
   ${kMxn>0?`<span class="pa-chip g">Kelly $${kMxn} MXN</span>`:''}
 </div>`:'';
 const b=(p.sim&&p.sim.bajas_equipo&&p.sim.bajas_equipo.length)?`<div class="pa-sim-box" style="margin-top:6px"><span class="pa-warn">⚡ Ajuste bajas:</span> ${esc(p.sim.resumen_baja)}</div>`:'';
 return splits+chips+`${p.inj?'<b class="r">⚠ '+esc(p.inj)+'.</b> ':''}Proy. modelo <b>${f1(a.proj.value)}</b> ${NAMES[m]} (línea ${pr.line}). L5 prom: <b>${f1(u)}</b>. `+
 (d?`${p.opp} permite ${f1(d.allowed)} a ${p.pos} (prom. ${f1(d.avg)}). `:'')+
 (l.length?`${p.home?'Local':'Visita'}: ${f1(mean(l.map(g=>g[m])))}. `:'')+b}
"""


RELATO = r"""<section class="card"><b>Análisis PropLab + Simulación (10,000 escenarios)</b><p>${(()=>{
const u=mean(p.log.slice(0,5).map(g=>g[m])),h=hit(p.log.slice(0,10),m,c.line,c.side),t=season(p).filter(g=>g.home===p.home);
const prObj=(p.props||[]).find(x=>x.m===m&&x.line===c.line);
const s=prObj&&prObj.sim?prObj.sim:null;
const distTxt=s?`<br><b>Distribución Monte Carlo:</b> Piso (P10) <b>${s.p10}</b> · Mediana (P50) <b>${s.p50}</b> · Techo (P90) <b>${s.p90}</b> · Momio justo <b>${s.fair_odds>0?'+':''}${s.fair_odds}</b> (Grado <b>${s.grado}</b> · ${s.confianza||''}).`:'';
const simTxt=p.sim?`<br><b>Contexto y bajas:</b> ${esc(p.sim.resumen_baja)} (Pace: ${p.sim.pace} pos., Blowout: ${p.sim.blowout_pct||0}%). `+(p.sim.cambios_rumbo&&p.sim.cambios_rumbo.length?`<span class="pa-warn"><b>Cambio de rumbo:</b> ${esc(p.sim.cambios_rumbo.join(' '))}</span>`:''):'';
return `${p.inj?'<b class="r">Ojo: reporte médico: '+esc(p.inj)+'.</b> ':''}${esc(p.name)} promedia ${f1(u)} en sus últimos 5 y cumplió "${sideTx(c.side)} ${c.line}" en ${h.h} de ${h.n}. `+
(t.length?`${p.home?'En casa':'De visita'} promedia ${f1(mean(t.map(g=>g[m])))}. `:'')+
(d?`${p.opp} permite ${d.allowed>d.avg*1.05?'más':d.allowed<d.avg*.95?'menos':'casi lo mismo'} que el promedio a su posición. `:'')+
`Proyección base: ${f1(a.proj.value)}, probabilidad ${f1(a.prob*100)}%. `+
(a.prob>=.6?'Ventaja estadística sólida.':a.prob>=.5?'Ventaja moderada: gestionar stake con Kelly.':'Sin ventaja clara.')+distTxt+simTxt})()}</p></section>
 """


EQUIPOS = [
    ("['Liga MX','Premier','LaLiga']", "['NBA','NHL','NFL']"),
    ("function render(){", r"""const HOYTX=new Intl.DateTimeFormat('es-MX',{day:'2-digit',month:'2-digit',timeZone:'America/Hermosillo'}).format(new Date());
const cuadro=k=>k?`<div class="pa-sim-box" style="margin:8px 0"><b>Marcador proyectado: ${esc(k.marcador_texto||('Ganador: '+k.quien))} (${k.quien} ${k.prob}%)</b> · ${k.conf}${k.pace?' · Pace: '+k.pace+' pos.':''}<br>${esc(k.porque)}</div>`:'<div class="mu">Sin muestra suficiente para proyectar ganador.</div>';
function porque(t,p){const l=values(games(t.team,t.team===p.home?p.away:p.home),t.m),k=p.pick;
 let s=`Se cumplió en ${t.r.h} de ${t.r.n}; promedio ${f1(mean(l.map(x=>x.v)))} contra línea ${t.line}.`;
 if(k){const v=t.m==='total'?k.total:t.m==='team'?(t.team===p.home?k.x:k.y):null;
  if(v!==null)s+=` El modelo proyecta ${v}: ${(v>t.line)===(t.side==='over')?'✅ lo apoya':'⚠ lo contradice'}.`}
 return `<div class="mu">${s}</div>`}
function render(){"""),
    ("${tag(t.r)}</div>`", "${tag(t.r)}${porque(t,p)}</div>`"),
    ('(Sonora)</div>', '(Sonora)</div>${cuadro(p.pick)}'),
    ('${own?\'\':`<div class="card">Combinado', '${cuadro(p.pick)}\n ${own?\'\':`<div class="card">Combinado'),
    ('No hay partidos en los próximos días.', 'No hay partidos programados hoy en esta liga. La cartelera se actualiza diariamente.'),
    ("D=j;", "D=j;for(const l of Object.values(D.leagues)){l.next=(l.next||[]).filter(p=>String(p.time||'').slice(0,5)===HOYTX);}\n S.lg=Object.keys(D.leagues).find(k=>D.leagues[k].next.length)||Object.keys(D.leagues)[0]||S.lg;\n"),
    ('<div class="row" id="lg">', '<div class="pa-topbar"><div class="pa-brand"><span class="pa-dot"></span>PropLab Equipos · Hoy</div><button id="pa-theme-btn" onclick="togglePaTheme()" style="padding:5px 10px;font-size:12px">☀️ Claro</button></div><p class="mu">Tendencias y rachas de equipos · Solo partidos de hoy (NBA, NHL, NFL).</p><div class="row" id="lg">'),
]


# ==============================================================================
# RENDERIZADO DE LAS 3 SECCIONES DEL DASHBOARD (picks.html)
# ==============================================================================

def render_top_picks_html(picks_hoy):
    if not picks_hoy:
        return (
            "<div class='pa-box' style='padding:16px;margin:10px 0;text-align:center'>"
            "<b>Sin picks con ventaja (+EV) disponibles en este momento</b><br>"
            "<small>Vuelve a ejecutar cuando se publiquen las líneas principales de hoy.</small>"
            "</div>"
        )

    cards = ""
    for idx, pk in enumerate(picks_hoy, 1):
        conf = pk.get("confianza") or "Confianza media"
        grade_cls = "pa-grade" if conf == "Alta confianza" else "pa-grade med"
        prob_val = num(pk.get("prob_pct"), 50.0)
        cuota_justa = num(pk.get("cuota_justa"), round(100.0 / max(5.0, prob_val), 2))
        c_dec = num(pk.get("cuota_dec"), 0.0)
        cuota_real = c_dec if c_dec > 1.0 else None
        cuota_txt = f"Cuota {cuota_real:.2f}" if cuota_real else f"Justa {cuota_justa:.2f} (sin cuota)"
        tag_cuota_cls = "pa-chip g" if cuota_real else "pa-chip"
        justif = pk.get("justificacion") or pk.get("resumen_baja") or "Respaldo estadístico del modelo."
        rumbo = f"<div class='pa-warn' style='font-size:12px;margin-top:5px'>⚠ {e(' '.join(pk['cambios_rumbo']))}</div>" if pk.get("cambios_rumbo") else ""
        kelly_pct = num(pk.get("kelly_pct"), 0.0)
        edge_pct = num(pk.get("edge_pct"), 0.0)
        dep = pk.get("deporte", "")
        search_str = f"{dep} {pk.get('partido', '')} {pk.get('seleccion', '')}".lower()

        cards += (
            f"<details class='pa-box uni-pick' "
            f"data-dep='{e(dep)}' data-tipo='{e(pk.get('tipo', 'Equipo'))}' "
            f"data-rank='{idx}' data-search='{e(search_str)}' "
            f"style='border-left:4px solid var(--pa-green)!important;padding:12px;margin:9px 0'>"
            f"<summary>"
            f"<div class='pa-row-top'><span class='pa-badge'>#{idx} · {ICONOS.get(dep, '')} {e(dep)} · {e(pk.get('hora', 'HOY'))}</span>"
            f"<span class='{grade_cls}'>{e(conf)}</span></div>"
            f"<div class='pa-match'>{e(pk.get('seleccion', ''))}</div>"
            f"<small>{e(pk.get('partido', ''))} · {e(pk.get('mercado', ''))}</small>"
            f"<div class='pa-chips'>"
            f"<span class='{tag_cuota_cls}'>💵 {e(cuota_txt)}</span>"
            f"<span class='pa-chip c'>Prob {prob_val}%</span>"
            f"<span class='pa-chip g'>EV +{edge_pct}%</span>"
            f"<span class='pa-chip g'>Kelly {kelly_pct}% (<span class='kelly-mxn' data-pct='{kelly_pct}'>${int(round(kelly_pct * 10))} MXN</span>)</span>"
            f"</div>"
            f"</summary>"
            f"<div class='pa-detail'>"
            f"<small><b>Por qué entra:</b> {e(justif)}</small><br>"
            f"<small class='pa-warn'><b>Riesgos:</b> {e(pk.get('riesgos', 'Varianza estándar'))}</small>"
            f"{rumbo}</div></details>"
        )
    return cards


def render_historial_html(resumen_hist):
    n_eval = resumen_hist.get("n_eval", 0)
    win_txt = f"{resumen_hist['win_rate']}%" if resumen_hist.get("win_rate") is not None else "Pendiente"
    roi_txt = f"{resumen_hist['roi']:+.1f}%" if resumen_hist.get("roi") is not None else "Pendiente"

    dep_badges = ""
    for dp, st in resumen_hist.get("por_deporte", {}).items():
        wr = round((st["ok"] / st["tot"]) * 100, 1) if st["tot"] else 0
        dep_badges += f"<span class='pa-chip c'>{ICONOS.get(dp, '')} {e(dp)}: {st['ok']}/{st['tot']} ({wr}% · {st['u']:+.2f}u)</span>"

    filas = ""
    for r in resumen_hist.get("registros", [])[:40]:
        est = r.get("estado", "PENDIENTE")
        cls = "pa-chip g" if est == "ACERTADO" else ("pa-chip a" if est == "PENDIENTE" else "pa-chip")
        res_real = f" · Real: <b>{e(r['resultado_real'])}</b>" if r.get("resultado_real") else ""
        filas += (
            f"<div class='pa-box hist-item' data-est='{e(est)}' style='padding:11px;margin:8px 0'>"
            f"<div class='pa-row-top'><span class='pa-badge'>{e(r.get('fecha', ''))} · {ICONOS.get(r.get('deporte', ''), '')} {e(r.get('deporte', ''))}</span>"
            f"<span class='{cls}'>{e(est)}</span></div>"
            f"<div style='font-size:14px;font-weight:700'>{e(r.get('seleccion', ''))}</div>"
            f"<small>{e(r.get('partido', ''))} · Cuota {r.get('cuota', '')} · Prob {r.get('prob_est', '')}% · EV +{r.get('ev', 0)}%{res_real}</small>"
            f"</div>"
        )

    return (
        f"<div data-sec='hist' hidden>"
        f"<div class='pa-panel'>"
        f"<div class='pa-row-top'><b>📈 Auditoría Real (NBA · NHL · NFL)</b><small>Base: sitio/historial.json</small></div>"
        f"<div class='pa-kpis'>"
        f"<div class='pa-kpi'><span>Evaluados</span><strong>{n_eval}</strong></div>"
        f"<div class='pa-kpi'><span>Acierto</span><strong style='color:var(--pa-green)'>{win_txt}</strong></div>"
        f"<div class='pa-kpi'><span>ROI Real</span><strong style='color:var(--pa-cyan)'>{roi_txt}</strong></div>"
        f"<div class='pa-kpi'><span>Pendientes</span><strong>{resumen_hist.get('n_pend', 0)}</strong></div>"
        f"</div>"
        f"<div class='pa-pills' style='margin-top:6px'>"
        f"<button type='button' class='h-pill on' onclick=\"filtrarHist('ALL',this)\">Todos</button>"
        f"<button type='button' class='h-pill' onclick=\"filtrarHist('ACERTADO',this)\">✅ Acertados</button>"
        f"<button type='button' class='h-pill' onclick=\"filtrarHist('FALLADO',this)\">❌ Fallados</button>"
        f"<button type='button' class='h-pill' onclick=\"filtrarHist('PENDIENTE',this)\">⏳ Pendientes</button>"
        f"</div>"
        f"<div class='pa-chips' style='margin-top:6px'>{dep_badges or '<small>Los picks de hoy se calificarán automáticamente al finalizar los partidos.</small>'}</div>"
        f"</div>"
        f"{filas}"
        f"</div>"
    )


def main():
    with open("sitio/equipos.json", encoding="utf-8") as f:
        completo = json.load(f)

    eq_raw = completo.get("leagues", {}) if isinstance(completo, dict) else {}
    eq = {lg: eq_raw[lg] for lg in DEPORTES if isinstance(eq_raw.get(lg), dict)}

    with open("sitio/data.json", encoding="utf-8") as f:
        jug_raw = json.load(f)

    jug = {}
    for lg in DEPORTES:
        plist = jug_raw.get(lg) if isinstance(jug_raw, dict) else []
        jug[lg] = [p for p in plist if isinstance(p, dict) and es_hoy(p.get("time"))] if isinstance(plist, list) else []

    les_por_liga = {}
    for lg in DEPORTES:
        d = eq.get(lg)
        if not isinstance(d, dict):
            continue
        les = lesiones(USA[lg][0])
        les_por_liga[lg] = les
        if les:
            rep = {n: s for v in les.values() for n, s in v}
            for p in jug[lg]:
                if p.get("name") in rep:
                    p["inj"] = rep[p["name"]]
                for i in p.get("imp", []):
                    if isinstance(i, dict):
                        i["out"] = rep.get(i.get("name"), "").lower() in ("out", "injured reserve")
        d["next"] = [g for g in d.get("next", []) if isinstance(g, dict) and es_hoy(g.get("time"))]

    picks_jugadores = []
    if ejecutar_simulacion_proplab is not None:
        try:
            picks_jugadores = ejecutar_simulacion_proplab(eq, jug, les_por_liga) or []
        except Exception as ex:
            print("aviso motor_simulacion:", ex)
            traceback.print_exc()

    cuerpo_juegos, total_juegos, picks_equipos = "", 0, []
    conteo_por_liga = {}
    for lg in DEPORTES:
        d = eq.get(lg)
        if not isinstance(d, dict):
            conteo_por_liga[lg] = 0
            continue
        les = les_por_liga.get(lg, {})
        ev = momios(lg)
        cards = []
        for g in d.get("next", []):
            try:
                res_t = construir_tarjeta_partido(lg, g, d.get("teams", {}), les, ev)
            except Exception as ex:
                print("aviso tarjeta:", lg, ex)
                res_t = None
            if res_t:
                prob_g, html_g, pk_eq = res_t
                cards.append((prob_g, html_g))
                if pk_eq:
                    picks_equipos.append(pk_eq)

        conteo_por_liga[lg] = len(cards)
        total_juegos += len(cards)
        cards_ord = "".join(c for _, c in sorted(cards, key=lambda t: -t[0]))
        cuerpo_juegos += (
            f"<div class='us-group' data-liga='{lg}'>"
            f"<div class='pa-sec-hdr'><h2>{ICONOS[lg]} {lg} ({len(cards)} hoy)</h2><small>Fecha: {HOY}</small></div>"
            f"{cards_ord or '<div class=\"pa-box\" style=\"padding:12px;margin:6px 0\"><small>Sin partidos programados hoy en ' + lg + '.</small></div>'}"
            f"</div>"
        )

    completo["leagues"] = eq
    with open("sitio/equipos.json", "w", encoding="utf-8") as f:
        json.dump(completo, f, ensure_ascii=False)
    with open("sitio/data.json", "w", encoding="utf-8") as f:
        json.dump(jug, f, ensure_ascii=False)

    for pk in picks_jugadores:
        if isinstance(pk, dict):
            pk.setdefault("hora", "HOY")
            if not pk.get("justificacion"):
                pk["justificacion"] = pk.get("resumen_baja", "")
            if pk.get("cuota_justa") is None:
                pk["cuota_justa"] = round(100.0 / max(5.0, num(pk.get("prob_pct"), 50.0)), 2)

    todos_picks = [p for p in (picks_jugadores + picks_equipos) if isinstance(p, dict) and p.get("deporte") in DEPORTES]
    todos_picks.sort(
        key=lambda x: (
            1 if x.get("confianza") == "Alta confianza" else 0,
            1 if num(x.get("cuota_dec"), 0.0) > 1.0 else 0,
            num(x.get("edge_pct"), 0.0) + (num(x.get("prob_pct"), 50.0) - 50.0) * 0.5,
        ),
        reverse=True,
    )

    try:
        resumen_hist = _actualizar_historial(todos_picks, eq, jug)
    except Exception as ex:
        print("aviso historial:", ex)
        resumen_hist = {"registros": [], "n_eval": 0, "n_pend": 0, "win_rate": None, "roi": None, "por_deporte": {}}

    mejor_edge = max((num(x.get("edge_pct")) for x in todos_picks), default=0.0)
    roi_hdr = f"{resumen_hist['roi']:+.1f}%" if resumen_hist.get("roi") is not None else "0 eval."

    header_html = (
        "<div class='pa-topbar'>"
        f"<div class='pa-brand'><span class='pa-dot'></span>PropLab · Hoy {HOY}</div>"
        "<button id='pa-theme-btn' onclick='togglePaTheme()' style='padding:5px 10px;font-size:12px'>☀️ Claro</button>"
        "</div>"
        "<div class='pa-subbar'>"
        f"<span>NBA · NHL · NFL · Act. {ACTUALIZADO_TXT}</span>"
        "<div><label for='bk-mxn'>Bankroll $</label>"
        "<input id='bk-mxn' type='number' value='1000' min='50' step='50' oninput='actKelly()' style='width:76px;padding:3px 6px;font-weight:700'> MXN</div>"
        "</div>"
        "<div class='pa-kpis'>"
        f"<div class='pa-kpi'><span>Juegos Hoy</span><strong>{total_juegos}</strong></div>"
        f"<div class='pa-kpi'><span>Top Picks</span><strong style='color:var(--pa-green)'>{min(10, len(todos_picks))}</strong></div>"
        f"<div class='pa-kpi'><span>Mejor Edge</span><strong style='color:var(--pa-cyan)'>+{mejor_edge:.1f}%</strong></div>"
        f"<div class='pa-kpi'><span>ROI Hist.</span><strong>{roi_hdr}</strong></div>"
        "</div>"
    )

    tabs_bar = (
        "<div class='pa-tabs'>"
        f"<button id='tab-picks' class='on' onclick=\"verSec('picks')\">🏆 Top 10 Picks</button>"
        f"<button id='tab-games' onclick=\"verSec('games')\">🏟️ Juegos ({total_juegos})</button>"
        f"<button id='tab-hist' onclick=\"verSec('hist')\">📈 Historial ({resumen_hist.get('n_eval', 0)})</button>"
        "</div>"
    )

    sec_picks = (
        "<div data-sec='picks'>"
        "<div class='pa-panel'>"
        "<input id='pk-q' class='pa-search' type='search' placeholder='Buscar jugador o equipo...' oninput='filtrarPicks()'>"
        "<div class='pa-pills'>"
        "<button type='button' class='dep-pill on' onclick=\"setDep('ALL',this)\">Todos</button>"
        "<button type='button' class='dep-pill' onclick=\"setDep('NBA',this)\">🏀 NBA</button>"
        "<button type='button' class='dep-pill' onclick=\"setDep('NHL',this)\">🏒 NHL</button>"
        "<button type='button' class='dep-pill' onclick=\"setDep('NFL',this)\">🏈 NFL</button>"
        "<button type='button' id='btn-top10' class='on' onclick='toggleTop10()'>⭐ Solo Top 10</button>"
        "</div></div>"
        f"{render_top_picks_html(todos_picks[:25])}"
        "</div>"
    )

    sec_games = (
        "<div data-sec='games' hidden>"
        "<div class='pa-panel'>"
        "<input id='gm-q' class='pa-search' type='search' placeholder='Buscar partido de hoy...' oninput='filtrarJuegos()'>"
        "<div class='pa-pills'>"
        f"<button type='button' class='gm-pill on' onclick=\"setLigaGame('ALL',this)\">Todos ({total_juegos})</button>"
        f"<button type='button' class='gm-pill' onclick=\"setLigaGame('NBA',this)\">🏀 NBA ({conteo_por_liga.get('NBA', 0)})</button>"
        f"<button type='button' class='gm-pill' onclick=\"setLigaGame('NHL',this)\">🏒 NHL ({conteo_por_liga.get('NHL', 0)})</button>"
        f"<button type='button' class='gm-pill' onclick=\"setLigaGame('NFL',this)\">🏈 NFL ({conteo_por_liga.get('NFL', 0)})</button>"
        "</div></div>"
        f"{cuerpo_juegos}"
        "</div>"
    )

    bloque_historial = render_historial_html(resumen_hist)

    script_ui = (
        "<script>"
        "let depSel='ALL',soloTop10=true;"
        "function verSec(sec){"
        "['picks','games','hist'].forEach(k=>{const b=document.getElementById('tab-'+k);if(b)b.classList.toggle('on',k===sec)});"
        "document.querySelectorAll('[data-sec]').forEach(el=>{el.hidden=(el.dataset.sec!==sec)});"
        "window.scrollTo({top:0,behavior:'smooth'});}"
        "function setDep(dp,btn){depSel=dp;document.querySelectorAll('.dep-pill').forEach(b=>b.classList.remove('on'));if(btn)btn.classList.add('on');filtrarPicks();}"
        "function toggleTop10(){soloTop10=!soloTop10;const b=document.getElementById('btn-top10');if(b)b.classList.toggle('on',soloTop10);filtrarPicks();}"
        "function filtrarPicks(){"
        "const q=(document.getElementById('pk-q')?.value||'').trim().toLowerCase();"
        "let vis=0;"
        "document.querySelectorAll('.uni-pick').forEach(el=>{"
        "const match=(depSel==='ALL'||el.dataset.dep===depSel)&&(!q||(el.dataset.search||'').includes(q));"
        "if(!match){el.hidden=true;return;}"
        "vis++;el.hidden=(soloTop10&&vis>10);});}"
        "function setLigaGame(lg,btn){"
        "document.querySelectorAll('.gm-pill').forEach(b=>b.classList.remove('on'));if(btn)btn.classList.add('on');"
        "document.querySelectorAll('.us-group').forEach(g=>{g.hidden=(lg!=='ALL'&&g.dataset.liga!==lg)});}"
        "function filtrarJuegos(){"
        "const q=(document.getElementById('gm-q')?.value||'').trim().toLowerCase();"
        "document.querySelectorAll('.game-card').forEach(c=>{c.hidden=(q&&!(c.dataset.search||'').includes(q))});}"
        "function filtrarHist(est,btn){"
        "document.querySelectorAll('.h-pill').forEach(b=>b.classList.remove('on'));if(btn)btn.classList.add('on');"
        "document.querySelectorAll('.hist-item').forEach(el=>{el.hidden=(est!=='ALL'&&el.dataset.est!==est)});}"
        "function actKelly(){const inp=document.getElementById('bk-mxn');if(!inp)return;"
        "const bk=Math.max(0,parseFloat(inp.value)||0);localStorage.setItem('proplab_bk_mxn',bk);"
        "document.querySelectorAll('.kelly-mxn').forEach(el=>{const pct=parseFloat(el.dataset.pct)||0;"
        "el.textContent='$'+Math.round((pct/100)*bk)+' MXN'})}"
        "(function(){const inp=document.getElementById('bk-mxn'),sv=localStorage.getItem('proplab_bk_mxn');"
        "if(inp&&sv){inp.value=sv}actKelly();filtrarPicks();})();"
        "</script>"
    )

    pagina = ('<!DOCTYPE html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
              f'<title>PropLab · NBA, NHL & NFL ({HOY})</title>'
              '<style>body{max-width:740px;margin:auto;padding:12px}details{padding:12px;margin:10px 0}summary{cursor:pointer;list-style:none}</style>'
              f'{header_html}{tabs_bar}{sec_picks}{sec_games}{bloque_historial}'
              + script_ui + NAV)

    with open("sitio/picks.html", "w", encoding="utf-8") as f:
        f.write(pagina)

    with open("sitio/index.html", encoding="utf-8") as f:
        s = f.read()
    if 'id="pa-style"' not in s:
        marca = '<section class="card"><b>Defensa vs. posición</b>'
        s = s.replace(marca, RELATO + marca, 1)
        for antes, despues in (
                ('/* ========= INTERFAZ ========= */', CORTO + '/* ========= INTERFAZ ========= */'),
                ('<div class="acts"><button data-open', '<p style="margin:8px 0">${corto(p,pr,side,a)}</p><div class="acts"><button data-open'),
                ("sort:'edge',cur:null", "sort:'edge',paGame:'',cur:null"),
                ("for(const pr of p.props){if(",
                 "const mStr=p.home?`${p.opp} @ ${p.team}`:`${p.team} @ ${p.opp}`;\n  if(state.paGame&&mStr!==state.paGame)continue;\n  if(String(p.time||'').slice(0,5)!==HOYTX)continue;\n  for(const pr of p.props){if("),
                ("const list=D[state.lg]||[];", "const list=D[state.lg]||[];paUpdateHud(list);"),
                ("'No hay resultados.'", "'No hay props disponibles hoy en esta liga.'"),
                ('</body>', NAV + '</body>')):
            if antes not in s:
                print("AVISO index:", antes)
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
                    print("AVISO equipos:", antes)
                q = q.replace(antes, despues, 1)
            with open("sitio/equipos.html", "w", encoding="utf-8") as f:
                f.write(q + NAV)
    except OSError as ex:
        print("aviso equipos", ex)


if __name__ == "__main__":
    main()