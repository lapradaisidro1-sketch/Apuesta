"""PropLab Intelligence: Dashboard Unificado (Fútbol Top 10, NBA, NFL, NHL + Historial ROI)."""
import json, math, html, os, sys, traceback, unicodedata, urllib.request, datetime as dt

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    from motor_simulacion import ejecutar_simulacion_proplab
except Exception as ex:
    print("aviso import motor_simulacion:", ex)
    ejecutar_simulacion_proplab = None

try:
    from futbol_forebet import actualizar_y_analizar_top10_futbol, TOP_10_LIGAS
except Exception as ex:
    print("aviso import futbol_forebet:", ex)
    actualizar_y_analizar_top10_futbol = None
    TOP_10_LIGAS = []

TOP10_FUT_NOMBRES = {x[0] for x in TOP_10_LIGAS}
HISTORIAL_PATH = "sitio/historial.json"

API = "https://site.api.espn.com/apis/site/v2/sports/{}"
FUT = {"Liga MX": "soccer/mex.1", "Premier": "soccer/eng.1", "LaLiga": "soccer/esp.1"}
USA = {"NBA": ("basketball/nba", 2.5, 12), "NFL": ("football/nfl", 1.8, 13.5), "NHL": ("hockey/nhl", .2, 0)}
MST = dt.timezone(dt.timedelta(hours=-7))
AHORA_MST = dt.datetime.now(MST)
HOY = AHORA_MST.strftime("%d/%m")
HOY_ISO = AHORA_MST.strftime("%Y-%m-%d")
ACTUALIZADO_TXT = AHORA_MST.strftime("%d/%m %H:%M MST")

e = lambda x: html.escape(str(x if x is not None else ""))
media = lambda a: sum(a) / len(a) if a else 0


def num(val, default=0.0):
    try:
        return float(val) if val is not None else float(default)
    except (TypeError, ValueError):
        return float(default)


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
    ok = n = 0
    for abbr, t in equipos.items():
        for i, j in enumerate(t.get("log", [])[:12]):
            if not j.get("home") or j.get("opp") not in equipos:
                continue
            h = t["log"][i + 1:]
            a = [k for k in equipos[j["opp"]].get("log", []) if k["d"] < j["d"]]
            if len(h) < 5 or len(a) < 5:
                continue
            _, _, g, em, p = modelo(liga, h, a)
            pred = max((g, 1), (em, 0), (p, -1))[1]
            ok += pred == (j["f"] > j["a"]) - (j["f"] < j["a"])
            n += 1
    return f"Validación fuera de muestra ({n} partidos): {ok / n:.0%} acierto." if n else "Sin historial suficiente."


def lesiones(ruta):
    try:
        d = bajar(API.format(ruta) + "/injuries")
        return {t["displayName"]: [(i["athlete"]["displayName"], i.get("status", "")) for i in t["injuries"]]
                for t in d["injuries"]}
    except Exception as ex:
        print("aviso lesiones", ruta, ex)
        return None


def tarjetas(ruta):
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
    nota = ("diferencia muy grande, revisar alineaciones" if ev > .15
            else "hay valor (+EV)" if ev > 0 else "sin valor suficiente")
    return f"{precio:+.0f} ({dec:.2f}) · modelo {p:.0%} vs mercado {1 / dec:.0%} · {nota}"


def comparar(liga, g, h, a, x, y, pl, em, pv, eventos):
    dia = lambda ev: dt.datetime.fromisoformat(ev["commence_time"].replace("Z", "+00:00")).astimezone(MST).strftime("%d/%m")
    ev = next((v for v in eventos if dia(v) == str(g.get("time", ""))[:5] and palabras(v["home_team"]) & palabras(h["name"])
               and palabras(v["away_team"]) & palabras(a["name"])), None)
    if not ev:
        return None, None, "<br><small>Sin cuota real publicada aún.</small>"
    bks_list = ev.get("bookmakers", [])
    bks_map = {b["key"]: b for b in bks_list}
    casas_ord = [bks_map[k] for k in CASAS if k in bks_map] + [b for b in bks_list if b["key"] not in CASAS]
    res, resumen_corto = {}, []
    lado, p = max((("home", pl), ("draw", em), ("away", pv)), key=lambda t: t[1])
    ml_precio = None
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
                        res["h2h"] = f"Ganador ({e(c['title'])}): {valor(p, precio)}"
                        resumen_corto.append(f"ML {precio:+.0f} ({c['title']})")
                        ml_precio = precio
                if m["key"] == "totals" and o.get("name") == "Over" and punto and punto % 1 == .5:
                    if liga in USA and USA[liga][2]:
                        sd = 18 if liga == "NBA" else 13.5
                        po = .5 - .5 * math.erf((punto - x - y) / (sd * math.sqrt(2)))
                    else:
                        po = mas(x + y, punto)
                    if "tot" not in res:
                        res["tot"] = f"Más de {punto} ({e(c['title'])}): {valor(po, precio)}"
                        resumen_corto.append(f"O {punto} ({precio:+.0f})")
    chip = " · ".join(resumen_corto) if resumen_corto else None
    detalle = "<br>" + "<br>".join(res.values()) if res else "<br><small>Sin cuota real en casas configuradas.</small>"
    return chip, ml_precio, detalle


def forma(t):
    return "".join(
        f"<span class='f-b f-{'G' if j['f'] > j['a'] else 'P' if j['f'] < j['a'] else 'E'}'>"
        f"{'G' if j['f'] > j['a'] else 'P' if j['f'] < j['a'] else 'E'}</span>"
        for j in t.get("log", [])[:5]
    )


def razones(liga, h, a):
    out = []
    for t, local in ((h, True), (a, False)):
        r = t.get("log", [])[:10]
        sede = [j for j in t.get("log", []) if j.get("home") == local][:10]
        g = sum(j["f"] > j["a"] for j in sede)
        out.append(f"{t['name']}: {media([j['f'] for j in r]):.1f} a favor / {media([j['a'] for j in r]):.1f} en contra "
                   f"(L{len(r)}, {'local' if local else 'visita'} {g}-{len(sede)-g}).")
        try:
            dias = (AHORA_MST.date() - dt.date.fromisoformat(str(t["log"][0]["d"])[:10])).days
            if dias == 1:
                out.append(f"Back-to-back: {t['name']} jugó ayer.")
        except Exception:
            pass
    prev = [j for j in h.get("log", []) if j.get("opp") == a.get("ab")][:5]
    if prev:
        out.append(f"H2H: {h['name']} ganó {sum(j['f'] > j['a'] for j in prev)}/{len(prev)}.")
    return " ".join(out)


def tarjeta(liga, g, T, les, tar, eventos):
    h, a = T.get(g.get("home")), T.get(g.get("away"))
    if not isinstance(h, dict) or not isinstance(a, dict) or len(h.get("log", [])) < 4 or len(a.get("log", [])) < 4:
        return None
    x, y, pl, em, pv = modelo(liga, h["log"], a["log"])
    sim = g.get("sim")
    if isinstance(sim, dict):
        x_int = int(num(sim.get("marcador_h"), round(x)))
        y_int = int(num(sim.get("marcador_a"), round(y)))
        marcador_texto = sim.get("marcador_texto") or f"{h['name']} {x_int} - {a['name']} {y_int}"
        pl = num(sim.get("prob_h"), pl * 100) / 100.0
        pv = num(sim.get("prob_a"), pv * 100) / 100.0
    else:
        sim = None
        x_int, y_int = round(x), round(y)
        if x_int == y_int and liga in USA:
            x_int += 1
        marcador_texto = f"{h['name']} {x_int} - {a['name']} {y_int}"

    prob, quien = max((pl, h["name"]), (em, "Empate"), (pv, a["name"]))
    conf = "Alta confianza" if prob >= .66 else "Confianza media" if prob >= .56 else "Confianza baja"
    grade_cls = "pa-grade" if conf == "Alta confianza" else "pa-grade med"
    a["ab"] = g.get("away")
    porque = razones(liga, h, a)
    bajas_arr = []
    if les is not None:
        for t in (h, a):
            fuera = [n for n, s in les.get(t["name"], []) if s.lower() in ("out", "injured reserve")]
            if fuera:
                bajas_arr.append(f"<b>{e(t['name'])}:</b> {e(', '.join(fuera[:5]))}")
            if len(fuera) >= 3 and conf == "Alta confianza":
                conf = "Confianza media"
    bajas_html = " · ".join(bajas_arr) if bajas_arr else "Sin bajas mayores reportadas"

    bloque_sim = ""
    if sim:
        extras_sim = []
        if sim.get("cuartos"):
            extras_sim.append(" · ".join(str(q) for q in sim["cuartos"]))
        elif sim.get("periodos"):
            extras_sim.append(" · ".join(str(p) for p in sim["periodos"]))
        tot_p = num(sim.get("total_proy"), x_int + y_int)
        spr_p = num(sim.get("spread_proy"), x_int - y_int)
        bloque_sim += (
            f"<div class='pa-sim-box'><b>Simulación 10k: {e(marcador_texto)}</b> · "
            f"Total: <b>{tot_p}</b> · Hándicap: <b>{spr_p:+.1f}</b>"
            + (f"<br><small>{e(' | '.join(extras_sim))}</small>" if extras_sim else "")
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
        "porque": f"Proyección: {marcador_texto} ({quien} {prob:.0%}). {porque}",
    }

    chip_momio, ml_precio, detalle_momio = comparar(liga, g, h, a, x, y, pl, em, pv, eventos)
    badge_momio = f"<span class='pa-chip g'>💵 {e(chip_momio)}</span>" if chip_momio else ""

    pick_equipo = None
    if prob >= 0.56:
        cuota_dec = round(1 + (ml_precio / 100 if ml_precio > 0 else 100 / -ml_precio), 2) if (ml_precio and ml_precio != 0) else None
        cuota_justa = round(1.0 / max(0.05, prob), 2)
        ev_pct = round(((prob * cuota_dec) - 1.0) * 100.0, 1) if cuota_dec else round((prob - 0.53) * 45.0, 1)
        if ev_pct > 1.0:
            pick_equipo = {
                "deporte": liga,
                "liga": liga,
                "tipo": "Equipo",
                "lado_ou": "SIDE",
                "partido": f"{a['name']} @ {h['name']}",
                "mercado": "Ganador / Moneyline",
                "seleccion": f"{quien} a ganar",
                "linea": "ML",
                "cuota_dec": cuota_dec,
                "cuota_justa": cuota_justa,
                "prob_pct": round(prob * 100, 1),
                "edge_pct": ev_pct,
                "confianza": conf if cuota_dec else "Confianza media",
                "kelly_pct": round(min(4.0, max(0.5, ev_pct * 0.25)), 2),
                "riesgos": "Factor cancha / lesiones de última hora" + ("" if cuota_dec else " · Sin cuota real publicada"),
                "justificacion": f"Marcador proyectado {marcador_texto}. {porque}",
            }

    hora_txt = str(g.get("time", ""))[6:]
    search_txt = f"{liga} {a['name']} {h['name']} {quien}".lower()
    html_card = (
        f"<details data-l='{liga}' data-search='{e(search_txt)}' class='pa-card us-card'><summary>"
        f"<div class='pa-row-top'><span class='pa-badge'>{liga} · {e(hora_txt)} MST</span>"
        f"<span class='{grade_cls}'>{conf}</span></div>"
        f"<div class='fb-match'>"
        f"<div><div class='fb-team'>{e(a['name'])} <span class='fb-rec'>(Visita)</span></div><div class='fb-form'>{forma(a)}</div></div>"
        f"<div class='fb-score-box'><div class='fb-exact'>{y_int} - {x_int}</div><div class='fb-xg'>Total {x_int + y_int}</div></div>"
        f"<div style='text-align:right'><div class='fb-team'><span class='fb-rec'>(Local)</span> {e(h['name'])}</div><div class='fb-form' style='justify-content:flex-end'>{forma(h)}</div></div>"
        f"</div>"
        f"<div class='pa-chips'><span class='pa-chip c'>Pick: {e(quien)} ({prob:.0%})</span>{badge_momio}</div>"
        f"</summary>"
        f"<div class='pa-detail-body'>"
        f"<p style='margin:6px 0'>{e(porque)}</p>"
        f"<p style='margin:6px 0'><small><b>Bajas:</b> {bajas_html}</small></p>"
        f"{bloque_sim}"
        f"<div class='pa-extra'>{detalle_momio}</div>"
        f"</div></details>"
    )
    return prob, html_card, pick_equipo


# ==============================================================================
# GESTIÓN REAL DE HISTORIAL Y RENDIMIENTO (ROI, YIELD, WIN RATE)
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


def _actualizar_y_guardar_historial(picks_hoy, eq_data, jug_data):
    hist = _cargar_historial()
    registros = hist.setdefault("picks", [])
    existentes = {r["id"]: r for r in registros if isinstance(r, dict) and "id" in r}

    resultados_eq = {}
    if isinstance(eq_data, dict):
        for lg, d in eq_data.items():
            if not isinstance(d, dict) or not isinstance(d.get("teams"), dict):
                continue
            teams_d = d["teams"]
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
    if isinstance(jug_data, dict):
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
                    if "over 2.5" in sel or "más de 2.5" in sel:
                        r["estado"] = "ACERTADO" if (fh + fa) >= 3 else "FALLADO"
                    elif "under 2.5" in sel or "menos de 2.5" in sel:
                        r["estado"] = "ACERTADO" if (fh + fa) <= 2 else "FALLADO"
                    elif "ambos anotan: sí" in sel:
                        r["estado"] = "ACERTADO" if (fh >= 1 and fa >= 1) else "FALLADO"
                    elif "ambos anotan: no" in sel:
                        r["estado"] = "ACERTADO" if (fh == 0 or fa == 0) else "FALLADO"
                    elif "1x2: 1" in sel or h_low[:6] in sel:
                        r["estado"] = "ACERTADO" if fh > fa else "FALLADO"
                    elif "1x2: 2" in sel or a_low[:6] in sel:
                        r["estado"] = "ACERTADO" if fa > fh else "FALLADO"
                    elif "1x2: x" in sel or "empate" in sel:
                        r["estado"] = "ACERTADO" if fh == fa else "FALLADO"
                    elif "1x2: 1x" in sel:
                        r["estado"] = "ACERTADO" if fh >= fa else "FALLADO"
                    elif "1x2: x2" in sel:
                        r["estado"] = "ACERTADO" if fa >= fh else "FALLADO"
                    if r["estado"] != "PENDIENTE":
                        r["resultado_real"] = f"{h_nom} {fh}-{fa} {a_nom}"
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
                "liga": pk.get("liga", ""),
                "tipo": pk.get("tipo", "Equipo"),
                "lado_ou": pk.get("lado_ou", "SIDE"),
                "jugador": pk.get("jugador", ""),
                "partido": pk.get("partido", ""),
                "mercado": pk.get("mercado", ""),
                "seleccion": pk.get("seleccion", ""),
                "linea": pk.get("linea", ""),
                "cuota": c_dec if c_dec > 1.0 else c_justa,
                "es_cuota_real": c_dec > 1.0,
                "prob_est": prob_val,
                "ev": num(pk.get("edge_pct"), 0.0),
                "confianza": pk.get("confianza", ""),
                "estado": "PENDIENTE",
                "resultado_real": "",
            })

    hist["picks"] = registros[-500:]
    hist["actualizado"] = ACTUALIZADO_TXT
    try:
        os.makedirs(os.path.dirname(HISTORIAL_PATH), exist_ok=True)
        with open(HISTORIAL_PATH, "w", encoding="utf-8") as f:
            json.dump(hist, f, ensure_ascii=False, indent=2)
    except Exception as ex:
        print("aviso guardar historial:", ex)

    evaluados = [r for r in registros if isinstance(r, dict) and r.get("estado") in ("ACERTADO", "FALLADO")]
    acertados = [r for r in evaluados if r.get("estado") == "ACERTADO"]
    anulados = [r for r in registros if isinstance(r, dict) and r.get("estado") == "ANULADO"]
    pendientes = [r for r in registros if isinstance(r, dict) and r.get("estado") == "PENDIENTE"]

    n_eval = len(evaluados)
    win_rate = round((len(acertados) / n_eval) * 100.0, 1) if n_eval else None
    ganancia_unidades = sum((num(r.get("cuota"), 1.91) - 1.0) if r["estado"] == "ACERTADO" else -1.0 for r in evaluados)
    roi = round((ganancia_unidades / n_eval) * 100.0, 1) if n_eval else None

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
        "registros": list(reversed(registros[-80:])),
        "n_eval": n_eval,
        "n_ok": len(acertados),
        "n_fail": n_eval - len(acertados),
        "n_void": len(anulados),
        "n_pend": len(pendientes),
        "win_rate": win_rate,
        "roi": roi,
        "por_deporte": por_deporte,
    }


# ==============================================================================
# SISTEMA DE DISEÑO UNIFICADO (CSS + JS + NAVEGACIÓN)
# ==============================================================================

PA_THEME_CSS = """
<style id="pa-style">
:root{
  --pa-bg:#070B14;--pa-card:#111827;--pa-card2:#182234;--pa-border:#24324B;
  --pa-text:#F8FAFC;--pa-muted:#94A3B8;--pa-green:#10B981;--pa-green-bg:#064E3B;
  --pa-red:#F43F5E;--pa-cyan:#38BDF8;--pa-amber:#F59E0B;--pa-amber-bg:#451A03;
}
body.pa-light{
  --pa-bg:#F3F6FB;--pa-card:#FFFFFF;--pa-card2:#EEF2F8;--pa-border:#D8E1EE;
  --pa-text:#0F172A;--pa-muted:#475569;--pa-green:#059669;--pa-green-bg:#D1FAE5;
  --pa-red:#E11D48;--pa-cyan:#0284C7;--pa-amber:#B45309;--pa-amber-bg:#FEF3C7;
}
*{box-sizing:border-box}
body{background:var(--pa-bg)!important;color:var(--pa-text)!important;font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif!important;padding-bottom:135px!important;line-height:1.45}
.card,details,.pa-card,.pa-box{background:var(--pa-card)!important;border:1px solid var(--pa-border)!important;color:var(--pa-text)!important;border-radius:14px!important;box-shadow:0 4px 14px rgba(0,0,0,.18)!important}
button,select,input{background:var(--pa-card2)!important;color:var(--pa-text)!important;border:1px solid var(--pa-border)!important;border-radius:10px!important;font:inherit}
button{cursor:pointer;transition:all .15s ease}
button.on{background:var(--pa-green)!important;color:#03140C!important;border-color:var(--pa-green)!important;font-weight:700!important}
small,.mu{color:var(--pa-muted)!important}
b{color:var(--pa-green)}
.r{color:var(--pa-red)!important}

/* Navegación inferior con indicador activo */
#nav{position:fixed;left:0;right:0;bottom:0;z-index:30;display:flex;background:var(--pa-card);border-top:1px solid var(--pa-border);padding-bottom:env(safe-area-inset-bottom)}
#nav a{flex:1;text-align:center;padding:12px 4px;color:var(--pa-muted);text-decoration:none;font:600 13px system-ui;border-top:2px solid transparent}
#nav a.active{color:var(--pa-green);border-top-color:var(--pa-green);background:rgba(16,185,129,.06)}
#fab{bottom:70px!important;background:var(--pa-green)!important;color:#03140C!important;font-weight:700!important}
#slip{bottom:120px!important;background:var(--pa-card)!important;border:1px solid var(--pa-border)!important;color:var(--pa-text)!important}

/* Cabecera y KPIs */
.pa-topbar{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:4px 0 8px}
.pa-brand{display:flex;align-items:center;gap:8px;font-weight:800;font-size:18px;letter-spacing:-.3px}
.pa-dot{width:8px;height:8px;border-radius:50%;background:var(--pa-green);box-shadow:0 0 8px var(--pa-green)}
.pa-subbar{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:10px;font-size:12px;color:var(--pa-muted)}
.pa-kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:6px;margin:8px 0 10px}
.pa-kpi{background:var(--pa-card);border:1px solid var(--pa-border);border-radius:12px;padding:8px 6px;text-align:center}
.pa-kpi span{display:block;font-size:10px;color:var(--pa-muted);text-transform:uppercase;letter-spacing:.4px}
.pa-kpi strong{font-size:15px;color:var(--pa-text);display:block;margin-top:2px}

/* Pestañas principales segmentadas */
.pa-tabs{display:grid;grid-template-columns:repeat(4,1fr);gap:5px;background:var(--pa-card);border:1px solid var(--pa-border);padding:5px;border-radius:14px;margin:10px 0;position:sticky;top:6px;z-index:20}
.pa-tabs button{padding:8px 4px;font-size:12px;font-weight:600;border:none!important;background:transparent!important;border-radius:10px!important;text-align:center}
.pa-tabs button.on{background:var(--pa-green)!important;color:#03140C!important;font-weight:800!important}

/* Paneles de filtro y buscador */
.pa-panel{background:var(--pa-card);border:1px solid var(--pa-border);border-radius:14px;padding:11px;margin:10px 0}
.pa-search{width:100%;padding:8px 11px;font-size:13px;margin-bottom:8px;background:var(--pa-bg)!important}
.flt-grid{display:grid;grid-template-columns:repeat(4,1fr);gap:6px}
.flt-grid select{padding:7px 6px;font-size:12px;width:100%}
.pa-pills{display:flex;gap:6px;overflow-x:auto;padding:2px 0 4px;scrollbar-width:none}
.pa-pills::-webkit-scrollbar{display:none}
.pa-pills button{white-space:nowrap;font-size:12px;padding:5px 10px;border-radius:999px!important}

/* Tarjetas y Badges */
.pa-sec-hdr{display:flex;align-items:center;justify-content:space-between;margin:12px 2px 6px}
.pa-sec-hdr h2{margin:0;font-size:16px;font-weight:800}
.pa-row-top{display:flex;justify-content:space-between;align-items:center;margin-bottom:5px;gap:6px}
.pa-badge{font-size:11px;color:var(--pa-cyan);font-weight:700;letter-spacing:.2px}
.pa-grade{font-size:11px;padding:2px 8px;border-radius:999px;background:var(--pa-green-bg);color:var(--pa-green);font-weight:700;white-space:nowrap}
.pa-grade.med{background:var(--pa-amber-bg);color:var(--pa-amber)}
.pa-match{font-size:15px;font-weight:800;margin:2px 0;color:var(--pa-text)}
.pa-chips{display:flex;flex-wrap:wrap;gap:5px;margin:7px 0 4px}
.pa-chip{font-size:11px;padding:3px 8px;border-radius:7px;background:var(--pa-card2);border:1px solid var(--pa-border);color:var(--pa-text)}
.pa-chip.g{background:var(--pa-green-bg);color:var(--pa-green);border-color:var(--pa-green);font-weight:700}
.pa-chip.c{color:var(--pa-cyan);border-color:#1E3A5F}
.pa-chip.a{background:var(--pa-amber-bg);color:var(--pa-amber);border-color:#78350F}
.pa-detail-body{margin-top:8px;padding-top:8px;border-top:1px dashed var(--pa-border);font-size:13px}
.pa-sim-box{background:var(--pa-card2);border-left:3px solid var(--pa-cyan);padding:8px 10px;border-radius:8px;margin-top:8px;font-size:13px}
.pa-warn{color:var(--pa-amber)}
.pa-list{margin:6px 0;padding-left:18px;font-size:13px}
.pa-splits{display:grid;grid-template-columns:repeat(5,1fr);gap:4px;margin:8px 0;background:var(--pa-card2);padding:6px;border-radius:10px;border:1px solid var(--pa-border)}
.pa-sp{text-align:center;font-size:11px}
.pa-sp span{display:block;color:var(--pa-muted);font-size:10px}
.pa-sp b{font-size:12px}

/* Marcadores y grids de partidos */
.fb-match{display:grid;grid-template-columns:1fr auto 1fr;gap:8px;align-items:center;margin:6px 0}
.fb-team{font-size:14px;font-weight:700}
.fb-rec{font-size:11px;font-weight:400;color:var(--pa-muted)}
.fb-form{display:flex;gap:3px;margin-top:4px}
.f-b{font-size:10px;font-weight:700;padding:1px 5px;border-radius:4px;background:var(--pa-card2);color:var(--pa-text)}
.f-G{background:#16A34A;color:#fff}
.f-E{background:#CA8A04;color:#fff}
.f-P{background:#DC2626;color:#fff}
.fb-score-box{text-align:center;background:var(--pa-card2);border:1px solid var(--pa-border);border-radius:10px;padding:5px 10px;min-width:74px}
.fb-exact{font-size:16px;font-weight:800;color:var(--pa-cyan)}
.fb-xg{font-size:10px;color:var(--pa-muted)}
.fb-probs{display:grid;grid-template-columns:repeat(4,1fr);gap:5px;margin-top:8px}
.pb-it{background:var(--pa-card2);border:1px solid var(--pa-border);border-radius:9px;padding:6px 4px;text-align:center;font-size:12px}
.pb-it span{display:block;font-size:10px;color:var(--pa-muted)}
.pb-win{border-color:var(--pa-cyan)!important}
.pb-pick{background:var(--pa-green-bg)!important;border-color:var(--pa-green)!important;color:var(--pa-green)!important}
.fb-mkts{display:flex;justify-content:space-between;flex-wrap:wrap;gap:6px;font-size:12px;margin-top:8px;padding-top:8px;border-top:1px dashed var(--pa-border)}
.fb-grid{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-top:8px;background:var(--pa-card2);padding:8px;border-radius:10px;font-size:12px}

@media(max-width:600px){
  .flt-grid{grid-template-columns:repeat(2,1fr)}
  .fb-probs{grid-template-columns:repeat(2,1fr)}
  .fb-grid{grid-template-columns:1fr}
}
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
       '<nav id="nav"><a href="picks.html">📊 Dashboard</a><a href="index.html">🔥 Props</a><a href="equipos.html">🛡️ Equipos</a></nav>'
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
      <div class="pa-brand"><span class="pa-dot"></span>PropLab Props <small style="font-size:11px;color:var(--pa-cyan)">10K SIM</small></div>
      <button id="pa-theme-btn" onclick="togglePaTheme()" style="padding:5px 10px;font-size:12px">${localStorage.getItem('proplab_theme')==='light'?'🌙 Oscuro':'☀️ Claro'}</button>
    </div>
    <div class="pa-kpis">
      <div class="pa-kpi"><span>Props</span><strong id="kpi-props">—</strong></div>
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
   <span class="pa-chip g">Grado ${s.grado} · ${s.confianza||''}</span>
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
    ("['Liga MX','Premier','LaLiga']", "['Liga MX','Premier','Premier League','LaLiga','Serie A','Bundesliga','Ligue 1','Champions League','Eredivisie','Primeira Liga','Brasileirão']"),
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
    ('No hay partidos en los próximos días.', 'No quedan partidos programados en esta vista. Cambia de liga o revisa el Dashboard.'),
    ("D=j;", "D=j;for(const l of Object.values(D.leagues)){const hoyL=l.next.filter(p=>p.time.slice(0,5)===HOYTX);if(hoyL.length)l.next=hoyL;}\n S.lg=Object.keys(D.leagues).find(k=>D.leagues[k].next.length)||S.lg;\n"),
    ('<div class="row" id="lg">', '<div class="pa-topbar"><div class="pa-brand"><span class="pa-dot"></span>PropLab Equipos</div><button id="pa-theme-btn" onclick="togglePaTheme()" style="padding:5px 10px;font-size:12px">☀️ Claro</button></div><p class="mu">Tendencias y rachas por equipo (Fútbol Top 10 Ligas, NBA, NFL, NHL).</p><div class="row" id="lg">'),
]


# ==============================================================================
# RENDERIZADO DE LAS 4 SECCIONES DEL DASHBOARD (picks.html)
# ==============================================================================

def render_unified_picks_html(picks_unificados):
    if not picks_unificados:
        return (
            "<div class='pa-box' style='padding:16px;margin:10px 0;text-align:center'>"
            "<b>Sin picks de valor detectados en este momento</b><br>"
            "<small>Vuelve a ejecutar cuando las casas publiquen las líneas principales del día.</small>"
            "</div>"
        )

    cards = ""
    for idx, pk in enumerate(picks_unificados, 1):
        conf = pk.get("confianza") or "Confianza media"
        grade_cls = "pa-grade" if conf == "Alta confianza" else "pa-grade med"
        prob_val = num(pk.get("prob_pct"), 50.0)
        cuota_justa = num(pk.get("cuota_justa"), round(100.0 / max(5.0, prob_val), 2))
        c_dec = num(pk.get("cuota_dec"), 0.0)
        cuota_real = c_dec if (pk.get("es_real", True) and c_dec > 1.0) else None
        cuota_txt = f"Cuota {cuota_real:.2f}" if cuota_real else f"Justa {cuota_justa:.2f} (sin cuota)"
        tag_cuota_cls = "pa-chip g" if cuota_real else "pa-chip"
        justif = pk.get("justificacion") or pk.get("resumen_baja") or "Respaldo estadístico del modelo."
        rumbo = f"<div class='pa-warn' style='font-size:12px;margin-top:5px'>⚠ {e(' '.join(pk['cambios_rumbo']))}</div>" if pk.get("cambios_rumbo") else ""
        kelly_pct = num(pk.get("kelly_pct"), 0.0)
        edge_pct = num(pk.get("edge_pct"), 0.0)
        search_str = f"{pk.get('deporte', '')} {pk.get('liga', '')} {pk.get('partido', '')} {pk.get('seleccion', '')}".lower()

        cards += (
            f"<details class='pa-box uni-pick' "
            f"data-dep='{e(pk.get('deporte', ''))}' data-tipo='{e(pk.get('tipo', 'Equipo'))}' "
            f"data-ou='{e(pk.get('lado_ou', 'SIDE'))}' data-conf='{e(conf)}' "
            f"data-hoy='{'1' if pk.get('es_hoy', True) else '0'}' data-search='{e(search_str)}' "
            f"style='border-left:4px solid var(--pa-green)!important;padding:12px;margin:9px 0'>"
            f"<summary>"
            f"<div class='pa-row-top'><span class='pa-badge'>#{idx} · {e(pk.get('deporte', ''))} · {e(pk.get('liga', ''))} · {e(pk.get('hora', 'HOY'))}</span>"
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
            f"<div class='pa-detail-body'>"
            f"<small><b>Por qué entra:</b> {e(justif)}</small><br>"
            f"<small class='pa-warn'><b>Riesgos:</b> {e(pk.get('riesgos', 'Varianza estándar'))}</small>"
            f"{rumbo}</div></details>"
        )
    return cards


def render_forebet_html(forebet_data):
    try:
        partidos = forebet_data.get("partidos", []) if isinstance(forebet_data, dict) else []
        ligas = forebet_data.get("ligas", []) if isinstance(forebet_data, dict) else []
        if not partidos and not ligas:
            return (
                "<div data-sec='fut' hidden>"
                "<div class='pa-box' style='padding:14px;margin:10px 0'><b>⚽ Fútbol Top 10 Ligas</b><br>"
                "<small>Sin partidos disponibles en este ciclo. Actualiza en unos minutos.</small></div></div>"
            )

        hoy_partidos = [p for p in partidos if p.get("es_hoy")]
        conteo_por_liga_hoy = {}
        for p in hoy_partidos:
            lg_n = p.get("liga", "")
            conteo_por_liga_hoy[lg_n] = conteo_por_liga_hoy.get(lg_n, 0) + 1

        opts = '<option value="ALL">Liga: Todas (Top 10)</option>' + "".join(
            f'<option value="{e(lg)}">{e(lg)} ({conteo_por_liga_hoy.get(lg, 0)} hoy)</option>' for lg in ligas
        )

        chips_ligas = (
            "<div class='pa-pills' style='margin-top:8px'>"
            "<button type='button' class='fb-pill on' data-lg='ALL' onclick=\"seleccionarLigaFut('ALL',this)\">Todas</button>"
            + "".join(
                f"<button type='button' class='fb-pill' data-lg='{e(lg)}' onclick=\"seleccionarLigaFut('{e(lg)}',this)\">{e(lg)} ({cnt})</button>"
                for lg, cnt in conteo_por_liga_hoy.items()
            )
            + "</div>"
        )

        rows_cards = ""
        for fp in partidos:
            pr = fp.get("pred", {})
            hm, aw = fp.get("home", {}), fp.get("away", {})
            bajas_d = fp.get("bajas", {})
            mom_d = fp.get("momios", {})

            forma_h = "".join(f"<span class='f-b f-{r}'>{r}</span>" for r in hm.get("forma", [])) or "<span class='f-b'>-</span>"
            forma_a = "".join(f"<span class='f-b f-{r}'>{r}</span>" for r in aw.get("forma", [])) or "<span class='f-b'>-</span>"
            bajas_h = ", ".join(bajas_d.get("home", [])[:3]) if bajas_d.get("home") else "Sin bajas"
            bajas_a = ", ".join(bajas_d.get("away", [])[:3]) if bajas_d.get("away") else "Sin bajas"
            top3_txt = " · ".join(f"{sc} ({pb}%)" for sc, pb in pr.get("top3_scores", []))

            st_badge = ""
            if fp.get("estado") == "in":
                st_badge = f"<span class='pa-chip a'>🔴 EN VIVO {e(fp.get('marcador_live', ''))}</span>"
            elif fp.get("estado") == "post":
                st_badge = f"<span class='pa-chip'>✅ FINAL {e(fp.get('marcador_live', ''))}</span>"

            m1, mx, m2 = mom_d.get("1"), mom_d.get("X"), mom_d.get("2")
            ov25_m = mom_d.get("ov25")
            casa_lbl = f" ({e(mom_d.get('casa'))})" if mom_d.get("casa") else ""
            odds_chip = ""
            if m1 or mx or m2 or ov25_m:
                odds_chip = (
                    f"<span class='pa-chip g'>💵{casa_lbl} 1: {m1 or '-'} · X: {mx or '-'} · 2: {m2 or '-'}"
                    + (f" · O2.5: {ov25_m}" if ov25_m else "")
                    + "</span>"
                )

            p1, px, p2 = num(pr.get("p1")), num(pr.get("px")), num(pr.get("p2"))
            corners_txt = " · ".join(f"{k}: {v}%" for k, v in pr.get("corners_ou", {}).items())
            cards_txt = " · ".join(f"{k}: {v}%" for k, v in pr.get("cards_ou", {}).items())
            search_str = f"{fp.get('liga', '')} {hm.get('name', '')} {aw.get('name', '')}".lower()

            rows_cards += (
                f"<details class='pa-box fb-item' data-liga='{e(fp.get('liga', ''))}' data-hoy='{'1' if fp.get('es_hoy') else '0'}' data-search='{e(search_str)}' style='padding:12px;margin:9px 0'>"
                f"<summary>"
                f"<div class='pa-row-top'><span class='pa-badge'>{e(fp.get('liga', ''))} · {e(fp.get('pais', ''))}</span><small>{e(fp.get('time', ''))} MST</small></div>"
                f"{st_badge}"
                f"<div class='fb-match'>"
                f"<div><div class='fb-team'>#{hm.get('pos', '-')} {e(hm.get('name', ''))}</div><div class='fb-form'>{forma_h}</div></div>"
                f"<div class='fb-score-box'><div class='fb-exact'>{e(pr.get('exact_score', '1-1'))}</div><div class='fb-xg'>xG {pr.get('xg_home', 0)} - {pr.get('xg_away', 0)}</div></div>"
                f"<div style='text-align:right'><div class='fb-team'>{e(aw.get('name', ''))} #{aw.get('pos', '-')}</div><div class='fb-form' style='justify-content:flex-end'>{forma_a}</div></div>"
                f"</div>"
                f"<div class='fb-probs'>"
                f"<div class='pb-it {'pb-win' if p1>=px and p1>=p2 else ''}'><span>1</span><b>{p1}%</b></div>"
                f"<div class='pb-it {'pb-win' if px>p1 and px>p2 else ''}'><span>X</span><b>{px}%</b></div>"
                f"<div class='pb-it {'pb-win' if p2>p1 and p2>=px else ''}'><span>2</span><b>{p2}%</b></div>"
                f"<div class='pb-it pb-pick'><span>Pick</span><b>{e(pr.get('pick_1x2', ''))} ({pr.get('prob_pick', 0)}%)</b></div>"
                f"</div>"
                f"<div class='pa-chips' style='margin-top:8px'>"
                f"<span class='pa-chip c'>{e(pr.get('pick_ou', ''))} ({pr.get('prob_ou', 0)}%)</span>"
                f"<span class='pa-chip'>BTTS {e(pr.get('pick_btts', ''))} ({pr.get('btts_yes', 0)}%)</span>"
                f"{odds_chip}"
                f"</div>"
                f"</summary>"
                f"<div class='pa-detail-body'>"
                f"<div class='fb-grid'>"
                f"<div><b>{e(hm.get('name', ''))} (Local)</b><br>{hm.get('record', '')} · {hm.get('ppg', 0)} PPG · Casa: {hm.get('home_gf', 0)} GF / {hm.get('home_ga', 0)} GC · CS {hm.get('cs_pct', 0)}%<br><span class='pa-warn'>Bajas: {e(bajas_h)}</span></div>"
                f"<div><b>{e(aw.get('name', ''))} (Visita)</b><br>{aw.get('record', '')} · {aw.get('ppg', 0)} PPG · Visita: {aw.get('away_gf', 0)} GF / {aw.get('away_ga', 0)} GC · CS {aw.get('cs_pct', 0)}%<br><span class='pa-warn'>Bajas: {e(bajas_a)}</span></div>"
                f"</div>"
                f"<div style='margin-top:6px;line-height:1.6'><small>"
                f"<b>Marcadores top:</b> {top3_txt} · <b>DNB:</b> 1 ({pr.get('dnb_1', 0)}%) / 2 ({pr.get('dnb_2', 0)}%)<br>"
                f"<b>Goles:</b> O0.5 {pr.get('ov05', 0)}% · O1.5 {pr.get('ov15', 0)}% · O2.5 {pr.get('ov25', 0)}% · O3.5 {pr.get('ov35', 0)}% · 1T O0.5 {pr.get('ht_ov05', 0)}%<br>"
                f"<b>Córners ({pr.get('corners_tot', 0)}):</b> {corners_txt}<br>"
                f"<b>Tarjetas ({pr.get('cards_tot', 0)}):</b> {cards_txt}"
                f"</small></div></div></details>"
            )

        return (
            f"<div data-sec='fut' hidden>"
            f"<div class='pa-panel'>"
            f"<div class='pa-row-top'><b>⚽ Centro Forebet · Top 10 Ligas</b><small><b>{len(hoy_partidos)} hoy</b> · {len(partidos)} total</small></div>"
            f"<input id='fb-q' class='pa-search' type='search' placeholder='Buscar equipo o liga (ej. Real Madrid, Arsenal, América)...' oninput='filtrarFutbol()'>"
            f"<div style='display:grid;grid-template-columns:1fr 1fr;gap:6px'>"
            f"<select id='fb-fecha' onchange='filtrarFutbol()' style='padding:7px;font-size:12px'>"
            f"<option value='ALL'>Fecha: Todos ({len(partidos)})</option>"
            f"<option value='HOY'>📅 Solo Hoy ({HOY} · {len(hoy_partidos)})</option></select>"
            f"<select id='fb-liga' onchange='filtrarFutbol()' style='padding:7px;font-size:12px'>{opts}</select>"
            f"</div>{chips_ligas}</div>"
            f"{rows_cards or '<p><small>No hay partidos programados.</small></p>'}"
            f"</div>"
        )
    except Exception as ex:
        print("aviso render_forebet_html:", ex)
        traceback.print_exc()
        return ""


def render_historial_html(resumen_hist):
    n_eval = resumen_hist.get("n_eval", 0)
    win_txt = f"{resumen_hist['win_rate']}%" if resumen_hist.get("win_rate") is not None else "Pendiente"
    roi_txt = f"{resumen_hist['roi']:+.1f}%" if resumen_hist.get("roi") is not None else "Pendiente"

    dep_badges = ""
    for dp, st in resumen_hist.get("por_deporte", {}).items():
        wr = round((st["ok"] / st["tot"]) * 100, 1) if st["tot"] else 0
        dep_badges += f"<span class='pa-chip c'>{e(dp)}: {st['ok']}/{st['tot']} ({wr}% · {st['u']:+.2f}u)</span>"

    filas = ""
    for r in resumen_hist.get("registros", [])[:40]:
        est = r.get("estado", "PENDIENTE")
        cls = "pa-chip g" if est == "ACERTADO" else ("pa-chip a" if est == "PENDIENTE" else "pa-chip")
        res_real = f" · Real: <b>{e(r['resultado_real'])}</b>" if r.get("resultado_real") else ""
        filas += (
            f"<div class='pa-box hist-item' data-est='{e(est)}' style='padding:11px;margin:8px 0'>"
            f"<div class='pa-row-top'><span class='pa-badge'>{e(r.get('fecha', ''))} · {e(r.get('deporte', ''))} · {e(r.get('liga', ''))}</span>"
            f"<span class='{cls}'>{e(est)}</span></div>"
            f"<div style='font-size:14px;font-weight:700'>{e(r.get('seleccion', ''))}</div>"
            f"<small>{e(r.get('partido', ''))} · Cuota {r.get('cuota', '')} · Prob {r.get('prob_est', '')}% · EV +{r.get('ev', 0)}%{res_real}</small>"
            f"</div>"
        )

    return (
        f"<div data-sec='hist' hidden>"
        f"<div class='pa-panel'>"
        f"<div class='pa-row-top'><b>📈 Auditoría Real (sitio/historial.json)</b><small>Calificación automática</small></div>"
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

    forebet_data = {"partidos": [], "top10": [], "ligas": []}
    if actualizar_y_analizar_top10_futbol is not None:
        try:
            forebet_data = actualizar_y_analizar_top10_futbol(completo) or forebet_data
        except Exception as ex:
            print("aviso futbol_forebet:", ex)
            traceback.print_exc()

    eq = completo.get("leagues", {})
    with open("sitio/data.json", encoding="utf-8") as f:
        jug = json.load(f)

    les_por_liga = {}
    for liga, d in eq.items():
        if not isinstance(d, dict):
            continue
        les = lesiones(USA[liga][0]) if liga in USA else None
        les_por_liga[liga] = les
        plist_liga = jug.get(liga) if isinstance(jug, dict) else None
        if les and isinstance(plist_liga, list):
            rep = {n: s for v in les.values() for n, s in v}
            for p in plist_liga:
                if not isinstance(p, dict):
                    continue
                if p.get("name") in rep:
                    p["inj"] = rep[p["name"]]
                for i in p.get("imp", []):
                    if isinstance(i, dict):
                        i["out"] = rep.get(i.get("name"), "").lower() in ("out", "injured reserve")
        if isinstance(d.get("next"), list):
            d["next"] = [g for g in d["next"] if isinstance(g, dict) and str(g.get("time", ""))[:5] == HOY]

    picks_jugadores_us = []
    if ejecutar_simulacion_proplab is not None:
        try:
            picks_jugadores_us = ejecutar_simulacion_proplab(eq, jug, les_por_liga) or []
        except Exception as ex:
            print("aviso motor_simulacion:", ex)
            traceback.print_exc()

    cuerpo_us, total_us_juegos, picks_equipos_us = "", 0, []
    ligas_us_activas = []
    for liga, d in eq.items():
        if not isinstance(d, dict) or liga in TOP10_FUT_NOMBRES:
            continue
        les = les_por_liga.get(liga)
        tar = tarjetas(FUT[liga]) if liga in FUT else {}
        ev = momios(liga)
        cards = []
        for g in d.get("next", []):
            try:
                res_t = tarjeta(liga, g, d["teams"], les, tar, ev)
            except Exception as ex:
                print("aviso tarjeta:", liga, ex)
                res_t = None
            if res_t:
                prob_g, html_g, pk_eq = res_t
                cards.append((prob_g, html_g))
                if pk_eq:
                    pk_eq["hora"] = str(g.get("time", ""))[6:] + " MST"
                    pk_eq["es_hoy"] = True
                    picks_equipos_us.append(pk_eq)
        if cards:
            ligas_us_activas.append((liga, len(cards)))
            total_us_juegos += len(cards)
            cards_ord = "".join(c for _, c in sorted(cards, key=lambda t: -t[0]))
            cuerpo_us += (
                f"<div class='us-group' data-liga='{liga}'>"
                f"<div class='pa-sec-hdr'><h2>{liga} ({len(cards)})</h2><small>{historial(liga, d['teams'])}</small></div>"
                f"{cards_ord}</div>"
            )

    completo["leagues"] = eq
    with open("sitio/equipos.json", "w", encoding="utf-8") as f:
        json.dump(completo, f, ensure_ascii=False)

    picks_futbol_uni = []
    try:
        for fp in forebet_data.get("partidos", []):
            if fp.get("estado") == "post" or fp.get("confianza") == "Sin valor suficiente":
                continue
            mejor_ap = fp.get("mejor_apuesta") or ""
            if not mejor_ap:
                continue
            pr_f = fp.get("pred", {})
            hm_f, aw_f = fp.get("home", {}), fp.get("away", {})
            bajas_f = fp.get("bajas", {})
            mom_f = fp.get("momios", {})
            picks_futbol_uni.append({
                "deporte": "Fútbol",
                "liga": fp.get("liga", ""),
                "tipo": "Equipo",
                "lado_ou": fp.get("lado_ou", "SIDE"),
                "partido": f"{hm_f.get('name', '')} vs {aw_f.get('name', '')}",
                "hora": str(fp.get("time", "")) + " MST",
                "es_hoy": bool(fp.get("es_hoy", True)),
                "mercado": "1X2 / Goles / BTTS",
                "seleccion": mejor_ap,
                "linea": "2.5" if "2.5" in mejor_ap else "Principal",
                "cuota_dec": fp.get("mejor_momio"),
                "es_real": bool(fp.get("es_momio_real")),
                "cuota_justa": num(fp.get("cuota_justa"), 1.90),
                "prob_pct": num(fp.get("mejor_prob"), 50.0),
                "edge_pct": num(fp.get("edge"), 0.0),
                "confianza": fp.get("confianza") or "Confianza media",
                "kelly_pct": num(fp.get("kelly_pct"), 0.0),
                "riesgos": ("Bajas reportadas · " if (bajas_f.get("home") or bajas_f.get("away")) else "") + ("Sin cuota real" if not fp.get("es_momio_real") else f"Casa: {mom_f.get('casa', 'Mercado')}"),
                "justificacion": f"Marcador exacto: {pr_f.get('exact_score', '')} ({pr_f.get('exact_prob', 0)}%) · xG {pr_f.get('xg_home', 0)}-{pr_f.get('xg_away', 0)} · 1X2: {pr_f.get('p1', 0)}%/{pr_f.get('px', 0)}%/{pr_f.get('p2', 0)}%.",
            })
    except Exception as ex:
        print("aviso picks_futbol_uni:", ex)
        traceback.print_exc()

    for pk in picks_jugadores_us:
        if isinstance(pk, dict):
            pk.setdefault("hora", "HOY")
            pk.setdefault("es_hoy", True)
            if not pk.get("justificacion"):
                pk["justificacion"] = pk.get("resumen_baja", "")
            if pk.get("cuota_justa") is None:
                pk["cuota_justa"] = round(100.0 / max(5.0, num(pk.get("prob_pct"), 50.0)), 2)

    todos_picks_unificados = [
        p for p in (picks_futbol_uni + picks_jugadores_us + picks_equipos_us) if isinstance(p, dict)
    ]
    todos_picks_unificados.sort(
        key=lambda x: (
            1 if x.get("confianza") == "Alta confianza" else 0,
            1 if (x.get("es_real", True) and num(x.get("cuota_dec"), 0.0) > 1.0) else 0,
            num(x.get("edge_pct"), 0.0) + (num(x.get("prob_pct"), 50.0) - 50.0) * 0.5,
        ),
        reverse=True,
    )

    try:
        resumen_hist = _actualizar_y_guardar_historial(todos_picks_unificados, eq, jug)
    except Exception as ex:
        print("aviso historial:", ex)
        traceback.print_exc()
        resumen_hist = {"registros": [], "n_eval": 0, "n_pend": 0, "win_rate": None, "roi": None, "por_deporte": {}}

    n_alta = sum(1 for x in todos_picks_unificados if x.get("confianza") == "Alta confianza")
    n_reales = sum(1 for x in todos_picks_unificados if (x.get("es_real", True) and num(x.get("cuota_dec"), 0.0) > 1.0))
    n_fut_total = len(forebet_data.get("partidos", [])) if isinstance(forebet_data, dict) else 0
    roi_hdr = f"{resumen_hist['roi']:+.1f}%" if resumen_hist.get("roi") is not None else "0 eval."

    header_html = (
        "<div class='pa-topbar'>"
        "<div class='pa-brand'><span class='pa-dot'></span>PropLab Intelligence</div>"
        "<button id='pa-theme-btn' onclick='togglePaTheme()' style='padding:5px 10px;font-size:12px'>☀️ Claro</button>"
        "</div>"
        "<div class='pa-subbar'>"
        f"<span>Actualizado: {ACTUALIZADO_TXT}</span>"
        "<div><label for='bk-mxn'>Bankroll $</label>"
        "<input id='bk-mxn' type='number' value='1000' min='50' step='50' oninput='actKelly()' style='width:78px;padding:3px 6px;font-weight:700'> MXN</div>"
        "</div>"
        "<div class='pa-kpis'>"
        f"<div class='pa-kpi'><span>Top Picks</span><strong style='color:var(--pa-green)'>{len(todos_picks_unificados)}</strong></div>"
        f"<div class='pa-kpi'><span>Alta Conf.</span><strong style='color:var(--pa-cyan)'>{n_alta}</strong></div>"
        f"<div class='pa-kpi'><span>Cuota Real</span><strong>{n_reales}</strong></div>"
        f"<div class='pa-kpi'><span>ROI Real</span><strong>{roi_hdr}</strong></div>"
        "</div>"
    )

    tabs_bar = (
        "<div class='pa-tabs'>"
        f"<button id='tab-picks' class='on' onclick=\"verSec('picks')\">⭐ Picks ({len(todos_picks_unificados)})</button>"
        f"<button id='tab-fut' onclick=\"verSec('fut')\">⚽ Fútbol ({n_fut_total})</button>"
        f"<button id='tab-us' onclick=\"verSec('us')\">🇺🇸 US ({total_us_juegos})</button>"
        f"<button id='tab-hist' onclick=\"verSec('hist')\">📈 Historial ({resumen_hist.get('n_eval', 0)})</button>"
        "</div>"
    )

    sec_picks = (
        "<div data-sec='picks'>"
        "<div class='pa-panel'>"
        "<input id='pk-q' class='pa-search' type='search' placeholder='Buscar pick, equipo o jugador...' oninput='filtrarDashboard()'>"
        "<div class='flt-grid'>"
        "<select id='f-dep' onchange='filtrarDashboard()'>"
        "<option value='ALL'>Deporte: Todos</option><option value='Fútbol'>⚽ Fútbol</option><option value='NBA'>🏀 NBA</option><option value='NFL'>🏈 NFL</option><option value='NHL'>🏒 NHL</option></select>"
        "<select id='f-tipo' onchange='filtrarDashboard()'>"
        "<option value='ALL'>Tipo: Todos</option><option value='Equipo'>🛡️ Equipos</option><option value='Jugador'>🏃 Jugadores</option></select>"
        "<select id='f-ou' onchange='filtrarDashboard()'>"
        "<option value='ALL'>Mercado: Todos</option><option value='OVER'>⬆️ Over</option><option value='UNDER'>⬇️ Under</option><option value='SIDE'>🎯 1X2 / ML</option></select>"
        "<select id='f-conf' onchange='filtrarDashboard()'>"
        "<option value='ALL'>Confianza: Todas</option><option value='Alta confianza'>⭐ Alta</option><option value='Confianza media'>✅ Media</option></select>"
        "</div>"
        "<div class='pa-pills' style='margin-top:8px'>"
        "<button type='button' id='btn-pk-hoy' class='on' onclick='togglePkHoy()'>📅 Solo Hoy (" + HOY + ")</button>"
        "<button type='button' onclick='resetFiltrosPicks()'>↺ Limpiar filtros</button>"
        "</div></div>"
        f"{render_unified_picks_html(todos_picks_unificados[:30])}"
        "</div>"
    )

    pills_us = (
        "<div class='pa-pills'>"
        "<button type='button' class='us-pill on' onclick=\"filtrarUs('ALL',this)\">Todas las ligas</button>"
        + "".join(
            f"<button type='button' class='us-pill' onclick=\"filtrarUs('{lg}',this)\">{lg} ({cnt})</button>"
            for lg, cnt in ligas_us_activas
        )
        + "</div>"
    )

    sec_us = (
        "<div data-sec='us' hidden>"
        "<div class='pa-panel'>"
        "<input id='us-q' class='pa-search' type='search' placeholder='Buscar equipo en NBA, NFL o NHL...' oninput='filtrarUsTexto()'>"
        f"{pills_us}"
        "</div>"
        f"{cuerpo_us or '<div class=\"pa-box\" style=\"padding:14px\"><small>No hay partidos programados hoy en ligas US.</small></div>'}"
        "</div>"
    )

    bloque_forebet = render_forebet_html(forebet_data)
    bloque_historial = render_historial_html(resumen_hist)

    script_ui = (
        "<script>"
        "let pkSoloHoy=true;"
        "function verSec(sec){"
        "['picks','fut','us','hist'].forEach(k=>{const b=document.getElementById('tab-'+k);if(b)b.classList.toggle('on',k===sec)});"
        "document.querySelectorAll('[data-sec]').forEach(el=>{el.hidden=(el.dataset.sec!==sec)});"
        "window.scrollTo({top:0,behavior:'smooth'});}"
        "function togglePkHoy(){pkSoloHoy=!pkSoloHoy;const b=document.getElementById('btn-pk-hoy');if(b)b.classList.toggle('on',pkSoloHoy);filtrarDashboard();}"
        "function resetFiltrosPicks(){['f-dep','f-tipo','f-ou','f-conf'].forEach(id=>{const el=document.getElementById(id);if(el)el.value='ALL'});"
        "const q=document.getElementById('pk-q');if(q)q.value='';pkSoloHoy=false;const b=document.getElementById('btn-pk-hoy');if(b)b.classList.remove('on');filtrarDashboard();}"
        "function filtrarDashboard(){"
        "const dp=document.getElementById('f-dep')?.value||'ALL';"
        "const tp=document.getElementById('f-tipo')?.value||'ALL';"
        "const ou=document.getElementById('f-ou')?.value||'ALL';"
        "const cf=document.getElementById('f-conf')?.value||'ALL';"
        "const q=(document.getElementById('pk-q')?.value||'').trim().toLowerCase();"
        "document.querySelectorAll('.uni-pick').forEach(el=>{"
        "const ok=(dp==='ALL'||el.dataset.dep===dp)&&(tp==='ALL'||el.dataset.tipo===tp)&&(ou==='ALL'||el.dataset.ou===ou)&&(cf==='ALL'||el.dataset.conf===cf)&&(!pkSoloHoy||el.dataset.hoy==='1')&&(!q||(el.dataset.search||'').includes(q));"
        "el.hidden=!ok;});}"
        "function seleccionarLigaFut(lg,btn){"
        "document.querySelectorAll('.fb-pill').forEach(b=>b.classList.remove('on'));if(btn)btn.classList.add('on');"
        "const s=document.getElementById('fb-liga');if(s)s.value=lg;filtrarFutbol();}"
        "function filtrarFutbol(){"
        "const lg=document.getElementById('fb-liga')?.value||'ALL';"
        "const fc=document.getElementById('fb-fecha')?.value||'ALL';"
        "const q=(document.getElementById('fb-q')?.value||'').trim().toLowerCase();"
        "document.querySelectorAll('.fb-item').forEach(el=>{"
        "el.hidden=!((lg==='ALL'||el.dataset.liga===lg)&&(fc==='ALL'||el.dataset.hoy==='1')&&(!q||(el.dataset.search||'').includes(q)));});}"
        "function filtrarUs(lg,btn){"
        "document.querySelectorAll('.us-pill').forEach(b=>b.classList.remove('on'));if(btn)btn.classList.add('on');"
        "document.querySelectorAll('.us-group').forEach(g=>{g.hidden=(lg!=='ALL'&&g.dataset.liga!==lg)});}"
        "function filtrarUsTexto(){"
        "const q=(document.getElementById('us-q')?.value||'').trim().toLowerCase();"
        "document.querySelectorAll('.us-card').forEach(c=>{c.hidden=(q&&!(c.dataset.search||'').includes(q))});}"
        "function filtrarHist(est,btn){"
        "document.querySelectorAll('.h-pill').forEach(b=>b.classList.remove('on'));if(btn)btn.classList.add('on');"
        "document.querySelectorAll('.hist-item').forEach(el=>{el.hidden=(est!=='ALL'&&el.dataset.est!==est)});}"
        "function actKelly(){const inp=document.getElementById('bk-mxn');if(!inp)return;"
        "const bk=Math.max(0,parseFloat(inp.value)||0);localStorage.setItem('proplab_bk_mxn',bk);"
        "document.querySelectorAll('.kelly-mxn').forEach(el=>{const pct=parseFloat(el.dataset.pct)||0;"
        "el.textContent='$'+Math.round((pct/100)*bk)+' MXN'})}"
        "(function(){const inp=document.getElementById('bk-mxn'),sv=localStorage.getItem('proplab_bk_mxn');"
        "if(inp&&sv){inp.value=sv}actKelly();filtrarDashboard();})();"
        "</script>"
    )

    pagina = ('<!DOCTYPE html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
              '<title>PropLab Intelligence · Fútbol, NBA, NFL, NHL</title>'
              '<style>body{max-width:760px;margin:auto;padding:12px}details{padding:12px;margin:10px 0}summary{cursor:pointer;list-style:none}</style>'
              f'{header_html}{tabs_bar}{sec_picks}{bloque_forebet}{sec_us}{bloque_historial}'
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