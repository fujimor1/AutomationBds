"""Lo que una persona puede corregir y lo que se exige para aprobar."""
import datetime as dt

from ..dominio import criterios
from ..dominio.criterios import medir
from ..dominio.motivos import MOTIVOS, PENDIENTE

# (clave, etiqueta, opciones)
CAMPOS = [("fecha", "Fecha del primer día (AAAA-MM-DD)", None), ("nombre", "Nombre", None),
          ("provincia", "Provincia", None), ("distrito", "Distrito", None), ("lugar", "Lugar", None),
          ("motivo", "Motivo", [PENDIENTE, *MOTIVOS]), ("ente", "Quién protesta", list(criterios.ENTES)),
          *[(k, criterios.NOMBRES[k].capitalize(), list(o)) for k, (_, _, o) in criterios.CRITERIOS.items()],
          ("latitud", "Latitud", None), ("longitud", "Longitud", None)]
OBLIGATORIOS = {"fecha", "motivo", "provincia", "distrito", "coordenadas"}


def corregir(datos, forma):
    for k, _, opciones in CAMPOS:
        if k not in forma:
            continue
        v = str(forma[k] if forma[k] is not None else "").strip()
        if k in ("latitud", "longitud"):
            datos[k] = float(v) if v not in ("", "None") else None
        elif opciones and v not in opciones:
            raise ValueError(f"{k}: {v}")
        else:
            datos[k] = v or PENDIENTE
    medir(datos)


def validar(datos) -> str:
    try:
        dt.date.fromisoformat(datos.get("fecha", ""))
    except ValueError:
        return "Revisa la fecha (AAAA-MM-DD)"
    if datos.get("motivo") not in MOTIVOS:
        return "Elige el motivo"
    if PENDIENTE in (datos.get("provincia"), datos.get("distrito")):
        return "Completa la provincia y el distrito"
    if datos.get("latitud") is None or datos.get("longitud") is None:
        return "Completa las coordenadas"
    return ""
