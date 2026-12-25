"""Vuelve a procesar en la base principal las noticias desde una fecha, con respaldo previo.

  python herramientas/reprocesar_desde.py 2026-11-26

Conserva lo exportado y todo incidente que una persona haya revisado, aprobado o descartado.
"""
import csv
import logging
import sqlite3
import sys
from contextlib import closing
from datetime import date, datetime, timezone
from pathlib import Path

PROYECTO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROYECTO / "src"))

from incidentes_rss.__main__ import crear_clasificador, crear_geocodificador  # noqa: E402
from incidentes_rss.aplicacion.agrupar_repetidas import AgruparRepetidas  # noqa: E402
from incidentes_rss.aplicacion.procesar_publicacion import ProcesarPublicacion, fecha_local  # noqa: E402
from incidentes_rss.dominio.incidente import Publicacion  # noqa: E402
from incidentes_rss.infraestructura.configuracion import Configuracion  # noqa: E402
from incidentes_rss.infraestructura.geografia import CatalogoUbigeo  # noqa: E402
from incidentes_rss.infraestructura.repositorio_sqlite import RepositorioSQLite, ejecucion_exclusiva  # noqa: E402


class SinPaginaOriginal:
    def ampliar(self, publicacion):
        return publicacion


def preparar(db, desde: str) -> list[str]:
    """Deshace lo automático desde la fecha y devuelve los enlaces que se reprocesan."""
    revisados = """exportado=1 OR estado_revision!='pendiente'
                   OR id IN (SELECT incidente_id FROM historial_revision)"""
    quitar = [f[0] for f in db.execute(
        f"SELECT id FROM incidentes WHERE id NOT LIKE 'historico-%' AND fecha>=? AND NOT ({revisados})", (desde,))]
    with db:
        for i in quitar:
            db.execute("UPDATE publicaciones SET incidente_id=NULL WHERE incidente_id=?", (i,))
            for tabla in ("observaciones", "fuentes_seguimiento", "sugerencias_revision", "actividad_noticias"):
                db.execute(f"DELETE FROM {tabla} WHERE incidente_id=?", (i,))
            db.execute("DELETE FROM incidentes WHERE id=?", (i,))
        enlaces = [f[0] for f in db.execute(
            "SELECT enlace, fecha_publicacion FROM publicaciones WHERE estado<>'historico' AND incidente_id IS NULL "
            "AND motivo NOT LIKE 'Una persona%'") if (d := fecha_local(f[1])) and d.isoformat() >= desde]
        for enlace in enlaces:
            db.execute("DELETE FROM observaciones WHERE enlace=?", (enlace,))
            db.execute("DELETE FROM fuentes_seguimiento WHERE enlace=?", (enlace,))
            db.execute("UPDATE publicaciones SET estado='pendiente', motivo='', candidato='{}', intentos=0, "
                       "reintentar_desde=0 WHERE enlace=?", (enlace,))
    print(f"incidentes automáticos rehechos: {len(quitar)} | publicaciones a reprocesar: {len(enlaces)}")
    return enlaces


def main():
    logging.disable(logging.WARNING)
    desde = date.fromisoformat(sys.argv[1]).isoformat()
    config = Configuracion.cargar(PROYECTO / "config/automatizacion.toml")
    catalogo = CatalogoUbigeo(config.ubigeo)
    geo = crear_geocodificador(config)
    with ejecucion_exclusiva(config.base), closing(sqlite3.connect(config.base)) as db:
        carpeta = config.base.parent / "respaldos"
        carpeta.mkdir(exist_ok=True)
        copia = carpeta / f"incidentes_antes_reproceso_{datetime.now():%Y%m%d_%H%M%S}.sqlite3"
        with closing(sqlite3.connect(copia)) as destino:
            db.backup(destino)
        print("respaldo:", copia)
        repo = RepositorioSQLite(db)
        preparar(db, desde)
        web = config.base.parent / "publicaciones_web.csv"
        if web.exists():
            with web.open(encoding="utf-8-sig", newline="") as archivo:
                repo.recibir([Publicacion(**f) for f in csv.DictReader(archivo)])
        procesar = ProcesarPublicacion(crear_clasificador(config, catalogo, geo), catalogo, geo, repo,
                                       SinPaginaOriginal(), config.zonas, config.usar_fecha_publicacion,
                                       config.ventana_busqueda)
        with repo.ciclo_rss(datetime.now(timezone.utc)) as ciclo:
            pendientes = repo.pendientes()
            pendientes.sort(key=lambda p: p[0].fecha_publicacion)
            for publicacion, _ in pendientes:
                procesar.ejecutar(publicacion)
            print("agrupación:", AgruparRepetidas(repo, catalogo, geo, config.zonas,
                                                  config.usar_fecha_publicacion).ejecutar(date.fromisoformat(desde)))
            ciclo["completo"] = True
        q = lambda s: [tuple(f) for f in db.execute(s)]
        print("incidentes desde la fecha:", q(
            f"select estado_revision,exportado,count(*) from incidentes where id not like 'historico-%' "
            f"and fecha>='{desde}' group by 1,2"))
        print("en revisión:", q("select count(*) from publicaciones where estado='revision'"),
              "| históricos intactos:", q("select count(*) from incidentes where id like 'historico-%'"))
        print("integridad:", q("pragma integrity_check")[0][0], "| referencias rotas:", len(q("pragma foreign_key_check")))


if __name__ == "__main__":
    main()
