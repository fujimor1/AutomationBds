"""Lo único del front que abre Incidentes. Si no carga, las demás BD siguen funcionando (ver app.py)."""
import sqlite3
from contextlib import closing, contextmanager, nullcontext
from pathlib import Path

from fastapi import HTTPException, Request

from incidentes_rss.infraestructura.configuracion import Configuracion
from incidentes_rss.infraestructura.geografia import CatalogoUbigeo
from incidentes_rss.infraestructura.repositorio_sqlite import RepositorioSQLite, ejecucion_exclusiva

from .compartido import configuracion


def cargar(ruta: Path) -> tuple[Configuracion, CatalogoUbigeo]:
    config = Configuracion.cargar(ruta)
    catalogo = CatalogoUbigeo(config.ubigeo)
    catalogo.validar_zonas(config.zonas)
    config.base.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(config.base)) as conexion:
        RepositorioSQLite(conexion)
    return config, catalogo


@contextmanager
def abrir_repositorio(request: Request, *, escritura: bool = False):
    base = configuracion(request).base
    bloqueo = ejecucion_exclusiva(base) if escritura else nullcontext()
    with bloqueo, closing(sqlite3.connect(base, timeout=5)) as conexion:
        if not escritura:
            conexion.execute("BEGIN")
        yield RepositorioSQLite(conexion, inicializar=False)


def cargar_caso(request: Request, repositorio, identificador: str) -> dict:
    try:
        caso = repositorio.caso_revision(identificador)
    except ValueError as error:
        raise HTTPException(404, str(error)) from error
    ventana = configuracion(request).ventana_busqueda
    if ventana and not ventana.cubre(caso["incidente"].fecha):
        raise HTTPException(404, "El incidente está fuera de las fechas de este panel.")
    return caso


def situacion(config) -> dict:
    """Lo mismo que Automatizacion.situacion() de comun/."""
    with closing(sqlite3.connect(config.base, timeout=5)) as conexion:
        return RepositorioSQLite(conexion, inicializar=False).situacion_rss() | dict(espera=config.espera_minutos)
