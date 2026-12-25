"""Catálogo local de nombres de lugar (ver herramientas/descargar_lugares.py)."""
import csv
from pathlib import Path

from ..dominio.incidente import normalizar

POBLADOS = {"centro poblado", "lugar poblado", "puente", "peaje", "tunel", "ponton", "equipamiento",
            "plaza", "baden"}
VIAS = {"calle", "carretera"}
# Cerros, ríos y demás solo valen si la noticia los nombra como tales.
NATURALES = ("quebrada", "laguna", "cerro", "rio")


class LugaresDescargados:
    def __init__(self, ruta: Path | None):
        self.nombres: dict[str, list[dict]] = {}
        self.postes: list[dict] = []
        if not ruta or not ruta.exists():
            return
        with ruta.open(encoding="utf-8-sig", newline="") as archivo:
            for fila in csv.DictReader(archivo):
                if fila["tipo"] == "ruta":
                    self.postes.append(fila)
                    continue
                clave = normalizar(fila["nombre"])
                if len(clave) > 3:
                    self.nombres.setdefault(clave, []).append(fila)

    def buscar(self, ubigeo: str, variantes) -> list[dict]:
        """Coincidencias de la primera variante hallada, prefiriendo lugares habitados."""
        for variante in variantes:
            clave = normalizar(variante)
            filas = [f for f in self.nombres.get(clave, []) if f["ubigeo"].startswith(ubigeo)]
            if not filas:
                continue
            for clases in (POBLADOS, VIAS):
                if elegidas := [f for f in filas if f["clase"].lower() in clases]:
                    return elegidas
            if clave.startswith(NATURALES):
                return filas
        return []
