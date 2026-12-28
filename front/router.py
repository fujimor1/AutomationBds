import importlib
import logging

from fastapi import APIRouter, Request

from .compartido import configuracion
from .features.casos.rutas import router as casos
from .features.descargas.rutas import router as descargas
from .features.estado.rutas import router as estado

LOG = logging.getLogger(__name__)


def de_incidentes() -> list[APIRouter]:
    return [importlib.import_module(f"front.features.{f}.rutas").router for f in ("bandeja", "revision", "agente")]


def sin_incidentes() -> APIRouter:
    """Las direcciones de Incidentes que enlazan las demás páginas, cuando su código no carga: avisan y nada más."""
    router = APIRouter()

    def aviso(request: Request):
        configuracion(request)   # responde 503 con el motivo

    for direccion, nombre in (("/", "bandeja"), ("/historial", "historial"), ("/llenado", "confirmar_llenado"),
                              ("/incidentes/{identificador}", "ver_incidente")):
        router.add_api_route(direccion, aviso, name=nombre)
    return router


def crear() -> tuple[APIRouter, str]:
    """(rutas, por qué no cargó Incidentes)."""
    router, error = APIRouter(), ""
    try:
        propias = de_incidentes()
    except Exception as excepcion:
        LOG.exception("No se pudo cargar el código de Incidentes")
        propias, error = [sin_incidentes()], f"{type(excepcion).__name__}: {excepcion}"
    # casos va al final: su ruta /{modulo} aceptaría también /historial.
    for feature in (estado, descargas, *propias, casos):
        router.include_router(feature)
    return router, error
