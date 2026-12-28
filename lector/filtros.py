"""Los cuatro filtros ya existentes, vistos por el lector de la misma forma, y las fuentes que hay que leer."""
import importlib
import logging
import os
import sqlite3
import sys
from contextlib import closing
from functools import partial
from pathlib import Path

from comun import cli, componer
from comun.dominio.casos import sin_sufijo
from comun.dominio.publicacion import fecha_publicacion
from comun.infraestructura import fuentes

LOG = logging.getLogger("lector")
RAIZ = Path(__file__).resolve().parents[1]
MODULOS = {"homicidios": "Homicidios", "detenciones": "Detenciones", "protestas": "Protestas"}
INCIDENTES = RAIZ / "incidentes" / "incidentes-rss"
FUERA = ("fuera_de_fechas", "")


class FiltroComun:
    """Homicidios, detenciones y protestas."""

    def __init__(self, nombre: str):
        raiz = RAIZ / f"{nombre}-rss"
        sys.path.append(str(raiz / "src"))
        cfg = cli.configuracion(raiz)
        adaptador = getattr(importlib.import_module(f"{nombre}_rss.adaptador"), MODULOS[nombre])(raiz, cfg)
        self.auto = componer.crear(raiz, cfg, adaptador)
        self.feeds = cfg.get("rss", {}).get("feeds", [])
        self.bundles = cfg.get("rss", {}).get("bundles", [])
        self.api = cfg.get("api", {}).get("url", "")
        self._vistas = {}

    def entregar(self, publicaciones, fallos, total):
        self._vistas = {p.enlace: p for p in publicaciones}
        LOG.info("%s: %s", self.auto.base.stem, self.auto.consultar(lectura=(publicaciones, list(fallos), total)))

    def marcas(self, enlaces) -> dict:
        with self.auto.almacen() as almacen:
            recibidas = {f["enlace"]: (f["estado"], f["motivo"] or "")
                         for f in almacen.db.execute("select enlace, estado, motivo from publicaciones")}
            casos = {sin_sufijo(f["enlace"]) for f in almacen.db.execute("select enlace from casos")}
        desde, hasta = self.auto.ventana()
        marcas = {}
        for enlace in enlaces:
            if enlace in casos:
                marcas[enlace] = ("aceptada", "")
            elif enlace in recibidas:
                estado, motivo = recibidas[enlace]
                marcas[enlace] = ("aceptada" if estado == "procesada" else estado, motivo)
            elif (p := self._vistas.get(enlace)) and not desde <= fecha_publicacion(p.fecha).date() <= hasta:
                marcas[enlace] = FUERA
        return marcas


class FiltroIncidentes:
    """Incidentes es independiente de comun/: tiene su propia forma de escribir enlaces y fechas."""

    def __init__(self):
        sys.path.append(str(INCIDENTES / "src"))
        from incidentes_rss.infraestructura.configuracion import Configuracion

        self.config = Configuracion.cargar(INCIDENTES / "config" / "automatizacion.toml")
        self.feeds, self.bundles, self.api = self.config.feeds, self.config.bundles, self.config.api_url
        self._propios, self._fuera = {}, set()

    def entregar(self, publicaciones, fallos, total):
        from incidentes_rss import __main__ as incidentes
        from incidentes_rss.aplicacion.puertos import ErrorTemporal
        from incidentes_rss.dominio.incidente import Publicacion
        from incidentes_rss.infraestructura.rss_app import enlace_canonico, fecha_feed

        ventana = self.config.ventana_busqueda
        suyas, self._propios, self._fuera = [], {}, set()
        for p in publicaciones:
            if not (enlace := enlace_canonico(p.enlace)):
                continue
            propia = Publicacion(enlace, p.titulo, p.descripcion, fecha_feed(p.fecha), p.fuente)
            suyas.append(propia)
            self._propios[p.enlace] = enlace
            if ventana and not ventana.cubre(incidentes.fecha_local(propia.fecha_publicacion)):
                self._fuera.add(p.enlace)

        def fallida(mensaje):
            raise ErrorTemporal(mensaje)

        lecturas = [lambda: [p for p in suyas if not ventana or ventana.cubre(incidentes.fecha_local(p.fecha_publicacion))]]
        lecturas += [partial(fallida, f"{f['origen']}: {f['mensaje']}") for f in fallos]
        incidentes.ejecutar_vuelta(self.config, fuentes=lecturas)

    def marcas(self, enlaces) -> dict:
        if not self.config.base.exists():
            return {}
        with closing(sqlite3.connect(self.config.base, timeout=30)) as db:
            recibidas = {e: (estado, motivo or "") for e, estado, motivo in
                         db.execute("select enlace, estado, motivo from publicaciones")}
        marcas = {}
        for enlace in enlaces:
            propio = self._propios.get(enlace, enlace)
            if propio in recibidas:
                estado, motivo = recibidas[propio]
                estado = {"registrado": "aceptada", "vinculado": "aceptada", "revision": "aceptada",
                          "descartado": "descartada"}.get(estado, estado)
                marcas[enlace] = (estado, motivo)
            elif enlace in self._fuera:
                marcas[enlace] = FUERA
        return marcas


def cargar() -> dict:
    """Un filtro que no carga se avisa y se omite: sus noticias quedan sin marca y se le entregan después."""
    filtros = {}
    for nombre, crear in [("incidentes", FiltroIncidentes),
                          *((n, partial(FiltroComun, n)) for n in MODULOS)]:
        try:
            filtros[nombre] = crear()
        except Exception:
            LOG.exception("No se pudo cargar %s", nombre)
    return filtros


def feeds_del_entorno(entorno=os.environ) -> list[str]:
    """RSS_FEEDS: en el servidor, la dirección del feed va en una variable y no en el repositorio."""
    return [u.strip() for u in entorno.get("RSS_FEEDS", "").split(",") if u.strip()]


def leer_fuentes(filtros: dict) -> tuple[list, list, int]:
    """Las fuentes de los cuatro config.toml, cada una leída una sola vez."""
    unicas = lambda valores: list(dict.fromkeys(valores))
    feeds = unicas([*feeds_del_entorno(), *(u for f in filtros.values() for u in f.feeds)])
    bundles = unicas(b for f in filtros.values() for b in f.bundles)
    apis = unicas(f.api for f in filtros.values() if f.api) or [""]
    publicaciones, fallos, total = fuentes.leer(
        {"rss": {"feeds": feeds, "bundles": bundles}, "api": {"url": apis[0]}})
    for url in apis[1:]:
        mas, malas, n = fuentes.leer({"api": {"url": url}})
        publicaciones, fallos, total = publicaciones + mas, fallos + malas, total + n
    return publicaciones, fallos, total
