"""Lo que una persona puede corregir y lo que se exige para aprobar."""
import datetime as dt

from ..dominio.delitos import ACTIVOS, PENDIENTE
from ..dominio.extraccion import DESC

# (clave, etiqueta, opciones)
CAMPOS = [("fecha", "Fecha (AAAA-MM-DD)", None), ("delito", "Delito", [PENDIENTE, *ACTIVOS]),
          ("provincia", "Provincia", None), ("distrito", "Distrito", None), ("banda", "Banda", None),
          ("detenidos", "Detenidos", None), ("hombres", "Hombres", None), ("mujeres", "Mujeres", None),
          ("autoridad", "Autoridad", None), ("palabras", "Palabras claves", None),
          ("latitud", "Latitud", None), ("longitud", "Longitud", None), ("descripcion", "Descripción", None)]
OBLIGATORIOS = {"fecha", "delito", "detenidos", "hombres", "mujeres"}


def corregir(datos, forma):
    for k, _, _ in CAMPOS:
        if k not in forma:
            continue
        v = str(forma[k] if forma[k] is not None else "").strip()
        if k in ("latitud", "longitud"):
            datos[k] = float(v) if v not in ("", "None") else None
        elif k in ("detenidos", "hombres", "mujeres"):
            datos[k] = int(v) if v.isdigit() else PENDIENTE
        else:
            datos[k] = v or (DESC if k == "banda" else "")


def validar(datos) -> str:
    try:
        dt.date.fromisoformat(datos.get("fecha", ""))
    except ValueError:
        return "Revisa la fecha (AAAA-MM-DD)"
    if datos.get("delito") not in ACTIVOS:
        return "Elige el delito"
    total, h, m = (datos.get(k) for k in ("detenidos", "hombres", "mujeres"))
    if not all(isinstance(n, int) for n in (total, h, m)) or total < 1 or h + m != total:
        return "Completa detenidos, hombres y mujeres (deben sumar)"
    return ""
