"""Une el flujo (aplicacion/) con SQLite, las fuentes y el Excel (infraestructura/)."""
from pathlib import Path

from .aplicacion.servicio import Automatizacion
from .infraestructura import excel_tabla, fuentes
from .infraestructura.almacen import Almacen
from .infraestructura.cerrojo import cerrojo


def crear(raiz: Path, cfg: dict, adaptador) -> Automatizacion:
    return Automatizacion(raiz, cfg, adaptador, abrir=Almacen, leer_fuentes=fuentes.leer,
                          escribir=excel_tabla.agregar_con_respaldo, cerrojo=cerrojo)
