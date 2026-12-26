"""Lo que los casos de uso necesitan de fuera. La infraestructura lo cumple; las pruebas pueden usar dobles."""
from typing import Protocol


class Clasificador(Protocol):
    def clasificar(self, texto: str) -> list[tuple[str, float]]:
        """Los delitos hallados con su probabilidad, del más al menos probable."""
        ...


class Ubicador(Protocol):
    def ubicar(self, texto: str) -> dict: ...


class PaginaOriginal(Protocol):
    def texto(self, enlace: str) -> str:
        """El texto de la noticia en su medio, o "" si no se pudo leer."""
        ...
