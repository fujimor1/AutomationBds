"""Arma data/sedes_policiales.csv (una vez; después todo se consulta en local).

Fuentes: data/osm_policia.json (amenity=police en Áncash, © colaboradores de OpenStreetMap, ODbL) y
las direcciones de MANUALES, ubicadas con el catálogo de calles. El distrito se toma del lugar
conocido más cercano: confirma los puntos que estén junto a un límite.
"""
import csv
import json
import re
import sys
from pathlib import Path

PROYECTO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROYECTO / "src"))

from detenciones_rss.dominio.lugares import clave  # noqa: E402
from detenciones_rss.infraestructura.calles import Calles  # noqa: E402

DATOS = PROYECTO / "data"
PRONTUARIO = ("https://cdn.www.gob.pe/uploads/document/file/7917029/"
              "6664107-prontuario-telefonico-de-las-comisarias-de-la-regpol-ancash.pdf")
# nombre | distrito | calle de la dirección ("plaza" = plaza de armas; vacío = sin calle utilizable)
COMISARIAS = """
Huaraz|Huaraz|jiron Sucre
Familia Huaraz|Huaraz|jiron Enrique Palacios
Monterrey|Independencia|
Tacllan|Huaraz|
San Gerónimo|Huaraz|avenida Bolognesi
Bolognesi Chiquian|Chiquian|jiron Comercio
Aija|Aija|avenida Tupac Amaru
Tarica|Tarica|avenida Amancaes
Pira|Pira|plaza
Chasquitambo|Colquioc|
Cajacay|Cajacay|
Huallanca Churcos|Huallanca|jiron Lima
Huanzala|Huallanca|
Recuay|Recuay|jiron La Soledad
Catac|Catac|avenida 31 de Mayo
Yanama|Yanama|plaza
Anta|Anta|plaza
Marca|Marca|jiron Ramon Zavala
Cotaparaco|Cotaparaco|jiron Salaverry
Marcara|Marcara|plaza
Yungay|Yungay|avenida Arias Graziani
Mancos|Mancos|
Ocros|Ocros|plaza
Caraz|Caraz|avenida 20 de Enero
Rajan|San Cristóbal de Raján|jiron Comercio
Huaylas|Huaylas|plaza
Cañón del Pato|Huallanca|avenida 14 de Abril
Corongo|Corongo|plaza
La Pampa|Corongo|avenida Rivasplata
Huari|Huari|jiron Ancash
Chavín|Chavin de Huantar|avenida 17 de Enero
San Marcos|San Marcos|plaza
Huaytuna|Masin|
Pomabamba|Pomabamba|
Piscobamba|Piscobamba|plaza
Llamellín|Llamellin|jiron Marañón
Yauya|Yauya|
Sihuas|Sihuas|plaza
Chimbote|Chimbote|plaza
Familia Chimbote|Chimbote|avenida Jose Pardo
21 de Abril|Chimbote|avenida Enrique Meiggs
La Libertad|Chimbote|jiron Moquegua
Alto Perú|Chimbote|jiron Alamos
San Pedro|Chimbote|jiron Independencia
Villa María|Nuevo Chimbote|avenida Pacifico
Buenos Aires|Nuevo Chimbote|
Pamparomas|Pamparomas|calle Hipolito Unanue
Nepeña|Nepeña|avenida Ramon Castilla
San Jacinto|Nepeña|
Moro|Moro|avenida Independencia
Samanco|Samanco|
Huarmey|Huarmey|avenida Alberto Reyes
Casma|Casma|avenida Magdalena
Yautan|Yautan|avenida Casma
Quillo|Quillo|plaza
Santa|Santa|jiron Ucayali
Coishco|Coishco|
Mácate|Macate|jiron Leoncio Prado
Chuquicara|Macate|
Conchucos|Conchucos|plaza
Cabana|Cabana|plaza
Pampas|Pampas|jiron Callao
Pallasca|Pallasca|avenida San Juan
Tauca|Tauca|plaza
"""
# Unidades de investigación: (nombre, distrito, calle, dirección publicada, fuente)
INVESTIGACION = [
    ("DEPINCRI Chimbote", "Chimbote", "jiron Ladislao Espinar", "Jr. Ladislao Espinar 120",
     "https://www.munisanta.gob.pe/chimbote/TRANSPARENCIA/2025/COPROSEC/DIRECTORIOAUTORIDADESCOPROSECJUNIO.pdf"),
    ("DEPINCRI Huaraz", "Huaraz", "jiron San Martin", "Jr. San Martín 754 (directorio de terceros)",
     "https://pe.worldorgs.com/catalogar/huaraz/oficina"),
]
EXCLUIR = r"serenazgo|control churup|quilcayhuanca|ishinca|respeta|caseta"


def main():
    def leer(nombre):
        with (DATOS / nombre).open(encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))

    distritos = {clave(r["distrito"]): r["ubigeo"] for r in leer("ubigeo.csv") if r["ubigeo"].startswith("02")}
    conocidos = leer("lugares_ancash.csv")
    osm = []
    for e in json.loads((DATOS / "osm_policia.json").read_text(encoding="utf-8"))["elements"]:
        nombre = e.get("tags", {}).get("name") or ""
        if not nombre or re.search(EXCLUIR, clave(nombre)):
            continue
        punto = e.get("center", e)
        cerca = min(conocidos, key=lambda c: (float(c["latitud"]) - punto["lat"]) ** 2
                    + (float(c["longitud"]) - punto["lon"]) ** 2)
        osm.append((nombre, cerca["ubigeo"], punto["lat"], punto["lon"],
                    f"https://www.openstreetmap.org/{e['type']}/{e['id']}"))
    calles = Calles(DATOS / "calles_ancash.json")
    filas, sin_punto = [], []

    def agregar(tipo, nombre, ubigeo, punto, precision, fuente):
        filas.append([tipo, nombre, ubigeo, round(punto[0], 6), round(punto[1], 6), precision, fuente])

    for linea in COMISARIAS.strip().splitlines():
        nombre, distrito, calle = linea.split("|")
        ubigeo = distritos.get(clave(distrito))
        if not ubigeo:
            sin_punto.append(f"{nombre} (distrito {distrito} no está en el catálogo)")
            continue
        del_distrito = [o for o in osm if o[1] == ubigeo]
        mismo = [o for o in del_distrito if re.search(rf"\b{clave(nombre)}\b", clave(o[0]))]
        plazas = [c for c in conocidos if c["ubigeo"] == ubigeo and clave(c["nombre"]).startswith("plaza de armas")]
        if len(mismo) == 1:
            agregar("comisaria", nombre, ubigeo, mismo[0][2:4], "punto de la comisaría", mismo[0][4])
        elif calle == "plaza" and plazas:
            agregar("comisaria", nombre, ubigeo, (float(plazas[0]["latitud"]), float(plazas[0]["longitud"])),
                    "plaza de armas", PRONTUARIO)
        elif calle not in ("", "plaza") and (hallado := calles.calle(ubigeo, calle)):
            agregar("comisaria", nombre, ubigeo, hallado[:2], "calle (no el número)", PRONTUARIO)
        elif len(del_distrito) == 1:
            agregar("comisaria", nombre, ubigeo, del_distrito[0][2:4], "única sede del distrito en OSM",
                    del_distrito[0][4])
        else:
            sin_punto.append(nombre)
    for nombre, distrito, calle, direccion, fuente in INVESTIGACION:
        if hallado := calles.calle(distritos[clave(distrito)], calle):
            agregar("depincri", nombre, distritos[clave(distrito)], hallado[:2],
                    f"calle (no el número): {direccion}", fuente)
        else:
            sin_punto.append(nombre)
    with (DATOS / "sedes_policiales.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["tipo", "nombre", "ubigeo", "latitud", "longitud", "precision", "fuente"])
        w.writerows(sorted(filas, key=lambda r: (r[2], r[1])))
    print(f"{len(filas)} sedes guardadas; sin punto ({len(sin_punto)}): {', '.join(sin_punto)}")


if __name__ == "__main__":
    main()
