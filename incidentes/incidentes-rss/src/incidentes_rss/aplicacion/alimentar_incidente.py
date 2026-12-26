"""Las fuentes de un incidente completan los datos que le faltan.

Solo llena lo vacío: lo que corrigió una persona, lo aprobado y lo exportado no cambian. Si dos fuentes dan lugares
distintos no se elige: queda anotado en la evolución.
"""
from dataclasses import replace
from datetime import date

from ..dominio.deduplicacion import comparten_nombre, fecha_flexible
from ..dominio.incidente import pistas_de

NIVEL = {"administrativa": 1, "referencia": 2, "exacta": 3}
DEL_LUGAR = ("centro_poblado", "via", "cruce")   # van con el lugar de la misma noticia, para no cruzar datos


class AlimentarIncidente:
    def __init__(self, repositorio, catalogo, geocodificador):
        self.repositorio, self.catalogo, self.geocodificador = repositorio, catalogo, geocodificador

    def ejecutar(self, incidente_id: str) -> bool:
        cambio = False
        for enlace, candidato in self.repositorio.candidatos_de(incidente_id):
            cambio = self._tomar(incidente_id, enlace, candidato) or cambio
        return cambio

    def _tomar(self, incidente_id: str, enlace: str, c: dict) -> bool:
        abierto = self.repositorio.para_alimentar(incidente_id)
        if abierto is None:
            return False
        actual, punto, tocados = abierto
        zona = actual.ubicacion
        otra = self.catalogo.resolver(c.get("departamento", ""), c.get("provincia", ""), c.get("distrito", ""))
        if not (otra.ubigeo.startswith(zona.ubigeo) or zona.ubigeo.startswith(otra.ubigeo)):
            self.repositorio.anotar_diferencia(incidente_id, enlace, "Otra fuente da una ubicación distinta: " + " / ".join(
                p for p in (otra.provincia, otra.distrito) if p))
            return False
        if len(otra.ubigeo) > len(zona.ubigeo) and not tocados & {"departamento", "provincia", "distrito"}:
            zona = otra
        detalles = dict(actual.detalles)
        if "ubicacion_en_revision" not in detalles:
            for campo in ("lugar", "ruta_km"):
                valor = (c.get(campo) or "").strip()
                if len(valor) < 4 or campo in tocados:   # "Km" suelto no es un lugar
                    continue
                if not detalles.get(campo):
                    detalles[campo] = valor
                    if campo == "lugar":
                        detalles.update({k: c[k] for k in DEL_LUGAR if c.get(k)})
                elif campo == "lugar" and not comparten_nombre(detalles[campo], valor):
                    self.repositorio.anotar_diferencia(incidente_id, enlace, f"Otra fuente da un lugar distinto: {valor}")
        for campo in ("referencia", "hora", "placa"):
            if c.get(campo) and not detalles.get(campo) and campo not in tocados:
                detalles[campo] = c[campo]
        nuevo = replace(actual, ubicacion=zona, detalles=detalles)
        if c.get("fecha_hecho") and fecha_flexible(actual) and "fecha" not in tocados:
            escrita = date.fromisoformat(c["fecha_hecho"])
            if 0 <= (actual.fecha - escrita).days <= 2:
                detalles.pop("fecha_asumida", None)
                nuevo = replace(nuevo, fecha=escrita, fecha_publicacion=False)
        if nuevo == actual:
            return False
        mejor = None
        ubicado = zona != actual.ubicacion or any(detalles.get(k) != actual.detalles.get(k) for k in ("lugar", "ruta_km", "referencia"))
        if ubicado and "coordenadas" not in tocados and (punto is None or punto.precision != "exacta"):
            hallado = self.geocodificador.buscar(zona, {**pistas_de(detalles, actual.titulo), "precision_geografica": "tramo"})
            if hallado and (punto is None or NIVEL[hallado.precision] > NIVEL[punto.precision]
                            or (hallado.precision == punto.precision == "administrativa" and zona != actual.ubicacion)):
                mejor = hallado
        self.repositorio.aplicar_fuente(nuevo, mejor, enlace)
        return True
