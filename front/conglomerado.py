"""Incidentes reúne también los homicidios y las protestas: aquí pasan los que se aprueban en su propia BD."""
import hashlib
import json
import logging
import sqlite3
import threading
from contextlib import closing

from incidentes_rss.aplicacion.recibir_de_modulo import MISMA, OTRA, RecibirDeModulo
from incidentes_rss.dominio.incidente import Motivo
from incidentes_rss.infraestructura.repositorio_sqlite import EjecucionActiva, RepositorioSQLite, ejecucion_exclusiva

LOG = logging.getLogger(__name__)
MOTIVOS = {"homicidios": Motivo.HOMICIDIO, "protestas": Motivo.PROTESTA}
_candado = threading.Lock()


def actualizar(app) -> bool:
    """Pone Incidentes al día. False si la base está ocupada: se reintenta en la siguiente visita."""
    with _candado:
        casos = {clave: modulo.revision.para_incidentes() for clave in MOTIVOS
                 if (modulo := app.state.modulos.get(clave)) is not None and modulo.auto is not None}
        huella = hashlib.sha256(json.dumps(casos, sort_keys=True, default=str).encode()).hexdigest()
        if huella == getattr(app.state, "conglomerado", None):
            return True
        base = app.state.config.base
        try:
            with ejecucion_exclusiva(base), closing(sqlite3.connect(base, timeout=5)) as db:
                recibir = RecibirDeModulo(RepositorioSQLite(db, inicializar=False), app.state.catalogo)
                for clave, lista in casos.items():
                    recibir.ejecutar(clave, MOTIVOS[clave], lista)
        except (EjecucionActiva, OSError, sqlite3.OperationalError):
            LOG.info("Incidentes está en uso; los casos aprobados pasarán en la siguiente visita")
            return False
        app.state.conglomerado = huella
        return True


def situacion(app, clave: str, id_: int) -> dict | None:
    """Cómo está el caso en Incidentes. None si todavía no pasó."""
    if clave not in MOTIVOS:
        return None
    with closing(sqlite3.connect(app.state.config.base, timeout=5)) as db:
        fila = RepositorioSQLite(db, inicializar=False).de_modulo(clave).get(f"{clave}-{id_}")
    if fila is None:
        return None
    detalles = json.loads(fila["detalles"])
    return dict(estado="subido" if fila["exportado"] else fila["estado_revision"], decision=detalles.get("decision", ""),
                parecido=detalles.get("parecido", ""))


def decidir(app, clave: str, id_: int, decision: str) -> None:
    """La persona dice si el caso ya estaba en el Excel de Incidentes."""
    if decision not in (MISMA, OTRA):
        raise ValueError("Indica si es el mismo hecho o es otro.")
    actual = situacion(app, clave, id_)
    if not actual or actual["estado"] != "requiere_correccion" or not actual["parecido"] or actual["decision"]:
        raise ValueError("Esa coincidencia ya se resolvió.")
    try:
        with ejecucion_exclusiva(app.state.config.base), closing(sqlite3.connect(app.state.config.base, timeout=5)) as db:
            RepositorioSQLite(db, inicializar=False).decidir_de_modulo(
                f"{clave}-{id_}", decision, "aprobado" if decision == OTRA else "descartado")
    except (EjecucionActiva, OSError) as error:
        raise ValueError("La automatización de Incidentes está usando la base. Vuelve a intentarlo.") from error
