"""¿La noticia habla de más de una víctima?"""
import re

from .extraccion import sin_tildes

VARIAS = re.compile(r"\b(doble|triple) (homicidio|asesinato|crimen)|\b(dos|tres|cuatro|cinco|[2-9]) (personas |hombres |mujeres |jovenes |sujetos )?"
                    r"(muert[oa]s|fallecid[oa]s|asesinad[oa]s|acribillad[oa]s|baleados y muertos)|"
                    r"\b(asesinan?|matan?|acribillan?|mataron|asesinaron) a (dos|tres|cuatro|cinco|[2-9])\b")


def habla_de_varias(texto: str) -> bool:
    return bool(VARIAS.search(sin_tildes(texto).lower()))
