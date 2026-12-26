"""Lee BD_RegistroProtestas (solo lectura). La escritura la hace comun/infraestructura/excel_tabla.py."""
import datetime as dt

import openpyxl

from ..dominio.lugares import clave
from ..dominio.motivos import MOTIVOS


def filas(ruta, hoja: str) -> list[dict]:
    libro = openpyxl.load_workbook(ruta, read_only=True, data_only=True)
    todas = libro[hoja].iter_rows(values_only=True)
    nombres = [str(n).strip() for n in next(todas)]
    salida = [dict(zip(nombres, f)) for f in todas if isinstance(f[1], dt.datetime)]
    libro.close()
    return salida


def es_ancash(fila) -> bool:
    return clave(str(fila["ID_DEPARTAMENTO"] or "")) == "ancash"


def motivo(valor) -> str:
    """'laboral', 'Laborales' e 'Infraestructura ' son el mismo motivo; la BD no se corrige."""
    v = clave(str(valor or ""))
    v = "laboral" if v == "laborales" else v
    return next((m for m in MOTIVOS if clave(m) == v), "")


def coordenadas(fila) -> tuple[float, float] | None:
    try:
        lat, lon = float(fila["LATITUD"]), float(fila["LONGUITUD"])
    except (TypeError, ValueError):
        return None
    return (lat, lon) if -10.9 < lat < -7.9 and -79 < lon < -76.5 else None
