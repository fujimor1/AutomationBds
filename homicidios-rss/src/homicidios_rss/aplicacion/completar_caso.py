"""Qué puede aportar otra fuente del mismo hecho (lo usa comun/dominio/alimentar.py)."""
from ..dominio import repetidas

BLOQUES = {"fecha": ("fecha", "nota_fecha"), "nombre_com": ("nombre_com", "nombre", "apellido"), "sexo": ("sexo",),
           "edad": ("edad", "grupo_etario"), "hora": ("hora", "hora_fuente", "horario"), "horario": ("horario",),
           "nacionalidad": ("nacionalidad",), "movil": ("movil",)}
CONTRASTAR = ("nombre_com", "sexo", "edad", "hora", "movil", "distrito")


def mejora(campo, datos, otro) -> bool:
    if campo == "fecha":   # una fecha dicha en la nota frente a la del día de publicación
        asumida = "deducida: día de publicación"
        return datos.get("nota_fecha") == asumida and otro.get("nota_fecha") not in (None, "", asumida)
    if campo == "nombre_com":   # "Luis" frente a "Luis Paz Soto"
        return repetidas.nombre_incompleto(datos[campo], otro[campo])
    return campo == "nacionalidad" and datos[campo] == "Perú" != otro[campo]   # "Perú" va cuando no la dice


def distinto(campo, a, b) -> bool:
    if campo == "nombre_com":
        return not repetidas.mismo_nombre(a, b)
    return str(a).strip().lower() != str(b).strip().lower()
