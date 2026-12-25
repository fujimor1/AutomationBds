from typing import Protocol
from uuid import uuid4

from ..dominio.incidente import Incidente, Motivo, Publicacion
from ..dominio.zonas import Cobertura, evaluar_zona
from .procesar_publicacion import fecha_local
from .puertos import CatalogoGeografico


class RegistroHallazgos(Protocol):
    def registrar_hallazgo(self, incidente: Incidente, publicaciones: list[Publicacion]) -> tuple[str, bool]: ...


def cargar_hallazgos(datos, repositorio: RegistroHallazgos, catalogo: CatalogoGeografico,
                     zonas: tuple[str, ...]) -> list[dict]:
    if not isinstance(datos, list) or not datos:
        raise ValueError("Indica una lista de hallazgos con sus fuentes")
    hallazgos = []
    enlaces_usados = set()
    for grupo in datos:
        if not isinstance(grupo, dict) or not isinstance(grupo.get("fuentes"), list):
            raise ValueError("Cada hallazgo debe incluir sus fuentes")
        try:
            fuentes = [Publicacion(**fuente) for fuente in grupo["fuentes"]]
            titulo = grupo["titulo"].strip()
            lugar = grupo.get("lugar", "").strip()
            ubicacion = catalogo.resolver(grupo["departamento"], grupo.get("provincia", ""), grupo.get("distrito", ""))
        except (AttributeError, KeyError, TypeError) as error:
            raise ValueError("Los campos del hallazgo o sus fuentes tienen un formato inválido") from error
        if any(not all(isinstance(valor, str) for valor in (
                fuente.enlace, fuente.titulo, fuente.descripcion, fuente.fecha_publicacion, fuente.fuente
        )) for fuente in fuentes):
            raise ValueError("Los campos de cada fuente deben ser texto")
        enlaces = {fuente.enlace for fuente in fuentes}
        fechas = [fecha_local(fuente.fecha_publicacion) for fuente in fuentes]
        if (not titulo or not fuentes or "" in enlaces or None in fechas or len(enlaces) != len(fuentes)
                or enlaces & enlaces_usados or evaluar_zona(ubicacion.ubigeo, zonas) != Cobertura.DENTRO):
            raise ValueError(f"Revisa las fechas, fuentes y ubicación del hallazgo: {titulo}")
        enlaces_usados.update(enlaces)
        incidente = Incidente(uuid4().hex, Motivo.ACCIDENTE, min(fechas), ubicacion,
                              titulo, fuentes[0].enlace, {"lugar": lugar} if lugar else {}, True)
        hallazgos.append((incidente, fuentes))
    resultados = []
    for incidente, fuentes in hallazgos:
        identificador, nuevo = repositorio.registrar_hallazgo(incidente, fuentes)
        resultados.append({"id": identificador, "nuevo": nuevo, "titulo": incidente.titulo})
    return resultados
