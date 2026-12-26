"""Un caso aprobado, como fila de la tabla de BD_RegistroProtestas."""
import datetime as dt
from pathlib import Path

from comun.infraestructura.excel_tabla import Calculada

from ..dominio import criterios
from ..dominio.fechas import DIAS
from .bd import filas

TABLA = "Tabla3"


class FilaExcel:
    def __init__(self, ruta: Path, hoja: str):
        self.ruta, self.hoja = ruta, hoja
        self._ids, self._ids_de = {}, None

    def _id(self, enlace) -> int:
        """El siguiente ID de la tabla. No renumera ni corrige los que ya tienen."""
        version = self.ruta.stat().st_mtime_ns
        if self._ids_de != version:
            self._ids, self._ids_de = {}, version
            self._mayor = max((f["ID"] for f in filas(self.ruta, self.hoja) if isinstance(f["ID"], int)), default=0)
        return self._ids.setdefault(enlace, self._mayor + 1 + len(self._ids))

    def fila(self, d, enlace) -> dict:
        fecha = dt.date.fromisoformat(d["fecha"])
        dia, puntos = DIAS[fecha.weekday()], criterios.puntaje(d)
        fila = {
            "ID": self._id(enlace), "ID_FECHA": fecha, "NOMBRE_ID": d["nombre"], "ID_DEPARTAMENTO": "Ancash",
            "PROVINCIA": d["provincia"], "DISTRITO": d["distrito"], "LUGAR": d["lugar"], "LINK REFERNCIA": enlace,
            "LATITUD": d["latitud"], "LONGUITUD": d["longitud"], "MOTIVO": d["motivo"], "ENTE": d["ente"],
            "NIVEL DE IMPACTO": Calculada(puntos, f"SUM({TABLA}[[#This Row],[TIPO]:[RESULTADOS_ECONMICOS]])"),
            "SEMANA": Calculada(dia), "DÍA": Calculada(dia),
            "CALIFICACIÓN": Calculada(criterios.impacto(puntos)),
            # Su fórmula compara "Impacto bajo" con "BAJO RIESGO" y siempre da 0: se respeta tal cual.
            "BAJO RIESGO": Calculada(0), "RIESGO MEDIO": Calculada(0), "RIESGO ALTO": Calculada(0),
        }
        for k, (columna_puntos, columna_texto, opciones) in criterios.CRITERIOS.items():
            fila[columna_puntos], fila[columna_texto] = opciones[d[k]], d[k]
        return fila
