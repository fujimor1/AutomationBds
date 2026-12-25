"""Dónde fue la detención, solo para Áncash, y sus coordenadas. Se distinguen dos cosas:

1) El sitio de la detención: si la noticia dice la calle o referencia, se toma esa coordenada.
2) Si no lo dice, la coordenada del lugar al que fueron llevados (DEPINCRI, comisaría, PNP...).
Solo si tampoco hay punto para la unidad se usa el habitual del distrito. 'origen' dice cuál fue.
"""
import collections
import csv
import re
from pathlib import Path

from ..dominio.frases import NOMBRE, extraer, recortar
from ..dominio.lugares import PENDIENTE, Lugares, clave, limpiar
from ..dominio.normalizar import legible
from .calles import Calles

ANCASH = "02"
UNIDAD = re.compile(
    r"\b(?i:(depincri|divincri|areincri|dirincri|divopus|gorex|dirmeamb|areandro|comisar[ií]a|terna|serenazgo|"
    r"pnp|polic[ií]a(?: nacional(?: del per[uú])?)?))\b"
    rf"(?: (?i:pnp|sectorial))?(?: (?i:de|del))?(?: (?i:la|el))?(?: ({NOMBRE}))?")
LLEVADOS = r"(?i)\b(trasladad|conducid|llevad|puest[oa]s? a disposici)\w*"
# A dónde se lleva a un detenido; PNP o "policía" a secas solo si no hay nada más preciso.
SEDES = ("depincri", "divincri", "areincri", "dirincri", "comisaria")
# Palabras que describen el sitio y que el catálogo no guarda en el nombre.
PREFIJO = r"(?i)^(sector|caser[ií]o|centro poblado|barrio|urbanizaci[oó]n|urb\.|anexo|asentamiento humano|paraje)\s+((de|del)\s+)?"


def tipo_unidad(texto: str) -> str:
    hallada = re.search(r"depincri|divincri|areincri|dirincri|divopus|gorex|dirmeamb|areandro|comisaria|terna|serenazgo|pnp|policia",
                        clave(texto))
    return ("pnp" if hallada.group() == "policia" else hallada.group()) if hallada else ""


def unidad_de(texto: str) -> tuple[str, str, str]:
    """(tipo, lugar que la acompaña, como está escrito) de la unidad a la que fueron llevados."""
    t = legible(texto)
    halladas = []
    for m in UNIDAD.finditer(t):
        tipo, nombre = tipo_unidad(m.group(1)), recortar(m.group(2) or "")
        llevados = re.search(LLEVADOS, t[max(0, m.start() - 70):m.start()])
        rango = 0 if llevados else 1 if tipo in SEDES else 3 if tipo == "pnp" else 2
        halladas.append((rango, not nombre, m.start(), tipo, nombre, f"{m.group(1)} {nombre}".strip()))
    return min(halladas)[3:] if halladas else ("", "", "")


def _punto_comun(puntos):
    if not puntos:
        return None
    return collections.Counter((round(a, 6), round(b, 6)) for a, b in puntos).most_common(1)[0][0]


class Ubicador:
    def __init__(self, datos: Path, historial=()):
        """historial: filas de Áncash de la BD como (distrito, autoridad, latitud, longitud)."""
        self.lugares = Lugares(datos / "ubigeo.csv")
        self.catalogo = collections.defaultdict(list)     # nombre -> [(ubigeo, lat, lon)]
        self.policiales = collections.defaultdict(list)   # ubigeo -> [(lat, lon)]
        self.calles = Calles(datos / "calles_ancash.json")
        self.sedes = []                                    # data/sedes_policiales.csv, mandan sobre la BD
        if (datos / "sedes_policiales.csv").exists():
            with (datos / "sedes_policiales.csv").open(encoding="utf-8-sig", newline="") as f:
                self.sedes = list(csv.DictReader(f))
        for archivo in ("referencias.csv", "lugares_ancash.csv"):
            with (datos / archivo).open(encoding="utf-8-sig", newline="") as f:
                for fila in csv.DictReader(f):
                    punto = (float(fila["latitud"]), float(fila["longitud"]))
                    if fila.get("clase") == "Infraestructura Policial":
                        self.policiales[fila["ubigeo"]].append(punto)
                    elif fila["tipo"] != "ruta":
                        self.catalogo[clave(fila["nombre"])].append((fila["ubigeo"], *punto))
        self.por_unidad, self.por_distrito = collections.defaultdict(list), collections.defaultdict(list)
        for distrito, autoridad, lat, lon in historial:
            self.por_distrito[clave(distrito)].append((lat, lon))
            if tipo := tipo_unidad(autoridad):
                self.por_unidad[tipo, clave(distrito)].append((lat, lon))

    def _claramente_fuera(self, limpio: str) -> bool:
        """Nombra otro departamento o provincia, y ese nombre no es además un sitio de Áncash.

        Un distrito de otra región no basta: "San Jacinto" o "Santo Domingo" también son sitios de Nepeña o Chimbote.
        """
        for nombre, contexto in self.lugares._menciones(limpio):
            opciones = self.lugares.nombres[nombre]
            if (contexto != "tramo" and not any(codigo.startswith(ANCASH) for _, codigo, _ in opciones)
                    and any(nivel != "distrito" for nivel, _, _ in opciones)
                    and not any(u.startswith(ANCASH) for u, _, _ in self.catalogo.get(nombre, []))):
                return True
        return False

    def _distritos(self):
        return (o for opciones in self.lugares.nombres.values() for o in opciones if o[0] == "distrito")

    def _codigo(self, provincia: str, distrito: str) -> str:
        for nombre, nivel in ((distrito, "distrito"), (provincia, "provincia")):
            for hallado, codigo, _ in self.lugares.nombres.get(clave(nombre), []):
                if hallado == nivel and codigo.startswith(ANCASH):
                    return codigo
        return ANCASH

    def _en_catalogo(self, nombres, codigo: str):
        for nombre in nombres:
            k = clave(nombre)
            if len(k) < 5 or k in self.lugares.nombres:
                continue
            puntos = [(a, b) for u, a, b in self.catalogo.get(k, []) if u.startswith(codigo)]
            # Si el nombre señala sitios separados (más de ~1 km) no se adivina.
            if puntos and max(a for a, _ in puntos) - min(a for a, _ in puntos) < .01 \
                    and max(b for _, b in puntos) - min(b for _, b in puntos) < .01:
                return nombre, puntos[0]
        return "", None

    def ubicar(self, texto: str) -> dict:
        limpio = limpiar(legible(texto))
        zona = self.lugares.reconocer(limpio)
        tipo, lugar_unidad, unidad = unidad_de(texto)
        # "DEPINCRI Chimbote": si la noticia no dice otro lugar, vale el de la unidad.
        if zona["en_ancash"] == PENDIENTE and lugar_unidad:
            zona = self.lugares.reconocer(f"distrito de {lugar_unidad}")
        if zona["en_ancash"] == "no" and not self._claramente_fuera(limpio):
            zona = dict(zona, en_ancash=PENDIENTE)
        # "comisaría de Alto Perú": el nombre de una sede conocida también dice dónde fue.
        if zona["en_ancash"] == PENDIENTE and lugar_unidad and (sede := self._por_nombre(lugar_unidad)):
            distrito = next((n for nivel, codigo, n in self._distritos() if codigo == sede["ubigeo"]), "")
            zona = self.lugares.reconocer(f"Áncash, distrito de {distrito}")
        r = dict(en_ancash=zona["en_ancash"], provincia="", distrito="", lugar="", unidad=unidad,
                 latitud=None, longitud=None, origen="")
        if zona["en_ancash"] != "si":
            return r
        for campo in ("provincia", "distrito"):
            r[campo] = "" if zona[campo] == PENDIENTE else zona[campo]
        if not r["distrito"] and lugar_unidad:
            otra = self.lugares.reconocer(f"Áncash, distrito de {lugar_unidad}")
            if otra["distrito"] != PENDIENTE and r["provincia"] in ("", otra["provincia"]):
                r["provincia"], r["distrito"] = otra["provincia"], otra["distrito"]
        pistas, nombres = extraer(limpio, set(self.lugares.nombres))
        r["lugar"] = pistas.get("lugar", "")
        codigo = self._codigo(r["provincia"], r["distrito"])
        punto = None
        if len(codigo) > 2:   # sin provincia ni distrito, un nombre suelto puede estar en cualquier parte
            punto = self._sitio(r, pistas, nombres, codigo)
        if not punto and tipo:
            punto = self._sede(tipo, lugar_unidad, r["distrito"])
            r["origen"] = "unidad a la que fueron llevados" if punto else ""
        if not punto:
            zona_bd = r["distrito"] or r["provincia"]
            if punto := _punto_comun(self.por_distrito.get(clave(zona_bd), [])):
                r["origen"] = "punto habitual del distrito" if r["distrito"] else "punto habitual de la provincia"
        if punto:
            r["latitud"], r["longitud"] = punto
        return r

    def _sitio(self, r, pistas, nombres, codigo):
        """Coordenada del sitio de la detención: cruce, lugar o calle que nombra la noticia."""
        # "avenida Pardo de Chimbote": el distrito no es parte del nombre de la calle.
        sin_zona = lambda v: re.sub(rf"(?i)[ ,]+(?:de|en) (?:{'|'.join(map(re.escape, filter(None, (r['distrito'], r['provincia'], 'Chimbote'))))})$", "", v)
        via, cruce = sin_zona(pistas.get("via", "")), sin_zona(pistas.get("cruce", ""))
        if via and cruce and (hallado := self.calles.cruce(codigo, via, cruce)):
            r["lugar"], r["origen"] = f"{via} con {cruce}", "calle de la detención"
            return hallado[:2]
        candidatos = [sin_zona(r["lugar"]), sin_zona(pistas.get("centro_poblado", "")), *nombres]
        candidatos += [re.sub(PREFIJO, "", c) for c in candidatos]
        nombre, punto = self._en_catalogo(candidatos, codigo)
        if punto:
            r["lugar"], r["origen"] = r["lugar"] or nombre, "referencia de la detención"
            return punto
        if via and (hallado := self.calles.calle(codigo, via)):
            r["lugar"], r["origen"] = r["lugar"] or via, "calle de la detención"
            return hallado[:2]
        return None

    def _sede(self, tipo, lugar_unidad, distrito):
        """Coordenada de la unidad: la del distrito que nombra ("DEPINCRI Chimbote") o el de la noticia."""
        # "comisaría San Pedro" es la de Chimbote, aunque también exista un distrito San Pedro.
        if (tipo == "comisaria" and lugar_unidad and clave(lugar_unidad) != clave(distrito)
                and (sede := self._por_nombre(lugar_unidad))):
            return float(sede["latitud"]), float(sede["longitud"])
        if lugar_unidad:
            propia = self.lugares.reconocer(f"Áncash, distrito de {lugar_unidad}")["distrito"]
            distrito = distrito if propia == PENDIENTE else propia
        if punto := self._sede_local(tipo, lugar_unidad, distrito):
            return punto
        if not distrito:
            return None
        punto = _punto_comun(self.por_unidad.get((tipo, clave(distrito)), []))
        codigo = self._codigo("", distrito)
        if not punto and tipo in ("comisaria", "pnp") and len(self.policiales.get(codigo, [])) == 1:
            punto = self.policiales[codigo][0]
        return punto

    def _sede_local(self, tipo, lugar_unidad, distrito):
        """Sede de data/sedes_policiales.csv. Orden: por su nombre, por tipo en el distrito y, como
        aproximación, la comisaría principal del distrito (la que lleva su nombre o la única)."""
        codigo = self._codigo("", distrito) if distrito else ""
        def punto(sede):
            return float(sede["latitud"]), float(sede["longitud"])

        if lugar_unidad and clave(lugar_unidad) != clave(distrito) and (sede := self._por_nombre(lugar_unidad)):
            return punto(sede)
        if len(codigo) != 6:
            return None
        aqui = [s for s in self.sedes if s["ubigeo"] == codigo]
        if tipo in ("depincri", "divincri", "areincri", "dirincri"):
            if investigacion := [s for s in aqui if s["tipo"] == "depincri"]:
                return punto(investigacion[0])
        comisarias = [s for s in aqui if s["tipo"] == "comisaria"]
        principal = [s for s in comisarias if clave(s["nombre"]) == clave(distrito)] or comisarias
        return punto(principal[0]) if len(principal) == 1 else None

    def _por_nombre(self, nombre):
        iguales = [s for s in self.sedes if s["tipo"] == "comisaria" and clave(s["nombre"]) == clave(nombre)]
        return iguales[0] if len(iguales) == 1 else None
