import urllib.request
import json
import math
import os
import random
import unicodedata
from datetime import datetime, timedelta, timezone

MST = timezone(timedelta(hours=-7))  # Hermosillo, Sonora

TOP_10_LIGAS = [
    ("Champions League", "soccer/uefa.champions", "UEFA"),
    ("Premier League", "soccer/eng.1", "Inglaterra"),
    ("LaLiga", "soccer/esp.1", "España"),
    ("Serie A", "soccer/ita.1", "Italia"),
    ("Bundesliga", "soccer/ger.1", "Alemania"),
    ("Ligue 1", "soccer/fra.1", "Francia"),
    ("Liga MX", "soccer/mex.1", "México"),
    ("Eredivisie", "soccer/ned.1", "Países Bajos"),
    ("Primeira Liga", "soccer/por.1", "Portugal"),
    ("Brasileirão", "soccer/bra.1", "Brasil"),
]

BASE_ODDS = "https://api.prop-line.com/v1/sports"
CASAS_PREF = ["pinnacle", "draftkings", "fanduel", "betmgm", "coderemx", "strendus", "bovada", "bet365", "caliente"]

# Palabras clave para detectar automáticamente la clave real de cada liga en /v1/sports
KEYWORDS_LIGA_ODDS = {
    "Champions League": ("uefa", "champ"),
    "Premier League": ("epl", "premier"),
    "LaLiga": ("la_liga", "laliga", "spain"),
    "Serie A": ("serie_a", "italy"),
    "Bundesliga": ("bundesliga", "germany"),
    "Ligue 1": ("ligue_one", "ligue1", "france"),
    "Liga MX": ("ligamx", "liga_mx", "mexico"),
    "Eredivisie": ("eredivisie", "netherlands"),
    "Primeira Liga": ("primeira", "portugal"),
    "Brasileirão": ("brazil", "brasileirao"),
}

ALIASES_EQUIPOS = {
    "internazionale": {"inter", "milan"},
    "paris": {"psg", "saint", "germain"},
    "wolverhampton": {"wolves"},
    "manchester": {"man", "utd", "united", "city"},
    "guadalajara": {"chivas"},
    "unam": {"pumas"},
    "tigres": {"uanl"},
    "america": {"club", "america"},
    "atletico": {"atl", "madrid", "san", "luis"},
    "leverkusen": {"bayer"},
    "monchengladbach": {"gladbach", "borussia"},
    "sporting": {"lisbon", "cp"},
    "psv": {"eindhoven"},
    "az": {"alkmaar"},
}


def _fetch_json(url, headers=None, timeout=18):
    try:
        hdrs = {"User-Agent": "Mozilla/5.0 (PropLab-Forebet/2.1)", "Accept": "application/json"}
        if headers:
            hdrs.update(headers)
        req = urllib.request.Request(url, headers=hdrs)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception as ex:
        print(f"[Forebet] Aviso fetch {url[:75]}: {ex}")
        return None


def _norm_palabras(n):
    t = unicodedata.normalize("NFKD", str(n)).encode("ascii", "ignore").decode().lower()
    for ch in ("-", ".", "/", "&", "'"):
        t = t.replace(ch, " ")
    stop = {"fc", "cf", "club", "real", "deportivo", "ac", "as", "sc", "cd", "ud", "ca", "sv", "vfb", "tsg", "rc", "rcd"}
    words = {w for w in t.split() if len(w) > 1 and w not in stop}
    expanded = set(words)
    for w in words:
        if w in ALIASES_EQUIPOS:
            expanded |= ALIASES_EQUIPOS[w]
    return expanded


def _coincide_equipo(nombre_api, nombre_espn):
    wa = _norm_palabras(nombre_api)
    we = _norm_palabras(nombre_espn)
    if not wa or not we:
        return False
    if wa & we:
        return True
    na = "".join(sorted(wa))
    ne = "".join(sorted(we))
    return na in ne or ne in na


def _americano_a_decimal(precio):
    try:
        p = float(precio)
    except (TypeError, ValueError):
        return None
    if 1.01 <= p <= 35.0:
        return round(p, 2)
    if p >= 100:
        return round(1.0 + (p / 100.0), 2)
    if p <= -100:
        return round(1.0 + (100.0 / abs(p)), 2)
    return None


def _descubrir_claves_propline():
    """Consulta /v1/sports una sola vez para mapear las claves reales activas hoy."""
    clave = os.environ.get("PROPLINE_API_KEY", "").strip()
    if not clave:
        print("[PropLine] PROPLINE_API_KEY no configurada en Secrets.")
        return {}
    sports = _fetch_json(BASE_ODDS, headers={"X-API-Key": clave}, timeout=20)
    if not isinstance(sports, list):
        print("[PropLine] No se pudo obtener catalogo de deportes.")
        return {}

    mapa = {}
    for liga, kws in KEYWORDS_LIGA_ODDS.items():
        for sp in sports:
            k = str(sp.get("key", "")).lower()
            t = str(sp.get("title", "")).lower().replace(" ", "")
            if not k.startswith("soccer"):
                continue
            if any(kw in k or kw in t for kw in kws):
                # Evitar confusión entre liga española y liga femenina / segunda
                if liga == "LaLiga" and ("2" in k or "women" in k):
                    continue
                if liga == "Premier League" and ("women" in k or "2" in k or "south_africa" in k or "russia" in k or "scotland" in k or "ireland" in k):
                    continue
                mapa[liga] = sp["key"]
                break
    print(f"[PropLine] Ligas futbol mapeadas hoy: {mapa}")
    return mapa


def _momios_liga_propline(liga, mapa_claves):
    clave = os.environ.get("PROPLINE_API_KEY", "").strip()
    deporte = mapa_claves.get(liga)
    if not clave or not deporte:
        return []
    data = _fetch_json(
        f"{BASE_ODDS}/{deporte}/odds?markets=h2h,totals",
        headers={"X-API-Key": clave},
        timeout=25,
    )
    eventos = data if isinstance(data, list) else []
    print(f"[PropLine] {liga} ({deporte}): {len(eventos)} eventos con momios")
    return eventos


def _poisson_pmf(k, lam):
    if lam <= 0:
        return 1.0 if k == 0 else 0.0
    return (lam ** k) * math.exp(-lam) / math.factorial(k)


def _dixon_coles_tau(x, y, lam_h, lam_a, rho=-0.11):
    if x == 0 and y == 0:
        return 1.0 - (lam_h * lam_a * rho)
    if x == 0 and y == 1:
        return 1.0 + (lam_h * rho)
    if x == 1 and y == 0:
        return 1.0 + (lam_a * rho)
    if x == 1 and y == 1:
        return 1.0 - rho
    return 1.0


def simular_partido_forebet(lam_h, lam_a, n_sims=10000):
    lam_h = max(0.30, min(3.80, lam_h))
    lam_a = max(0.25, min(3.50, lam_a))

    max_g = 8
    matriz = []
    total_p = 0.0
    for h in range(max_g + 1):
        ph = _poisson_pmf(h, lam_h)
        for a in range(max_g + 1):
            pa = _poisson_pmf(a, lam_a)
            tau = max(0.05, _dixon_coles_tau(h, a, lam_h, lam_a, rho=-0.11))
            p = ph * pa * tau
            matriz.append((h, a, p))
            total_p += p

    p1 = px = p2 = 0.0
    ov15 = ov25 = ov35 = btts = 0.0
    marcadores = []
    cdf = []
    acum = 0.0

    for h, a, raw_p in matriz:
        p = raw_p / total_p if total_p > 0 else 0.0
        acum += p
        cdf.append((acum, h, a))
        marcadores.append((f"{h}-{a}", p))
        if h > a:
            p1 += p
        elif h == a:
            px += p
        else:
            p2 += p
        tot = h + a
        if tot >= 2:
            ov15 += p
        if tot >= 3:
            ov25 += p
        if tot >= 4:
            ov35 += p
        if h >= 1 and a >= 1:
            btts += p

    rng = random.Random(int((lam_h * 1000) + (lam_a * 100)))
    mc_1 = mc_x = mc_2 = mc_ov25 = mc_btts = 0
    for _ in range(n_sims):
        u = rng.random()
        sh, sa = 0, 0
        for lim, h, a in cdf:
            if u <= lim:
                sh, sa = h, a
                break
        if sh > sa:
            mc_1 += 1
        elif sh == sa:
            mc_x += 1
        else:
            mc_2 += 1
        if (sh + sa) >= 3:
            mc_ov25 += 1
        if sh >= 1 and sa >= 1:
            mc_btts += 1

    p1 = round((0.7 * p1 + 0.3 * (mc_1 / n_sims)) * 100, 1)
    px = round((0.7 * px + 0.3 * (mc_x / n_sims)) * 100, 1)
    p2 = round(max(0.1, 100.0 - p1 - px), 1)
    ov25 = round((0.7 * ov25 + 0.3 * (mc_ov25 / n_sims)) * 100, 1)
    btts = round((0.7 * btts + 0.3 * (mc_btts / n_sims)) * 100, 1)

    marcadores.sort(key=lambda x: x[1], reverse=True)
    top3_scores = [(sc, round(pr * 100, 1)) for sc, pr in marcadores[:3]]

    if p1 >= 54.0:
        pick_1x2, prob_pick = "1", p1
    elif p2 >= 54.0:
        pick_1x2, prob_pick = "2", p2
    elif (p1 + px) >= 74.0 and p1 >= p2:
        pick_1x2, prob_pick = "1X", round(p1 + px, 1)
    elif (p2 + px) >= 74.0 and p2 > p1:
        pick_1x2, prob_pick = "X2", round(p2 + px, 1)
    else:
        best = max([("1", p1), ("X", px), ("2", p2)], key=lambda t: t[1])
        pick_1x2, prob_pick = best[0], best[1]

    return {
        "p1": p1,
        "px": px,
        "p2": p2,
        "p1x": round(p1 + px, 1),
        "px2": round(px + p2, 1),
        "p12": round(p1 + p2, 1),
        "pick_1x2": pick_1x2,
        "prob_pick": prob_pick,
        "xg_home": round(lam_h, 2),
        "xg_away": round(lam_a, 2),
        "xg_total": round(lam_h + lam_a, 2),
        "exact_score": top3_scores[0][0],
        "exact_prob": top3_scores[0][1],
        "top3_scores": top3_scores,
        "ov15": round(ov15 * 100, 1),
        "ov25": ov25,
        "un25": round(100.0 - ov25, 1),
        "ov35": round(ov35 * 100, 1),
        "pick_ou": "OVER 2.5" if ov25 >= 52.0 else "UNDER 2.5",
        "prob_ou": ov25 if ov25 >= 52.0 else round(100.0 - ov25, 1),
        "btts_yes": btts,
        "btts_no": round(100.0 - btts, 1),
        "pick_btts": "SÍ (GG)" if btts >= 52.0 else "NO (NG)",
    }


def _construir_stats_equipo(abbr, info, liga_avg_gf):
    log = info.get("log", [])
    pj = len(log)
    if pj == 0:
        return {
            "abbr": abbr,
            "name": info.get("name", abbr),
            "pos": info.get("pos", "-"),
            "pj": 0,
            "record": "0-0-0",
            "pts": 0,
            "ppg": 0.0,
            "forma": [],
            "gf_pg": liga_avg_gf,
            "ga_pg": liga_avg_gf,
            "home_gf": liga_avg_gf,
            "home_ga": liga_avg_gf,
            "away_gf": liga_avg_gf,
            "away_ga": liga_avg_gf,
            "cs_pct": 0.0,
            "fts_pct": 0.0,
            "ov25_pct": 50.0,
            "btts_pct": 50.0,
            "corners_pg": 4.9,
            "cards_pg": 2.2,
        }

    w = d = l = gf = ga = cs = fts = ov25 = btts = 0
    h_pj = h_gf = h_ga = 0
    a_pj = a_gf = a_ga = 0
    corners_list = []
    forma = []

    for idx, g in enumerate(log):
        f_g = int(g.get("f", 0))
        a_g = int(g.get("a", 0))
        gf += f_g
        ga += a_g
        if f_g > a_g:
            w += 1
            res = "G"
        elif f_g == a_g:
            d += 1
            res = "E"
        else:
            l += 1
            res = "P"
        if idx < 5:
            forma.append(res)
        if a_g == 0:
            cs += 1
        if f_g == 0:
            fts += 1
        if (f_g + a_g) >= 3:
            ov25 += 1
        if f_g >= 1 and a_g >= 1:
            btts += 1
        if g.get("home"):
            h_pj += 1
            h_gf += f_g
            h_ga += a_g
        else:
            a_pj += 1
            a_gf += f_g
            a_ga += a_g
        if g.get("c") is not None and g.get("ca") is not None:
            corners_list.append(float(g["c"]) + float(g["ca"]))

    rec = log[:6]
    rec_gf = sum(x.get("f", 0) for x in rec) / len(rec)
    rec_ga = sum(x.get("a", 0) for x in rec) / len(rec)

    gf_pg = 0.65 * (gf / pj) + 0.35 * rec_gf
    ga_pg = 0.65 * (ga / pj) + 0.35 * rec_ga

    peso = min(1.0, pj / 6.0)
    gf_pg = peso * gf_pg + (1 - peso) * liga_avg_gf
    ga_pg = peso * ga_pg + (1 - peso) * liga_avg_gf

    home_gf = (h_gf / h_pj) if h_pj >= 2 else gf_pg * 1.10
    home_ga = (h_ga / h_pj) if h_pj >= 2 else ga_pg * 0.92
    away_gf = (a_gf / a_pj) if a_pj >= 2 else gf_pg * 0.88
    away_ga = (a_ga / a_pj) if a_pj >= 2 else ga_pg * 1.08

    pts = info.get("pts", w * 3 + d)
    return {
        "abbr": abbr,
        "name": info.get("name", abbr),
        "pos": info.get("pos", "-"),
        "pj": pj,
        "record": f"{w}-{d}-{l}",
        "pts": pts,
        "ppg": round(pts / pj, 2),
        "forma": forma,
        "gf_pg": round(gf_pg, 2),
        "ga_pg": round(ga_pg, 2),
        "home_gf": round(home_gf, 2),
        "home_ga": round(home_ga, 2),
        "away_gf": round(away_gf, 2),
        "away_ga": round(away_ga, 2),
        "cs_pct": round((cs / pj) * 100, 1),
        "fts_pct": round((fts / pj) * 100, 1),
        "ov25_pct": round((ov25 / pj) * 100, 1),
        "btts_pct": round((btts / pj) * 100, 1),
        "corners_pg": round((sum(corners_list) / len(corners_list)) / 2.0, 1) if corners_list else 4.9,
        "cards_pg": 2.2,
    }


def _extraer_bajas(ev):
    bajas = {"home": [], "away": []}
    for comp in ev.get("competitions", []):
        for c in comp.get("competitors", []):
            side = c.get("homeAway", "home")
            for inj in c.get("injuries", []):
                ath = inj.get("athlete", {})
                nom = ath.get("shortName") or ath.get("displayName")
                st = inj.get("status", "")
                if nom:
                    bajas[side].append(f"{nom} ({st})" if st else nom)
    return bajas


def _extraer_momios_partido(odds_eventos, nombre_h, nombre_a):
    momios = {"1": None, "X": None, "2": None, "ov25": None, "un25": None, "casa": ""}
    if not odds_eventos:
        return momios

    ev_o = next(
        (
            v for v in odds_eventos
            if _coincide_equipo(v.get("home_team", ""), nombre_h)
            and _coincide_equipo(v.get("away_team", ""), nombre_a)
        ),
        None,
    )
    if not ev_o:
        return momios

    bks_list = ev_o.get("bookmakers", [])
    bks_by_key = {str(b.get("key", "")).lower(): b for b in bks_list}
    orden_bks = [bks_by_key[k] for k in CASAS_PREF if k in bks_by_key] + [
        b for b in bks_list if str(b.get("key", "")).lower() not in CASAS_PREF
    ]

    for bk in orden_bks:
        for mk in bk.get("markets", []):
            if mk.get("suspended_at") or mk.get("line_type", "main") != "main":
                continue
            mkey = mk.get("key")
            if mkey == "h2h" and not (momios["1"] and momios["2"]):
                for out in mk.get("outcomes", []):
                    dec = _americano_a_decimal(out.get("price"))
                    if not dec:
                        continue
                    side = str(out.get("side", "")).lower()
                    oname = str(out.get("name", ""))
                    if side == "home" or _coincide_equipo(oname, nombre_h):
                        momios["1"] = dec
                    elif side == "away" or _coincide_equipo(oname, nombre_a):
                        momios["2"] = dec
                    elif side == "draw" or oname.lower() in ("draw", "empate", "tie"):
                        momios["X"] = dec
                if momios["1"] and not momios["casa"]:
                    momios["casa"] = bk.get("title", bk.get("key", ""))
            elif mkey == "totals" and not (momios["ov25"] and momios["un25"]):
                for out in mk.get("outcomes", []):
                    try:
                        pt = float(out.get("point") or 0)
                    except (TypeError, ValueError):
                        pt = 0
                    if pt == 2.5:
                        dec = _americano_a_decimal(out.get("price"))
                        if not dec:
                            continue
                        oname = str(out.get("name", "")).lower()
                        if oname == "over":
                            momios["ov25"] = dec
                        elif oname == "under":
                            momios["un25"] = dec
                if momios["ov25"] and not momios["casa"]:
                    momios["casa"] = bk.get("title", bk.get("key", ""))
        if momios["1"] and momios["2"] and momios["ov25"]:
            break

    return momios


def actualizar_y_analizar_top10_futbol(eq_data):
    """
    Descarga historial reciente y TODOS los partidos próximos (Hoy + 3 días,
    incluyendo los ya iniciados o finalizados hoy) de las Top 10 ligas de fútbol,
    cruza momios reales y devuelve el análisis estilo Forebet + Top 10 picks.
    """
    ahora_mst = datetime.now(MST)
    hoy_str = ahora_mst.strftime("%d/%m")
    ayer_str = (ahora_mst - timedelta(days=1)).strftime("%d/%m")

    # Rango historial en bloques de 28 días para que ESPN no rechace ni corte resultados
    f_b1_ini = (ahora_mst - timedelta(days=56)).strftime("%Y%m%d")
    f_b1_fin = (ahora_mst - timedelta(days=29)).strftime("%Y%m%d")
    f_b2_ini = (ahora_mst - timedelta(days=28)).strftime("%Y%m%d")
    f_b2_fin = ahora_mst.strftime("%Y%m%d")

    leagues = eq_data.setdefault("leagues", {})
    leagues.pop("Premier", None)

    mapa_claves_odds = _descubrir_claves_propline()
    partidos_forebet = []

    for liga, ruta, pais in TOP_10_LIGAS:
        liga_obj = leagues.setdefault(liga, {"teams": {}, "next": []})
        teams_map = liga_obj.setdefault("teams", {})

        # 1. Historial reciente en 2 bloques limpios (sin limit=300 que falla en ESPN soccer)
        seen_hist = set()
        logs_temp = {}
        for d_ini, d_fin in ((f_b1_ini, f_b1_fin), (f_b2_ini, f_b2_fin)):
            data_h = _fetch_json(f"https://site.api.espn.com/apis/site/v2/sports/{ruta}/scoreboard?dates={d_ini}-{d_fin}")
            if not data_h:
                continue
            for ev in data_h.get("events", []):
                eid = ev.get("id")
                if eid in seen_hist:
                    continue
                seen_hist.add(eid)
                comp = (ev.get("competitions") or [{}])[0]
                if not comp.get("status", {}).get("type", {}).get("completed"):
                    continue
                comps = comp.get("competitors", [])
                if len(comps) < 2:
                    continue
                h_c = next((c for c in comps if c.get("homeAway") == "home"), comps[0])
                a_c = next((c for c in comps if c.get("homeAway") == "away"), comps[1])
                h_t = h_c.get("team", {})
                a_t = a_c.get("team", {})
                h_ab = h_t.get("abbreviation") or h_t.get("shortDisplayName", "LOC")[:4].upper()
                a_ab = a_t.get("abbreviation") or a_t.get("shortDisplayName", "VIS")[:4].upper()
                try:
                    hs = int(float(h_c.get("score", 0)))
                    as_ = int(float(a_c.get("score", 0)))
                except Exception:
                    continue

                fecha_ev = ev.get("date", "")[:10]
                logs_temp.setdefault(h_ab, {"name": h_t.get("displayName", h_ab), "log": []})
                logs_temp.setdefault(a_ab, {"name": a_t.get("displayName", a_ab), "log": []})
                logs_temp[h_ab]["log"].append({"d": fecha_ev, "home": True, "opp": a_ab, "f": hs, "a": as_})
                logs_temp[a_ab]["log"].append({"d": fecha_ev, "home": False, "opp": h_ab, "f": as_, "a": hs})

        for ab, obj in logs_temp.items():
            obj["log"].sort(key=lambda x: x["d"], reverse=True)
            prev = teams_map.get(ab, {})
            prev["name"] = obj["name"]
            prev["log"] = obj["log"][:20]
            teams_map[ab] = prev

        # Ranking interno de la liga
        ranking = []
        for ab, t_info in teams_map.items():
            lg = t_info.get("log", [])
            w = sum(1 for g in lg if g.get("f", 0) > g.get("a", 0))
            d = sum(1 for g in lg if g.get("f", 0) == g.get("a", 0))
            gf = sum(g.get("f", 0) for g in lg)
            ga = sum(g.get("a", 0) for g in lg)
            pts = w * 3 + d
            ranking.append((pts, gf - ga, gf, ab))
        ranking.sort(reverse=True)
        for idx_r, (pts, _, _, ab) in enumerate(ranking, 1):
            teams_map[ab]["pos"] = idx_r
            teams_map[ab]["pts"] = pts

        all_gf = [g.get("f", 0) for t in teams_map.values() for g in t.get("log", [])]
        liga_avg_gf = max(1.05, min(1.85, (sum(all_gf) / len(all_gf)) if all_gf else 1.35))

        # 2. Cartelera completa: consultar día por día (-1 a +4 días UTC) + scoreboard por defecto
        eventos_agenda = {}
        urls_agenda = [f"https://site.api.espn.com/apis/site/v2/sports/{ruta}/scoreboard"]
        for offset in range(-1, 5):
            dia_q = (ahora_mst + timedelta(days=offset)).strftime("%Y%m%d")
            urls_agenda.append(f"https://site.api.espn.com/apis/site/v2/sports/{ruta}/scoreboard?dates={dia_q}")

        for u_ag in urls_agenda:
            data_ag = _fetch_json(u_ag)
            if not data_ag:
                continue
            for ev in data_ag.get("events", []):
                eid = ev.get("id")
                if eid and eid not in eventos_agenda:
                    eventos_agenda[eid] = ev

        odds_eventos = _momios_liga_propline(liga, mapa_claves_odds)
        next_list = []
        conteo_hoy = 0

        for ev in eventos_agenda.values():
            comp = (ev.get("competitions") or [{}])[0]
            st_obj = comp.get("status", {}).get("type", {})
            st_state = st_obj.get("state", "pre")  # 'pre', 'in', 'post'
            st_detail = st_obj.get("shortDetail", "")

            raw_dt = ev.get("date", "")
            try:
                dt_utc = datetime.fromisoformat(raw_dt.replace("Z", "+00:00"))
                dt_mst = dt_utc.astimezone(MST)
                fecha_mst = dt_mst.strftime("%d/%m")
                hora_mst = dt_mst.strftime("%d/%m %H:%M")
            except Exception:
                fecha_mst = hoy_str
                hora_mst = f"{hoy_str} 12:00"

            es_hoy = fecha_mst == hoy_str
            # Descartar partidos pasados de ayer; conservar TODOS los de hoy (pre, en vivo o final) y próximos 3 días
            if fecha_mst == ayer_str:
                continue
            if not es_hoy and st_state == "post":
                continue

            comps = comp.get("competitors", [])
            if len(comps) < 2:
                continue
            h_c = next((c for c in comps if c.get("homeAway") == "home"), comps[0])
            a_c = next((c for c in comps if c.get("homeAway") == "away"), comps[1])
            h_t = h_c.get("team", {})
            a_t = a_c.get("team", {})
            h_ab = h_t.get("abbreviation") or h_t.get("shortDisplayName", "LOC")[:4].upper()
            a_ab = a_t.get("abbreviation") or a_t.get("shortDisplayName", "VIS")[:4].upper()

            teams_map.setdefault(h_ab, {"name": h_t.get("displayName", h_ab), "log": []})
            teams_map.setdefault(a_ab, {"name": a_t.get("displayName", a_ab), "log": []})

            if es_hoy:
                conteo_hoy += 1

            marcador_live = ""
            if st_state in ("in", "post"):
                marcador_live = f"{h_c.get('score', '0')}-{a_c.get('score', '0')} ({st_detail})"

            next_list.append({"home": h_ab, "away": a_ab, "time": hora_mst})

            st_h = _construir_stats_equipo(h_ab, teams_map[h_ab], liga_avg_gf)
            st_a = _construir_stats_equipo(a_ab, teams_map[a_ab], liga_avg_gf)

            att_h = (0.55 * st_h["home_gf"] + 0.45 * st_h["gf_pg"]) / liga_avg_gf
            def_a = (0.55 * st_a["away_ga"] + 0.45 * st_a["ga_pg"]) / liga_avg_gf
            lam_h = att_h * def_a * liga_avg_gf * 1.08

            att_a = (0.55 * st_a["away_gf"] + 0.45 * st_a["gf_pg"]) / liga_avg_gf
            def_h = (0.55 * st_h["home_ga"] + 0.45 * st_h["ga_pg"]) / liga_avg_gf
            lam_a = att_a * def_h * liga_avg_gf * 0.94

            pred = simular_partido_forebet(lam_h, lam_a, n_sims=10000)
            bajas = _extraer_bajas(ev)
            estadio = comp.get("venue", {}).get("fullName", "")

            xg_h_int = round(pred["xg_home"])
            xg_a_int = round(pred["xg_away"])
            best_1x2 = max([(pred["p1"], st_h["name"]), (pred["px"], "Empate"), (pred["p2"], st_a["name"])])
            next_list[-1]["pick"] = {
                "quien": best_1x2[1],
                "prob": round(best_1x2[0]),
                "conf": "Alta" if best_1x2[0] >= 62 else ("Media" if best_1x2[0] >= 50 else "Baja"),
                "total": round(pred["xg_total"], 1),
                "x": xg_h_int,
                "y": xg_a_int,
                "marcador_texto": f"{st_h['name']} {pred['exact_score']} {st_a['name']}",
                "porque": (
                    f"Forebet 1X2: {pred['p1']}% / {pred['px']}% / {pred['p2']}% · "
                    f"Marcador exacto: {pred['exact_score']} ({pred['exact_prob']}%) · "
                    f"{pred['pick_ou']} ({pred['prob_ou']}%) · Ambos anotan: {pred['pick_btts']} ({pred['btts_yes']}%)."
                ),
            }

            momios = _extraer_momios_partido(odds_eventos, st_h["name"], st_a["name"])

            candidatos = [
                ("1X2: " + pred["pick_1x2"], pred["prob_pick"], momios.get(pred["pick_1x2"])),
                (pred["pick_ou"], pred["prob_ou"], momios["ov25"] if pred["pick_ou"] == "OVER 2.5" else momios["un25"]),
                ("Ambos Anotan: " + pred["pick_btts"], pred["btts_yes"] if pred["btts_yes"] >= 52 else pred["btts_no"], None),
            ]
            mejor_apuesta, mejor_prob, mejor_momio = max(candidatos, key=lambda c: c[1])
            es_momio_real = bool(mejor_momio and mejor_momio > 1.01)
            if es_momio_real:
                imp = (1.0 / mejor_momio) * 100.0
                edge = round(mejor_prob - imp, 1)
                b_dec = mejor_momio - 1.0
                p_dec = mejor_prob / 100.0
                kelly_pct = round(min(5.0, max(0.0, ((b_dec * p_dec - (1 - p_dec)) / b_dec) * 0.25 * 100)), 2)
            else:
                mejor_momio = round(100.0 / max(15.0, mejor_prob), 2)
                edge = round(max(0.0, (mejor_prob - 52.0) * 0.35), 1)
                kelly_pct = round(min(4.0, max(0.5, (mejor_prob - 50.0) * 0.12)), 2)

            partidos_forebet.append({
                "liga": liga,
                "pais": pais,
                "time": hora_mst,
                "es_hoy": es_hoy,
                "estado": st_state,
                "marcador_live": marcador_live,
                "estadio": estadio,
                "home": st_h,
                "away": st_a,
                "pred": pred,
                "bajas": bajas,
                "momios": momios,
                "es_momio_real": es_momio_real,
                "corners_est": round(st_h["corners_pg"] + st_a["corners_pg"], 1),
                "cards_est": round(st_h["cards_pg"] + st_a["cards_pg"], 1),
                "mejor_apuesta": mejor_apuesta,
                "mejor_prob": mejor_prob,
                "mejor_momio": mejor_momio,
                "edge": edge,
                "kelly_pct": kelly_pct,
            })

        liga_obj["next"] = next_list
        print(f"[Forebet] {liga}: {conteo_hoy} partidos hoy, {len(next_list)} total en ventana")

    partidos_forebet.sort(key=lambda x: (0 if x["es_hoy"] else 1, x["time"]))
    top10_futbol = sorted(
        [p for p in partidos_forebet if p["estado"] != "post"],
        key=lambda x: (1 if x["es_momio_real"] else 0, x["mejor_prob"] + x["edge"] * 1.5),
        reverse=True,
    )[:10]

    return {
        "partidos": partidos_forebet,
        "top10": top10_futbol,
        "ligas": [l[0] for l in TOP_10_LIGAS],
    }