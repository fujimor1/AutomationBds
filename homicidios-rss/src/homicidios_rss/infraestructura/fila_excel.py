"""Un caso aprobado, como fila de la tabla de BD_Homicidios."""
import datetime as dt

from comun.infraestructura.excel_tabla import Calculada

from ..dominio.extraccion import DESC, DIAS


def fila(d, enlace) -> dict:
    hora, fecha = d.get("hora"), dt.date.fromisoformat(d["fecha"])
    fila = {
        "ID": Calculada(lambda n: n - 1), "ANIO": Calculada(str(fecha.year)),
        "DÍA": Calculada(DIAS[fecha.weekday()]),
        "ID_FECHA": fecha,
        "HORA_MUERTE": dt.datetime.strptime(hora, "%H:%M").time() if hora not in (None, DESC) else DESC,
        "ID_DEPARTAMENTO": "Ancash", "CANT.": 1, "LINK": enlace,
    }
    for columna, campo in (("HORARIO", "horario"), ("NOMBRE_COM", "nombre_com"), ("NOMBRE", "nombre"),
                           ("APELLIDO", "apellido"), ("SEXO", "sexo"), ("EDAD", "edad"),
                           ("GRUPO_ETARIO", "grupo_etario"), ("NACIONALIDAD", "nacionalidad"),
                           ("ID_PROVINCIA", "provincia"), ("DISTRITO", "distrito"), ("LUGAR", "lugar"),
                           ("MOVIL", "movil")):
        fila[columna] = d.get(campo, DESC)
    for columna, campo in (("LATITUD", "latitud"), ("LONGITUD", "longitud")):
        fila[columna] = d[campo] if d.get(campo) is not None else "PENDIENTE"
    return fila
