"""La unidad policial que nombra la noticia y a la que llevaron a los detenidos."""
import re

from .frases import NOMBRE, recortar
from comun.dominio.lugares import clave
from comun.dominio.normalizar import legible

UNIDAD = re.compile(
    r"\b(?i:(depincri|divincri|areincri|dirincri|divopus|gorex|dirmeamb|areandro|comisar[ií]a|terna|serenazgo|"
    r"pnp|polic[ií]a(?: nacional(?: del per[uú])?)?))\b"
    rf"(?: (?i:pnp|sectorial))?(?: (?i:de|del))?(?: (?i:la|el))?(?: ({NOMBRE}))?")
LLEVADOS = r"(?i)\b(trasladad|conducid|llevad|puest[oa]s? a disposici)\w*"
# A dónde se lleva a un detenido; PNP o "policía" a secas solo si no hay nada más preciso.
SEDES = ("depincri", "divincri", "areincri", "dirincri", "comisaria")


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
