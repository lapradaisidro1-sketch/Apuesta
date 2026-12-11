"""Se ejecuta al final: pone lineas y momios reales (PropLine) en sitio/data.json."""
import json, os, unicodedata, datetime as dt, urllib.request, urllib.parse

BASE = "https://api.prop-line.com/v1/sports"
ZONA = dt.timezone(dt.timedelta(hours=-7))
CASAS = ["draftkings", "fanduel", "betmgm", "pinnacle", "bovada", "betonlineag"]  # orden de preferencia
LIGAS = {
    "NBA": ("basketball_nba", {"player_points": "pts", "player_rebounds": "reb", "player_assists": "ast",
                               "player_threes": "tpm", "player_points_rebounds_assists": "pra"}),
    "NFL": ("football_nfl", {"player_pass_yds": "pass", "player_receptions": "rec", "player_rush_yds": "rush"}),
    "NHL": ("hockey_nhl", {"player_goals": "g", "player_assists": "as", "player_points": "pt",
                           "player_shots_on_goal": "sog"}),
}
CAMBIOS = [
    ("props:p.props.map(x=>({...x,over:-110,under:-110}))", "props:p.props.map(x=>({over:-110,under:-110,...x}))"),
    ('<span class="mu">línea de referencia, momio supuesto</span>',
     '<span class="mu">${pr.book?\'momio real · \'+pr.book:\'línea de referencia, momio supuesto\'}</span>'),
    ("${pr.custom&&c.line===pr.line?'':', supuesto o estimado'}",
     "${(pr.custom||pr.book)&&c.line===pr.line?(pr.custom?'':', real de '+pr.book):', supuesto o estimado'}"),
    ("||y.h.n-x.h.n);", "||y.h.n-x.h.n);list.sort((x,y)=>!!y.pr.book-!!x.pr.book);"),
    ("Líneas y momios NO son de casas de apuestas.", "${j.momios||'Líneas y momios NO son de casas de apuestas.'}"),
]


def limpio(nombre):
    t = unicodedata.normalize("NFKD", nombre).encode("ascii", "ignore").decode().lower()
    partes = "".join(c for c in t if c.isalnum() or c == " ").split()
    return " ".join(p for p in partes if p not in ("jr", "sr", "ii", "iii", "iv"))


def pedir(ruta, clave, **params):
    url = f"{BASE}/{ruta}" + ("?" + urllib.parse.urlencode(params) if params else "")
    req = urllib.request.Request(url, headers={"X-API-Key": clave, "User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.load(r)


def lineas(evento, mapa):
    """Devuelve {(jugador, mercado): {line, over, under, book}} usando la casa preferida."""
    casas = {b["key"]: b for b in evento.get("bookmakers", [])}
    salida = {}
    for llave in CASAS:
        casa = casas.get(llave)
        if not casa:
            continue
        for m in casa.get("markets", []):
            if m.get("key") not in mapa or m.get("line_type", "main") != "main":
                continue
            pares = {}
            for o in m.get("outcomes", []):
                lado = str(o.get("name", "")).lower()
                if lado in ("over", "under") and o.get("point") is not None and o.get("description"):
                    pares.setdefault((limpio(o["description"]), o["point"]), {})[lado] = o.get("price")
            for (jugador, punto), p in pares.items():
                if all(isinstance(p.get(k), (int, float)) and abs(p[k]) >= 100 for k in ("over", "under")):
                    k = (jugador, mapa[m["key"]])
                    nom = casa.get("title", llave)
                    e = salida.setdefault(k, {"line": punto, "over": round(p["over"]), "under": round(p["under"]),
                                              "book": nom, "books": []})
                    e["books"].append({"book": nom, "line": punto, "over": round(p["over"]), "under": round(p["under"])})
    return salida


def movimiento(datos):
    """Compara con la apertura del dia (datos/lineas.json, que el flujo guarda en el repo)."""
    ruta = "datos/lineas.json"
    try:
        with open(ruta, encoding="utf-8") as f:
            ant = json.load(f)
    except Exception:
        ant = {}
    hoy = dt.datetime.now(ZONA).strftime("%Y-%m-%d")
    nuevo = {}
    for liga in LIGAS:
        for p in datos.get(liga, []):
            for x in p["props"]:
                if "book" not in x:
                    continue
                k = f"{liga}|{p['id']}|{x['m']}"
                a = ant.get(k)
                ap = a if a and a["d"] == hoy else {"d": hoy, "line": x["line"], "over": x["over"], "under": x["under"]}
                nuevo[k] = ap
                if (ap["line"], ap["over"], ap["under"]) != (x["line"], x["over"], x["under"]):
                    x["mov"] = {"line": ap["line"], "over": ap["over"], "under": ap["under"]}
    os.makedirs("datos", exist_ok=True)
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(nuevo, f, separators=(",", ":"))


def main():
    clave = os.environ.get("PROPLINE_API_KEY", "").strip()
    if not clave:
        print("Sin clave PROPLINE_API_KEY: se dejan las lineas de referencia.")
        return
    with open("sitio/data.json", encoding="utf-8") as f:
        datos = json.load(f)
    total = 0
    for liga, (deporte, mapa) in LIGAS.items():
        jugadores = {limpio(p["name"]): p for p in datos.get(liga, [])}
        if not jugadores:
            continue
        try:
            eventos = pedir(f"{deporte}/events", clave)
        except Exception as ex:
            print("ERROR", liga, ex)
            continue
        fechas = {p["time"][:5] for p in jugadores.values()}
        puestos = 0
        for e in eventos:
            try:
                inicio = dt.datetime.fromisoformat(e["commence_time"].replace("Z", "+00:00")).astimezone(ZONA)
                if inicio < dt.datetime.now(ZONA) or inicio.strftime("%d/%m") not in fechas:
                    continue
                odds = pedir(f"{deporte}/events/{e['id']}/odds", clave, markets=",".join(mapa))
            except Exception as ex:
                print("  aviso", liga, e.get("id"), ex)
                continue
            for (nombre, m), real in lineas(odds, mapa).items():
                p = jugadores.get(nombre)
                if not p or p["time"][:5] != inicio.strftime("%d/%m"):
                    continue
                prop = next((x for x in p["props"] if x["m"] == m), None)
                if prop:
                    prop.update(real)
                    puestos += 1
        print(liga, puestos, "lineas reales")
        total += puestos
    if total:
        hora = dt.datetime.now(ZONA).strftime("%H:%M")
        datos["momios"] = f"{total} líneas con momio real, tomadas a las {hora}. El resto es supuesto."
    movimiento(datos)
    with open("sitio/data.json", "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, separators=(",", ":"))
    with open("sitio/index.html", encoding="utf-8") as f:
        html = f.read()
    for antes, despues in CAMBIOS:
        if antes not in html:
            print("AVISO: no se encontro", antes)
        html = html.replace(antes, despues, 1)
    with open("sitio/index.html", "w", encoding="utf-8") as f:
        f.write(html)


if __name__ == "__main__":
    try:
        main()
    except Exception as ex:  # los momios nunca deben impedir publicar la pagina
        print("ERROR momios:", repr(ex))
