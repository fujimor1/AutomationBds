import asyncio
import sqlite3
from contextlib import closing
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from starlette.datastructures import FormData
from starlette.responses import RedirectResponse, StreamingResponse

from incidentes_rss.aplicacion.llenar_ahora import huella_de, llenar_ahora
from incidentes_rss.aplicacion.procesar_publicacion import fecha_local
from incidentes_rss.aplicacion.resolver_noticia import ResolverNoticia
from incidentes_rss.dominio.incidente import Motivo
from incidentes_rss.infraestructura.decisiones import anotar
from incidentes_rss.infraestructura.exportador_excel import ExportadorExcel
from incidentes_rss.infraestructura.geografia import CatalogoReferencias
from incidentes_rss.infraestructura.repositorio_sqlite import EjecucionActiva
from ... import conglomerado
from ...compartido import (
    ESTADOS, abrir_repositorio, configuracion, es_htmx, formulario, paginacion, render, revisor, texto,
)

router = APIRouter()
TAMANO = 15
POR_ACLARAR = "por_aclarar"
AVISOS = {
    "no_es_accidente": "Noticia descartada: no es un accidente vehicular.",
    "ya_registrada": "La noticia quedó como fuente del incidente elegido.",
    "registrar": "Incidente registrado. Aparece en la lista para revisarlo.",
    "llenado": "Excel llenado. Los incidentes enviados aparecen en Exportados.",
}


async def eventos_bandeja(base):
    with closing(sqlite3.connect(base, timeout=.2)) as db:
        anterior = None
        reloj = asyncio.get_running_loop().time
        ultimo_envio = reloj()
        while True:
            version, = db.execute("PRAGMA data_version").fetchone()
            if version != anterior:
                anterior = version
                ultimo_envio = reloj()
                yield "event: bandeja\ndata: actualizada\n\n"
            elif reloj() - ultimo_envio >= 15:
                ultimo_envio = reloj()
                yield ": conectado\n\n"
            await asyncio.sleep(.75)


@router.get("/bandeja/eventos", name="eventos_bandeja")
def conexion_bandeja(request: Request):
    return StreamingResponse(eventos_bandeja(configuracion(request).base), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/", name="bandeja")
def bandeja(request: Request, estado: str = "",
            q: Annotated[str, Query(max_length=120)] = "", p: Annotated[int, Query(ge=1, le=1_000_000)] = 1,
            aviso: str = "", motivo: str = ""):
    conglomerado.actualizar(request.app)
    return mostrar_bandeja(request, estado, q, p, aviso=AVISOS.get(aviso, ""), motivo=motivo)


def pagina_llenado(request: Request, *, error: str = "", status: int = 200):
    with abrir_repositorio(request) as repositorio:
        pendientes = repositorio.por_exportar()
    return render(request, "llenado.html", seccion="bandeja", pendientes=pendientes, error=error,
                  huella=huella_de(pendientes), destino=str(configuracion(request).excel), status=status)


@router.get("/llenado", name="confirmar_llenado")
def confirmar_llenado(request: Request):
    conglomerado.actualizar(request.app)
    return pagina_llenado(request)


@router.post("/llenado", name="ejecutar_llenado")
def ejecutar_llenado(request: Request, datos: Annotated[FormData, Depends(formulario)]):
    config = configuracion(request)
    try:
        nombre = revisor(request, datos)
        if not conglomerado.actualizar(request.app):   # no escribir datos que en su BD ya cambiaron
            raise EjecucionActiva
        with abrir_repositorio(request, escritura=True) as repositorio:
            llenar_ahora(repositorio, ExportadorExcel(config.excel, config.hoja, config.tabla), config.excel,
                         config.base.parent / "respaldos_excel", texto(datos, "huella"), nombre)
    except ValueError as error:
        return pagina_llenado(request, error=str(error), status=422)
    except (EjecucionActiva, OSError):
        return pagina_llenado(request, status=409,
                              error="La base o el Excel están en uso. Ciérralos y vuelve a intentarlo.")
    destino = request.url_for("bandeja").include_query_params(aviso="llenado")
    return RedirectResponse(f"{destino.path}?{destino.query}", status_code=303)


@router.post("/por-aclarar", name="resolver_noticia")
def resolver(request: Request, datos: Annotated[FormData, Depends(formulario)]):
    config = configuracion(request)
    accion, enlace = texto(datos, "accion"), texto(datos, "enlace")
    try:
        nombre = revisor(request, datos)
        geo = CatalogoReferencias(config.referencias, config.consultar_ign, lugares=config.lugares)
        with abrir_repositorio(request, escritura=True) as repositorio:
            servicio = ResolverNoticia(repositorio, request.app.state.catalogo, geo, config.zonas)
            publicacion, incidente = servicio.ejecutar(enlace, accion, nombre, texto(datos, "incidente"))
        anotar(config.base, accion, nombre, publicacion, incidente)
    except ValueError as error:
        return mostrar_bandeja(request, POR_ACLARAR, "", 1, error=str(error), status=422)
    except (EjecucionActiva, OSError):
        return mostrar_bandeja(request, POR_ACLARAR, "", 1, status=409,
                               error="La automatización está usando la base. Vuelve a intentarlo.")
    destino = request.url_for("bandeja").include_query_params(estado=POR_ACLARAR, aviso=accion)
    return RedirectResponse(f"{destino.path}?{destino.query}", status_code=303)


def mostrar_bandeja(request: Request, estado: str, q: str, p: int, *, aviso: str = "", error: str = "",
                    status: int = 200, motivo: str = ""):
    motivo = motivo if motivo in [m.value for m in Motivo] else ""
    estado = estado if estado in ESTADOS or estado == POR_ACLARAR else ""
    q = q.strip()
    config = configuracion(request)
    ventana = config.ventana_busqueda
    with abrir_repositorio(request) as repositorio:
        conteos = repositorio.resumen_bandeja(ventana)
        ultimo_ciclo = repositorio.ultimo_ciclo_rss()
        ultimo_llenado = repositorio.estado("ultimo_llenado_programado")
        cantidad_por_aclarar = repositorio.cantidad_noticias_por_aclarar(ventana)
        abiertos = repositorio.incidentes_abiertos(ventana) if estado == POR_ACLARAR else []

        def listar(numero):
            if estado == POR_ACLARAR:
                return repositorio.listar_noticias_por_aclarar(q, numero, TAMANO, ventana)
            return repositorio.listar_bandeja(estado, q, numero, TAMANO, ventana, motivo=motivo)

        filas, total = listar(p)
        pagina = min(p, paginacion(p, total, TAMANO)["ultima"])
        if filas == [] and total and pagina != p:
            filas, total = listar(pagina)
    if estado == POR_ACLARAR:
        filas = [fila | {"publicada": fecha_local(fila["fecha_publicacion"])} for fila in filas]
    url = request.url_for("bandeja")

    def enlace(*, filtro=estado, numero=1):
        valores = {"estado": filtro, "motivo": motivo, "q": q, "p": numero if numero > 1 else ""}
        destino = url.include_query_params(**{clave: valor for clave, valor in valores.items() if valor})
        return destino.path + ("?" + destino.query if destino.query else "")

    zonas = config.zonas
    cobertura = "Áncash" if zonas == ("02",) else "UBIGEO " + ", ".join(zonas)
    nombres_dias = ("Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom")
    agenda = ""
    if config.hora_llenado is not None:
        dias = ", ".join(nombres_dias[dia] for dia in sorted(config.dias_llenado))
        agenda = f"{dias} · {config.hora_llenado:%H:%M}"
    fragmento = es_htmx(request) and request.method == "GET"
    return render(request, "bandeja_resultados.html" if fragmento else "bandeja.html", seccion="bandeja",
                  conteos=conteos, filas=filas, estado=estado, q=q, cobertura=cobertura,
                  enlace=enlace, paginas=paginacion(pagina, total, TAMANO), agenda=agenda,
                  fecha_autorizada=config.fecha_exportacion_autorizada, ultimo_llenado=ultimo_llenado,
                  ultimo_ciclo=ultimo_ciclo,
                  fragmento=fragmento, cantidad_por_aclarar=cantidad_por_aclarar,
                  ventana_busqueda=config.ventana_busqueda, abiertos=abiertos, aviso=aviso, error=error,
                  motivo=motivo, motivos=[(m.value, m.value.capitalize()) for m in Motivo], status=status)


@router.get("/historial", name="historial")
def historial(request: Request, p: Annotated[int, Query(ge=1, le=1_000_000)] = 1):
    ventana = configuracion(request).ventana_busqueda
    with abrir_repositorio(request) as repositorio:
        eventos, total = repositorio.historial_reciente(p, TAMANO, ventana)
        pagina = min(p, paginacion(p, total, TAMANO)["ultima"])
        if not eventos and total and pagina != p:
            eventos, total = repositorio.historial_reciente(pagina, TAMANO, ventana)
    return render(request, "historial.html", seccion="historial", eventos=eventos,
                  paginas=paginacion(pagina, total, TAMANO))
