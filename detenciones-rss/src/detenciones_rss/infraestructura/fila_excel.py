"""Un caso aprobado, como fila de la tabla de BD_Detenciones."""
import datetime as dt

from comun.infraestructura.excel_tabla import Calculada

from ..dominio import extraccion
from ..dominio.delitos import PENDIENTE

# Columnas 1/0 por delito de la tabla (su fórmula compara DELITO con el nombre en mayúsculas).
MARCAS = ("Homicidio", "Extorsión", "Hurto", "Robo", "Contrabando", "Receptación", "TIAF", "TID", "Usurpación",
          "Minería ilegal", "Estafa", "Secuestro")


def fila(d, enlace) -> dict:
    fecha = dt.date.fromisoformat(d["fecha"])
    return {
        "ID_FECHA": fecha, "ID_DEPARTAMENTO": "Áncash", "PROVINCIA": d["provincia"], "DISTRITO": d["distrito"],
        "BANDA": d["banda"], "DETENIDOS": d["detenidos"], "DELITO": d["delito"],
        "DIA": extraccion.DIAS[fecha.weekday()], "AUTORIDAD": d["autoridad"], "M": d["hombres"], "F": d["mujeres"],
        "PALABRAS CLAVES": d["palabras"] or extraccion.palabras_clave(d["delito"], d["distrito"]),
        "LATITUD": d["latitud"] if d.get("latitud") is not None else PENDIENTE,
        "LONGITUD": d["longitud"] if d.get("longitud") is not None else PENDIENTE,
        "LINK": enlace, "DESCRIPCION": d["descripcion"],
        "ID": Calculada(lambda n: n - 1), "CANTIDAD": Calculada(1),
        **{columna: Calculada(int(d["delito"] == columna.upper())) for columna in MARCAS},
    }
