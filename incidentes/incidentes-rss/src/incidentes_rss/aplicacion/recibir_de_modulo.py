"""Homicidios y protestas aprobados en su propia BD entran a Incidentes ya resumidos.

Aquí no se corrigen: mandan los datos de su BD. Si se corrige allá, salen de la lista por exportar hasta que se vuelvan
a aprobar. Lo que ya está en el Excel no se toca. Si parece que el hecho ya estaba en el Excel de Incidentes, espera a
que una persona diga si es el mismo.
"""
import json
import re
from datetime import date

from ..dominio.incidente import Incidente, Motivo, normalizar
from .puertos import Coordenadas

MISMA, OTRA = "misma", "otra"
NO_ES_NOMBRE = re.compile(r"\b(hombre|mujer|joven|sujeto|varon|cadaver|cuerpo|asesin\w*|homicidio|crimen|muert\w*|matan?|sicari\w*|balacera|en)\b")


def _nombre(texto) -> set[str]:
    plano = normalizar(texto or "")
    return set() if not plano or plano == "desconocido" or NO_ES_NOMBRE.search(plano) else {p for p in plano.split() if len(p) > 2}


class RecibirDeModulo:
    def __init__(self, repositorio, catalogo):
        self.repositorio, self.catalogo = repositorio, catalogo

    def ejecutar(self, clave: str, motivo: Motivo, casos: list[dict]) -> int:
        previos = self.repositorio.de_modulo(clave)
        historicos = self.repositorio.historicos(motivo)
        cambios = 0
        for caso in casos:
            identificador = f"{clave}-{caso['id']}"
            previo = previos.get(identificador)
            aprobado = caso["estado"] in ("aprobado", "exportado")
            if (previo is None and not aprobado) or (previo and previo["exportado"]):
                continue
            if not aprobado:
                estado = "requiere_correccion" if caso["estado"] == "por_revisar" else "descartado"
                if previo["estado_revision"] != estado:
                    self.repositorio.estado_de_modulo(identificador, estado)
                    cambios += 1
                continue
            sin = lambda k: "" if normalizar(str(caso[k] or "")) in ("pendiente", "desconocido") else caso[k] or ""  # noqa: E731
            incidente = Incidente(identificador, motivo, date.fromisoformat(caso["fecha"]),
                                  self.catalogo.resolver("Áncash", sin("provincia"), sin("distrito")),
                                  caso["titulo"], caso["enlace"], {})
            detalles = {"modulo": clave, "caso": caso["id"], "fuentes": caso["fuentes"]}
            decision = json.loads(previo["detalles"]).get("decision", "") if previo else ""
            if not decision:
                parecido, seguro = self._registrado(incidente, caso.get("persona"), historicos)
                if parecido:
                    detalles["parecido"] = parecido
                    decision = MISMA if seguro else ""
            estado = {MISMA: "descartado", OTRA: "aprobado"}.get(
                decision, "requiere_correccion" if "parecido" in detalles else "aprobado")
            if decision:
                detalles["decision"] = decision
                if previo and "parecido" in json.loads(previo["detalles"]):
                    detalles["parecido"] = json.loads(previo["detalles"])["parecido"]
            punto = None
            if caso["latitud"] is not None and caso["longitud"] is not None:
                punto = Coordenadas(float(caso["latitud"]), float(caso["longitud"]), f"BD de {clave}", "exacta")
            cambios += self.repositorio.guardar_de_modulo(incidente, detalles, punto, estado)
        return cambios

    @staticmethod
    def _registrado(nuevo: Incidente, persona, historicos) -> tuple[str, bool]:
        """(a qué fila del Excel se parece, si es seguro que es la misma)."""
        dudoso = ""
        for h in historicos:
            dias = abs((nuevo.fecha - h.fecha).days)
            mismo_enlace = nuevo.enlace == h.enlace
            a, b = nuevo.ubicacion.ubigeo, h.ubicacion.ubigeo
            cerca = dias <= 1 and min(len(a), len(b)) >= 4 and (a.startswith(b) or b.startswith(a))
            texto = f"«{h.titulo}» · {h.fecha:%d/%m/%Y} · {h.ubicacion.distrito or h.ubicacion.provincia or 'Áncash'}"
            if nuevo.motivo == Motivo.HOMICIDIO:
                na, nb = _nombre(persona), _nombre(h.titulo)
                if len(na & nb) >= 2 and dias <= 2:
                    return texto, True
                if na and nb and not na & nb:   # otra víctima, aunque sea la misma noticia
                    continue
            elif mismo_enlace:
                return texto, True
            if mismo_enlace or cerca:
                dudoso = dudoso or texto
        return dudoso, False
