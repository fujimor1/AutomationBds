"""Lo que el flujo necesita de fuera: el adaptador de cada BD y, de infraestructura/, dónde guardar, leer y escribir."""
import datetime as dt
from collections.abc import Callable, Iterable
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Protocol

from ..dominio.publicacion import Publicacion


class Adaptador(Protocol):
    """Lo propio de cada BD. Además, si le hace falta:
      ordenar(publicaciones)          en qué orden se procesan
      bloques, contrastar, falta, mejora, tras_alimentar   qué puede aportar otra fuente (ver dominio/alimentar.py)
    """
    titulo: str
    campos: list            # (clave, etiqueta, opciones)
    columnas_lista: list    # (clave, etiqueta)
    hoja: str
    tabla: str
    enlaces_bd: set         # lo que ya está en la BD
    hechos_bd: list

    def preparar(self, bd: Path) -> None: ...   # carga modelo y catálogos, y lee la BD

    def procesar(self, p: Publicacion, fecha: dt.datetime) -> dict | str: ...
    # dict(datos, probabilidad, decision, nota) o el motivo de descarte

    def mismo_hecho(self, a: dict, b: dict) -> bool: ...

    def corregir(self, datos: dict, forma: dict) -> None: ...

    def validar(self, datos: dict) -> str: ...   # el error, o ""

    def fila(self, datos: dict, enlace: str) -> dict: ...   # {columna del Excel: valor}


class Almacen(Protocol):
    """Los casos, su historial, las noticias recibidas y las consultas. Se abre con 'with' en cada operación."""

    def recibir(self, publicaciones: Iterable[Publicacion]) -> int: ...

    def por_procesar(self) -> list[tuple[Publicacion, int]]: ...

    def resolver(self, enlace: str, estado: str, motivo: str = "") -> None: ...

    def aplazar(self, enlace: str, intentos: int, espera: int, clase: str, error: str) -> None: ...

    def agregar(self, p: Publicacion, probabilidad, decision, datos, estado, duplicado_de, nota) -> int: ...

    def lista(self, estado: str | None = None) -> list[dict]: ...

    def uno(self, id_: int) -> dict | None: ...


AbrirAlmacen = Callable[[Path], AbstractContextManager[Almacen]]
# (publicaciones, fallos [dict(origen, clase, mensaje)], cuántas fuentes hay)
LeerFuentes = Callable[[dict], tuple[list[Publicacion], list[dict], int]]
Escribir = Callable[[Path, str, str, list, Path], None]     # (bd, hoja, tabla, filas, carpeta de respaldos)
Cerrojo = Callable[[Path, Exception], AbstractContextManager]
