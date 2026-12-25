"""Reglas para comparar nombres de lugares y medir distancias."""
import re
from math import asin, cos, radians, sin, sqrt

from ..dominio.incidente import normalizar

# "cerca del parque X" -> "parque X"
_RELACION = re.compile(
    r"^(?:a la altura|altura|al (?:norte|sur|este|oeste)|cerca|en las inmediaciones|"
    r"las inmediaciones|inmediaciones|frente|junto)\s+(?:del|de la|de|al|a la|a)\s+", re.I)
# Palabras que describen un poblado y que el nomenclátor no incluye en el nombre.
_POBLADO = re.compile(
    r"^(?:(?:en )?(?:el|la) )?(?:sector|centro poblado|caser[ií]o|localidad|anexo|barrio|zona|"
    r"paraje|comunidad campesina|comunidad|peaje)\s+(?:(?:de|del)\s+)?", re.I)
_SINONIMOS = {"av": "avenida", "avda": "avenida", "jr": "jiron", "ca": "calle", "psje": "pasaje"}
TIPOS = {"avenida", "jiron", "calle", "pasaje", "malecon", "parque", "plaza", "puente", "playa",
         "ovalo", "mercado", "colegio", "peaje", "rio", "laguna", "cerro"}
VIAS_URBANAS = {"avenida", "jiron", "calle", "pasaje", "malecon"}
_VACIAS = {"de", "del", "la", "las", "el", "los", "y"}


def palabras(nombre: str) -> list[str]:
    return [_SINONIMOS.get(p, p) for p in normalizar(nombre).split()]


def variantes_nombre(nombre: str, excluir: set[str] = frozenset()) -> list[str]:
    """Devuelve el nombre original y sus formas simplificadas, de más a menos específica."""
    original = " ".join(nombre.split()).strip(" .,;:")
    sin_relacion = _RELACION.sub("", original.split(",")[0].strip())
    sin_tipo = _POBLADO.sub("", sin_relacion)
    resultado, vistas = [], set()
    for variante in (original, sin_relacion, sin_tipo):
        clave = normalizar(variante)
        # Una variante igual a la jurisdicción solo señalaría su capital.
        if len(clave) < 3 or clave in vistas or clave in excluir:
            continue
        vistas.add(clave)
        resultado.append(variante)
    return resultado


def nombre_compatible(buscado: str, encontrado: str) -> bool:
    """Exige las palabras propias y, si se pidió, el mismo tipo de lugar."""
    consulta, resultado = set(palabras(buscado)), set(palabras(encontrado))
    propias = consulta - TIPOS - _VACIAS
    if not propias:
        return consulta <= resultado
    tipos = consulta & TIPOS
    return propias <= resultado and (not tipos or bool(tipos & resultado))


def nucleo(nombre: str) -> list[str]:
    return [p for p in palabras(nombre) if p not in TIPOS | _VACIAS]


def distancia_metros(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1, lat2, lon2 = map(radians, (*a, *b))
    h = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
    return 2 * 6_371_000 * asin(sqrt(h))


def agrupar(candidatos: list, radio: float) -> list[list]:
    """Une los candidatos encadenados a menos de `radio` metros."""
    grupos: list[list] = []
    for candidato in candidatos:
        punto = (candidato.latitud, candidato.longitud)
        cercanos = [g for g in grupos
                    if any(distancia_metros(punto, (o.latitud, o.longitud)) <= radio for o in g)]
        unido = [candidato]
        for grupo in cercanos:
            unido.extend(grupo)
            grupos.remove(grupo)
        grupos.append(unido)
    return grupos


def central(grupo: list):
    """Elige un punto real del grupo: el más cercano a su centro."""
    centro = (sum(c.latitud for c in grupo) / len(grupo), sum(c.longitud for c in grupo) / len(grupo))
    return min(grupo, key=lambda c: (distancia_metros(centro, (c.latitud, c.longitud)), c.fuente))
