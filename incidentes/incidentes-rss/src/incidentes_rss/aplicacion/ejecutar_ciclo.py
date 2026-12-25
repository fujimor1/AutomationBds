import logging
from collections.abc import Callable, Iterable
from typing import Protocol

from ..dominio.incidente import Publicacion
from .procesar_publicacion import ProcesarPublicacion
from .puertos import ErrorServicio, ErrorTemporal, RespuestaInvalida

LOG = logging.getLogger(__name__)


class EstadoCiclo(Protocol):
    def recibir(self, publicaciones: Iterable[Publicacion]) -> None: ...
    def pendientes(self) -> list[tuple[Publicacion, int]]: ...
    def aplazar(self, enlace: str, intentos: int, motivo: str) -> None: ...
    def finalizar(self, enlace: str, estado: str, motivo: str, candidato: dict) -> None: ...
    def por_exportar(self) -> list[dict]: ...
    def confirmar_exportacion(self, identificadores: list[str]) -> None: ...


def sincronizar(repositorio: EstadoCiclo, exportar: Callable[[list[dict]], list[str]]) -> bool:
    pendientes = repositorio.por_exportar()
    if not pendientes:
        return True
    try:
        confirmados = exportar(pendientes)
    except (ErrorTemporal, ValueError, OSError) as error:
        LOG.warning("Exportación pendiente (%d): %s", len(pendientes), error)
        return False
    repositorio.confirmar_exportacion(confirmados)
    LOG.info("Exportación confirmada para %d incidentes", len(confirmados))
    return True


def ejecutar_ciclo(repositorio: EstadoCiclo, procesar: ProcesarPublicacion,
                   fuentes: Iterable[Callable[[], Iterable[Publicacion]]],
                   exportar: Callable[[list[dict]], list[str]] | None = None) -> bool:
    correcto = True
    for consultar in fuentes:
        try:
            repositorio.recibir(consultar())
        except (ErrorTemporal, ErrorServicio) as error:
            LOG.warning("Una fuente RSS quedó pendiente: %s", error)
            correcto = False

    for publicacion, intentos in repositorio.pendientes():
        try:
            estado = procesar.ejecutar(publicacion)
            LOG.info("Publicación procesada: %s", estado)
        except RespuestaInvalida as error:
            repositorio.finalizar(publicacion.enlace, "revision", f"Respuesta de la IA rechazada: {error}", {})
            LOG.warning("Respuesta de la IA rechazada, pasa a revisión: %s", error)
        except ErrorTemporal as error:
            repositorio.aplazar(publicacion.enlace, intentos + 1, str(error))
            LOG.warning("Clasificación pendiente: %s", error)
            correcto = False
        except ErrorServicio as error:
            LOG.error("Servicio de clasificación rechazó la solicitud: %s", error)
            correcto = False
            break
    if exportar is not None:
        return sincronizar(repositorio, exportar) and correcto
    return correcto
