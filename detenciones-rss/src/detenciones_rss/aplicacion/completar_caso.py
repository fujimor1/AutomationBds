"""Qué puede aportar otra fuente del mismo hecho (lo usa comun/dominio/alimentar.py)."""
from ..dominio.delitos import PENDIENTE

BLOQUES = {"delito": ("delito", "palabras"), "detenidos": ("detenidos", "hombres", "mujeres"), "banda": ("banda",),
           "autoridad": ("autoridad",)}
CONTRASTAR = ("delito", "detenidos", "banda", "distrito")


def mejora(campo, datos, otro) -> bool:
    return campo == "autoridad" and datos[campo] == "PNP" != otro[campo]   # "PNP" va cuando no dice la unidad


def nota_vigente(datos, nota) -> str:
    return " | ".join(p for p in nota.split(" | ") if datos.get("delito") == PENDIENTE or not p.startswith("No es uno de los seis"))
