"""El flujo común: recibir noticias -> procesarlas -> revisar en el panel -> llenar la BD (solo lo aprobado y confirmado).

No conoce SQLite, RSS ni Excel: los recibe (ver puertos.py) y los une comun/componer.py.
"""
import collections
import copy
import datetime as dt
import hashlib
import json
import logging
import threading
from pathlib import Path

from ..dominio import alimentar
from ..dominio.casos import ESTADOS, INTENTOS_MAXIMOS, espera_reintento, sin_sufijo
from ..dominio.errores import ErrorConfiguracion, ErrorTemporal, ExcelOcupado, clase_de, mensaje_de
from ..dominio.publicacion import LIMA, fecha_publicacion
from .puertos import AbrirAlmacen, Adaptador, Cerrojo, Escribir, LeerFuentes

LOG = logging.getLogger(__name__)


class Automatizacion:
    def __init__(self, raiz: Path, cfg: dict, adaptador: Adaptador, *, abrir: AbrirAlmacen, leer_fuentes: LeerFuentes,
                 escribir: Escribir, cerrojo: Cerrojo):
        self.raiz, self.cfg, self.adaptador = Path(raiz), cfg, adaptador
        self._abrir, self._leer_fuentes, self._escribir, self._cerrojo = abrir, leer_fuentes, escribir, cerrojo
        self.bd = (self.raiz / cfg["bd"]).resolve()
        self.base = self.raiz / cfg["base"]
        self._consulta, self._llenado = threading.Lock(), threading.Lock()

    def almacen(self):
        return self._abrir(self.base)

    def _exclusivo(self, accion: str, ocupado: Exception):
        return self._cerrojo(self.base.with_name(f"{self.base.name}.{accion}"), ocupado)

    def ventana(self):
        hoy = dt.datetime.now(LIMA).date()
        leer = lambda v, d: dt.date.fromisoformat(v) if v else d
        busqueda = self.cfg.get("busqueda", {})
        return leer(busqueda.get("desde"), hoy - dt.timedelta(days=3)), leer(busqueda.get("hasta"), hoy)

    # --- consultar -----------------------------------------------------------------------------------------------

    def consultar(self, publicaciones=None, *, lectura=None) -> dict:
        """Una consulta completa. Queda anotada como completa, incompleta, fallida o interrumpida, y por qué."""
        with self._consulta, self._exclusivo("consultando", ErrorTemporal("Ya hay otra consulta en curso")):
            with self.almacen() as almacen:
                ciclo = almacen.iniciar_ciclo()
            r, fallos, estado = collections.Counter(leidas=0, nuevas=0), [], "interrumpido"
            try:
                leidas = self._recibir(publicaciones, r, fallos, lectura)
                self._procesar(r)
                estado = "fallido" if not leidas else "incompleto" if fallos or r["errores"] else "completo"
                return dict(r)
            except Exception as error:
                estado = "fallido"
                fallos.append(dict(origen="Proceso", clase=clase_de(error), mensaje=mensaje_de(error)))
                raise
            finally:
                with self.almacen() as almacen:
                    almacen.terminar_ciclo(ciclo, estado, fallos)

    def _recibir(self, publicaciones, r, fallos, lectura=None) -> bool:
        """Guarda las noticias nuevas antes de procesarlas. Dice si se pudo leer alguna fuente."""
        total = 1
        if publicaciones is None:
            publicaciones, malas, total = lectura or self._leer_fuentes(self.cfg)   # lectura: ya leído por lector/
            fallos += malas
            for fallo in malas:
                LOG.warning("%s: %s", fallo["origen"], fallo["mensaje"])
            total -= len(malas)
        desde, hasta = self.ventana()
        validas = []
        for p in publicaciones:
            r["leidas"] += 1
            if not desde <= fecha_publicacion(p.fecha).date() <= hasta:
                r["fuera_de_fechas"] += 1
            elif p.enlace:
                validas.append(p)
            else:
                r["sin_enlace"] += 1
        with self.almacen() as almacen:
            r["repetidas"] += len(validas) - almacen.recibir(validas)
        return total > 0

    def _procesar(self, r):
        try:
            self.adaptador.preparar(self.bd)
        except (ValueError, OSError) as error:   # falta el modelo o el Excel, o está en uso: lo recibido espera en la cola
            if clase_de(error) == "temporal":
                raise ErrorTemporal(mensaje_de(error)) from error
            raise ErrorConfiguracion(mensaje_de(error) if isinstance(error, OSError) else str(error)) from error
        with self.almacen() as almacen:
            intentos = {}
            pendientes = []
            for p, veces in almacen.por_procesar():
                intentos[p.enlace] = veces
                pendientes.append(p)
            if hasattr(self.adaptador, "ordenar"):
                pendientes = self.adaptador.ordenar(pendientes)
            for p in pendientes:
                try:
                    self._una(almacen, p, r)
                except Exception as error:
                    self._anotar_fallo(almacen, p, intentos[p.enlace] + 1, error)
                    r["errores"] += 1
            for caso in almacen.lista("por_revisar"):   # también las que se vincularon antes
                try:
                    self.alimentar(almacen, caso["id"])
                except Exception:
                    LOG.exception("No se pudo completar el caso #%s con sus fuentes", caso["id"])
                    r["errores"] += 1

    def _una(self, almacen, p, r):
        if almacen.existe(p.enlace):   # se cortó justo después de crear el caso
            return almacen.resolver(p.enlace, "procesada")
        if p.enlace in self.adaptador.enlaces_bd:
            r["ya_en_la_bd"] += 1
            return almacen.resolver(p.enlace, "descartada", "ya_en_la_bd")
        descarte = self._uno(almacen, p, fecha_publicacion(p.fecha), r)
        almacen.resolver(p.enlace, "descartada" if descarte else "procesada", descarte or "")

    @staticmethod
    def _anotar_fallo(almacen, p, intentos, error):
        clase = clase_de(error)
        espera = None if clase == "datos" or intentos >= INTENTOS_MAXIMOS else espera_reintento(intentos)
        almacen.aplazar(p.enlace, intentos, espera, clase, mensaje_de(error))
        LOG.error("No se pudo procesar %s (intento %d): %s", p.enlace, intentos, mensaje_de(error),
                  exc_info=error if clase == "inesperado" else None)

    def reintentar(self, estado: str = "fallida", enlace: str | None = None) -> int:
        """Vuelven a la cola las que fallaron, o las 'descartada' si cambiaron las reglas o el modelo."""
        if estado not in ("fallida", "descartada"):
            raise ValueError("Solo se reintentan las fallidas o las descartadas")
        with self.almacen() as almacen:
            return almacen.reintentar(estado, enlace)

    def situacion(self) -> dict:
        """Cómo va la búsqueda, para el front."""
        with self.almacen() as almacen:
            ultimo, correcto, recibidas = almacen.ultimo_ciclo(), almacen.ultimo_ciclo("completo"), almacen.recibidas()
        return dict(ultimo=ultimo, correcto=correcto["inicio"] if correcto else "", espera=self.espera_minutos,
                    pendientes=recibidas["conteos"].get("pendiente", 0), fallidas=recibidas["conteos"].get("fallida", 0),
                    con_fallo=recibidas["con_fallo"])

    @property
    def espera_minutos(self) -> float:
        return self.cfg.get("ciclo", {}).get("espera_minutos", 5)

    def _uno(self, almacen, p, fecha, r) -> str | None:
        """Crea el caso, o devuelve por qué se descarta."""
        hallado = self.adaptador.procesar(p, fecha)
        if isinstance(hallado, str):
            r[hallado] += 1
            return hallado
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
        if previo:
            self.alimentar(almacen, previo["id"])

    def alimentar(self, almacen, id_: int, quitar=()) -> None:
        """El caso toma de sus fuentes lo que le falta. 'quitar': enlaces que ya no son fuentes suyas."""
        caso = almacen.uno(id_)
        if caso["estado"] != "por_revisar":   # lo aprobado o escrito en el Excel no cambia solo
            return
        tocados = {k for e in almacen.historial(id_) if e["revisor"] for k in e["cambios"]}
        antes, datos = caso["datos"], copy.deepcopy(caso["datos"])
        if quitar:
            alimentar.devolver(self.adaptador, datos, quitar, tocados)
        alimentar.alimentar(self.adaptador, datos, almacen.fuentes(id_), tocados)
        if datos == antes:
            return
        almacen.guardar_datos(id_, datos)
        cambios = self._cambios(antes, datos)
        for campo, cambio in cambios.items():
            dato = next((v for k, v in (datos.get("de_fuentes") or {}).items() if k == campo or campo in v["antes"]), None)
            cambio.update(fuente=dato["fuente"] if dato else "")
        if cambios:
            almacen.anotar(id_, "", "", "Datos actualizados", cambios)

    def _cambios(self, antes, despues) -> dict:
        def valores(d):
            v = {k: d.get(k) for k, *_ in self.adaptador.campos if k not in ("latitud", "longitud")}
            if d.get("latitud") is not None and d.get("longitud") is not None:
                v["coordenadas"] = dict(latitud=float(d["latitud"]), longitud=float(d["longitud"]), precision="punto",
                                        fuente=d.get("origen") or d.get("precision_coordenadas") or "")
            return v
        a, b = valores(antes), valores(despues)
        return {k: dict(antes=a.get(k), despues=b.get(k)) for k in {**a, **b} if a.get(k) != b.get(k)}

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
            datos, antes = caso["datos"], copy.deepcopy(caso["datos"])
            if cambios:
                try:
                    self.adaptador.corregir(datos, cambios)
                except ValueError as error:
                    return f"Valor no válido: {error}"
                almacen.guardar_datos(id_, datos)
                if tocados := self._cambios(antes, datos):   # para que las fuentes no lo pisen después
                    almacen.anotar(id_, "Panel del módulo", "requiere_correccion", "", {
                        k: dict(motivo="Corregido en el panel del módulo", enlace="", evidencia="", resuelto=True,
                                anterior=c["antes"], posterior=c["despues"]) for k, c in tocados.items()})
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
        with self._llenado, self._exclusivo("llenando", ExcelOcupado("Hay otro llenado en curso. Espera a que termine")):
            casos, actual = self.pendientes()
            if not casos:
                raise ValueError("No hay casos aprobados por escribir")
            if huella != actual:
                raise ValueError("La lista cambió. Revísala y confirma de nuevo")
            if not self.bd.exists():
                raise ValueError(f"No existe el Excel: {self.bd}")
            filas = [(c["enlace"], self.adaptador.fila(c["datos"], sin_sufijo(c["enlace"]))) for c in casos]
            self._escribir(self.bd, self.adaptador.hoja, self.adaptador.tabla, filas, self.base.parent / "respaldos_excel")
            with self.almacen() as a:
                for c in casos:
                    a.estado(c["id"], "exportado")
                    a.anotar(c["id"], revisor, "subido", f"Escrito en {self.bd.name}")
            LOG.info("%d fila(s) escritas en %s; confirmó %s", len(casos), self.bd.name, revisor)
            return len(casos)
