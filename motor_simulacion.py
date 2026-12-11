import math
import random

# ==============================================================================
# MOTOR UNIFICADO DE SIMULACIÓN MONTE CARLO (NBA, NFL, NHL) - PROPLAB
# Conserva 100% de compatibilidad con sitio/data.json, sitio/equipos.json e index.html
# ==============================================================================

N_SIMULACIONES = 10000
LIGA_PACE_NBA = 99.5
PTS_POR_POS_NBA = 1.148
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
    if 1.01 <= p <= 35.0:
        return round(p, 3)
    if p >= 100:
        return round(1.0 + (p / 100.0), 3)
    if p <= -100:
        return round(1.0 + (100.0 / abs(p)), 3)
    return 1.91


def _limpiar_momio_americano(precio):
    try:
        p = float(precio)
        if 1.01 <= p <= 35.0:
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


def clasificar_oportunidad(edge_pct, prob_pct, n_muestra, cv, es_real, inj_status=""):
    """
    Distingue nivel de confianza (solidez estadística + muestra + estabilidad)
    de la probabilidad de ganar. Nunca fuerza picks sin respaldo.
    """
    if edge_pct <= 0.5 or prob_pct < 52.0 or n_muestra < 4:
        return "Sin valor suficiente"
    penalizacion_inj = 1 if str(inj_status).lower() in ("questionable", "doubtful", "day-to-day") else 0
    if es_real and edge_pct >= 4.5 and prob_pct >= 57.0 and n_muestra >= 8 and cv <= 0.36 and not penalizacion_inj:
        return "Alta confianza"
    if edge_pct >= 2.0 and prob_pct >= 54.0 and n_muestra >= 5:
        return "Confianza media"
    return "Confianza baja"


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


def _valor_metrica_base(p, perf, m, liga="NBA"):
    log = p.get("log", [])[:15]
    # Soporte de mercados combinados en NBA si no vienen precalculados en log
    vals = []
    for g in log:
        if m in g and g[m] is not None:
            vals.append(float(g[m]))
        elif m == "pr" and "pts" in g and "reb" in g:
            vals.append(float(g["pts"]) + float(g["reb"]))
        elif m == "pa" and "pts" in g and "ast" in g:
            vals.append(float(g["pts"]) + float(g["ast"]))
        elif m == "ra" and "reb" in g and "ast" in g:
            vals.append(float(g["reb"]) + float(g["ast"]))
        elif m == "pra" and "pts" in g and "reb" in g and "ast" in g:
            vals.append(float(g["pts"]) + float(g["reb"]) + float(g["ast"]))

    if vals:
        # Ponderación reciente: 60% últimos 5-10 juegos + 40% muestra completa
        rec = vals[:5]
        prom = (0.55 * _media(rec) + 0.45 * _media(vals)) if len(vals) >= 5 else _media(vals)
        sd = max(0.65 if liga == "NHL" else 1.0, (sum((v - _media(vals)) ** 2 for v in vals) / len(vals)) ** 0.5)
        return prom, sd, vals

    mapa = {
        "pts": (perf.get("pts", 12.0), max(2.8, perf.get("pts", 12.0) * 0.28)),
        "reb": (perf.get("reb", 4.5), max(1.4, perf.get("reb", 4.5) * 0.32)),
        "ast": (perf.get("ast", 2.5), max(1.2, perf.get("ast", 2.5) * 0.34)),
        "pra": (perf.get("pts", 12.0) + perf.get("reb", 4.5) + perf.get("ast", 2.5), 4.5),
    }
    mu, sd = mapa.get(m, (8.0, 2.5))
    return mu, sd, []


# ==============================================================================
# 1. MÓDULO NBA: EQUIPO, CUARTOS, CON/SIN AUSENCIAS Y SIMULACIÓN 10K
# ==============================================================================

def _estimar_pace_y_eficiencia_nba(equipo_obj, es_local):
    log = equipo_obj.get("log", [])[:15]
    if not log:
        return LIGA_PACE_NBA, 114.5, 114.5, {"l5": "0-0", "l10": "0-0", "ppg": 114.0, "papg": 114.0}

    paces, ortgs, drtgs = [], [], []
    for j in log:
        pf = float(j.get("f", 112.0))
        pa = float(j.get("a", 112.0))
        pos = max(88.0, min(112.0, (pf + pa) / (2.0 * PTS_POR_POS_NBA)))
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

    w5 = sum(1 for j in log[:5] if j.get("f", 0) > j.get("a", 0))
    w10 = sum(1 for j in log[:10] if j.get("f", 0) > j.get("a", 0))
    stats_eq = {
        "l5": f"{w5}-{min(5, len(log[:5])) - w5}",
        "l10": f"{w10}-{min(10, len(log[:10])) - w10}",
        "ppg": round(_media([float(j.get("f", 0)) for j in log[:10]]), 1),
        "papg": round(_media([float(j.get("a", 0)) for j in log[:10]]), 1),
        "ortg": round(ortg_prom, 1),
        "drtg": round(drtg_prom, 1),
        "net_rtg": round(ortg_prom - drtg_prom, 1),
    }
    return pace_prom, ortg_prom, drtg_prom, stats_eq


def _perfil_base_nba(p):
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


def _analizar_impacto_bajas_nba(jugadores_eq, bajas_espn, pace_proy, margen_esperado):
    activos, ausentes = [], []
    for p in jugadores_eq:
        estado_inj = str(p.get("inj", "")).lower()
        perfil = _perfil_base_nba(p)
        if estado_inj in ("out", "injured reserve", "suspendido"):
            ausentes.append((p["name"], perfil, p.get("pos", "G")))
        else:
            activos.append((p, perfil))

    nombres_ya = {n.lower() for n, _, _ in ausentes}
    for nombre_les, status in bajas_espn:
        if status.lower() in ("out", "injured reserve") and nombre_les.lower() not in nombres_ya:
            ausentes.append((nombre_les, {"min": 26.0, "usg": 21.0, "fga": 11.5, "pot_ast": 5.0}, "F"))

    min_vacantes = sum(x[1]["min"] for x in ausentes)
    usg_vacante = sum(x[1]["usg"] * (x[1]["min"] / 48.0) for x in ausentes)
    fga_vacantes = sum(x[1]["fga"] for x in ausentes)
    pot_ast_vacantes = sum(x[1]["pot_ast"] for x in ausentes)
    pos_ausentes = {x[2] for x in ausentes}
    nombres_ausentes = [x[0] for x in ausentes]

    pesos = [perf["min"] * (1.35 if p.get("pos", "G") in pos_ausentes else 0.85) for p, perf in activos]
    suma_pesos = sum(pesos) or 1.0
    es_blowout = abs(margen_esperado) >= 13.5
    pace_factor = pace_proy / LIGA_PACE_NBA

    resultados = []
    for idx, (p, perf) in enumerate(activos):
        extra_min = (min_vacantes * (pesos[idx] / suma_pesos)) * 0.80
        min_proy = min(40.5, perf["min"] + extra_min)
        cambios_rumbo = []
        es_titular = perf["min"] >= 27.0

        inj_st = str(p.get("inj", ""))
        if inj_st.lower() in ("questionable", "doubtful", "day-to-day"):
            min_proy = max(18.0, min_proy - 3.0)
            cambios_rumbo.append(f"Estado médico {inj_st}: posible restricción de minutos (-3.0 min).")

        if es_blowout:
            if es_titular:
                min_proy = max(22.0, min_proy - 2.5)
                cambios_rumbo.append(f"Riesgo alto de paliza ({margen_esperado:+.1f} pts): posible descanso en 4.º cuarto (-2.5 min).")
            else:
                min_proy = min(33.0, min_proy + 2.5)
                cambios_rumbo.append("Riesgo alto de paliza: mayor rotación esperada en cierre (+2.5 min).")

        if pace_proy >= 102.5:
            cambios_rumbo.append(f"Ritmo acelerado ({pace_proy} pos.): mayor volumen ofensivo.")
        elif pace_proy <= 96.5:
            cambios_rumbo.append(f"Ritmo lento ({pace_proy} pos.): juego estacionario con menos posesiones.")

        pos = str(p.get("pos", "G")).upper()
        es_generador = pos in ("PG", "SG", "G", "SF")
        peso_uso = 1.30 if es_generador else 0.85
        peso_ast = 1.45 if pos in ("PG", "G") else 0.75

        factor_min = min_proy / perf["min"] if perf["min"] > 0 else 1.0
        delta_usg = (usg_vacante * 0.52) * (peso_uso / max(1, len(activos))) * 4.0
        usg_proy = round(min(38.5, perf["usg"] + delta_usg), 1)
        factor_usg = usg_proy / perf["usg"] if perf["usg"] > 0 else 1.0

        fga_proy = round((perf["fga"] * factor_min * (0.65 + 0.35 * factor_usg) + (fga_vacantes * 0.08 * peso_uso)) * pace_factor, 1)
        pot_ast_proy = round((perf["pot_ast"] * factor_min + (pot_ast_vacantes * 0.14 * peso_ast)) * pace_factor, 1)

        # Splits reales Con / Sin compañero desde el campo 'imp' de data.json
        imp_activos = [i for i in p.get("imp", []) if i.get("out")]
        notas_imp = []
        bonus_imp = 1.0
        rol_impacto = "Neutral"
        for i in imp_activos:
            diff = float(i.get("diff", 0.0))
            if diff != 0:
                signo = "+" if diff > 0 else ""
                notas_imp.append(f"Split histórico sin {i['name']}: {signo}{diff:.1f} en su métrica")
                bonus_imp += max(-0.12, min(0.15, diff / max(10.0, perf["pts"])))
                if diff >= 1.5:
                    rol_impacto = "Beneficiado"
                elif diff <= -1.5:
                    rol_impacto = "Perjudicado"
            else:
                notas_imp.append(f"Ausencia de {i['name']}: absorbe cuota ofensiva")
                if extra_min >= 2.0:
                    rol_impacto = "Beneficiado"

        if rol_impacto == "Neutral" and extra_min >= 2.5 and delta_usg >= 1.5:
            rol_impacto = "Beneficiado"

        mult_pts = factor_min * (0.55 + 0.45 * factor_usg) * pace_factor * bonus_imp
        mult_reb = factor_min * pace_factor * (1.06 if ("C" in pos_ausentes or "PF" in pos_ausentes) else 1.0)
        mult_ast = (pot_ast_proy / perf["pot_ast"]) if perf["pot_ast"] > 0 else factor_min

        if nombres_ausentes:
            resumen_baja = (
                f"[{rol_impacto}] Sin {', '.join(nombres_ausentes[:3])}: Min {perf['min']}→{min_proy:.1f}, "
                f"USG {perf['usg']}%→{usg_proy}%, FGA {perf['fga']}→{fga_proy}, Pot. AST {perf['pot_ast']}→{pot_ast_proy}."
            )
            if notas_imp:
                resumen_baja += " " + "; ".join(notas_imp) + "."
        else:
            resumen_baja = f"Plantilla completa: Min {min_proy:.1f}, USG {usg_proy}%, FGA {fga_proy}, Pot. AST {pot_ast_proy}."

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
            "rol_impacto": rol_impacto,
            "resumen_baja": resumen_baja,
            "cambios_rumbo": cambios_rumbo,
            "bajas_equipo": nombres_ausentes,
        })

    return resultados


def _proyectar_cuartos_nba(mh, ma):
    # Distribución empírica NBA por cuarto (Q1: 25.4%, Q2: 25.2%, Q3: 24.9%, Q4: 24.5%)
    pesos = (0.254, 0.252, 0.249, 0.245)
    qh = [int(round(mh * w)) for w in pesos]
    qa = [int(round(ma * w)) for w in pesos]
    qh[3] += mh - sum(qh)
    qa[3] += ma - sum(qa)
    return [f"Q{i+1}: {qh[i]}-{qa[i]}" for i in range(4)]


# ==============================================================================
# 2. MÓDULO NFL Y NHL: SIMULACIÓN MONTE CARLO Y PROPS INDIVIDUALES
# ==============================================================================

def _simular_partido_nfl(g, teams_dict, jugadores_nfl, les_dict, seed=100):
    h_abbr, a_abbr = g["home"], g["away"]
    h_team, a_team = teams_dict.get(h_abbr), teams_dict.get(a_abbr)
    if not h_team or not a_team:
        return None, []

    h_name, a_name = h_team["name"], a_team["name"]
    h_log, a_log = h_team.get("log", [])[:12], a_team.get("log", [])[:12]

    pf_h = _media([float(j.get("f", 22.0)) for j in h_log], 22.0)
    pa_h = _media([float(j.get("a", 22.0)) for j in h_log], 22.0)
    pf_a = _media([float(j.get("f", 21.0)) for j in a_log], 21.0)
    pa_a = _media([float(j.get("a", 21.0)) for j in a_log], 21.0)

    bajas_h = les_dict.get(h_name, []) if les_dict else []
    bajas_a = les_dict.get(a_name, []) if les_dict else []
    out_h = sum(1 for _, s in bajas_h if s.lower() in ("out", "injured reserve"))
    out_a = sum(1 for _, s in bajas_a if s.lower() in ("out", "injured reserve"))

    pts_h_base = max(10.0, ((pf_h + pa_a) / 2.0) + 1.8 - (out_h * 0.75))
    pts_a_base = max(10.0, ((pf_a + pa_h) / 2.0) - (out_a * 0.75))

    rng = random.Random(seed)
    gauss = rng.gauss
    suma_h = suma_a = 0.0
    wins_h = 0

    jug_partido = []
    for p in jugadores_nfl:
        lado, _ = _pertenece_a_partido(p, h_abbr, a_abbr, h_name, a_name)
        if lado:
            jug_partido.append(p)

    targets = []
    for p in jug_partido:
        for pr in p.get("props", []):
            m = pr.get("m")
            linea = float(pr.get("line", 0))
            if not m or linea <= 0:
                continue
            mu, sd, vals_hist = _valor_metrica_base(p, {}, m, liga="NFL")
            targets.append({
                "p": p, "pr": pr, "m": m, "linea": linea, "mu": mu, "sd": sd,
                "vals_hist": vals_hist, "hits_over": 0, "hits_under": 0, "sim_vals": []
            })

    for _ in range(N_SIMULACIONES):
        sh = max(0.0, gauss(pts_h_base, 9.8))
        sa = max(0.0, gauss(pts_a_base, 9.8))
        suma_h += sh
        suma_a += sa
        if sh > sa:
            wins_h += 1
        for tp in targets:
            v = max(0.0, gauss(tp["mu"], tp["sd"]))
            tp["sim_vals"].append(v)
            if v > tp["linea"]:
                tp["hits_over"] += 1
            elif v < tp["linea"]:
                tp["hits_under"] += 1

    mh = int(round(suma_h / N_SIMULACIONES))
    ma = int(round(suma_a / N_SIMULACIONES))
    if mh == ma:
        mh += 1
    marcador_texto = f"{h_name} {mh} - {a_name} {ma}"
    prob_h = round((wins_h / N_SIMULACIONES) * 100.0, 1)
    prob_a = round(100.0 - prob_h, 1)

    picks_nfl = _evaluar_targets_props(targets, h_abbr, a_abbr, marcador_texto, "NFL")
    sim_partido = {
        "marcador_h": mh, "marcador_a": ma, "marcador_texto": marcador_texto,
        "pace": 64.0, "blowout_pct": round(abs(mh - ma) * 1.4, 1),
        "total_proy": round(mh + ma, 1), "spread_proy": round(mh - ma, 1),
        "prob_h": prob_h, "prob_a": prob_a,
        "riesgo_blowout": "ALTO" if abs(mh - ma) >= 14 else ("MEDIO" if abs(mh - ma) >= 8 else "BAJO"),
        "cuartos": _proyectar_cuartos_nba(mh, ma),
        "jugadores_impacto": [],
    }
    g["sim"] = sim_partido
    return sim_partido, picks_nfl


def _simular_partido_nhl(g, teams_dict, jugadores_nhl, les_dict, seed=200):
    h_abbr, a_abbr = g["home"], g["away"]
    h_team, a_team = teams_dict.get(h_abbr), teams_dict.get(a_abbr)
    if not h_team or not a_team:
        return None, []

    h_name, a_name = h_team["name"], a_team["name"]
    h_log, a_log = h_team.get("log", [])[:15], a_team.get("log", [])[:15]

    gf_h = _media([float(j.get("f", 3.1)) for j in h_log], 3.1)
    ga_h = _media([float(j.get("a", 3.0)) for j in h_log], 3.0)
    gf_a = _media([float(j.get("f", 2.9)) for j in a_log], 2.9)
    ga_a = _media([float(j.get("a", 3.1)) for j in a_log], 3.1)

    lam_h = max(1.4, min(5.2, ((gf_h + ga_a) / 2.0) * 1.05))
    lam_a = max(1.3, min(4.9, ((gf_a + ga_h) / 2.0) * 0.96))

    rng = random.Random(seed)
    wins_h = puckline_h = 0
    suma_h = suma_a = 0.0

    def _sample_poisson(lam):
        L = math.exp(-lam)
        k = 0
        p = 1.0
        while p > L:
            k += 1
            p *= rng.random()
        return k - 1

    jug_partido = [p for p in jugadores_nhl if _pertenece_a_partido(p, h_abbr, a_abbr, h_name, a_name)[0]]
    targets = []
    for p in jug_partido:
        for pr in p.get("props", []):
            m = pr.get("m")
            linea = float(pr.get("line", 0))
            if not m or linea <= 0:
                continue
            mu, sd, vals_hist = _valor_metrica_base(p, {}, m, liga="NHL")
            targets.append({
                "p": p, "pr": pr, "m": m, "linea": linea, "mu": mu, "sd": sd,
                "vals_hist": vals_hist, "hits_over": 0, "hits_under": 0, "sim_vals": []
            })

    for _ in range(N_SIMULACIONES):
        gh = _sample_poisson(lam_h)
        ga = _sample_poisson(lam_a)
        if gh == ga:
            # Desempate OT/SO NHL (53% ventaja local)
            if rng.random() < 0.53:
                gh += 1
            else:
                ga += 1
        suma_h += gh
        suma_a += ga
        if gh > ga:
            wins_h += 1
        if (gh - ga) >= 2:
            puckline_h += 1

        for tp in targets:
            if tp["m"] in ("goals", "ast", "pts", "g", "a"):
                v = float(_sample_poisson(max(0.05, tp["mu"])))
            else:
                v = max(0.0, rng.gauss(tp["mu"], tp["sd"]))
            tp["sim_vals"].append(v)
            if v > tp["linea"]:
                tp["hits_over"] += 1
            elif v < tp["linea"]:
                tp["hits_under"] += 1

    mh = max(1, int(round(suma_h / N_SIMULACIONES)))
    ma = max(1, int(round(suma_a / N_SIMULACIONES)))
    if mh == ma:
        mh += 1
    marcador_texto = f"{h_name} {mh} - {a_name} {ma}"
    prob_h = round((wins_h / N_SIMULACIONES) * 100.0, 1)
    prob_a = round(100.0 - prob_h, 1)

    picks_nhl = _evaluar_targets_props(targets, h_abbr, a_abbr, marcador_texto, "NHL")
    sim_partido = {
        "marcador_h": mh, "marcador_a": ma, "marcador_texto": marcador_texto,
        "pace": round((lam_h + lam_a) * 9.5, 1), "blowout_pct": round((puckline_h / N_SIMULACIONES) * 100.0, 1),
        "total_proy": round(lam_h + lam_a, 2), "spread_proy": round(lam_h - lam_a, 2),
        "prob_h": prob_h, "prob_a": prob_a,
        "riesgo_blowout": "MEDIO" if (puckline_h / N_SIMULACIONES) >= 0.36 else "BAJO",
        "periodos": [
            f"P1: {round(lam_h*0.30, 1)}-{round(lam_a*0.30, 1)}",
            f"P2: {round(lam_h*0.35, 1)}-{round(lam_a*0.35, 1)}",
            f"P3: {round(lam_h*0.35, 1)}-{round(lam_a*0.35, 1)}",
        ],
        "jugadores_impacto": [],
    }
    g["sim"] = sim_partido
    return sim_partido, picks_nhl


def _evaluar_targets_props(targets, h_abbr, a_abbr, marcador_texto, deporte):
    picks = []
    for tp in targets:
        pr = tp["pr"]
        p = tp["p"]
        sv = sorted(tp["sim_vals"])
        proy_sim = round(sum(sv) / N_SIMULACIONES, 2 if deporte == "NHL" else 1)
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
            lado, lado_en, prob_est, edge, precio_raw = "Más de", "over", prob_over, edge_o, odds_over
        else:
            lado, lado_en, prob_est, edge, precio_raw = "Menos de", "under", prob_under, edge_u, odds_under

        precio = _limpiar_momio_americano(precio_raw)
        fair_odds = _prob_a_momio_justo(prob_est)
        kelly_pct, kelly_mxn = _kelly_fraccionado(prob_est, precio)
        racha, consistencia, cv = _racha_y_consistencia(tp["vals_hist"], tp["linea"], lado_en, tp["mu"], tp["sd"])
        grado = _grado_prop(edge, prob_est * 100.0, cv)
        confianza = clasificar_oportunidad(edge, prob_est * 100.0, len(tp["vals_hist"]), cv, es_momio_real, p.get("inj", ""))

        pr["sim"] = {
            "proy": proy_sim, "p10": p10, "p50": p50, "p90": p90,
            "lado": lado_en, "prob": round(prob_est * 100.0, 1), "edge": round(edge, 2),
            "fair_odds": fair_odds, "grado": grado, "confianza": confianza,
            "racha": racha, "consistencia": consistencia, "es_real": es_momio_real, "kelly_pct": kelly_pct,
        }

        if confianza == "Sin valor suficiente":
            continue

        score = round((edge * 0.65) + ((prob_est * 100.0 - 50.0) * 0.35), 2)
        picks.append({
            "deporte": deporte,
            "liga": deporte,
            "tipo": "Jugador",
            "lado_ou": "OVER" if lado_en == "over" else "UNDER",
            "jugador": p["name"],
            "equipo": h_abbr if p.get("home") else a_abbr,
            "partido": marcador_texto,
            "mercado": tp["m"].upper(),
            "seleccion": f"{p['name']} {lado} {tp['linea']} {tp['m'].upper()}",
            "linea": tp["linea"],
            "proy_sim": proy_sim,
            "p10": p10, "p50": p50, "p90": p90,
            "precio": precio,
            "cuota_dec": _americano_a_decimal(precio),
            "fair_odds": fair_odds,
            "grado": grado,
            "confianza": confianza,
            "racha": racha,
            "consistencia": consistencia,
            "es_real": es_momio_real,
            "prob_pct": round(prob_est * 100.0, 1),
            "edge_pct": round(edge, 2),
            "kelly_pct": kelly_pct,
            "kelly_mxn": kelly_mxn,
            "score": score,
            "riesgos": f"Consistencia {consistencia} (CV {cv})" + (f" · Reporte: {p['inj']}" if p.get("inj") else ""),
            "resumen_baja": f"Simulación 10k: {proy_sim} (P10 {p10} / P90 {p90}) vs línea {tp['linea']}.",
            "cambios_rumbo": [],
        })
    return picks


def simular_partido_nba(g, teams_dict, jugadores_nba, les_dict, seed=42):
    h_abbr, a_abbr = g["home"], g["away"]
    h_team = teams_dict.get(h_abbr)
    a_team = teams_dict.get(a_abbr)
    if not h_team or not a_team:
        return None, []

    h_name, a_name = h_team["name"], a_team["name"]
    pace_h, ortg_h, drtg_h, st_h = _estimar_pace_y_eficiencia_nba(h_team, True)
    pace_a, ortg_a, drtg_a, st_a = _estimar_pace_y_eficiencia_nba(a_team, False)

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

    adj_h = _analizar_impacto_bajas_nba(jug_h, bajas_h, pace_proy, margen_base)
    adj_a = _analizar_impacto_bajas_nba(jug_a, bajas_a, pace_proy, -margen_base)
    todos_adj = adj_h + adj_a

    rng = random.Random(seed)
    gauss = rng.gauss
    suma_h = suma_a = 0.0
    wins_h = blowouts = 0

    targets_props = []
    for item in todos_adj:
        p = item["player"]
        perf = item["perfil_base"]
        for pr in p.get("props", []):
            m = pr.get("m")
            linea = float(pr.get("line", 0))
            if not m or linea <= 0:
                continue
            base_mu, base_sd, vals_hist = _valor_metrica_base(p, perf, m, liga="NBA")
            if m == "pts":
                mu_adj = base_mu * item["mult_pts"]
            elif m == "reb":
                mu_adj = base_mu * item["mult_reb"]
            elif m == "ast":
                mu_adj = base_mu * item["mult_ast"]
            elif m == "pr":
                mu_adj = base_mu * ((item["mult_pts"] + item["mult_reb"]) / 2.0)
            elif m == "pa":
                mu_adj = base_mu * ((item["mult_pts"] + item["mult_ast"]) / 2.0)
            elif m == "ra":
                mu_adj = base_mu * ((item["mult_reb"] + item["mult_ast"]) / 2.0)
            elif m == "pra":
                mu_adj = base_mu * ((item["mult_pts"] + item["mult_reb"] + item["mult_ast"]) / 3.0)
            else:
                mu_adj = base_mu * ((item["mult_pts"] + item["mult_reb"]) / 2.0)

            targets_props.append({
                "item": item, "pr": pr, "m": m, "linea": linea,
                "mu": mu_adj, "sd": base_sd, "vals_hist": vals_hist,
                "hits_over": 0, "hits_under": 0, "sim_vals": [],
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

    marcador_texto = f"{h_name} {marcador_h} - {a_name} {marcador_a}"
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
            "rol_impacto": item["rol_impacto"],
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
            lado, lado_en, prob_est, edge, precio_raw = "Más de", "over", prob_over, edge_o, odds_over
        else:
            lado, lado_en, prob_est, edge, precio_raw = "Menos de", "under", prob_under, edge_u, odds_under

        precio = _limpiar_momio_americano(precio_raw)
        fair_odds = _prob_a_momio_justo(prob_est)
        kelly_pct, kelly_mxn = _kelly_fraccionado(prob_est, precio)
        racha, consistencia, cv = _racha_y_consistencia(tp["vals_hist"], tp["linea"], lado_en, tp["mu"], tp["sd"])
        grado = _grado_prop(edge, prob_est * 100.0, cv)
        confianza = clasificar_oportunidad(edge, prob_est * 100.0, len(tp["vals_hist"]), cv, es_momio_real, p.get("inj", ""))

        pr["sim"] = {
            "proy": proy_sim, "p10": p10, "p50": p50, "p90": p90,
            "lado": lado_en, "prob": round(prob_est * 100.0, 1), "edge": round(edge, 2),
            "fair_odds": fair_odds, "grado": grado, "confianza": confianza,
            "racha": racha, "consistencia": consistencia, "es_real": es_momio_real, "kelly_pct": kelly_pct,
        }

        if confianza == "Sin valor suficiente":
            continue

        score = round((edge * 0.65) + ((prob_est * 100.0 - 50.0) * 0.35), 2)
        riesgos = []
        if riesgo_blowout == "ALTO":
            riesgos.append(f"Riesgo de paliza ({blowout_pct}%)")
        if p.get("inj"):
            riesgos.append(f"Reporte médico: {p['inj']}")
        if not es_momio_real:
            riesgos.append("Línea de referencia sin cuota real")

        picks_partido.append({
            "deporte": "NBA",
            "liga": "NBA",
            "tipo": "Jugador",
            "lado_ou": "OVER" if lado_en == "over" else "UNDER",
            "jugador": p["name"],
            "equipo": h_abbr if p.get("home") else a_abbr,
            "partido": marcador_texto,
            "mercado": tp["m"].upper(),
            "seleccion": f"{p['name']} {lado} {tp['linea']} {tp['m'].upper()}",
            "linea": tp["linea"],
            "proy_sim": proy_sim,
            "p10": p10, "p50": p50, "p90": p90,
            "precio": precio,
            "cuota_dec": _americano_a_decimal(precio),
            "fair_odds": fair_odds,
            "grado": grado,
            "confianza": confianza,
            "racha": racha,
            "consistencia": consistencia,
            "es_real": es_momio_real,
            "prob_pct": round(prob_est * 100.0, 1),
            "edge_pct": round(edge, 2),
            "kelly_pct": kelly_pct,
            "kelly_mxn": kelly_mxn,
            "score": score,
            "riesgos": " · ".join(riesgos) if riesgos else f"Variabilidad {consistencia} (CV {cv})",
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
        "spread_proy": round(marcador_h - marcador_a, 1),
        "prob_h": prob_h,
        "prob_a": prob_a,
        "riesgo_blowout": riesgo_blowout,
        "cuartos": _proyectar_cuartos_nba(marcador_h, marcador_a),
        "stats_h": st_h,
        "stats_a": st_a,
        "jugadores_impacto": [
            {
                "nombre": x["player"]["name"],
                "rol": x["rol_impacto"],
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
        les_dict = les_por_liga.get(liga)
        jugadores_lg = jug.get(liga, [])
        teams_dict = d.get("teams", {})
        for idx, g in enumerate(d.get("next", [])):
            if liga == "NBA":
                _, picks_g = simular_partido_nba(g, teams_dict, jugadores_lg, les_dict, seed=2026 + idx)
                todos_picks.extend(picks_g)
            elif liga == "NFL":
                _, picks_g = _simular_partido_nfl(g, teams_dict, jugadores_lg, les_dict, seed=3026 + idx)
                todos_picks.extend(picks_g)
            elif liga == "NHL":
                _, picks_g = _simular_partido_nhl(g, teams_dict, jugadores_lg, les_dict, seed=4026 + idx)
                todos_picks.extend(picks_g)

    todos_picks.sort(key=lambda x: (1 if x["es_real"] else 0, x["score"], x["edge_pct"]), reverse=True)
    return todos_picks