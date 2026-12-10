"""Se ejecuta despues de actualizar.py: crea sitio/equipos.json, agrega NHL a data.json y enlaza la pagina."""
import json, math, time, datetime as dt, urllib.request, urllib.parse

ESPN = "https://site.api.espn.com/apis/site/v2/sports/{}/scoreboard?dates={}&limit=1000"
NHL = "https://api.nhle.com/stats/rest/en/skater/summary"
LIGAS = {"Liga MX": "soccer/mex.1", "Premier": "soccer/eng.1", "LaLiga": "soccer/esp.1",
         "NBA": "basketball/nba", "NFL": "football/nfl", "NHL": "hockey/nhl"}
ZONA = dt.timezone(dt.timedelta(hours=-7))
HOY = dt.datetime.now(ZONA).date()
ABREV = {"TB": "TBL", "NJ": "NJD", "LA": "LAK", "SJ": "SJS", "UTAH": "UTA"}  # ESPN -> NHL


def bajar(url):
    for intento in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=40) as r:
                return json.load(r)
        except Exception:
            if intento == 2:
                raise
            time.sleep(3)


def meses(atras=15, adelante=1):
    base = HOY.year * 12 + HOY.month - 1
    return [f"{m // 12}{m % 12 + 1:02d}" for m in range(base - atras, base + adelante + 1)]


def numero(x):
    try:
        return int(float(x))
    except (TypeError, ValueError):
        return None


def liga(ruta):
    eventos, fallos = {}, 0
    for mes in meses():
        try:
            for e in bajar(ESPN.format(ruta, mes)).get("events", []):
                eventos[e["id"]] = e
        except Exception as ex:
            fallos += 1
            print("  aviso", ruta, mes, ex)
    if not eventos:
        raise RuntimeError(f"sin eventos ({fallos} meses con error)")
    equipos, proximos, temporada = {}, [], 0
    for e in sorted(eventos.values(), key=lambda x: x["date"]):
        if not ruta.startswith("soccer") and e.get("season", {}).get("type") not in (2, 3, 5):
            continue  # sin pretemporada ni juego de estrellas
        comp = e["competitions"][0]
        lados = {c["homeAway"]: c for c in comp["competitors"]}
        if set(lados) != {"home", "away"}:
            continue
        inicio = dt.datetime.fromisoformat(e["date"].replace("Z", "+00:00")).astimezone(ZONA)
        estado = e["status"]["type"]
        nom = {k: v["team"].get("abbreviation", v["team"].get("displayName")) for k, v in lados.items()}
        if estado.get("state") == "pre" and HOY <= inicio.date() <= HOY + dt.timedelta(days=8):
            proximos.append({"home": nom["home"], "away": nom["away"], "time": inicio.strftime("%d/%m %H:%M")})
        if not estado.get("completed"):
            continue
        anio = e.get("season", {}).get("year", inicio.year)
        temporada = max(temporada, anio)
        est = {k: {s["name"]: s.get("displayValue") for s in v.get("statistics", [])} for k, v in lados.items()}
        for yo, otro in (("home", "away"), ("away", "home")):
            f, a = numero(lados[yo].get("score")), numero(lados[otro].get("score"))
            if f is None or a is None:
                continue
            j = {"d": inicio.date().isoformat(), "opp": nom[otro], "home": yo == "home", "f": f, "a": a, "y": anio}
            for clave, campo in (("c", "wonCorners"), ("s", "shotsOnTarget")):
                x, y = numero(est[yo].get(campo)), numero(est[otro].get(campo))
                if x is not None and y is not None:
                    j[clave], j[clave + "a"] = x, y
            t = equipos.setdefault(nom[yo], {"name": lados[yo]["team"].get("displayName", nom[yo]), "log": []})
            t["log"].append(j)
    for t in equipos.values():
        for j in t["log"]:
            j["cur"] = j.pop("y") == temporada
        t["log"] = t["log"][::-1][:50]
    return {"teams": equipos, "next": sorted(proximos, key=lambda p: (p["time"][3:5], p["time"]))}


def filas_nhl():
    inicio = HOY.year if HOY.month >= 9 else HOY.year - 1
    filas = []
    for anio in (inicio - 1, inicio):
        for mes in (10, 11, 12, 1, 2, 3, 4):
            a = anio if mes >= 10 else anio + 1
            desde = dt.date(a, mes, 1)
            if desde > HOY:
                continue
            hasta = (desde + dt.timedelta(days=32)).replace(day=1)
            filtro = f'seasonId={anio}{anio + 1} and gameTypeId=2 and gameDate>="{desde}" and gameDate<"{hasta}"'
            n = 0
            while True:
                q = urllib.parse.urlencode({"isGame": "true", "isAggregate": "false", "start": n, "limit": 100,
                                            "sort": '[{"property":"gameId"},{"property":"playerId"}]',
                                            "cayenneExp": filtro})
                r = bajar(f"{NHL}?{q}")
                for x in r["data"]:
                    x["cur"] = anio == inicio
                filas += r["data"]
                n += len(r["data"])
                if not r["data"] or n >= r.get("total", 0):
                    break
    return filas


def jugadores_nhl(proximos):
    prox = {}
    for p in proximos:
        h, v = ABREV.get(p["home"], p["home"]), ABREV.get(p["away"], p["away"])
        prox.setdefault(h, {"opp": v, "home": True, "time": p["time"]})
        prox.setdefault(v, {"opp": h, "home": False, "time": p["time"]})
    por_jugador, permitido = {}, {}
    mercados = ["g", "as", "pt", "sog"]
    for x in filas_nhl():
        pos = "D" if x.get("positionCode") == "D" else "F"
        j = {"date": x["gameDate"][:10], "opp": x["opponentTeamAbbrev"], "home": x["homeRoad"] == "H",
             "cur": x["cur"], "min": round((x.get("timeOnIcePerGame") or 0) / 60), "vol": x.get("shots") or 0,
             "g": x.get("goals") or 0, "as": x.get("assists") or 0, "pt": x.get("points") or 0, "sog": x.get("shots") or 0}
        p = por_jugador.setdefault(x["playerId"], {"name": x["skaterFullName"], "pos": pos, "log": []})
        p["log"].append((j, x["teamAbbrev"]))
        if x["cur"]:
            dia = permitido.setdefault((j["opp"], pos), {}).setdefault(j["date"], dict.fromkeys(mercados, 0))
            for m in mercados:
                dia[m] += j[m]
    prom = {k: {m: sum(d[m] for d in v.values()) / len(v) for m in mercados} for k, v in permitido.items()}
    salida = []
    for pid, p in por_jugador.items():
        juegos = sorted(p["log"], key=lambda t: t[0]["date"], reverse=True)
        equipo = juegos[0][1]
        actual = [j for j, _ in juegos if j["cur"]]
        if len(actual) < 3 or equipo not in prox or sum(j["min"] for j in actual[:10]) / len(actual[:10]) < 12:
            continue
        sig, pos = prox[equipo], p["pos"]
        props, dvp = [], {}
        for m in mercados:
            media = (sum(j[m] for j in actual[:10]) / len(actual[:10]) + sum(j[m] for j in actual) / len(actual)) / 2
            if media < 0.15:
                continue
            props.append({"m": m, "line": math.floor(media) + 0.5})
            rivales = sorted(v[m] for k, v in prom.items() if k[1] == pos)
            mio = prom.get((sig["opp"], pos))
            if mio and sum(rivales) > 0:
                dvp[m] = {"rank": rivales.index(mio[m]) + 1, "of": len(rivales), "allowed": mio[m],
                          "avg": sum(rivales) / len(rivales)}
        if props:
            log = [j for j, _ in juegos]
            log = log[:max(40, len(actual))] + [j for j in log[max(40, len(actual)):] if j["opp"] == sig["opp"]][:10]
            salida.append({"id": str(pid), "name": p["name"], "pos": pos, "team": equipo, "opp": sig["opp"],
                           "home": sig["home"], "time": sig["time"], "props": props, "dvp": dvp, "log": log})
    return salida


CAMBIOS = [  # agrega NHL a la pagina de jugadores sin tener que volver a subirla
    ("NFL:{players:[]}};", "NFL:{players:[]},NHL:{players:[]}};"),
    ("for(const lg of ['NBA','NFL'])db[lg]={players:j[lg].map(", "for(const lg of ['NBA','NFL','NHL'])db[lg]={players:(j[lg]||[]).map("),
    ("$('leagues').innerHTML=['NBA','NFL']", "$('leagues').innerHTML=['NBA','NFL','NHL']"),
    ("NFL:['pass','rec','rush','td']};", "NFL:['pass','rec','rush','td'],NHL:['g','as','pt','sog']};\nObject.assign(NAMES,{g:'Goles',as:'Asistencias',pt:'Puntos',sog:'Tiros a puerta'});"),
    ("if(m==='td'||m==='tpm')", "if(['td','tpm','g','as','pt','sog'].includes(m))"),
    ("const vol=state.lg==='NBA'?", "const vol=state.lg==='NHL'?'Tiros a puerta':state.lg==='NBA'?"),
    ("${state.lg==='NBA'?'Minutos':'Partidos'}", "${state.lg!=='NFL'?'Minutos':'Partidos'}"),
    ("${state.lg==='NBA'?f1(", "${state.lg!=='NFL'?f1("),
    ('<b style="font-size:18px">Prop<span class="g">Lab</span></b>',
     '<b style="font-size:18px">Prop<span class="g">Lab</span></b><a href="equipos.html" style="color:var(--g)">Equipos →</a>'),
]


def main():
    datos = {"updated": HOY.isoformat(), "errors": [], "leagues": {}}
    for nombre, ruta in LIGAS.items():
        try:
            datos["leagues"][nombre] = liga(ruta)
            print(nombre, len(datos["leagues"][nombre]["teams"]), "equipos")
        except Exception as ex:
            datos["errors"].append(f"{nombre}: {ex}")
            print("ERROR", nombre, repr(ex))
    with open("sitio/equipos.json", "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, separators=(",", ":"))

    with open("sitio/data.json", encoding="utf-8") as f:
        jug = json.load(f)
    try:
        jug["NHL"] = jugadores_nhl(datos["leagues"]["NHL"]["next"])
        print("NHL", len(jug["NHL"]), "jugadores")
    except Exception as ex:
        jug["NHL"] = []
        jug["errors"].append(f"NHL: {ex}")
        print("ERROR jugadores NHL", repr(ex))
    with open("sitio/data.json", "w", encoding="utf-8") as f:
        json.dump(jug, f, ensure_ascii=False, separators=(",", ":"))

    with open("sitio/index.html", encoding="utf-8") as f:
        html = f.read()
    for antes, despues in CAMBIOS:
        if antes not in html:
            print("AVISO: no se encontro", antes)
        html = html.replace(antes, despues, 1)
    with open("sitio/index.html", "w", encoding="utf-8") as f:
        f.write(html)


if __name__ == "__main__":
    main()
