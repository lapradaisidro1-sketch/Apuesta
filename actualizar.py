"""Descarga estadisticas reales de NBA (sportsdataverse) y NFL (nflverse) y crea sitio/data.json."""
import json, math, os, datetime as dt
import pandas as pd

SDV = "https://github.com/sportsdataverse/sportsdataverse-data/releases/download"
NFLV = "https://github.com/nflverse/nflverse-data/releases/download/stats_player/stats_player_week_{}.csv"
NFL_JUEGOS = "https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv"
HOY = dt.datetime.now(dt.timezone(dt.timedelta(hours=-7))).date()  # hora de Sonora
NBA_TEMP = HOY.year + 1 if HOY.month >= 9 else HOY.year          # 2026-27 = 2027
NFL_TEMP = HOY.year if HOY.month >= 8 else HOY.year - 1


def num(x):
    try:
        v = float(x)
        return 0 if math.isnan(v) else int(round(v))
    except (TypeError, ValueError):
        return 0


def impacto(df, actual, u, mercados):
    """Como rinde el jugador cuando falta uno de sus 3 companeros clave (temporada actual)."""
    try:
        eq = df[(df.team == u.team) & df.cur & (df.pid != u.pid)]
        t = eq.groupby("pid").agg(nombre=("name", "first"), mi=("min", "mean"), vo=("vol", "mean"), n=("date", "count"))
        t = t[t.n >= 5].assign(k=lambda x: x.mi if x.mi.max() > 0 else x.vo).nlargest(3, "k")
        res = []
        for pid, r in t.iterrows():
            fechas = set(eq[eq.pid == pid].date)
            con, sin = actual[actual.date.isin(fechas)], actual[~actual.date.isin(fechas)]
            if len(con) >= 3 and len(sin) >= 3:
                res.append({"name": r.nombre, "n": int(len(sin)),
                            "d": {m: [round(float(con[m].mean()), 1), round(float(sin[m].mean()), 1)] for m in mercados}})
        return res
    except Exception:
        return []


def armar(df, mercados, proximos, filtro):
    """df: una fila por jugador y partido con name,pid,pos,team,opp,home,date,cur,min,vol y mercados."""
    df = df.sort_values("date", ascending=False)
    # Defensa vs posicion: total permitido por partido a cada posicion en la temporada actual
    juego = df[df.cur].groupby(["opp", "pos", "date"])[mercados].sum()
    permitido = juego.groupby(level=["opp", "pos"]).mean()
    promedio = permitido.groupby(level="pos").mean()
    ranking = permitido.groupby(level="pos").rank(method="first")
    equipos = permitido.groupby(level="pos").size()
    jugadores = []
    for pid, g in df.groupby("pid", sort=False):
        u = g.iloc[0]
        actual = g[g.cur]
        if len(actual) < 3 or u.team not in proximos or not filtro(u.pos, actual):
            continue
        sig = proximos[u.team]
        rival, pos = sig["opp"], u.pos
        log = pd.concat([g.head(max(40, len(actual))), g[g.opp == rival].head(10)])
        log = log.drop_duplicates("date").sort_values("date", ascending=False)
        props, dvp = [], {}
        for m in mercados:
            media = (actual[m].head(10).mean() + actual[m].mean()) / 2
            if media < (0.2 if m in ("td", "tpm") else 1.5):
                continue
            props.append({"m": m, "line": math.floor(media) + 0.5})
            if (rival, pos) in permitido.index and promedio.loc[pos, m] > 0:
                dvp[m] = {"rank": int(ranking.loc[(rival, pos), m]), "of": int(equipos[pos]),
                          "allowed": float(permitido.loc[(rival, pos), m]), "avg": float(promedio.loc[pos, m])}
        if not props:
            continue
        cols = ["date", "opp", "home", "cur", "min", "vol"] + mercados
        jugadores.append({"id": str(pid), "name": u["name"], "pos": pos, "team": u.team, "opp": rival,
                          "home": sig["home"], "time": sig["time"], "props": props, "dvp": dvp,
                          "log": log[cols].to_dict("records"),
                          "imp": impacto(df, actual, u, mercados)})
    return jugadores


def nba():
    filas = []
    for anio in (NBA_TEMP - 1, NBA_TEMP):
        d = pd.read_parquet(f"{SDV}/espn_nba_player_boxscores/player_box_{anio}.parquet")
        d = d[d.season_type.isin([2, 3]) & d.minutes.notna() & (d.minutes.astype(float) > 0)]
        for r in d.to_dict("records"):
            p, rb, a = num(r["points"]), num(r["rebounds"]), num(r["assists"])
            filas.append({"pid": num(r["athlete_id"]), "name": r["athlete_display_name"],
                          "pos": r.get("athlete_position_abbreviation") or "-",
                          "team": r["team_abbreviation"], "opp": r["opponent_team_abbreviation"],
                          "home": r["home_away"] == "home", "date": str(r["game_date"])[:10],
                          "cur": anio == NBA_TEMP, "min": num(r["minutes"]),
                          "vol": num(r["field_goals_attempted"]), "pts": p, "reb": rb, "ast": a,
                          "tpm": num(r["three_point_field_goals_made"]), "pra": p + rb + a})
    s = pd.read_parquet(f"{SDV}/espn_nba_schedules/nba_schedule_{NBA_TEMP}.parquet")
    s = s.assign(inicio=pd.to_datetime(s["date"], utc=True).dt.tz_convert("America/Hermosillo"))
    s = s[(s.inicio.dt.date >= HOY) & (s.inicio.dt.date <= HOY + dt.timedelta(days=6))]
    prox = {}
    for r in s.sort_values("inicio").to_dict("records"):
        h, v, t = r["home_abbreviation"], r["away_abbreviation"], r["inicio"].strftime("%d/%m %H:%M")
        prox.setdefault(h, {"opp": v, "home": True, "time": t})
        prox.setdefault(v, {"opp": h, "home": False, "time": t})
    return armar(pd.DataFrame(filas), ["pts", "reb", "ast", "tpm", "pra"], prox,
                 lambda pos, g: g["min"].head(10).mean() >= 18)


def nfl():
    filas = []
    juegos = pd.read_csv(NFL_JUEGOS)
    fechas = {}
    for r in juegos[juegos.season >= NFL_TEMP - 1].to_dict("records"):
        for eq in (r["home_team"], r["away_team"]):
            fechas[(r["season"], r["week"], eq)] = (r["gameday"], eq == r["home_team"])
    for anio in (NFL_TEMP - 1, NFL_TEMP):
        d = pd.read_csv(NFLV.format(anio), low_memory=False)
        d = d[d.position.isin(["QB", "RB", "WR", "TE"])]
        for r in d.to_dict("records"):
            info = fechas.get((anio, r["week"], r["team"]))
            if not info:
                continue
            pos = r["position"]
            vol = num(r["attempts"]) if pos == "QB" else num(r["carries"]) + num(r["targets"])
            td = num(r["rushing_tds"]) + num(r["receiving_tds"]) + (num(r["passing_tds"]) if pos == "QB" else 0)
            filas.append({"pid": r["player_id"], "name": r["player_display_name"], "pos": pos,
                          "team": r["team"], "opp": r["opponent_team"], "home": info[1], "date": info[0],
                          "cur": anio == NFL_TEMP, "min": 0, "vol": vol, "pass": num(r["passing_yards"]),
                          "rec": num(r["receptions"]), "rush": num(r["rushing_yards"]), "td": td})
    desde, hasta = HOY.isoformat(), (HOY + dt.timedelta(days=8)).isoformat()
    s = juegos[(juegos.gameday >= desde) & (juegos.gameday <= hasta)].sort_values(["gameday", "gametime"])
    prox = {}
    for r in s.to_dict("records"):
        t = f"{r['gameday'][8:]}/{r['gameday'][5:7]} {r['gametime']} ET"
        h, v = r["home_team"], r["away_team"]
        prox.setdefault(h, {"opp": v, "home": True, "time": t})
        prox.setdefault(v, {"opp": h, "home": False, "time": t})
    return armar(pd.DataFrame(filas), ["pass", "rec", "rush", "td"], prox,
                 lambda pos, g: g["vol"].head(5).mean() >= (15 if pos == "QB" else 4))


if __name__ == "__main__":
    salida = {"updated": HOY.isoformat(), "errors": []}
    for liga, fn in (("NBA", nba), ("NFL", nfl)):
        try:
            salida[liga] = fn()
            print(liga, len(salida[liga]), "jugadores")
        except Exception as e:  # una liga con fallo no tumba la otra
            salida[liga] = []
            salida["errors"].append(f"{liga}: {e}")
            print("ERROR", liga, repr(e))
    if not salida["NBA"] and not salida["NFL"]:
        raise SystemExit("No se obtuvieron datos; se conserva la version publicada.")
    os.makedirs("sitio", exist_ok=True)
    with open("sitio/data.json", "w", encoding="utf-8") as f:
        json.dump(salida, f, ensure_ascii=False, separators=(",", ":"))
