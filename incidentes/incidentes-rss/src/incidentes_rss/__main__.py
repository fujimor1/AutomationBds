import argparse
import hashlib
import json
import logging
import os
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timedelta, timezone
from functools import partial
from logging.handlers import RotatingFileHandler
from pathlib import Path
from urllib.request import Request
from zipfile import BadZipFile

from lxml import etree

from .aplicacion.agrupar_repetidas import AgruparRepetidas
from .aplicacion.cargar_hallazgos import cargar_hallazgos
from .aplicacion.ejecutar_ciclo import ejecutar_ciclo, sincronizar
from .aplicacion.procesar_publicacion import ProcesarPublicacion, fecha_local
from .aplicacion.puertos import ErrorServicio, ErrorTemporal
from .aplicacion.revision_manual import CAMPOS, RevisarIncidente, datos_revision, sugerir_correccion
from .dominio.incidente import Publicacion, pistas_de
from .infraestructura.agente_revision_openai import AgenteRevisionOpenAI
from .infraestructura.api_alertas import desde_api
from .infraestructura.busqueda_noticias import BuscadorNoticias
from .infraestructura.clasificador_openai import ClasificadorOpenAI
from .infraestructura.configuracion import Configuracion, LIMA
from .infraestructura.exportador_excel import ExportadorExcel
from .infraestructura.geografia import CatalogoReferencias, CatalogoUbigeo
from .infraestructura.http import leer
from .infraestructura.local.clasificador import ClasificadorLocal
from .infraestructura.osm import ClienteOSM
from .infraestructura.repositorio_sqlite import (
    EjecucionActiva, RepositorioSQLite, como_incidente, ejecucion_exclusiva,
)
from .infraestructura.rss_app import PaginaOriginal, desde_bundle, desde_xml, enlace_canonico
from .infraestructura.selector_openai import SelectorOpenAI

LOG = logging.getLogger(__name__)
EXPORTACION_EN_CURSO = "exportacion_en_curso"
ULTIMO_LLENADO = "ultimo_llenado_programado"


def consultar_feed(url: str):
    if not enlace_canonico(url):
        raise ErrorServicio("La URL del feed debe ser HTTP o HTTPS")
    try:
        return list(desde_xml(leer(Request(url, headers={"User-Agent": "IncidentesRSS/0.1"})), url))
    except etree.XMLSyntaxError:
        raise ErrorTemporal("El feed no devolvió RSS o Atom válido") from None


def exportar_pendientes(repositorio: RepositorioSQLite, excel: ExportadorExcel) -> bool:
    if not repositorio.por_exportar():
        return True
    repositorio.guardar_estado(EXPORTACION_EN_CURSO, "1")
    if not sincronizar(repositorio, excel.guardar):
        return False
    repositorio.guardar_estado(EXPORTACION_EN_CURSO, "0")
    return True


def buscar_fuentes_pendientes(repositorio, buscador, original, ahora: datetime) -> tuple[bool, bool]:
    local = ahora.astimezone(LIMA)
    fecha = local.date().isoformat()
    # Asigna el turno por el inicio del ciclo, aunque el contraste se ejecute más tarde.
    referencia = local + timedelta(minutes=7, seconds=30)
    turno = referencia.replace(minute=(referencia.minute // 15) * 15, second=0, microsecond=0).isoformat()
    nuevas = False
    correcto = True
    consultados = 0
    for incidente in repositorio.incidentes_en_seguimiento(fecha):
        clave = f"seguimiento:{incidente.id}"
        if repositorio.estado(clave) == turno:
            continue
        try:
            consultados += 1
            candidatos = buscador.buscar(incidente)
        except ErrorServicio as error:
            repositorio.registrar_actividad(incidente.id, "Contraste de fuentes pendiente",
                                           "El servicio de búsqueda no está disponible.")
            LOG.warning("Búsqueda web no disponible: %s", error)
            return nuevas, False
        except ErrorTemporal as error:
            repositorio.registrar_actividad(incidente.id, "Contraste de fuentes pendiente",
                                           "La consulta falló temporalmente. Se reintentará.")
            LOG.warning("Seguimiento web pendiente de %s: %s", incidente.id, error)
            correcto = False
            continue
        encontradas = 0
        for enlace, titulo in candidatos:
            if not repositorio.necesita_fuente_seguimiento(enlace, incidente.id):
                continue
            articulo = original.publicacion(enlace)
            if articulo:
                publicacion = Publicacion(enlace, articulo.titulo or titulo, articulo.descripcion,
                                          articulo.fecha_publicacion, articulo.fuente)
                repositorio.recibir_seguimiento(publicacion, incidente.id)
                encontradas += 1
        nuevas = nuevas or encontradas > 0
        repositorio.registrar_contraste(incidente.id, turno, encontradas)
    LOG.info("Contraste de fuentes del turno %s: %d casos consultados", turno, consultados)
    return nuevas, correcto


def crear_geocodificador(config, selector_activo: bool = True) -> CatalogoReferencias:
    osm = selector = None
    if config.consultar_osm:
        osm = ClienteOSM(config.base.parent / "cache_osm.sqlite3", config.url_nominatim,
                         config.url_overpass, config.intervalo_osm)
    if (selector_activo and config.selector_modelo and config.modelo != "local"
            and os.getenv("OPENAI_API_KEY")):
        selector = SelectorOpenAI(os.environ["OPENAI_API_KEY"], config.modelo, config.esfuerzo)
    return CatalogoReferencias(config.referencias, config.consultar_ign, osm, selector, config.lugares)


def completar_coordenadas_pendientes(repositorio, geocodificador):
    """Busca cada caso una vez por conjunto de datos; sin punto alguno, hasta 3 veces."""
    for fila in repositorio.sin_exportar():
        if not repositorio.seguimiento_abierto(fila["id"]):
            continue
        incidente = como_incidente(fila)
        if (fila["latitud"] is not None and incidente.detalles.get("precision_coordenadas", "exacta") == "exacta"):
            continue
        en_revision = bool(incidente.detalles.get("ubicacion_en_revision"))
        pistas = pistas_de(incidente.detalles, incidente.titulo)
        datos = [incidente.ubicacion.ubigeo, pistas, en_revision, getattr(geocodificador, "version", "")]
        huella = hashlib.sha256(json.dumps(datos, sort_keys=True, default=str).encode()).hexdigest()
        clave = f"coordenadas:{incidente.id}"
        previa, _, veces = (repositorio.estado(clave) or "").partition(":")
        intentos = int(veces) if previa == huella else 0
        if intentos >= (3 if fila["latitud"] is None else 1):
            continue
        repositorio.guardar_estado(clave, f"{huella}:{intentos + 1}")
        if en_revision:
            puntos = geocodificador.respaldo_administrativo(incidente.ubicacion)
        else:
            puntos = geocodificador.buscar(incidente.ubicacion, pistas)
        if puntos:
            repositorio.completar_coordenadas(incidente.id, puntos)


def fuentes_rss(config, *, filtrar=True):
    fuentes = [partial(consultar_feed, url) for url in config.feeds]
    fuentes.extend(partial(desde_bundle, bundle, os.environ["RSS_API_KEY"],
                           os.environ["RSS_API_SECRET"]) for bundle in config.bundles)
    if config.api_url:
        fuentes.append(partial(desde_api, config.api_url, os.getenv("ALERTAS_API_TOKEN", "")))
    if filtrar and config.ventana_busqueda:
        fuentes = [partial(consultar_en_ventana, fuente, config.ventana_busqueda) for fuente in fuentes]
    return fuentes


def consultar_en_ventana(fuente, ventana):
    return (publicacion for publicacion in fuente() if ventana.cubre(fecha_local(publicacion.fecha_publicacion)))


def imprimir_json(datos) -> None:
    print(json.dumps(datos, ensure_ascii=True, indent=2))


def agente_revision(config: Configuracion) -> AgenteRevisionOpenAI:
    clave = os.getenv("OPENAI_API_KEY")
    if not clave:
        raise ValueError("Configura OPENAI_API_KEY para consultar el agente de revisión")
    return AgenteRevisionOpenAI(clave, config.modelo, config.esfuerzo, config.reglas_revision)


def guardar_revision_manual(repositorio, catalogo, config, archivo: Path) -> None:
    datos = json.loads(archivo.read_text(encoding="utf-8-sig"))
    obligatorios = {"incidente", "version", "accion", "revisor"}
    if (not isinstance(datos, dict) or not obligatorios <= datos.keys()
            or not datos.keys() <= obligatorios | {"campos", "motivo"}
            or not isinstance(datos["incidente"], str)):
        raise ValueError("El archivo de revisión debe indicar incidente, versión, acción y revisor")
    version = RevisarIncidente(repositorio, catalogo, config.zonas).guardar(
        datos["incidente"], datos["version"], datos["accion"], datos["revisor"],
        datos.get("campos", {}), datos.get("motivo", ""),
    )
    imprimir_json({"incidente": datos["incidente"], "version": version})


def leer_hallazgos(archivo: Path) -> list[dict]:
    grupos = json.loads(archivo.read_text(encoding="utf-8-sig"))
    if not isinstance(grupos, list):
        raise ValueError("El archivo debe contener una lista de hallazgos")
    for grupo in grupos:
        if not isinstance(grupo, dict) or not isinstance(grupo.get("fuentes"), list):
            raise ValueError("Cada hallazgo debe incluir una lista de fuentes")
        for fuente in grupo["fuentes"]:
            if not isinstance(fuente, dict) or not isinstance(fuente.get("enlace"), str):
                raise ValueError("Cada fuente debe indicar un enlace")
            enlace = enlace_canonico(fuente["enlace"])
            if not enlace:
                raise ValueError("Cada fuente debe ser un enlace HTTP o HTTPS")
            fuente["enlace"] = enlace
    return grupos


def capturar_rss(config: Configuracion) -> bool:
    correcto = True
    config.base.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(config.base, timeout=10)) as conexion:
        repositorio = RepositorioSQLite(conexion, inicializar=False)
        for consultar in fuentes_rss(config, filtrar=False):
            try:
                recibidas = list(consultar())
            except (ErrorServicio, ErrorTemporal) as error:
                LOG.warning("Captura RSS pendiente: %s", error)
                correcto = False
                continue
            publicaciones = [p for p in recibidas if not config.ventana_busqueda
                             or config.ventana_busqueda.cubre(fecha_local(p.fecha_publicacion))]
            if publicaciones:
                repositorio.guardar_captura_rss(publicaciones, datetime.now(timezone.utc).isoformat())
            LOG.info("Captura RSS completada: %d publicaciones recibidas, %d en la ventana",
                     len(recibidas), len(publicaciones))
    return correcto


def ubicador(catalogo, geocodificador):
    def ubicar(departamento: str, provincia: str, nombres: list[str]):
        zona = catalogo.resolver(departamento, provincia, "")
        if not zona.ubigeo:
            return None
        hallados = {}
        for nombre in nombres:
            if codigo := geocodificador.distrito_de(zona, nombre):
                hallados.setdefault(codigo, nombre)
        if len(hallados) != 1:  # nombres que apuntan a distritos distintos: queda pendiente
            return None
        codigo, nombre = hallados.popitem()
        lugar = next((d for d in catalogo.distritos if d.ubigeo == codigo), None)
        return (nombre, lugar) if lugar else None

    return ubicar


def crear_clasificador(config, catalogo=None, geocodificador=None):
    if config.modelo == "local":
        ubicar = ubicador(catalogo, geocodificador) if catalogo and geocodificador else None
        return ClasificadorLocal(config.modelo_local, config.ubigeo, ubicar=ubicar)
    return ClasificadorOpenAI(os.environ["OPENAI_API_KEY"], config.modelo, config.esfuerzo)


def consultar_noticias(config, repositorio, catalogo, geocodificador, excel, inicio: datetime,
                       *, desde_capturas: bool = False, continuar_seguimiento: bool = True, fuentes=None) -> bool:
    if fuentes is None:   # con fuentes dadas (lector común) no hace falta leer ninguna aquí
        config.comprobar_conexion()
    if repositorio.estado(EXPORTACION_EN_CURSO) == "1":
        repositorio.confirmar_exportacion(excel.ids_exportados())
        repositorio.guardar_estado(EXPORTACION_EN_CURSO, "0")
    try:
        if not repositorio.historico_importado():
            repositorio.importar_historico(excel.inspeccionar(catalogo))
    except (OSError, BadZipFile, ValueError, etree.XMLSyntaxError) as error:
        LOG.warning("Lectura histórica pendiente: %s", error)
        if not repositorio.historico_importado():
            return False
    original = PaginaOriginal(config.dominios_original)
    procesar = ProcesarPublicacion(
        crear_clasificador(config, catalogo, geocodificador),
        catalogo, geocodificador, repositorio, original,
        config.zonas, config.usar_fecha_publicacion, config.ventana_busqueda,
    )
    if desde_capturas:
        cantidad = repositorio.incorporar_capturas_rss()
        LOG.info("Capturas RSS incorporadas: %d", cantidad)
    if fuentes is None:
        fuentes = () if desde_capturas else fuentes_rss(config)
    correcto = ejecutar_ciclo(repositorio, procesar, fuentes)
    if config.modelo == "local":
        desde = datetime.now(LIMA).date() - timedelta(days=7)
        LOG.info("Noticias repetidas: %s",
                 AgruparRepetidas(repositorio, catalogo, geocodificador, config.zonas,
                                  config.usar_fecha_publicacion).ejecutar(desde))
    if not continuar_seguimiento:
        return correcto
    if config.modelo_seguimiento:
        buscador = BuscadorNoticias(os.environ["OPENAI_API_KEY"], config.modelo_seguimiento,
                                   config.dominios_original)
        nuevas, seguimiento_correcto = buscar_fuentes_pendientes(
            repositorio, buscador, original, inicio,
        )
        if nuevas:
            correcto = ejecutar_ciclo(repositorio, procesar, ()) and correcto
        correcto = seguimiento_correcto and correcto
    completar_coordenadas_pendientes(repositorio, geocodificador)
    return correcto


def consultar_si_corresponde(config, repositorio, catalogo, geocodificador, excel,
                             *, desde_capturas: bool = False, fuentes=None) -> bool:
    ventana = config.ventana_busqueda
    hoy = datetime.now(LIMA).date()
    en_ventana = not ventana or ventana.cubre(hoy)
    if not en_ventana and not (
        desde_capturas and hoy > ventana.hasta
        and (repositorio.hay_capturas_rss() or repositorio.pendientes())
    ):
        LOG.info("Consulta fuera de la ventana de búsqueda %s a %s (Lima)", ventana.desde, ventana.hasta)
        return True
    inicio = datetime.now(timezone.utc)
    with repositorio.ciclo_rss(inicio) as ciclo:
        LOG.info("Inicio del ciclo RSS")
        ciclo["completo"] = consultar_noticias(
            config, repositorio, catalogo, geocodificador, excel, inicio,
            desde_capturas=desde_capturas, continuar_seguimiento=en_ventana, fuentes=fuentes,
        )
    LOG.info("Fin del ciclo RSS (%s)", "completo" if ciclo["completo"] else "incompleto")
    return ciclo["completo"]


def ejecutar_vuelta(config: Configuracion, *, fuentes=None) -> None:
    catalogo = CatalogoUbigeo(config.ubigeo)
    catalogo.validar_zonas(config.zonas)
    geocodificador = crear_geocodificador(config)
    excel = ExportadorExcel(config.excel, config.hoja, config.tabla)
    with ejecucion_exclusiva(config.base), closing(sqlite3.connect(config.base)) as conexion:
        consultar_si_corresponde(config, RepositorioSQLite(conexion), catalogo, geocodificador, excel,
                                 fuentes=fuentes)


def ejecutar_continuo(ruta_config: Path, *, dormir=time.sleep) -> None:
    """Recorre el RSS, procesa, descansa y repite. Un fallo no detiene el ciclo."""
    espera = 5
    while True:
        try:
            # Se relee en cada vuelta para aplicar cambios sin reiniciar.
            config = Configuracion.cargar(ruta_config)
            espera = config.espera_minutos
            ejecutar_vuelta(config)
        except EjecucionActiva as error:
            LOG.info("%s", error)
        except Exception:
            LOG.exception("El ciclo falló; se intentará de nuevo")
        LOG.info("Esperando %d minutos antes del siguiente ciclo", espera)
        dormir(espera * 60)


def main() -> int:
    parser = argparse.ArgumentParser(description="Registro de incidentes desde RSS")
    parser.add_argument("--config", type=Path, default=Path("config/automatizacion.toml"))
    parser.add_argument("--log", type=Path, help="Archivo de diagnóstico para tareas de Windows")
    modos = parser.add_mutually_exclusive_group()
    modos.add_argument("--consultar", action="store_true", help="Consulta RSS y guarda en SQLite (modo predeterminado)")
    modos.add_argument("--continuo", action="store_true",
                       help="Consulta y procesa el RSS en ciclos, con una pausa entre cada uno")
    modos.add_argument("--capturar-rss", action="store_true", help="Guarda publicaciones RSS para el procesamiento")
    modos.add_argument("--procesar-rss", action="store_true", help="Procesa las capturas RSS guardadas")
    modos.add_argument("--verificar", action="store_true", help="Revisa la configuración local y el Excel")
    modos.add_argument("--verificar-conexion", action="store_true", help="Prueba RSS.app y OpenAI sin guardar datos")
    modos.add_argument("--revision", action="store_true", help="Muestra los casos pendientes de revisión")
    modos.add_argument("--bandeja", action="store_true", help="Lista incidentes para confirmación manual")
    modos.add_argument("--ver-incidente", metavar="ID", help="Muestra campos, fuentes e historial de un incidente")
    modos.add_argument("--guardar-revision", type=Path, metavar="JSON", help="Aplica una revisión manual")
    modos.add_argument("--cargar-hallazgos", type=Path, metavar="JSON", help="Carga hallazgos web pendientes de confirmar")
    modos.add_argument("--sugerir-correccion", nargs=2, metavar=("ID", "CAMPO"),
                       help="Pide al agente una sugerencia para un campo")
    modos.add_argument("--proponer-mejora", action="store_true", help="Pide al agente analizar correcciones confirmadas")
    modos.add_argument("--estado", action="store_true", help="Muestra si los incidentes están pendientes o subidos")
    modos.add_argument("--exportar-programado", action="store_true", help="Exporta si hoy corresponde el llenado")
    modos.add_argument("--solo-exportar", action="store_true", help="Solicita el llenado de aprobados según la agenda")
    modos.add_argument("--reprocesar", metavar="ENLACE", help="Devuelve un caso a la cola")
    args = parser.parse_args()
    try:
        handlers = None
        if args.log:
            args.log.parent.mkdir(parents=True, exist_ok=True)
            handlers = [RotatingFileHandler(args.log, maxBytes=5_000_000, backupCount=5, encoding="utf-8")]
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", handlers=handlers)
        if args.continuo:
            try:
                ejecutar_continuo(args.config)
            except KeyboardInterrupt:
                LOG.info("Ciclo continuo detenido")
            return 0
        config = Configuracion.cargar(args.config)
        if args.capturar_rss:
            ventana = config.ventana_busqueda
            if ventana and not ventana.cubre(datetime.now(LIMA).date()):
                return 0
            return 0 if capturar_rss(config) else 2
        modo_exportacion = args.exportar_programado or args.solo_exportar
        fecha_llenado = None
        if modo_exportacion:
            fecha_llenado = config.fecha_llenado(datetime.now(timezone.utc))
            if fecha_llenado is None:
                if args.solo_exportar:
                    LOG.info("Llenado en espera de autorización expresa y de la agenda de Lima")
                return 0
        catalogo = CatalogoUbigeo(config.ubigeo)
        catalogo.validar_zonas(config.zonas)
        geocodificador = crear_geocodificador(config)
        excel = ExportadorExcel(config.excel, config.hoja, config.tabla)
        if args.verificar:
            historico = excel.inspeccionar(catalogo)
            LOG.info("Excel compatible: %s / %s. Filas históricas utilizables: %d",
                     config.hoja, config.tabla, len(historico))
            try:
                config.comprobar_conexion()
                LOG.info("Feeds y variables de entorno configurados")
            except ValueError as error:
                LOG.info("Conexión pendiente: %s", error)
            return 0
        if args.verificar_conexion:
            config.comprobar_conexion()
            cantidad = sum(len(list(consultar())) for consultar in fuentes_rss(config))
            LOG.info("RSS accesible. Publicaciones devueltas: %d", cantidad)
            crear_clasificador(config).clasificar(
                Publicacion("", "Boletín cultural", "La biblioteca anunció su nuevo horario de lectura.", "", "Prueba")
            )
            LOG.info("El clasificador respondió con un resultado válido")
            return 0
        if args.sugerir_correccion or args.proponer_mejora:
            with ejecucion_exclusiva(config.base), closing(sqlite3.connect(config.base)) as conexion:
                repositorio = RepositorioSQLite(conexion)
                if args.sugerir_correccion:
                    incidente, campo = args.sugerir_correccion
                    if campo not in CAMPOS:
                        raise ValueError("Campo inválido. Usa: " + ", ".join(CAMPOS))
                    caso = datos_revision(repositorio.caso_revision(incidente))
                    if caso["exportado"] or caso["estado"] == "descartado":
                        raise ValueError("El incidente está cerrado")
                    ejemplos = repositorio.ejemplos_revision(campo)
                else:
                    ejemplos = repositorio.ejemplos_revision()
            if args.sugerir_correccion:
                sugerencia = sugerir_correccion(agente_revision(config), caso, campo, ejemplos)
                with ejecucion_exclusiva(config.base), closing(sqlite3.connect(config.base)) as conexion:
                    RepositorioSQLite(conexion).guardar_sugerencia(sugerencia)
                imprimir_json(sugerencia)
            elif ejemplos:
                imprimir_json(agente_revision(config).proponer(ejemplos))
            else:
                imprimir_json({"area": "sin_patron", "hallazgo": "Todavía no hay correcciones confirmadas"})
            return 0
        with ejecucion_exclusiva(config.base), closing(sqlite3.connect(config.base)) as conexion:
            repositorio = RepositorioSQLite(conexion)
            if args.estado:
                print(json.dumps(repositorio.estados_incidentes(), ensure_ascii=True, indent=2))
                return 0
            if args.revision:
                print(json.dumps(repositorio.revision(), ensure_ascii=True, indent=2))
                return 0
            if args.bandeja:
                imprimir_json(repositorio.bandeja_revision())
                return 0
            if args.ver_incidente:
                imprimir_json(datos_revision(repositorio.caso_revision(args.ver_incidente)))
                return 0
            if args.cargar_hallazgos:
                imprimir_json(cargar_hallazgos(leer_hallazgos(args.cargar_hallazgos), repositorio, catalogo, config.zonas))
                return 0
            if args.guardar_revision:
                if repositorio.estado(EXPORTACION_EN_CURSO) == "1":
                    repositorio.confirmar_exportacion(excel.ids_exportados())
                    repositorio.guardar_estado(EXPORTACION_EN_CURSO, "0")
                guardar_revision_manual(repositorio, catalogo, config, args.guardar_revision)
                return 0
            if modo_exportacion:
                if repositorio.estado(ULTIMO_LLENADO) == fecha_llenado:
                    return 0
                if not repositorio.por_exportar():
                    return 0
                if repositorio.estado(EXPORTACION_EN_CURSO) != "1":
                    completar_coordenadas_pendientes(repositorio, geocodificador)
                if Configuracion.cargar(args.config).fecha_llenado(datetime.now(timezone.utc)) != fecha_llenado:
                    return 0
                if not exportar_pendientes(repositorio, excel):
                    return 2
                repositorio.guardar_estado(ULTIMO_LLENADO, fecha_llenado)
                LOG.info("Llenado programado completado para %s", fecha_llenado)
                return 0
            if args.reprocesar:
                if not repositorio.reprocesar(enlace_canonico(args.reprocesar)):
                    raise ValueError("El enlace debe corresponder a un caso en revisión o descartado")
                LOG.info("Publicación disponible para el siguiente ciclo")
                return 0
            completo = consultar_si_corresponde(
                config, repositorio, catalogo, geocodificador, excel, desde_capturas=args.procesar_rss,
            )
            return 0 if completo else 2
    except EjecucionActiva as error:
        LOG.info("%s", error)
        if any((args.bandeja, args.ver_incidente, args.guardar_revision, args.cargar_hallazgos,
                args.sugerir_correccion, args.proponer_mejora)):
            return 2
        return 0
    except (ErrorServicio, ErrorTemporal, OSError, ValueError, KeyError,
            BadZipFile, sqlite3.Error, etree.XMLSyntaxError) as error:
        LOG.error("%s", error)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
