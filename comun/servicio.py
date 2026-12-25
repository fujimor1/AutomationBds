"""El flujo común: consultar noticias -> revisar en el panel -> llenar la BD (solo lo aprobado y confirmado).

Cada proyecto entrega un 'adaptador' con lo suyo:
  titulo, campos [(clave, etiqueta, opciones)], columnas_lista [(clave, etiqueta)], hoja, tabla
  preparar()                      carga modelo y catálogos, y lee la BD
  procesar(publicacion, fecha)    -> dict(datos, probabilidad, decision, nota) o el motivo de descarte (str)
  enlaces_bd / hechos_bd          lo que ya está en la BD
  mismo_hecho(a, b)               ¿dos casos cuentan lo mismo?
  corregir(datos, formulario)     aplica lo escrito en el panel
  validar(datos)                  -> mensaje de error o ""
  fila(datos, enlace)             -> {columna del Excel: valor}
"""
import collections
import datetime as dt
import hashlib
import json
import logging
import os
import shutil
import threading
from pathlib import Path

from . import excel_tabla, fuentes
from .almacen import ESTADOS, Almacen

LOG = logging.getLogger(__name__)


class Automatizacion:
    def __init__(self, raiz: Path, cfg: dict, adaptador):
        self.raiz, self.cfg, self.adaptador = Path(raiz), cfg, adaptador
        self.bd = (self.raiz / cfg["bd"]).resolve()
        self.base = self.raiz / cfg["base"]
        self._consulta, self._llenado = threading.Lock(), threading.Lock()

    def almacen(self) -> Almacen:
        return Almacen(self.base)

    def ventana(self):
        hoy = dt.datetime.now(fuentes.LIMA).date()
        leer = lambda v, d: dt.date.fromisoformat(v) if v else d
        busqueda = self.cfg.get("busqueda", {})
        return leer(busqueda.get("desde"), hoy - dt.timedelta(days=3)), leer(busqueda.get("hasta"), hoy)

    def consultar(self, publicaciones=None) -> dict:
        with self._consulta:
            self.adaptador.preparar(self.bd)
            desde, hasta = self.ventana()
            r = collections.Counter(leidas=0, nuevas=0)
            with self.almacen() as almacen:
                for p in fuentes.configuradas(self.cfg) if publicaciones is None else publicaciones:
                    r["leidas"] += 1
                    fecha = fuentes.fecha_publicacion(p.fecha)
                    if not desde <= fecha.date() <= hasta:
                        r["fuera_de_fechas"] += 1
                    elif not p.enlace or almacen.existe(p.enlace):
                        r["repetidas"] += 1
                    elif p.enlace in self.adaptador.enlaces_bd:
                        r["ya_en_la_bd"] += 1
                    else:
                        try:
                            self._uno(almacen, p, fecha, r)
                        except Exception:
                            LOG.exception("No se pudo procesar %s", p.enlace)
                            r["errores"] += 1
            return dict(r)

    def _uno(self, almacen, p, fecha, r):
        hallado = self.adaptador.procesar(p, fecha)
        if isinstance(hallado, str):
            r[hallado] += 1
            return
        datos, nota = hallado["datos"], hallado["nota"]
        previo = next((c for c in almacen.lista() if c["estado"] != "rechazado" and not c["duplicado_de"]
                       and self.adaptador.mismo_hecho(datos, c["datos"])), None)
        en_bd = not previo and any(self.adaptador.mismo_hecho(datos, h) for h in self.adaptador.hechos_bd)
        if previo:
            nota = " | ".join(filter(None, (f"Parece el mismo hecho que el caso #{previo['id']}", nota)))
        elif en_bd:
            nota = " | ".join(filter(None, ("Parece un hecho que ya está en la BD", nota)))
        estado = "duplicado" if previo or en_bd else "por_revisar"
        almacen.agregar(p, hallado["probabilidad"], hallado["decision"], datos, estado,
                        previo["id"] if previo else None, nota)
        r["duplicados" if estado == "duplicado" else "nuevas"] += 1

    def resumen(self) -> dict:
        with self.almacen() as a:
            return {estado: len(a.lista(estado)) for estado in ESTADOS}

    def guardar(self, id_: int, cambios: dict, estado: str = "") -> str:
        """Aplica correcciones y, si se pide, cambia el estado. Devuelve el error o ""."""
        with self.almacen() as almacen:
            caso = almacen.uno(id_)
            if not caso:
                return "No existe el caso"
            if caso["estado"] == "exportado":
                return "Ya se escribió en el Excel; no se puede cambiar"
            if estado and estado not in ("aprobado", "rechazado", "por_revisar"):
                return "Estado no válido"
            datos = caso["datos"]
            if cambios:
                try:
                    self.adaptador.corregir(datos, cambios)
                except ValueError as error:
                    return f"Valor no válido: {error}"
                almacen.guardar_datos(id_, datos)
            if estado == "aprobado" and (error := self.adaptador.validar(datos)):
                return error
            if estado:
                almacen.estado(id_, estado)
            elif cambios and caso["estado"] == "aprobado" and self.adaptador.validar(datos):
                almacen.estado(id_, "por_revisar")
        return ""

    def pendientes(self):
        """(casos aprobados, huella). La huella cambia si la lista cambia antes de confirmar."""
        with self.almacen() as a:
            casos = sorted(a.lista("aprobado"), key=lambda c: (c["datos"].get("fecha", ""), c["id"]))
        texto = json.dumps([(c["id"], c["datos"]) for c in casos], sort_keys=True, ensure_ascii=False)
        return casos, hashlib.sha256(texto.encode()).hexdigest()

    def llenar(self, huella: str, revisor: str) -> int:
        """Escribe los aprobados en la BD, con respaldo previo."""
        revisor = str(revisor or "").strip()
        if not revisor:
            raise ValueError("Indica quién confirma el llenado")
        with self._llenado, _cerrojo(self.base.with_suffix(".llenando")):
            casos, actual = self.pendientes()
            if not casos:
                raise ValueError("No hay casos aprobados por escribir")
            if huella != actual:
                raise ValueError("La lista cambió. Revísala y confirma de nuevo")
            if not self.bd.exists():
                raise ValueError(f"No existe el Excel: {self.bd}")
            filas = [(c["enlace"], self.adaptador.fila(c["datos"], c["enlace"])) for c in casos]
            respaldos = self.base.parent / "respaldos_excel"
            respaldos.mkdir(parents=True, exist_ok=True)
            shutil.copy2(self.bd, respaldos / f"{self.bd.stem}_{dt.datetime.now():%Y%m%d_%H%M%S}.xlsx")
            excel_tabla.agregar_filas(self.bd, self.adaptador.hoja, self.adaptador.tabla, filas)
            with self.almacen() as a:
                for c in casos:
                    a.estado(c["id"], "exportado")
            LOG.info("%d fila(s) escritas en %s; confirmó %s", len(casos), self.bd.name, revisor)
            return len(casos)


class _cerrojo:
    """Impide que dos procesos llenen el Excel a la vez."""

    def __init__(self, ruta: Path):
        self.ruta = ruta

    def __enter__(self):
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.close(os.open(self.ruta, os.O_CREAT | os.O_EXCL))
        except FileExistsError:
            raise excel_tabla.ExcelOcupado(
                f"Hay otro llenado en curso. Si no es así, borra {self.ruta}") from None

    def __exit__(self, *_):
        self.ruta.unlink(missing_ok=True)
