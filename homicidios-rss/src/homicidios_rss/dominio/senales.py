"""Señales de texto que indican una muerte violenta. Se usan para dos cosas:
elegir negativos limpios al entrenar y respaldar la decisión del clasificador."""
import re

MUERTE_VIOLENTA = re.compile(
    r"asesin|sicari|homicid|feminicid|acribill|balace|baleado|baleada|ultimad|"
    r"apu[nñ]al|degoll|estrangul|mataron|matar[oó]n|lo mat|la mat|"
    r"muri[oó] (tras|luego|despu[eé]s)|muerto a|muerta a|hallan (muert|sin vida|cad[aá]ver)|"
    r"cad[aá]ver|cuerpo sin vida|encuentran sin vida|sin vida|disparos? (mortal|a quema)|"
    r"disparo(s)? que (le )?(quit|cost)|ataque armado|ejecutad|linchamiento|crimen",
    re.I,
)


def tiene_muerte_violenta(texto: str) -> bool:
    return bool(MUERTE_VIOLENTA.search(texto))
