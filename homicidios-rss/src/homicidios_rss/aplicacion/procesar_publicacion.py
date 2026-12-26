"""De una publicación a un caso por revisar, o el motivo por el que se descarta."""
from ..dominio import extraccion
from ..dominio.victimas import habla_de_varias
from .puertos import Clasificador, Geocodificador, PaginaOriginal


class ProcesarPublicacion:
    def __init__(self, clasificador: Clasificador, geo: Geocodificador, original: PaginaOriginal, lugares: dict):
        """lugares: los distritos y provincias que ya usa la BD, con su centro."""
        self.clasificador, self.geo, self.original, self.lugares = clasificador, geo, original, lugares

    def ejecutar(self, p, publicada):
        veredicto = self.clasificador.clasificar(p.titulo, p.descripcion)
        if veredicto["decision"] == "no":
            return "no_es_homicidio"
        texto = p.texto
        if original := self.original.texto(p.enlace):
            texto += " " + original
        zona = extraccion.en_ancash(texto)
        if zona == "no":
            return "fuera_de_ancash"
        datos = extraccion.extraer(texto, publicada, self.lugares)
        lat, lon, precision = self.geo.buscar(datos["lugar"], datos["distrito"], datos["provincia"])
        datos.update(latitud=lat, longitud=lon, precision_coordenadas=precision)
        notas = []
        if veredicto["decision"] == "revisar":
            notas.append("El modelo duda: confirma que sea homicidio")
        if zona != "si":
            notas.append("No se reconoce el lugar: confirma que sea de Áncash")
        if habla_de_varias(p.texto):
            notas.append("La noticia habla de más de una víctima: agrega las otras, una por fila")
        return dict(datos=datos, probabilidad=veredicto["probabilidad"], decision=veredicto["decision"],
                    nota=" | ".join(notas))
