from dataclasses import dataclass
from typing import Protocol

from ..dominio.incidente import Incidente, Publicacion, Ubicacion


class ErrorTemporal(Exception):
    pass


class RespuestaInvalida(ErrorTemporal):
    pass


class ErrorServicio(Exception):
    pass


@dataclass(frozen=True)
class Coordenadas:
    latitud: float
    longitud: float
    fuente: str
    precision: str = "exacta"


class Clasificador(Protocol):
    def clasificar(self, publicacion: Publicacion) -> dict: ...


class CatalogoGeografico(Protocol):
    def resolver(self, departamento: str, provincia: str, distrito: str) -> Ubicacion: ...


class Geocodificador(Protocol):
    def buscar(self, ubicacion: Ubicacion, pistas: dict[str, str]) -> Coordenadas | None: ...

    def respaldo_administrativo(self, ubicacion: Ubicacion) -> Coordenadas | None: ...


class FuenteOriginal(Protocol):
    def ampliar(self, publicacion: Publicacion) -> Publicacion: ...


class Repositorio(Protocol):
    def guardar_texto_original(self, enlace: str, descripcion: str) -> None: ...

    def finalizar(self, enlace: str, estado: str, motivo: str, candidato: dict,
                  incidente_id: str | None = None) -> None: ...

    def candidatos(self, incidente: Incidente) -> list[Incidente]: ...

    def objetivos_seguimiento(self, enlace: str) -> set[str]: ...

    def registrar_incidente(self, incidente: Incidente, candidato: dict,
                            coordenadas: Coordenadas | None) -> None: ...

    def incidente_vinculado(self, enlace: str) -> Incidente | None: ...

    def seguimiento_abierto(self, incidente_id: str) -> bool: ...

    def vincular(self, incidente: Incidente, candidato: dict, anterior: Incidente,
                 coordenadas: Coordenadas | None) -> None: ...
