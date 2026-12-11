import math
import random

# ==============================================================================
# MOTOR DE SIMULACIÓN MONTE CARLO, MÉTRICAS PROPANALYTIX Y KELLY MXN - PROPLAB
# 100% compatible con sitio/equipos.json y sitio/data.json (solo librería estándar)
# ==============================================================================

N_SIMULACIONES = 10000
LIGA_PACE_NBA = 99.5
PTS_POR_POS_LIGA = 1.148
BANKROLL_DEFAULT_MXN = 1000.0


def _media(vals, default=0.0):
    return sum(vals) / len(vals) if vals else default


def _extraer(reg, claves, default=0.0):
    for k in claves:
        if k in reg and reg[k] is not None:
            try:
                return float(reg[k])
            except (TypeError, ValueError):
                pass
    return default


def _americano_a_decimal(precio):
    try:
        p = float(precio)
    except (TypeError, ValueError):
        return 1.91
    if 1.01 <= p <= 25.0:
        return p
    if p >= 100:
        return 1.0 + (p / 100.0)
    if p <= -100:
        return 1.0 + (100.0 / abs(p))
    return 1.91


def _limpiar_momio_americano(precio):
    try:
        p = float(precio)
        if 1.01 <= p <= 25.0:
            return int(round((p - 1.0) * 100)) if p >= 2.0 else int(round(-100.0 / (p - 1.0)))
        return int(round(p))
    except (TypeError, ValueError):
        return -110


def _prob_a_momio_justo(prob):
    p = max(0.02, min(0.98, float(prob)))
    if p >= 0.5:
        return int(round(-100.0 * p / (1.0 - p)))
    return int(round(100.0 * (1.0 - p) / p))


def _prob_implicita(precio_lado, precio_opuesto=None):
    d1 = _americano_a_decimal(precio_lado)
    p1 = 1.0 / d1
    if precio_opuesto is not None:
        d2 = _americano_a_decimal(precio_opuesto)
        p2 = 1.0 / d2
        if (p1 + p2) > 0:
            return p1 / (p1 + p2)
    return p1


def _kelly_fraccionado(prob_est, precio, fraccion=0.25, tope_pct=5.0):
    """Devuelve porcentaje de bankroll sugerido (Kelly 0.25x, tope 5%) y monto en MXN."""
    dec = _americano_a_decimal(precio)
    b = dec - 1.0
    if b <= 0:
        return 0.0, 0
    f_full = ((b * prob_est) - (1.0 - prob_est)) / b
    f_frac = max(0.0, f_full * fraccion) * 100.0
    pct = round(min(tope_pct, f_frac), 2)
    mxn = int(round((pct / 100.0) * BANKROLL_DEFAULT_MXN))
    return pct, mxn


def _grado_prop(edge, prob_pct, cv):
    """Calificación estilo PropAnalytix (A+, A, B+, B, C)."""
    score = (edge * 1.4) + ((prob_pct - 50.0) * 0.9) - (max(0.0, cv - 0.30) * 18.0)
    if score >= 18.0 and prob_pct >= 58.0:
        return "A+"
    if score >= 12.0 and prob_pct >= 55.0:
        return "A"
    if score >= 7.0 and prob_pct >= 53.0:
        return "B+"
    if score >= 2.5:
        return "B"
    return "C"


def _estimar_pace_y_eficiencia(equipo_obj, es_local):
    log = equipo_obj.get("log", [])[:15]
    if not log:
        return LIGA_PACE_NBA, 114.5, 114.5

    paces, ortgs, drtgs = [], [], []
    for j in log:
        pf = float(j.get("f", 112.0))
        pa = float(j.get("a", 112.0))
        pos = max(88.0, min(112.0, (pf + pa) / (2.0 * PTS_POR_POS_LIGA)))
        paces.append(pos)
        ortgs.append((pf / pos) * 100.0)
        drtgs.append((pa / pos) * 100.0)

    pace_prom = _media(paces, LIGA_PACE_NBA)
    ortg_prom = _media(ortgs, 114.5)
    drtg_prom = _media(drtgs, 114.5)

    sede = [j for j in log if j.get("home") == es_local]
    if len(sede) >= 3:
        pf_sede = _media([float(j.get("f", 112.0)) for j in sede])
        ortg_prom = (ortg_prom * 0.65) + (((pf_sede / pace_prom) * 100.0) * 0.35)

    return pace_prom, ortg_prom, drtg_prom


def _perfil_base_jugador(p):
    log = p.get("log", [])[:15]
    if not log:
        return {"min": 24.0, "usg": 19.5, "fga": 10.0, "pot_ast": 4.5, "pts": 12.0, "reb": 4.5, "ast": 2.5}

    mins = [_extraer(g, ("min", "mp", "minutos"), 28.0) for g in log]
    pts = [_extraer(g, ("pts", "puntos"), 0.0) for g in log]
    reb = [_extraer(g, ("reb", "rebotes"), 0.0) for g in log]
    ast = [_extraer(g, ("ast", "asistencias"), 0.0) for g in log]
    fga = [_extraer(g, ("fga", "fg_a", "tiros"), -1.0) for g in log]
    tov = [_extraer(g, ("tov", "to", "perdidas"), 1.5) for g in log]
    pot_ast = [_extraer(g, ("pot_ast", "potential_assists"), -1.0) for g in log]
    usg = [_extraer(g, ("usg", "usg_pct"), -1.0) for g in log]

    min_m = max(8.0, _media(mins, 28.0))
    pts_m = _media(pts, 12.0)
    reb_m = _media(reb, 4.5)
    ast_m = _media(ast, 2.5)

    fga_validos = [v for v in fga if v >= 0]
    fga_m = _media(fga_validos) if fga_validos else max(3.5, pts_m * 0.76)

    pot_validos = [v for v in pot_ast if v >= 0]
    pot_ast_m = _media(pot_validos) if pot_validos else round(ast_m * 1.85, 1)

    usg_validos = [v for v in usg if v > 0]
    if usg_validos:
        usg_m = _media(usg_validos)
    else:
        posesiones_usadas = fga_m + (pts_m * 0.14) + _media(tov, 1.5)
        usg_m = max(11.0, min(37.0, (posesiones_usadas / min_m) * 48.0 * 0.92))

    return {
        "min": round(min_m, 1),
        "usg": round(usg_m, 1),
        "fga": round(fga_m, 1),
        "pot_ast": round(pot_ast_m, 1),
        "pts": round(pts_m, 2),
        "reb": round(reb_m, 2),
        "ast": round(ast_m, 2),
    }


def _pertenece_a_partido(p, h_abbr, a_abbr, h_name, a_name):
    opp = str(p.get("opp", "")).strip().lower()
    es_home = bool(p.get("home"))
    h_keys = {h_abbr.lower(), h_name.lower()}
    a_keys = {a_abbr.lower(), a_name.lower()}

    if es_home and (opp in a_keys or any(w in opp for w in a_name.lower().split() if len(w) > 3)):
        return "home", h_abbr
    if (not es_home) and (opp in h_keys or any(w in opp for w in h_name.lower().split() if len(w) > 3)):
        return "away", a_abbr
    return None, None


def _analizar_impacto_bajas_equipo(jugadores_eq, bajas_espn, pace_proy, margen_esperado):
    activos = []
    ausentes = []

    for p in jugadores_eq:
        estado_inj = str(p.get("inj", "")).lower()
        perfil = _perfil_base_jugador(p)
        if estado_inj in ("out", "injured reserve", "suspendido"):
            ausentes.append((p["name"], perfil, p.get("pos", "G")))
        else:
            activos.append((p, perfil))

    nombres_ya_detectados = {n.lower() for n, _, _ in ausentes}
    for nombre_les, status in bajas_espn:
        if status.lower() in ("out", "injured reserve") and nombre_les.lower() not in nombres_ya_detectados:
            ausentes.append((nombre_les, {"min": 26.0, "usg": 21.0, "fga": 11.5, "pot_ast": 5.0}, "F"))

    min_vacantes = sum(x[1]["min"] for x in ausentes)
    usg_vacante = sum(x[1]["usg"] * (x[1]["min"] / 48.0) for x in ausentes)
    fga_vacantes = sum(x[1]["fga"] for x in ausentes)
    pot_ast_vacantes = sum(x[1]["pot_ast"] for x in ausentes)
    pos_ausentes = {x[2] for x in ausentes}
    nombres_ausentes = [x[0] for x in ausentes]

    pesos = []
    for p, perf in activos:
        afinidad = 1.35 if p.get("pos", "G") in pos_ausentes else 0.85
        pesos.append(perf["min"] * afinidad)
    suma_pesos = sum(pesos) or 1.0

    es_blowout = abs(margen_esperado) >= 13.5
    pace_factor = pace_proy / LIGA_PACE_NBA

    resultados = []
    for idx, (p, perf) in enumerate(activos):
        extra_min = (min_vacantes * (pesos[idx] / suma_pesos)) * 0.80
        min_proy = min(40.5, perf["min"] + extra_min)

        cambios_rumbo = []
        es_titular = perf["min"] >= 27.0

        if es_blowout:
            if es_titular:
                min_proy = max(22.0, min_proy - 2.5)
                cambios_rumbo.append(
                    f"Riesgo alto de paliza ({margen_esperado:+.1f} pts): posible descanso en el 4.º cuarto (-2.5 min)."
                )
            else:
                min_proy = min(33.0, min_proy + 2.5)
                cambios_rumbo.append(
                    "Riesgo alto de paliza: mayor rotación esperada en cierre de partido (+2.5 min)."
                )

        if pace_proy >= 102.5:
            cambios_rumbo.append(f"Ritmo acelerado ({pace_proy} posesiones): más volumen de tiros y transiciones.")
        elif pace_proy <= 96.5:
            cambios_rumbo.append(f"Ritmo lento ({pace_proy} posesiones): juego estacionario con menos posesiones.")

        pos = str(p.get("pos", "G")).upper()
        es_generador = pos in ("PG", "SG", "G", "SF")
        peso_uso = 1.30 if es_generador else 0.85
        peso_ast = 1.45 if pos in ("PG", "G") else 0.75

        factor_min = min_proy / perf["min"] if perf["min"] > 0 else 1.0
        delta_usg = (usg_vacante * 0.52) * (peso_uso / max(1, len(activos))) * 4.0
        usg_proy = round(min(38.5, perf["usg"] + delta_usg), 1)
        factor_usg = usg_proy / perf["usg"] if perf["usg"] > 0 else 1.0

        fga_proy = round(
            (perf["fga"] * factor_min * (0.65 + 0.35 * factor_usg) + (fga_vacantes * 0.08 * peso_uso)) * pace_factor,
            1,
        )
        pot_ast_proy = round(
            (perf["pot_ast"] * factor_min + (pot_ast_vacantes * 0.14 * peso_ast)) * pace_factor,
            1,
        )

        imp_activos = [i for i in p.get("imp", []) if i.get("out")]
        notas_imp = []
        bonus_imp = 1.0
        for i in imp_activos:
            diff = float(i.get("diff", 0.0))
            if diff != 0:
                signo = "+" if diff > 0 else ""
                notas_imp.append(f"Sin {i['name']} rinde {signo}{diff:.1f} en su métrica principal")
                bonus_imp += max(-0.12, min(0.15, diff / max(10.0, perf["pts"])))
            else:
                notas_imp.append(f"Ausencia clave de {i['name']} absorbiendo su cuota ofensiva")

        mult_pts = factor_min * (0.55 + 0.45 * factor_usg) * pace_factor * bonus_imp
        mult_reb = factor_min * pace_factor * (1.06 if ("C" in pos_ausentes or "PF" in pos_ausentes) else 1.0)
        mult_ast = (pot_ast_proy / perf["pot_ast"]) if perf["pot_ast"] > 0 else factor_min

        if nombres_ausentes:
            resumen_baja = (
                f"Sin {', '.join(nombres_ausentes[:3])}: Min {perf['min']}→{min_proy:.1f}, "
                f"USG {perf['usg']}%→{usg_proy}%, FGA {perf['fga']}→{fga_proy}, "
                f"Pot. AST {perf['pot_ast']}→{pot_ast_proy}."
            )
            if notas_imp:
                resumen_baja += " " + "; ".join(notas_imp) + "."
        else:
            resumen_baja = (
                f"Plantilla completa: Min {min_proy:.1f}, USG {usg_proy}%, "
                f"FGA {fga_proy}, Pot. AST {pot_ast_proy}."
            )

        resultados.append({
            "player": p,
            "perfil_base": perf,
            "min_proy": round(min_proy, 1),
            "usg_proy": usg_proy,
            "fga_proy": fga_proy,
            "pot_ast_proy": pot_ast_proy,
            "mult_pts": mult_pts,
            "mult_reb": mult_reb,
            "mult_ast": mult_ast,
            "es_titular": es_titular,
            "resumen_baja": resumen_baja,
            "cambios_rumbo": cambios_rumbo,
            "bajas_equipo": nombres_ausentes,
        })

    return resultados


def _valor_metrica_base(p, perf, m):
    log = p.get("log", [])[:15]
    vals = [float(g[m]) for g in log if m in g and g[m] is not None]
    if vals:
        prom = _media(vals)
        sd = max(1.0, (sum((v - prom) ** 2 for v in vals) / len(vals)) ** 0.5)
        return prom, sd, vals
    mapa = {
        "pts": (perf["pts"], max(2.8, perf["pts"] * 0.28)),
        "reb": (perf["reb"], max(1.4, perf["reb"] * 0.32)),
        "ast": (perf["ast"], max(1.2, perf["ast"] * 0.34)),
        "pra": (perf["pts"] + perf["reb"] + perf["ast"], max(4.0, (perf["pts"] + perf["reb"] + perf["ast"]) * 0.24)),
    }
    mu, sd = mapa.get(m, (10.0, 3.0))
    return mu, sd, []


def _racha_y_consistencia(vals, linea, lado_en, prom, sd):
    cv = (sd / prom) if prom > 0 else 0.5
    consistencia = "Alta" if cv <= 0.26 else ("Media" if cv <= 0.42 else "Volátil")
    racha = 0
    for v in vals:
        cumple = (v > linea) if lado_en == "over" else (v < linea)
        if cumple:
            racha += 1
        else:
            break
    return racha, consistencia, round(cv, 2)


def simular_partido_nba(g, teams_dict, jugadores_nba, les_dict, seed=42):
    """
    Ejecuta 10,000 simulaciones por partido NBA y calcula métricas estilo PropAnalytix:
    - P10 (Piso), P50 (Mediana), P90 (Techo)
    - Fair Odds (Momio Justo), Edge, Grado (A+ a C), Racha, Consistencia y Kelly MXN
    """
    h_abbr, a_abbr = g["home"], g["away"]
    h_team = teams_dict.get(h_abbr)
    a_team = teams_dict.get(a_abbr)
    if not h_team or not a_team:
        return None, []

    h_name = h_team["name"]
    a_name = a_team["name"]

    pace_h, ortg_h, drtg_h = _estimar_pace_y_eficiencia(h_team, True)
    pace_a, ortg_a, drtg_a = _estimar_pace_y_eficiencia(a_team, False)

    bajas_h = les_dict.get(h_name, []) if les_dict else []
    bajas_a = les_dict.get(a_name, []) if les_dict else []
    num_out_h = sum(1 for _, s in bajas_h if s.lower() in ("out", "injured reserve"))
    num_out_a = sum(1 for _, s in bajas_a if s.lower() in ("out", "injured reserve"))

    pace_proy = round(max(91.0, min(109.0, ((pace_h * pace_a) / LIGA_PACE_NBA) - (num_out_h + num_out_a) * 0.25)), 1)

    eff_h = ((ortg_h + drtg_a) / 2.0) + 2.3 - (num_out_h * 1.15) + (num_out_a * 0.75)
    eff_a = ((ortg_a + drtg_h) / 2.0) - (num_out_a * 1.15) + (num_out_h * 0.75)

    pts_h_base = (pace_proy / 100.0) * eff_h
    pts_a_base = (pace_proy / 100.0) * eff_a
    margen_base = pts_h_base - pts_a_base

    jug_h, jug_a = [], []
    for p in jugadores_nba:
        lado, _ = _pertenece_a_partido(p, h_abbr, a_abbr, h_name, a_name)
        if lado == "home":
            jug_h.append(p)
        elif lado == "away":
            jug_a.append(p)

    adj_h = _analizar_impacto_bajas_equipo(jug_h, bajas_h, pace_proy, margen_base)
    adj_a = _analizar_impacto_bajas_equipo(jug_a, bajas_a, pace_proy, -margen_base)
    todos_adj = adj_h + adj_a

    rng = random.Random(seed)
    gauss = rng.gauss

    suma_h = 0.0
    suma_a = 0.0
    wins_h = 0
    blowouts = 0

    targets_props = []
    for item in todos_adj:
        p = item["player"]
        perf = item["perfil_base"]
        for pr in p.get("props", []):
            m = pr.get("m")
            linea = float(pr.get("line", 0))
            if not m or linea <= 0:
                continue
            base_mu, base_sd, vals_hist = _valor_metrica_base(p, perf, m)
            if m == "pts":
                mu_adj = base_mu * item["mult_pts"]
            elif m == "reb":
                mu_adj = base_mu * item["mult_reb"]
            elif m == "ast":
                mu_adj = base_mu * item["mult_ast"]
            elif m == "pra":
                mu_adj = base_mu * ((item["mult_pts"] + item["mult_reb"] + item["mult_ast"]) / 3.0)
            else:
                mu_adj = base_mu * ((item["mult_pts"] + item["mult_reb"]) / 2.0)

            targets_props.append({
                "item": item,
                "pr": pr,
                "m": m,
                "linea": linea,
                "mu": mu_adj,
                "sd": base_sd,
                "vals_hist": vals_hist,
                "hits_over": 0,
                "hits_under": 0,
                "sim_vals": [],
            })

    for _ in range(N_SIMULACIONES):
        pace_i = max(88.0, min(114.0, gauss(pace_proy, 3.4)))
        factor_pace = pace_i / pace_proy

        sh = max(80.0, gauss(pts_h_base * factor_pace, 10.2))
        sa = max(80.0, gauss(pts_a_base * factor_pace, 10.2))
        suma_h += sh
        suma_a += sa
        if sh > sa:
            wins_h += 1

        hay_garbage_time = abs(sh - sa) >= 17.5
        if hay_garbage_time:
            blowouts += 1

        for tp in targets_props:
            factor_gt = 0.86 if (hay_garbage_time and tp["item"]["es_titular"]) else 1.0
            val_i = max(0.0, gauss(tp["mu"] * factor_pace * factor_gt, tp["sd"]))
            tp["sim_vals"].append(val_i)
            if val_i > tp["linea"]:
                tp["hits_over"] += 1
            elif val_i < tp["linea"]:
                tp["hits_under"] += 1

    marcador_h = int(round(suma_h / N_SIMULACIONES))
    marcador_a = int(round(suma_a / N_SIMULACIONES))
    if marcador_h == marcador_a:
        marcador_h += 1

    marcador_texto = f"{h_name} {marcador_h} contra {a_name} {marcador_a}"
    prob_h = round((wins_h / N_SIMULACIONES) * 100.0, 1)
    prob_a = round(100.0 - prob_h, 1)
    blowout_pct = round((blowouts / N_SIMULACIONES) * 100.0, 1)
    riesgo_blowout = "ALTO" if abs(marcador_h - marcador_a) >= 14 else ("MEDIO" if abs(marcador_h - marcador_a) >= 9 else "BAJO")

    for item in todos_adj:
        p = item["player"]
        p["sim"] = {
            "partido": marcador_texto,
            "pace": pace_proy,
            "blowout_pct": blowout_pct,
            "min_proy": item["min_proy"],
            "usg_proy": item["usg_proy"],
            "fga_proy": item["fga_proy"],
            "pot_ast_proy": item["pot_ast_proy"],
            "resumen_baja": item["resumen_baja"],
            "cambios_rumbo": item["cambios_rumbo"],
            "bajas_equipo": item["bajas_equipo"],
        }

    picks_partido = []
    for tp in targets_props:
        pr = tp["pr"]
        p = tp["item"]["player"]
        sv = sorted(tp["sim_vals"])
        proy_sim = round(sum(sv) / N_SIMULACIONES, 1)
        p10 = round(sv[int(0.10 * N_SIMULACIONES)], 1)
        p50 = round(sv[int(0.50 * N_SIMULACIONES)], 1)
        p90 = round(sv[int(0.90 * N_SIMULACIONES)], 1)

        prob_over = tp["hits_over"] / N_SIMULACIONES
        prob_under = tp["hits_under"] / N_SIMULACIONES

        odds_over = pr.get("over", pr.get("odds", -110))
        odds_under = pr.get("under", -110)
        es_momio_real = not pr.get("ref") and not pr.get("supuesto") and ("over" in pr or "under" in pr)

        imp_o = _prob_implicita(odds_over, odds_under if "under" in pr else None)
        imp_u = _prob_implicita(odds_under, odds_over if "over" in pr else None)

        edge_o = (prob_over - imp_o) * 100.0
        edge_u = (prob_under - imp_u) * 100.0

        if edge_o >= edge_u:
            lado = "Más de"
            lado_en = "over"
            prob_est = prob_over
            edge = edge_o
            precio_raw = odds_over
        else:
            lado = "Menos de"
            lado_en = "under"
            prob_est = prob_under
            edge = edge_u
            precio_raw = odds_under

        precio = _limpiar_momio_americano(precio_raw)
        fair_odds = _prob_a_momio_justo(prob_est)
        kelly_pct, kelly_mxn = _kelly_fraccionado(prob_est, precio)
        racha, consistencia, cv = _racha_y_consistencia(tp["vals_hist"], tp["linea"], lado_en, tp["mu"], tp["sd"])
        grado = _grado_prop(edge, prob_est * 100.0, cv)

        pr["sim"] = {
            "proy": proy_sim,
            "p10": p10,
            "p50": p50,
            "p90": p90,
            "lado": lado_en,
            "prob": round(prob_est * 100.0, 1),
            "edge": round(edge, 2),
            "fair_odds": fair_odds,
            "grado": grado,
            "racha": racha,
            "consistencia": consistencia,
            "es_real": es_momio_real,
            "kelly_pct": kelly_pct,
        }

        score = round((edge * 0.65) + ((prob_est * 100.0 - 50.0) * 0.35), 2)
        picks_partido.append({
            "jugador": p["name"],
            "equipo": h_abbr if p.get("home") else a_abbr,
            "partido": marcador_texto,
            "mercado": tp["m"].upper(),
            "seleccion": f"{lado} {tp['linea']}",
            "linea": tp["linea"],
            "proy_sim": proy_sim,
            "p10": p10,
            "p50": p50,
            "p90": p90,
            "precio": precio,
            "fair_odds": fair_odds,
            "grado": grado,
            "racha": racha,
            "consistencia": consistencia,
            "es_real": es_momio_real,
            "prob_pct": round(prob_est * 100.0, 1),
            "edge_pct": round(edge, 2),
            "kelly_pct": kelly_pct,
            "kelly_mxn": kelly_mxn,
            "score": score,
            "resumen_baja": tp["item"]["resumen_baja"],
            "cambios_rumbo": tp["item"]["cambios_rumbo"],
        })

    sim_partido = {
        "marcador_h": marcador_h,
        "marcador_a": marcador_a,
        "marcador_texto": marcador_texto,
        "pace": pace_proy,
        "blowout_pct": blowout_pct,
        "total_proy": round(marcador_h + marcador_a, 1),
        "prob_h": prob_h,
        "prob_a": prob_a,
        "riesgo_blowout": riesgo_blowout,
        "jugadores_impacto": [
            {
                "nombre": x["player"]["name"],
                "resumen": x["resumen_baja"],
                "rumbo": x["cambios_rumbo"],
            }
            for x in todos_adj
            if x["bajas_equipo"] or x["cambios_rumbo"]
        ],
    }
    g["sim"] = sim_partido
    return sim_partido, picks_partido


def ejecutar_simulacion_proplab(eq, jug, les_por_liga):
    todos_picks = []
    for liga, d in eq.items():
        if liga != "NBA":
            continue
        les_dict = les_por_liga.get(liga)
        jugadores_nba = jug.get(liga, [])
        for idx, g in enumerate(d.get("next", [])):
            _, picks_g = simular_partido_nba(g, d.get("teams", {}), jugadores_nba, les_dict, seed=2026 + idx)
            todos_picks.extend(picks_g)

    validos = [x for x in todos_picks if x["edge_pct"] > 0 and x["prob_pct"] >= 53.0]
    # Prioriza momios reales de casa primero, luego mejor score (Edge + Probabilidad)
    validos.sort(key=lambda x: (1 if x["es_real"] else 0, x["score"], x["edge_pct"]), reverse=True)
    return validos[:10]
