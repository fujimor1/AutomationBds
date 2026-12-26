import os
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from starlette.datastructures import FormData
from starlette.responses import RedirectResponse

from incidentes_rss.aplicacion.puertos import ErrorServicio, ErrorTemporal
from incidentes_rss.aplicacion.revision_manual import CAMPOS, datos_revision, sugerir_correccion
from incidentes_rss.infraestructura.agente_revision_openai import AgenteRevisionOpenAI
from incidentes_rss.infraestructura.repositorio_sqlite import EjecucionActiva
from ...compartido import LOG, configuracion, es_htmx, formulario, render, texto
from ...incidentes import abrir_repositorio, cargar_caso

router = APIRouter()
Formulario = Annotated[FormData, Depends(formulario)]
AREAS = {"clasificacion": "Clasificación", "geocodificacion": "Geocodificación", "deduplicacion": "Deduplicación"}


def crear_agente(request):
    config = configuracion(request)
    clave = os.getenv("OPENAI_API_KEY")
    if not clave:
        raise ValueError("El agente necesita OPENAI_API_KEY en el servidor.")
    return AgenteRevisionOpenAI(clave, config.modelo, config.esfuerzo, config.reglas_revision)


@router.get("/agente", name="agente")
def pagina_agente(request: Request):
    with abrir_repositorio(request) as repositorio:
        ejemplos = repositorio.ejemplos_revision(ventana=configuracion(request).ventana_busqueda)
    return render(request, "agente.html", seccion="agente", total=len(ejemplos), ejemplos=ejemplos[:8], areas=AREAS)


@router.post("/agente/propuestas", name="propuesta_mejora")
def proponer(request: Request, datos: Formulario):
    with abrir_repositorio(request) as repositorio:
        ejemplos = repositorio.ejemplos_revision(ventana=configuracion(request).ventana_busqueda)
    propuesta, error = None, ""
    if ejemplos:
        try:
            propuesta = crear_agente(request).proponer(ejemplos)
        except ValueError as excepcion:
            error = str(excepcion)
        except (ErrorServicio, ErrorTemporal) as excepcion:
            LOG.warning("No se pudo generar la propuesta: %s", excepcion)
            error = "El agente no pudo responder. Intenta nuevamente."
    else:
        error = "Todavía no hay correcciones confirmadas para analizar."
    return render(request, "propuesta.html" if es_htmx(request) else "agente.html", seccion="agente",
                  total=len(ejemplos), ejemplos=ejemplos[:8], referencias=ejemplos, areas=AREAS,
                  propuesta=propuesta, error=error)


@router.post("/incidentes/{identificador}/sugerencias/{campo}", name="sugerencia_campo")
def sugerencia(request: Request, identificador: str, campo: str, datos: Formulario):
    if campo not in CAMPOS:
        raise HTTPException(404, "El campo solicitado no existe.")
    with abrir_repositorio(request) as repositorio:
        caso = datos_revision(cargar_caso(request, repositorio, identificador))
        ejemplos = repositorio.ejemplos_revision(campo)
    propuesta, error = None, ""
    try:
        if caso["exportado"] or caso["estado"] == "descartado" or texto(datos, "version") != str(caso["version"]):
            raise ValueError("El incidente cambió. Recarga la página para ver la versión vigente.")
        propuesta = sugerir_correccion(crear_agente(request), caso, campo, ejemplos)
        with abrir_repositorio(request, escritura=True) as repositorio:
            repositorio.guardar_sugerencia(propuesta)
    except ValueError as excepcion:
        propuesta, error = None, str(excepcion)
    except (ErrorServicio, ErrorTemporal, EjecucionActiva) as excepcion:
        LOG.warning("Sugerencia de revisión pendiente: %s", excepcion)
        propuesta, error = None, "El agente no pudo completar la consulta. Vuelve a intentarlo."
    if es_htmx(request):
        return render(request, "sugerencia.html", seccion="bandeja", propuesta_campo=propuesta,
                      error_sugerencia=error, campo=campo)
    if error:
        return render(request, "error.html", seccion="bandeja", mensaje=error, status=422)
    destino = request.url_for("ver_incidente", identificador=identificador).path + f"#campo-{campo}"
    return RedirectResponse(destino, status_code=303)
