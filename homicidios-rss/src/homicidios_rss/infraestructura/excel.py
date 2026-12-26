"""Lee BD_Homicidios. La escritura la hace comun/infraestructura/excel_tabla.py."""
import datetime as dt

import openpyxl

HOJA, TABLA = "Homicidios", "Registro_Homicidios"


def filas(ruta_bd):
    libro = openpyxl.load_workbook(ruta_bd, read_only=True, data_only=True)
    hoja = libro[HOJA].iter_rows(values_only=True)
    ix = {str(n).strip(): i for i, n in enumerate(next(hoja))}
    for r in hoja:
        yield {nombre: r[i] for nombre, i in ix.items()}
    libro.close()


def es_ancash(fila) -> bool:
    return str(fila["ID_DEPARTAMENTO"]).strip().lower() in ("ancash", "áncash")


def como_datos(fila) -> dict | None:
    """Una fila de la BD con los nombres que usa el detector de repetidos."""
    if not isinstance(fila["ID_FECHA"], dt.datetime):
        return None
    d = {"fecha": fila["ID_FECHA"].date().isoformat()}
    for campo, columna in (("nombre_com", "NOMBRE_COM"), ("distrito", "DISTRITO"), ("edad", "EDAD"),
                           ("sexo", "SEXO"), ("lugar", "LUGAR")):
        d[campo] = fila[columna] or "Desconocido"
    return d
