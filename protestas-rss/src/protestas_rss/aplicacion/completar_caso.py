"""Qué puede aportar otra fuente del mismo hecho (lo usa comun/dominio/alimentar.py) y qué conviene confirmar."""
from ..dominio import criterios
from ..dominio.criterios import medir
from ..dominio.lugares import clave
from ..dominio.motivos import PENDIENTE

BLOQUES = {k: (k,) for k in ("fecha", "motivo", "ente", *criterios.CRITERIOS)}
CONTRASTAR = ("distrito", *criterios.CRITERIOS)


def falta(datos, campo) -> bool:
    return (campo in datos.get("faltan", ()) or datos.get(campo) in (None, "", PENDIENTE)
            or (campo == "ente" and datos[campo] == "Ciudadanos"))   # "Ciudadanos": no dice quiénes


def mejora(campo, datos, otro) -> bool:
    if campo == "fecha":   # cuenta el primer día
        return otro["fecha"] < datos["fecha"]
    if campo == "lugar":   # "Calles de Huaraz" o "Huaraz" frente a "UGEL de Huaraz"
        def general(d):
            return str(d["lugar"]).startswith("Calles de") or clave(d["lugar"]) in (clave(str(d.get(k))) for k in ("distrito", "provincia"))
        return general(datos) and not general(otro)
    return False


def tras_alimentar(datos, tomados, devueltos):
    datos["faltan"] = [k for k in datos.get("faltan", ()) if k not in tomados] + [
        k for k in criterios.CRITERIOS if k in devueltos]
    medir(datos)


def nota_vigente(datos, nota) -> str:
    partes = [p for p in nota.split(" | ") if p and not p.startswith("La noticia no dice")]
    if datos.get("faltan"):
        partes.append(criterios.nota_faltan(datos["faltan"]))
    return " | ".join(partes)


def provisionales(datos, nota) -> dict:
    """Campos que conviene confirmar y por qué."""
    avisos = {k: "La noticia no lo dice: va el valor más bajo" for k in datos.get("faltan", ())}
    for parte in nota.split(" | "):
        if parte.startswith("Motivo"):
            avisos["motivo"] = "El modelo no está seguro"
        elif parte.startswith("Ubicación: "):
            avisos["distrito"] = parte.removeprefix("Ubicación: ").capitalize()
    return avisos
