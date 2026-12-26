"""Dónde fue la protesta (no de dónde vienen quienes protestan) y su coordenada."""
import collections
import csv
import re
import statistics
from pathlib import Path

from ..dominio.frases import DESTINO, NOMBRE, extraer, recortar
from ..dominio.lugares import PENDIENTE, Lugares, clave
from comun.dominio.normalizar import legible
from . import bd

ANCASH = "02"
# "protestan en Chimbote", "llegaron hasta la ciudad de Huaraz", "se moviliza en Huaraz".
SITIO = re.compile(
    r"(?i:protest\w*|plant[oó]n\w*|moviliz\w*|marcha\w*|paro|huelga|bloque\w*|lleg\w*|concentra\w*)\b(?:[^\w.!?]+\w+){0,7}?[^\w.!?]+"
    r"(?i:en|hasta|hacia)[^\w.!?]+(?:(?i:el|la|los|las|de|del|distrito|ciudad|provincia|plaza|armas|calles|principales|centro)[^\w.!?]+)*"
    rf"#?({NOMBRE})")
# Sedes que dicen la ciudad cuando la noticia no la nombra.
SEDES = {r"\bunasam\b|santiago antunez de mayolo": "Huaraz", r"\bgore\b|gobierno regional": "Huaraz",
         r"\bsider ?peru\b": "Chimbote", r"universidad nacional del santa": "Nuevo Chimbote"}
# La mina está en San Marcos, aunque la página que lo publica sea de Huaraz o de Huari.
MINA = r"trabajadores de (la )?(\w+ ){0,3}antamina\b.*\b(paro|planton|huelga)|campamento (minero )?(de )?yanacancha"
# Primero el sitio donde están; la entidad a la que reclaman, solo si no dicen otro.
DELANTE = r"(?:frente (?:a la|al|a)|frontis (?:de la|del|de)|exteriores (?:de la|del|de)|afueras (?:de la|del|de)|puertas (?:de la|del|de)|protest\w+ en (?:la|el))"
LUGARES = (r"plaza de armas|gobierno regional|gore|municipalidad(?: provincial| distrital)?|banco de la naci[oó]n|"
           r"hospital(?: la caleta| regional| v[ií]ctor ramos guardia)?|corte superior de justicia|poder judicial|ministerio p[uú]blico|"
           r"fiscal[ií]a|ugel|unasam|universidad nacional del santa|eps chav[ií]n|seda ?chimbote|comisar[ií]a|direcci[oó]n regional de \w+|"
           r"panamericana norte|minera antamina|sider ?per[uú]|essalud|odpe|terminal pesquero")
# "Municipalidad" sin apellido o "GORE" se buscan igual en el historial de la BD.
IGUALES = {"gore": "gobierno regional", "gobierno regional de ancash": "gobierno regional", "gore ancash": "gobierno regional",
           "gobierno regional ancash": "gobierno regional"}


class Ubicador:
    def __init__(self, datos: Path, historial=()):
        self.lugares = Lugares(datos / "ubigeo.csv")
        self.catalogo = collections.defaultdict(list)
        self.centros = {}
        for archivo in ("referencias.csv", "lugares_ancash.csv"):
            with (datos / archivo).open(encoding="utf-8-sig", newline="") as f:
                for fila in csv.DictReader(f):
                    punto = (float(fila["latitud"]), float(fila["longitud"]))
                    if fila["tipo"] == "administrativo":
                        self.centros.setdefault(fila["ubigeo"], punto)
                    elif fila["tipo"] != "ruta":
                        self.catalogo[clave(fila["nombre"])].append((fila["ubigeo"], *punto))
        self.usados = collections.defaultdict(list)   # (distrito, lugar) -> puntos que ya usaron en la BD
        for fila in historial:
            if punto := bd.coordenadas(fila):
                self.usados[clave(str(fila["DISTRITO"])), self._sede(fila["LUGAR"])].append(punto)

    @staticmethod
    def _sede(lugar) -> str:
        k = clave(str(lugar or ""))
        if k in IGUALES:
            return IGUALES[k]
        m = re.search(clave_patron(LUGARES), k)
        return IGUALES.get(m.group(), re.sub(r" (provincial|distrital)$", "", m.group())) if m else k

    def _nombrado(self, texto: str) -> dict | None:
        """La jurisdicción de Áncash que sigue a "protestan en", "llegaron hasta"..."""
        for m in SITIO.finditer(texto):
            palabras = m.group(1).split()
            for n in range(len(palabras), 0, -1):
                k = clave(" ".join(palabras[:n]))
                propias = [o for o in self.lugares.nombres.get(k, []) if o[1].startswith(ANCASH) and o[0] != "departamento"]
                if propias:
                    nivel = "distrito" if any(o[0] == "distrito" for o in propias) else "provincia"
                    zona = self.lugares.reconocer(f"Áncash, {nivel} de {propias[0][2]}")
                    if zona["provincia"] != PENDIENTE:
                        return zona
        return None

    def _procedencia(self, texto: str, es_ancash: bool = False) -> dict | None:
        """"Pobladores de Chiquián protestan", sin otro sitio: Chiquián, si no se confunde con otra región."""
        for nombre, papel in self.lugares._menciones(texto):
            opciones = [o for o in self.lugares.nombres.get(clave(nombre), []) if o[0] != "departamento"]
            if es_ancash:
                opciones = [o for o in opciones if o[1].startswith(ANCASH)]
            if papel == "origen" and opciones and all(o[1].startswith(ANCASH) for o in opciones):
                nivel = "distrito" if any(o[0] == "distrito" for o in opciones) else "provincia"
                zona = self.lugares.reconocer(f"Áncash, {nivel} de {opciones[0][2]}")
                if zona["provincia"] != PENDIENTE:
                    return zona
        return None

    def ubicar(self, texto: str, tipo: str = "") -> dict:
        limpio = re.sub(DESTINO, " | ", legible(texto).replace("*", ""))
        zona = self.lugares.reconocer(limpio)
        r = dict(en_ancash=zona["en_ancash"], provincia="", distrito="", lugar="", latitud=None, longitud=None, origen="", aviso="")
        fuera = zona["en_ancash"] == "no"
        if not fuera and (nombrada := self._nombrado(limpio)):
            zona = nombrada
        if not fuera and re.search(MINA, clave(limpio)):
            zona, r["aviso"] = self.lugares.reconocer("Áncash, distrito de San Marcos"), "la mina está en San Marcos"
        if not fuera and zona["provincia"] == PENDIENTE:
            for patron, ciudad in SEDES.items():
                if re.search(patron, clave(limpio)):
                    zona, r["aviso"] = self.lugares.reconocer(f"Áncash, distrito de {ciudad}"), f"ciudad deducida de la sede ({ciudad})"
                    break
        if not fuera and zona["provincia"] == PENDIENTE and (
                procedencia := self._procedencia(limpio, zona["en_ancash"] == "si")):
            zona, r["aviso"] = procedencia, "deducida de dónde son los que protestan"
        r["en_ancash"] = zona["en_ancash"]
        if zona["en_ancash"] != "si":
            return r
        for campo in ("provincia", "distrito"):
            r[campo] = "" if zona[campo] == PENDIENTE else zona[campo]
        if r["provincia"] and not r["distrito"]:
            # En su BD "en Huaraz" es el distrito de Huaraz; "Santa" no, porque la capital es Chimbote.
            capital = next((n for nivel, c, n in self.lugares.nombres.get(clave(r["provincia"]), [])
                            if nivel == "distrito" and c.startswith(ANCASH)), "")
            if capital and clave(capital) != "santa":
                r["distrito"], r["aviso"] = capital, "se asumió el distrito capital"
        r["lugar"], nombres = self._lugar(limpio, r["distrito"] or r["provincia"], tipo)
        r["latitud"], r["longitud"], r["origen"] = self._punto(r, nombres)
        return r

    def _lugar(self, texto, ciudad, tipo):
        pistas, nombres = extraer(texto, set(self.lugares.nombres))
        if m := (re.search(rf"(?i)\b{DELANTE} ({LUGARES})\b", texto) or re.search(rf"(?i)\b({LUGARES})\b", texto)):
            sede = m.group(1)
            sede = sede.upper() if len(sede) <= 6 else " ".join(
                p.lower() if p.lower() in ("de", "del", "la", "y") else p.capitalize() for p in sede.split())
            return (f"{sede} de {ciudad}" if ciudad and clave(ciudad) not in clave(sede) else sede), nombres
        if pistas.get("lugar"):
            return pistas["lugar"], nombres
        return (f"Calles de {ciudad}" if tipo == "MARCHA" and ciudad else ciudad), nombres

    def _punto(self, r, nombres):
        distrito = clave(r["distrito"])
        if distrito:
            if puntos := self.usados.get((distrito, self._sede(r["lugar"]))):
                return (statistics.median(a for a, _ in puntos), statistics.median(b for _, b in puntos),
                        "mismo lugar en la BD")
        codigo = next((c for nivel in ("distrito", "provincia") if r[nivel]
                       for n, c, _ in self.lugares.nombres.get(clave(r[nivel]), []) if n == nivel and c.startswith(ANCASH)), "")
        for nombre in nombres if codigo else ():
            puntos = [(a, b) for u, a, b in self.catalogo.get(clave(nombre), []) if u.startswith(codigo)]
            if len(clave(nombre)) >= 5 and puntos and max(a for a, _ in puntos) - min(a for a, _ in puntos) < .01 \
                    and max(b for _, b in puntos) - min(b for _, b in puntos) < .01:
                return (*puntos[0], "sector que nombra la noticia")
        if punto := self.centros.get(codigo) or self.centros.get(codigo[:4]):
            return (*punto, "centro del distrito" if len(codigo) == 6 else "centro de la provincia")
        return None, None, ""


def clave_patron(patron: str) -> str:
    """El patrón de lugares, para texto sin tildes."""
    return re.sub(r"\[(\w)[óíúáé]\]", r"\1", patron)
