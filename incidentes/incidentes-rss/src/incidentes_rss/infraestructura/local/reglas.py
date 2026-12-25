"""Contexto puntual sobre accidentes vehiculares. Se puede ampliar con nuevos casos."""
import re

from .texto import sin_disfraz, sin_tildes

SENALES = [
    r"\bdespist\w+", r"\bvolcadura\w*", r"\bse volco\b", r"\bvolco (un|una|el|la)\b",
    r"\bchoque (frontal|multiple|vehicular|entre|contra|de (un|dos|tres|vehiculos|autos))",
    r"\bchoca(n|ron)? (con|contra|entre)\b", r"\bcolision\w*", r"\bcolisiona\w*",
    r"\batropell(ad[oa]s?|an|aron|a a|o a)\b", r"\batropello (a|de) (un|una)\b",
    r"\baccidente (de transito|vehicular|vial|automovilistico)", r"\baccidente en la (carretera|via)",
    r"\bembisti\w+", r"\bembiste\b", r"\bsiniestro vial", r"\barrollad[oa]s?\b",
    r"\bincidente vehicular\b", r"\bchoca y\b",
    r"\b(chofer|conductor|auto|automovil|vehiculo|carro|camion|camioneta|bus)\b.{0,40}"
    r"\b(choco|chocando|chocar (con|contra))\b",
    r"\b(auto|camion|bus|microbus|volquete|moto|mototaxi|combi|camioneta|trailer|vehiculo)\b"
    r".{0,40}\b(impacta|impacto|se estrella|se estrello)\b",
    r"\b(auto|camion|bus|omnibus|volquete|moto|mototaxi|combi|camioneta|trailer|vehiculo|minivan)\b"
    r".{0,60}\b(cae|cayo|caer) (a|al) (un |el )?(abismo|barranco|rio|canal|precipicio)",
]
# Usos de esas palabras que no son un accidente vehicular.
FIGURADOS = [
    r"\bchoque de (poderes|posiciones|ideas|intereses|trenes politic\w+)",
    r"\batropell\w+ (a |de )?(los |sus )?derechos", r"\bcolision de (normas|competencias)",
    r"\bsimulacro\b",
    r"\bchoca(n|ron)? (con|contra) (la |el |las |los |su |sus )?"
    r"(postura|posicion|posiciones|version|versiones|decision|propuesta|politica|norma|ley|interes\w*)\b",
]
# Pueden ser accidentes, pero no de vehículos de carretera: los decide una persona.
OTROS_TRANSPORTES = r"\b(embarcacion|lancha|bote|avioneta|aeronave|helicoptero|tren)\b"


def evaluar(texto: str) -> tuple[bool, bool]:
    """Devuelve (hay señal de accidente vehicular, conviene que lo vea una persona)."""
    plano = sin_disfraz(sin_tildes(texto).lower())
    for patron in FIGURADOS:
        plano = re.sub(patron, " ", plano)
    senal = any(re.search(p, plano) for p in SENALES)
    return senal, bool(senal and re.search(OTROS_TRANSPORTES, plano))


def decidir(probabilidad: float, texto: str) -> str:
    senal, dudoso = evaluar(texto)
    if senal and probabilidad >= 0.5 and not dudoso:
        return "accidente"
    # Se prefiere revisar de más antes que perder un accidente.
    if senal or probabilidad >= 0.75:
        return "revisar"
    return "no"
