"""Lo que los casos de uso necesitan de fuera. La infraestructura lo cumple; las pruebas pueden usar dobles."""
from typing import Protocol


class Clasificador(Protocol):
    def clasificar(self, texto: str) -> tuple[str, float]: ...

    def motivo_de(self, texto: str) -> tuple[str, float]: ...


class Ubicador(Protocol):
    def ubicar(self, texto: str, tipo: str = "") -> dict: ...


class PaginaOriginal(Protocol):
    def texto(self, enlace: str) -> str:
        """El texto de la noticia en su medio, o "" si no se pudo leer."""
        ...
