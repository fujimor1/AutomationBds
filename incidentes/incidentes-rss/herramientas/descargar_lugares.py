"""Descarga una sola vez los nombres de lugar de Áncash con sus coordenadas y distrito.

Fuentes gratuitas: nomenclátor del IGN, límites distritales de Osinergmin, OpenStreetMap
(ODbL, © colaboradores de OpenStreetMap) y los CSV de rutas del MTC ya extraídos.
Se vuelve a ejecutar solo para actualizar el catálogo.
"""
import csv
import json
import sys
import time
from collections import Counter
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

PROYECTO = Path(__file__).resolve().parents[1]
SALIDA = PROYECTO / "data" / "lugares_ancash.csv"
CALLES = PROYECTO / "data" / "calles_ancash.json"
RUTAS = PROYECTO.parent.parent / "Rutas" / "salida" / "rutas_ancash.csv"
IGN = "https://www.idep.gob.pe/geoportal/rest/services/SERVICIOS_IGN/TOPONIMIA_25K/MapServer/0/query"
LIMITES = ("https://gisem.osinergmin.gob.pe/serverosih/rest/services/"
           "Cartografia/LIMITES_DISTRITALES/MapServer/0/query")
OVERPASS = "https://overpass-api.de/api/interpreter"
CAMPOS = ["tipo", "clase", "nombre", "ubigeo", "latitud", "longitud", "fuente", "kilometro"]


def pedir(url, datos):
    peticion = Request(url, data=urlencode(datos).encode(), headers={"User-Agent": "IncidentesRSS/0.1"})
    for intento in range(6):
        try:
            with urlopen(peticion, timeout=180) as respuesta:
                return json.loads(respuesta.read(200_000_000))
        except (OSError, ValueError):
            if intento == 5:
                raise
            time.sleep(5 * (intento + 1))


def paginas(url, **datos):
    desde = 0
    while True:
        r = pedir(url, {**datos, "f": "json", "outSR": 4326, "resultOffset": desde})
        if "features" not in r:
            raise SystemExit(f"Respuesta inesperada de {url}: {str(r)[:200]}")
        yield from r["features"]
        desde += len(r["features"])
        if not r.get("exceededTransferLimit") or not r["features"]:
            return
        time.sleep(1)  # el servicio corta las descargas seguidas


def distritos():
    salida = []
    for f in paginas(LIMITES, where="UBIGEO LIKE '02%'", outFields="UBIGEO", returnGeometry="true"):
        anillos = f["geometry"]["rings"]
        xs = [x for a in anillos for x, _ in a]
        ys = [y for a in anillos for _, y in a]
        salida.append((str(f["attributes"]["UBIGEO"]).zfill(6), (min(xs), min(ys), max(xs), max(ys)), anillos))
    return salida


def distrito_de(lat, lon, limites):
    for codigo, (o, s, e, n), anillos in limites:
        if not (o <= lon <= e and s <= lat <= n):
            continue
        dentro = False
        for anillo in anillos:
            for (x1, y1), (x2, y2) in zip(anillo, anillo[1:]):
                if (y1 > lat) != (y2 > lat) and lon < x1 + (lat - y1) * (x2 - x1) / (y2 - y1):
                    dentro = not dentro
        if dentro:
            return codigo
    return ""


def del_ign():
    for f in paginas(IGN, where="UPPER(DEPARTAMENTO) IN ('ANCASH','ÁNCASH')",
                     outFields="RefName,Layer", returnGeometry="true", orderByFields="OBJECTID"):
        a, g = f["attributes"], f.get("geometry") or {}
        if a.get("RefName") and "y" in g:
            yield a.get("Layer") or "", a["RefName"], g["y"], g["x"], IGN.removesuffix("/query")


def de_osm():
    consulta = ('[out:json][timeout:150];area["ISO3166-2"="PE-ANC"]->.a;('
                'node["place"]["name"](area.a);'
                'way["highway"]["bridge"]["name"](area.a);'
                'way["bridge:name"](area.a);'
                'way["highway"~"^(primary|secondary|tertiary|residential|trunk)$"]["name"](area.a);'
                'nwr["amenity"~"^(bus_station|marketplace)$"]["name"](area.a);'
                ');out center;')
    for e in pedir(OVERPASS, {"data": consulta})["elements"]:
        t, centro = e.get("tags", {}), e.get("center", e)
        nombre = t.get("bridge:name") or t.get("name")
        if not nombre or "lat" not in centro:
            continue
        clase = ("centro poblado" if "place" in t else "puente" if "bridge" in t or "bridge:name" in t
                 else "calle" if "highway" in t else "equipamiento")
        yield clase, nombre, centro["lat"], centro["lon"], f"https://www.openstreetmap.org/{e['type']}/{e['id']}"


def de_rutas():
    if not RUTAS.exists():
        return
    with RUTAS.open(encoding="utf-8-sig", newline="") as archivo:
        for f in csv.DictReader(archivo):
            if f["avisos"] or not f["latitud"] or len(f["ubigeo"]) != 6:
                continue
            fuente = f"{f['archivo']} p.{f['pagina']} (MTC, sin revisar)"
            if f["tipo"] == "poste_km" and f["km_poste"].isdigit():
                yield dict(tipo="ruta", clase="poste", nombre=f["ruta"], ubigeo=f["ubigeo"],
                           latitud=f["latitud"], longitud=f["longitud"], fuente=fuente,
                           kilometro=f["km_poste"])
            elif f["tipo"] in ("puente", "ponton", "centro_poblado", "peaje", "tunel") and f["descripcion"]:
                clase = "centro poblado" if f["tipo"] == "centro_poblado" else f["tipo"]
                yield dict(tipo="toponimo", clase=clase, nombre=f["descripcion"], ubigeo=f["ubigeo"],
                           latitud=f["latitud"], longitud=f["longitud"], fuente=fuente, kilometro="")


def descargar_calles(limites):
    """Trazado de las calles con nombre: dos calles se cruzan donde comparten un nodo."""
    consulta = ('[out:json][timeout:170];area["ISO3166-2"="PE-ANC"]->.a;'
                'way["highway"]["name"](area.a);out body geom;')
    respuesta = pedir(OVERPASS, {"data": consulta})
    if "remark" in respuesta:
        raise OSError(respuesta["remark"])
    zonas, calles = {}, []
    for via in respuesta["elements"]:
        nodos = []
        for numero, punto in zip(via.get("nodes", []), via.get("geometry", [])):
            if numero not in zonas:
                zonas[numero] = distrito_de(punto["lat"], punto["lon"], limites)
            if zonas[numero]:
                nodos.append([numero, round(punto["lat"], 6), round(punto["lon"], 6), zonas[numero]])
        if nodos:
            calles.append({"id": via["id"], "nombre": via["tags"]["name"], "nodos": nodos})
    if not calles:
        raise OSError("sin calles")
    temporal = CALLES.with_suffix(".tmp")
    temporal.write_text(json.dumps(calles, ensure_ascii=False), encoding="utf-8")
    temporal.replace(CALLES)
    print("Calles:", len(calles), "->", CALLES, flush=True)


def main():
    if "--solo-calles" in sys.argv:
        descargar_calles(distritos())
        return
    limites = distritos()
    print("Distritos con límites:", len(limites), flush=True)
    descargar_calles(limites)
    filas, conteo, incompletas = [], Counter(), []
    for etiqueta, origen in (("IGN", del_ign), ("OpenStreetMap", de_osm)):
        try:
            for clase, nombre, lat, lon, fuente in origen():
                if codigo := distrito_de(lat, lon, limites):
                    filas.append(dict(tipo="toponimo", clase=clase, nombre=" ".join(nombre.split()),
                                      ubigeo=codigo, latitud=round(lat, 6), longitud=round(lon, 6),
                                      fuente=fuente, kilometro=""))
                    conteo[etiqueta] += 1
        except OSError as error:
            print(f"{etiqueta} no respondió: {error}", flush=True)
            incompletas.append(etiqueta)
        print(etiqueta, conteo[etiqueta], flush=True)
    for fila in de_rutas():
        filas.append(fila)
        conteo["rutas " + fila["tipo"]] += 1
    if not conteo["IGN"]:
        raise SystemExit("Sin datos del IGN: no se reemplaza el catálogo")
    if incompletas:
        print("AVISO: descarga incompleta de", ", ".join(incompletas))
    temporal = SALIDA.with_suffix(".tmp")
    with temporal.open("w", encoding="utf-8-sig", newline="") as archivo:
        escritor = csv.DictWriter(archivo, CAMPOS)
        escritor.writeheader()
        escritor.writerows(filas)
    temporal.replace(SALIDA)
    print(dict(conteo), "->", SALIDA)


if __name__ == "__main__":
    main()
