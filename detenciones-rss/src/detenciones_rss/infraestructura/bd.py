"""Lee BD_Detenciones (solo lectura) y arma un ejemplo por noticia."""
import datetime as dt

import openpyxl

from comun.dominio.publicacion import enlace_canonico

from ..dominio.delitos import categorias
from comun.dominio.lugares import clave as normalizar
from comun.infraestructura.texto import para_modelo


def ejemplos(ruta, hoja: str) -> list[dict]:
    """Una noticia con varios delitos ocupa varias filas: aquí se juntan en un solo ejemplo."""
    libro = openpyxl.load_workbook(ruta, read_only=True, data_only=True)
    filas = libro[hoja].iter_rows(values_only=True)
    ix = {str(nombre).strip(): i for i, nombre in enumerate(next(filas))}
    juntos: dict[str, dict] = {}
    for fila in filas:
        descripcion, fecha = fila[ix["DESCRIPCION"]], fila[ix["ID_FECHA"]]
        delitos = categorias(fila[ix["DELITO"]])
        if not descripcion or not delitos or not isinstance(fecha, dt.datetime):
            continue
        clave = para_modelo(str(descripcion))
        if len(clave) < 20:
            continue
        ejemplo = juntos.setdefault(clave, {"texto": str(descripcion), "fecha": fecha.date(), "delitos": set()})
        ejemplo["delitos"] |= delitos
    libro.close()
    return sorted(juntos.values(), key=lambda e: e["fecha"])


def historial_ancash(ruta, hoja: str) -> list[tuple]:
    """(distrito, autoridad, latitud, longitud, fecha, descripcion) de las filas de Áncash con coordenadas."""
    libro = openpyxl.load_workbook(ruta, read_only=True, data_only=True)
    filas = libro[hoja].iter_rows(values_only=True)
    ix = {str(nombre).strip(): i for i, nombre in enumerate(next(filas))}
    salida = []
    for fila in filas:
        if str(fila[ix["ID_DEPARTAMENTO"]]).strip().lower() not in ("ancash", "áncash"):
            continue
        try:
            lat, lon = (float(str(fila[ix[c]]).strip()) for c in ("LATITUD", "LONGITUD"))
        except ValueError:
            continue
        if -11 < lat < -7.9 and -79 < lon < -76.5 and isinstance(fila[ix["ID_FECHA"]], dt.datetime):
            salida.append((str(fila[ix["DISTRITO"]] or "").strip(), str(fila[ix["AUTORIDAD"]] or ""), lat, lon,
                           fila[ix["ID_FECHA"]].date(), str(fila[ix["DESCRIPCION"]] or "")))
    libro.close()
    return salida


def registrados(ruta, hoja: str) -> tuple[set[str], list[dict]]:
    """Lo que ya está en la BD: los enlaces y, de Áncash, los hechos para comparar."""
    libro = openpyxl.load_workbook(ruta, read_only=True, data_only=True)
    filas = libro[hoja].iter_rows(values_only=True)
    ix = {str(nombre).strip(): i for i, nombre in enumerate(next(filas))}
    enlaces, hechos = set(), []
    for f in filas:
        if enlace := enlace_canonico(f[ix["LINK"]]):
            enlaces.add(enlace)
        if normalizar(str(f[ix["ID_DEPARTAMENTO"]] or "")) == "ancash" and isinstance(f[ix["ID_FECHA"]], dt.datetime):
            hechos += [dict(fecha=f[ix["ID_FECHA"]].date().isoformat(), delito=d, distrito=f[ix["DISTRITO"]],
                            detenidos=f[ix["DETENIDOS"]]) for d in categorias(f[ix["DELITO"]])]
    libro.close()
    return enlaces, hechos
