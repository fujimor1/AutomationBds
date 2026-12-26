"""Incidentes reúne también los homicidios y las protestas: aquí pasan los que se aprueban en su propia BD.

Si Incidentes no está disponible no se detiene a las demás: pasarán cuando vuelva.
"""
import hashlib
import json
import logging
import sqlite3
import threading
from contextlib import closing

LOG = logging.getLogger(__name__)
MOTIVOS = {"homicidios": "HOMICIDIO", "protestas": "PROTESTA"}   # clave -> nombre en Motivo
_candado = threading.Lock()


def actualizar(app) -> bool:
    """Pone Incidentes al día. False si no se pudo del todo: se reintenta en la siguiente visita."""
    if app.state.config is None:
        return False
    from incidentes_rss.aplicacion.recibir_de_modulo import RecibirDeModulo
    from incidentes_rss.dominio.incidente import Motivo
    from incidentes_rss.infraestructura.repositorio_sqlite import EjecucionActiva, RepositorioSQLite, ejecucion_exclusiva

    with _candado:
        casos, faltan = {}, False
        for clave in MOTIVOS:
            modulo = app.state.modulos.get(clave)
            if modulo is None or modulo.auto is None:
                continue
            try:
                casos[clave] = modulo.revision.para_incidentes()
            except Exception:
                LOG.exception("No se pudieron leer los casos de %s; Incidentes conserva los que ya tenía", clave)
                faltan = True
        huella = hashlib.sha256(json.dumps(casos, sort_keys=True, default=str).encode()).hexdigest()
        if huella == getattr(app.state, "conglomerado", None):
            return not faltan
        base = app.state.config.base
        try:
            with ejecucion_exclusiva(base), closing(sqlite3.connect(base, timeout=5)) as db:
                recibir = RecibirDeModulo(RepositorioSQLite(db, inicializar=False), app.state.catalogo)
                for clave, lista in casos.items():
                    recibir.ejecutar(clave, Motivo[MOTIVOS[clave]], lista)
        except (EjecucionActiva, OSError, sqlite3.OperationalError):
            LOG.info("Incidentes está en uso; los casos aprobados pasarán en la siguiente visita")
            return False
        except Exception:
            LOG.exception("No se pudo poner al día Incidentes")
            return False
        app.state.conglomerado = huella
        return not faltan


def situacion(app, clave: str, id_: int) -> dict | None:
    """Cómo está el caso en Incidentes. None si todavía no pasó."""
    if clave not in MOTIVOS or app.state.config is None:
        return None
    from incidentes_rss.infraestructura.repositorio_sqlite import RepositorioSQLite

    try:
        with closing(sqlite3.connect(app.state.config.base, timeout=5)) as db:
            fila = RepositorioSQLite(db, inicializar=False).de_modulo(clave).get(f"{clave}-{id_}")
    except sqlite3.Error:
        LOG.exception("No se pudo leer Incidentes")
        return None
    if fila is None:
        return None
    detalles = json.loads(fila["detalles"])
    return dict(estado="subido" if fila["exportado"] else fila["estado_revision"], decision=detalles.get("decision", ""),
                parecido=detalles.get("parecido", ""))


def decidir(app, clave: str, id_: int, decision: str) -> None:
    """La persona dice si el caso ya estaba en el Excel de Incidentes."""
    if app.state.config is None:
        raise ValueError("Incidentes no está disponible. Vuelve a intentarlo cuando se recupere.")
    from incidentes_rss.aplicacion.recibir_de_modulo import MISMA, OTRA
    from incidentes_rss.infraestructura.repositorio_sqlite import EjecucionActiva, RepositorioSQLite, ejecucion_exclusiva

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
