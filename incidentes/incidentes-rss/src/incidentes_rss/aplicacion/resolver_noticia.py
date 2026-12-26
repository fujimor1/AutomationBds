"""La decisión de una persona sobre una noticia de "Por aclarar"."""
from datetime import date
from uuid import uuid4

from ..dominio.incidente import Incidente, Motivo, pistas_de
from ..dominio.zonas import Cobertura, evaluar_zona
from .alimentar_incidente import AlimentarIncidente
from .procesar_publicacion import fecha_local

ACCIONES = ("no_es_accidente", "ya_registrada", "registrar")
LUGAR = ("lugar", "centro_poblado", "via", "cruce", "referencia", "hora", "placa")


class ResolverNoticia:
    def __init__(self, repositorio, catalogo, geocodificador, zonas: tuple[str, ...]):
        self.repositorio = repositorio
        self.catalogo = catalogo
        self.geocodificador = geocodificador
        self.zonas = zonas

    def ejecutar(self, enlace: str, accion: str, revisor: str, incidente_id: str = "") -> tuple:
        """Devuelve la noticia y el enlace principal del incidente que la recibió, si hay."""
        if accion not in ACCIONES:
            raise ValueError("Selecciona qué hacer con la noticia.")
        noticia = self.repositorio.noticia_por_aclarar(enlace)
        if noticia is None:
            raise ValueError("La noticia ya fue resuelta. Recarga la página.")
        publicacion, candidato = noticia
        if accion == "no_es_accidente":
            self.repositorio.descartar_noticia(enlace, revisor)
            return publicacion, ""
        if accion == "ya_registrada":
            destino = self.repositorio.incidente_abierto(incidente_id)
            if destino is None:
                raise ValueError("Elige a qué incidente pertenece la noticia.")
            self.repositorio.vincular_por_persona(enlace, destino.id, revisor)
            AlimentarIncidente(self.repositorio, self.catalogo, self.geocodificador).ejecutar(destino.id)
            return publicacion, destino.enlace
        ubicacion = self.catalogo.resolver(candidato.get("departamento", ""), candidato.get("provincia", ""),
                                           candidato.get("distrito", ""))
        cobertura = evaluar_zona(ubicacion.ubigeo, self.zonas)
        if cobertura == Cobertura.FUERA and ubicacion.ubigeo:
            raise ValueError("La noticia está fuera de la zona de cobertura.")
        if cobertura != Cobertura.DENTRO:
            # La persona confirma la zona; provincia y distrito quedan pendientes.
            ubicacion = self.catalogo.resolver("Áncash", "", "")
        escrita = candidato.get("fecha_hecho")
        fecha = date.fromisoformat(escrita) if escrita else fecha_local(publicacion.fecha_publicacion)
        if fecha is None:
            raise ValueError("La noticia no tiene una fecha utilizable.")
        detalles = {c: candidato[c] for c in LUGAR if candidato.get(c)}
        if not escrita:
            detalles["fecha_asumida"] = "1"
        incidente = Incidente(uuid4().hex, Motivo.ACCIDENTE, fecha, ubicacion,
                              candidato.get("titulo") or publicacion.titulo, enlace, detalles)
        punto = self.geocodificador.buscar(
            ubicacion, {**pistas_de(detalles, incidente.titulo),
                        "precision_geografica": candidato.get("precision_geografica", "tramo")})
        self.repositorio.crear_desde_revision(incidente, candidato, punto, f"Registrada por {revisor}")
        return publicacion, enlace
