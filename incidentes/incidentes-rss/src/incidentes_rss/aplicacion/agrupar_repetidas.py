"""Revisa de nuevo lo pendiente y junta las noticias repetidas.

Nunca borra: las publicaciones cambian de incidente y los incidentes repetidos quedan
descartados con su motivo. Lo aprobado o exportado no se modifica.
"""
from datetime import date, timedelta
from uuid import uuid4

from ..dominio.incidente import Incidente, Motivo, pistas_de
from ..dominio.mismo_hecho import agrupar, rasgos
from ..dominio.zonas import Cobertura, evaluar_zona
from .alimentar_incidente import AlimentarIncidente
from .procesar_publicacion import fecha_local

LUGAR = ("lugar", "centro_poblado", "via", "cruce", "referencia")


class AgruparRepetidas:
    def __init__(self, repositorio, catalogo, geocodificador, zonas: tuple[str, ...],
                 usar_fecha_publicacion: bool = False):
        self.usar_fecha_publicacion = usar_fecha_publicacion
        self.repositorio = repositorio
        self.catalogo = catalogo
        self.geocodificador = geocodificador
        self.zonas = zonas

    def ejecutar(self, desde: date) -> dict[str, int]:
        elementos = []
        for incidente in self.repositorio.incidentes_agrupables(desde - timedelta(days=2)):
            elementos.append(("incidente", incidente,
                              rasgos("\n".join(incidente["textos"]), incidente["fecha"])))
        for noticia in self.repositorio.noticias_agrupables():
            fecha = fecha_local(noticia["publicacion"].fecha_publicacion)
            if fecha and fecha >= desde:
                elementos.append(("noticia", noticia, rasgos(noticia["publicacion"].texto, fecha)))
        cuenta = {"unidas": 0, "incidentes_fusionados": 0, "incidentes_creados": 0, "repetidas": 0}
        razones = {}
        grupos = agrupar([e[2] for e in elementos], razones)
        # Cada unión queda explicada para que una persona pueda comprobarla en el panel.
        self.explicacion = {}
        for i, (j, motivo) in razones.items():
            otro = " ".join(elementos[j][2].texto.split())[:70]
            self.explicacion[id(elementos[i][1])] = f"{motivo}. Coincide con «{otro}…»"
        for posiciones in grupos:
            if len(posiciones) < 2:
                continue
            incidentes = [elementos[i][1] for i in posiciones if elementos[i][0] == "incidente"]
            todas = [elementos[i][1] for i in posiciones if elementos[i][0] == "noticia"]
            noticias = [n for n in todas if not n.get("antigua")]
            antiguas = [n for n in todas if n.get("antigua")]
            if incidentes and antiguas:
                fecha = min(n["candidato"].get("fecha_hecho", "") for n in antiguas)
                for incidente in incidentes:
                    self.repositorio.dudar_de_la_fecha(
                        incidente["id"], f"Una fuente indica que ocurrió el {fecha}, fuera del periodo")
            if incidentes:
                self._sobre_incidente(incidentes, noticias, cuenta)
            elif antiguas:
                # Hablan de un accidente anterior al periodo: no hace falta revisarlas.
                for noticia in noticias:
                    self.repositorio.marcar_repetida(noticia["publicacion"].enlace,
                                                     antiguas[0]["publicacion"].enlace)
                    cuenta["repetidas"] += 1
            elif len(noticias) > 1:
                self._sin_incidente(noticias, cuenta)
        return cuenta

    def _sobre_incidente(self, incidentes: list[dict], noticias: list[dict], cuenta: dict):
        # Manda lo aprobado por una persona; después, lo más completo.
        incidentes.sort(key=lambda i: (not i["cerrado"], -len(i["ubigeo"]), -len(i["textos"])))
        principal, resto = incidentes[0], incidentes[1:]
        for otro in resto:
            if not otro["cerrado"]:
                if not principal["cerrado"]:
                    self._heredar_fecha(principal["id"], otro["id"])
                self.repositorio.fusionar(otro["id"], principal["id"], self.explicacion.get(id(otro), ""))
                cuenta["incidentes_fusionados"] += 1
        for noticia in noticias:
            self.repositorio.adjuntar(noticia["publicacion"].enlace, principal["id"],
                                      self.explicacion.get(id(noticia), ""))
            cuenta["unidas"] += 1
        if not principal["cerrado"]:
            candidatos = [n["candidato"] for n in noticias]
            self._completar(principal["id"], candidatos)
            actual, _, _ = self.repositorio.incidente_y_precision(principal["id"])
            escritas = [date.fromisoformat(c["fecha_hecho"]) for c in candidatos if c.get("fecha_hecho")]
            if escritas and "fecha_asumida" in actual.detalles and min(escritas) <= actual.fecha:
                self.repositorio.fijar_fecha(principal["id"], min(escritas))
            AlimentarIncidente(self.repositorio, self.catalogo, self.geocodificador).ejecutar(principal["id"])

    def _heredar_fecha(self, principal: str, otro: str):
        """Una fecha escrita en la noticia vale más que la tomada del día en que se publicó (un velorio, un entierro)."""
        queda, _, _ = self.repositorio.incidente_y_precision(principal)
        sale, _, _ = self.repositorio.incidente_y_precision(otro)
        if "fecha_asumida" in queda.detalles and "fecha_asumida" not in sale.detalles and sale.fecha <= queda.fecha:
            self.repositorio.fijar_fecha(principal, sale.fecha)

    def _completar(self, incidente_id: str, candidatos: list[dict]):
        """El incidente toma el punto más concreto que aporte alguna de sus noticias."""
        incidente, precision, lugar_actual = self.repositorio.incidente_y_precision(incidente_id)
        if precision != "administrativa" and not lugar_actual.lower().startswith(("v", "av", "carretera")):
            return
        for datos in candidatos:
            # Solo un paraje o punto concreto mejora a una calle entera.
            if not datos.get("lugar") or datos["lugar"].lower() == datos.get("via", "").lower():
                continue
            detalles = {c: datos[c] for c in LUGAR if datos.get(c)}
            punto = self.geocodificador.buscar(
                incidente.ubicacion, {**pistas_de(detalles, incidente.titulo), "precision_geografica": "tramo"})
            if punto and punto.precision == "referencia":
                self.repositorio.mejorar_punto(incidente_id, detalles["lugar"], punto)
                return

    def _sin_incidente(self, noticias: list[dict], cuenta: dict):
        noticias.sort(key=lambda n: (not n["candidato"].get("distrito"), not n["candidato"].get("provincia"),
                                     not n["candidato"].get("departamento"),
                                     -len(n["publicacion"].texto)))
        principal, resto = noticias[0], noticias[1:]
        datos, publicacion = principal["candidato"], principal["publicacion"]
        ubicacion = self.catalogo.resolver(datos.get("departamento", ""), datos.get("provincia", ""),
                                           datos.get("distrito", ""))
        # Un incidente nuevo exige al menos una noticia que el clasificador dé por accidente.
        seguro = any(n["candidato"].get("decision") == "incluir" for n in noticias)
        if seguro and evaluar_zona(ubicacion.ubigeo, self.zonas) == Cobertura.DENTRO:
            detalles = {c: datos[c] for c in (*LUGAR, "hora", "placa") if datos.get(c)}
            escrita = datos.get("fecha_hecho")
            if not escrita and self.usar_fecha_publicacion:
                detalles["fecha_asumida"] = "1"
            fecha = date.fromisoformat(escrita) if escrita else fecha_local(publicacion.fecha_publicacion)
            incidente = Incidente(uuid4().hex, Motivo.ACCIDENTE, fecha, ubicacion,
                                  datos.get("titulo") or publicacion.titulo, publicacion.enlace, detalles,
                                  not escrita and not self.usar_fecha_publicacion)
            punto = self.geocodificador.buscar(
                ubicacion, {**pistas_de(detalles, incidente.titulo),
                            "precision_geografica": datos.get("precision_geografica", "tramo")})
            self.repositorio.crear_desde_revision(incidente, datos, punto)
            cuenta["incidentes_creados"] += 1
            for noticia in resto:
                self.repositorio.adjuntar(noticia["publicacion"].enlace, incidente.id,
                                          self.explicacion.get(id(noticia), ""))
                cuenta["unidas"] += 1
        else:  # dudoso o sin zona: queda una sola para que decida una persona
            for noticia in resto:
                self.repositorio.marcar_repetida(noticia["publicacion"].enlace, publicacion.enlace)
                cuenta["repetidas"] += 1
