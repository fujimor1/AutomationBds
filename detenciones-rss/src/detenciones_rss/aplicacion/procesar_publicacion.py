"""De una publicación a un caso por revisar, o el motivo por el que se descarta."""
from ..dominio import extraccion
from ..dominio.delitos import PENDIENTE
from ..dominio.unidades import unidad_de
from .puertos import Clasificador, PaginaOriginal, Ubicador


class ProcesarPublicacion:
    def __init__(self, clasificador: Clasificador, ubicador: Ubicador, original: PaginaOriginal):
        self.clasificador, self.ubicador, self.original = clasificador, ubicador, original

    def ejecutar(self, p, publicada):
        if not extraccion.es_detencion(p.texto):
            return "no_es_detencion"
        texto = p.texto
        if original := self.original.texto(p.enlace):
            texto += " " + original
        lugar = self.ubicador.ubicar(texto)
        if lugar["en_ancash"] == "no":
            return "fuera_de_ancash"
        delitos = self.clasificador.clasificar(p.texto)
        delito, probabilidad = delitos[0]
        total, hombres, mujeres = extraccion.detenidos(p.texto)
        fecha = extraccion.fecha_hecho(p.texto, publicada)
        datos = dict(
            fecha=fecha.isoformat(), delito=delito, provincia=lugar["provincia"] or PENDIENTE,
            distrito=lugar["distrito"] or PENDIENTE, banda=extraccion.banda(texto), detenidos=total,
            hombres=hombres, mujeres=mujeres, autoridad=extraccion.autoridad(unidad_de(texto)[0]),
            palabras="" if delito == PENDIENTE else extraccion.palabras_clave(delito, lugar["distrito"]),
            latitud=lugar["latitud"], longitud=lugar["longitud"], origen=lugar["origen"], descripcion=p.texto[:1500])
        notas = []
        if delito == PENDIENTE:
            notas.append("No es uno de los seis delitos o no está claro: elígelo o rechaza")
        if len(delitos) > 1:
            notas.append("También podría ser: " + ", ".join(d for d, _ in delitos[1:]))
        if lugar["en_ancash"] != "si":
            notas.append("No se reconoce el lugar: confirma que sea de Áncash")
        return dict(datos=datos, probabilidad=round(probabilidad, 3),
                    decision="revisar" if delito == PENDIENTE else "detencion", nota=" | ".join(notas))
