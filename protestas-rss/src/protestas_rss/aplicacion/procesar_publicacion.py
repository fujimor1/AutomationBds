"""De una publicación a un caso por revisar, o el motivo por el que se descarta."""
from ..dominio import criterios
from ..dominio.criterios import medir
from ..dominio.fechas import fecha_hecho
from ..dominio.motivos import PENDIENTE
from ..dominio.titulos import palabras, titulo_de
from .puertos import Clasificador, PaginaOriginal, Ubicador


class ProcesarPublicacion:
    def __init__(self, clasificador: Clasificador, ubicador: Ubicador, original: PaginaOriginal):
        self.clasificador, self.ubicador, self.original = clasificador, ubicador, original

    def ejecutar(self, p, publicada):
        decision, probabilidad = self.clasificador.clasificar(p.texto)
        if decision == "no":
            return "no_es_protesta"
        if decision == "anuncio":
            return "solo_anuncio"
        texto = p.texto
        if original := self.original.texto(p.enlace):
            texto += " " + original
        medidas, faltan = criterios.leer(texto)
        lugar = self.ubicador.ubicar(texto, medidas["tipo"])
        if lugar["en_ancash"] == "no":
            return "fuera_de_ancash"
        motivo, seguridad = self.clasificador.motivo_de(p.texto)
        datos = dict(fecha=fecha_hecho(p.texto, publicada).isoformat(), nombre=titulo_de(p.titulo, p.descripcion),
                     provincia=lugar["provincia"] or PENDIENTE, distrito=lugar["distrito"] or PENDIENTE,
                     lugar=lugar["lugar"] or PENDIENTE, motivo=motivo, ente=criterios.ente(p.texto), **medidas,
                     latitud=lugar["latitud"], longitud=lugar["longitud"], origen=lugar["origen"],
                     palabras=palabras(p.texto[:700]), faltan=faltan)
        medir(datos)
        notas = []
        if decision == "revisar":
            notas.append("No está claro que sea una protesta en curso: confírmalo")
        if lugar["en_ancash"] != "si":
            notas.append("No se reconoce el lugar: confirma que sea de Áncash")
        if lugar["aviso"]:
            notas.append(f"Ubicación: {lugar['aviso']}")
        if seguridad < .5:
            notas.append("Motivo poco seguro: confírmalo")
        if faltan:
            notas.append(criterios.nota_faltan(faltan))
        return dict(datos=datos, probabilidad=probabilidad, decision=decision, nota=" | ".join(notas))
