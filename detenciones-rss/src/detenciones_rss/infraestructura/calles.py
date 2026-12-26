"""Calles de Áncash descargadas de OpenStreetMap (ODbL): nombres parecidos y cruces."""
import json
from math import cos, floor, hypot, radians
from pathlib import Path

from comun.dominio.lugares import clave as normalizar

TIPOS = {"avenida": "avenida", "av": "avenida", "jiron": "jiron", "jr": "jiron", "calle": "calle",
         "pasaje": "pasaje", "psje": "pasaje", "via": "via", "prolongacion": "prolongacion",
         "malecon": "malecon", "alameda": "alameda", "carretera": "carretera"}
RELLENO = {"de", "del", "la", "las", "los", "el", "y", "e"}
CELDA = 0.005  # unos 550 m
CASI_CRUCE = 60  # metros: separadores y empalmes que no comparten punto


def partes(nombre: str) -> tuple[str, frozenset[str]]:
    palabras = normalizar(nombre).split()
    tipo = ""
    while palabras and palabras[0] in TIPOS:
        # Se consume siempre la palabra; manda el primer tipo ("Avenida Prolongación Grau").
        primero = TIPOS[palabras.pop(0)]
        tipo = tipo or primero
    return tipo, frozenset(p for p in palabras if p not in RELLENO)


def es_calle(nombre: str) -> bool:
    palabras = normalizar(nombre).split()
    return bool(palabras) and palabras[0] in TIPOS


def tramos(nodos: list) -> list[list]:
    """Separa los puntos en zonas que no se tocan entre sí."""
    celdas: dict[tuple, list] = {}
    for n in nodos:
        celdas.setdefault((floor(n[1] / CELDA), floor(n[2] / CELDA)), []).append(n)
    grupos = []
    while celdas:
        inicio = next(iter(celdas))
        grupo, cola = celdas.pop(inicio), [inicio]
        while cola:
            x, y = cola.pop()
            for vecina in [(x + i, y + j) for i in (-1, 0, 1) for j in (-1, 0, 1)]:
                if vecina in celdas:
                    grupo += celdas.pop(vecina)
                    cola.append(vecina)
        grupos.append(grupo)
    return grupos


def distancia(punto: list, desde: list, hasta: list) -> float:
    """Metros entre un punto y un tramo recto de calle."""
    escala = cos(radians(punto[1]))
    ax, ay = (desde[2] - punto[2]) * 111_000 * escala, (desde[1] - punto[1]) * 111_000
    dx, dy = (hasta[2] - desde[2]) * 111_000 * escala, (hasta[1] - desde[1]) * 111_000
    largo = dx * dx + dy * dy
    parte = max(0, min(1, -(ax * dx + ay * dy) / largo)) if largo else 0
    return hypot(ax + parte * dx, ay + parte * dy)


def central(nodos: list) -> list:
    """El punto de la propia calle más cercano al promedio."""
    lat = sum(n[1] for n in nodos) / len(nodos)
    lon = sum(n[2] for n in nodos) / len(nodos)
    return min(nodos, key=lambda n: (n[1] - lat) ** 2 + (n[2] - lon) ** 2)


class Calles:
    def __init__(self, ruta: Path | None):
        self.ruta = ruta
        self._vias = None

    @property
    def vias(self) -> list[tuple]:
        if self._vias is None:
            datos = (json.loads(self.ruta.read_text(encoding="utf-8"))
                     if self.ruta and self.ruta.exists() else [])
            self._vias = [(*partes(v["nombre"]), v) for v in datos]
        return self._vias

    def coincidencias(self, ubigeo: str, nombre: str) -> list[tuple[dict, list]]:
        """Vías de la jurisdicción con ese nombre; si no hay exactas, las que lo contienen."""
        tipo, buscado = partes(nombre)
        if not buscado or not any(len(p) > 3 for p in buscado):
            return []
        dentro = []
        for propio, palabras, via in self.vias:
            if buscado <= palabras and (nodos := [n for n in via["nodos"] if n[3].startswith(ubigeo)]):
                dentro.append((propio, palabras, via, nodos))
        elegidas = [d for d in dentro if d[1] == buscado]
        # Un nombre abreviado solo se completa si se conoce al menos la provincia.
        if not elegidas and len(ubigeo) >= 4 and len({d[1] for d in dentro}) == 1:
            elegidas = dentro
        if tipo and (mismo := [d for d in elegidas if d[0] == tipo]):
            elegidas = mismo
        return [(via, nodos) for _, _, via, nodos in elegidas]

    def calle(self, ubigeo: str, nombre: str) -> tuple[float, float, str] | None:
        halladas = self.coincidencias(ubigeo, nombre)
        zonas = tramos([n for _, nodos in halladas for n in nodos])
        if len(zonas) != 1:  # no existe, o hay homónimas en sitios distintos
            return None
        punto = central(zonas[0])
        via = next(v for v, nodos in halladas if punto in nodos)
        return punto[1], punto[2], f"https://www.openstreetmap.org/way/{via['id']}"

    def cruce(self, ubigeo: str, una: str, otra: str) -> tuple[float, float, str] | None:
        primeras = {n[0]: n for _, nodos in self.coincidencias(ubigeo, una) for n in nodos}
        comunes = {n[0]: n for _, nodos in self.coincidencias(ubigeo, otra) for n in nodos
                   if n[0] in primeras}
        if not comunes:
            comunes = self._casi_cruce(ubigeo, una, otra)
        zonas = tramos(list(comunes.values()))
        if len(zonas) != 1:
            return None
        punto = central(zonas[0])
        return punto[1], punto[2], f"https://www.openstreetmap.org/node/{punto[0]}"

    def _casi_cruce(self, ubigeo: str, una: str, otra: str) -> dict:
        """Puntos de una calle que casi tocan a la otra."""
        a, b = self.coincidencias(ubigeo, una), self.coincidencias(ubigeo, otra)
        cercanos = {}
        for primera, segunda in ((a, b), (b, a)):
            lados = [(x, y) for _, nodos in segunda for x, y in zip(nodos, nodos[1:])]
            for _, nodos in primera:
                for n in nodos:
                    if any(distancia(n, x, y) <= CASI_CRUCE for x, y in lados
                           if min(abs(n[1] - x[1]), abs(n[1] - y[1])) < 0.01):
                        cercanos[n[0]] = n
        return cercanos
