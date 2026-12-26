import re
import unicodedata
from pathlib import Path

from ...aplicacion.procesar_publicacion import fecha_local
from ...dominio.incidente import Motivo, Publicacion
from ..clasificador_openai import PROPIEDADES
from .fechas import fecha_del_hecho
from .frases import extraer, limpiar
from .lugares import PENDIENTE, Lugares, clave
from .reglas import SENALES, decidir
from .texto import para_modelo, sin_tildes
from .titulos import titulo_de

MARCA = "Clasificador propio"
HORA = r"\b([01]?\d|2[0-3]):[0-5]\d(\s*(a\.?\s?m\.?|p\.?\s?m\.?|horas|hrs))?"
PLACA = r"\bplaca\s*(?:de rodaje\s*)?[:#]?\s*([A-Z0-9]{3}-?\d{3})\b"
RUTA = r"(?P<ruta>PE\s?-?\s?\d{1,2}[A-Z]{0,2}\b|panamericana norte)"
KM = r"\b(?:km|kilometro)\.?\s*#?\s*(?P<km>\d{1,4})\b"
# En cualquiera de los dos órdenes: "PE-14 km 20" o "km 20 de la PE-14".
RUTA_KM = (rf"\b{RUTA}.{{0,40}}?{KM}", rf"{KM}.{{0,40}}?\b{RUTA}")


class ClasificadorLocal:
    """Misma salida que el clasificador anterior; lo que no consta queda vac\u00edo (PENDIENTE)."""

    def __init__(self, modelo: Path, ubigeo: Path, *, predictor=None, ubicar=None):
        if predictor is None:
            if not modelo.exists():
                raise ValueError(f"Falta el modelo {modelo}: ejecuta herramientas/entrenar_clasificador.py")
            import joblib

            predictor = joblib.load(modelo)
        self.predictor = predictor
        # Busca un nombre de lugar y devuelve la jurisdicción donde cae.
        self.ubicar = ubicar
        self.lugares = Lugares(ubigeo)

    def clasificar(self, publicacion: Publicacion) -> dict:
        texto = publicacion.texto
        probabilidad = float(self.predictor.predict_proba([para_modelo(texto)])[0][1])
        decision = decidir(probabilidad, texto)
        datos = dict.fromkeys(PROPIEDADES, "")
        datos.update(origen="local", probabilidad=f"{probabilidad:.2f}",
                     precision_geografica="desconocida")
        if decision == "no":
            datos.update(decision="descartar", observacion=f"{MARCA}: sin accidente vehicular")
            return datos
        lugar = self.lugares.reconocer(limpiar(texto))
        if lugar["en_ancash"] == "no":
            datos.update(decision="descartar",
                         observacion=f"{MARCA}: fuera de \u00c1ncash ({lugar['departamento']})")
            return datos
        valor = {c: "" if lugar[c] == PENDIENTE else lugar[c]
                 for c in ("departamento", "provincia", "distrito")}
        datos.update(valor, motivo=Motivo.ACCIDENTE.value, titulo=titulo_de(publicacion, {
                         c: o[0][2] for c, o in self.lugares.nombres.items()
                         if any(codigo.startswith("02") for _, codigo, _ in o)}),
                     evidencia_hecho=texto, evidencia_ubicacion=texto,
                     precision_geografica="administrativa", etapa="ocurrido")
        pistas, nombres = extraer(texto, set(self.lugares.nombres))
        datos.update(pistas)
        if pistas:
            datos["precision_geografica"] = "tramo"
        parajes, sitio = nombres, {c: datos[c] for c in ("centro_poblado", "lugar")}
        # "sector de Yanac": si es una jurisdicción, hay homónimos que señalan otro sitio.
        if not datos["provincia"] and clave(datos["centro_poblado"]) in self.lugares.nombres:
            nombres = [n for n in nombres if n != datos["centro_poblado"]]
            if datos["lugar"].endswith(datos["centro_poblado"]):
                datos["lugar"] = ""
            datos["centro_poblado"] = ""
        contradiccion = False
        if (self.ubicar and datos["departamento"] and datos["provincia"] and datos["centro_poblado"]
                and clave(datos["centro_poblado"]) not in self.lugares.nombres):
            aparte = self.ubicar(datos["departamento"], "", [datos["centro_poblado"]])
            if aparte and aparte[1].provincia != datos["provincia"]:
                # Hay parajes homónimos: vale la provincia que dice la noticia, sin fijar el distrito.
                lugar["aviso_lugar"] = (f"'{datos['centro_poblado']}' apunta a {aparte[1].provincia} y "
                                        f"el texto menciona {datos['provincia']}")
                datos["distrito"] = ""
                contradiccion = True
        if self.ubicar and datos["departamento"] and not datos["distrito"] and not contradiccion:
            if hallado := self.ubicar(datos["departamento"], datos["provincia"], nombres):
                nombre, ubicacion = hallado
                datos.update(provincia=ubicacion.provincia, distrito=ubicacion.distrito,
                             precision_geografica="tramo")
                datos.setdefault("centro_poblado", "")
                datos["centro_poblado"] = datos["centro_poblado"] or nombre
                lugar["aviso_lugar"] = "; ".join(filter(None, (
                    lugar["aviso_lugar"], f"distrito deducido de '{nombre}', confirmar")))
            elif not datos["provincia"]:
                # Ruta entre dos provincias: decide el paraje si solo existe en una de ellas.
                halladas = [h for p in lugar.get("provincias_ruta", ())
                            if (h := self.ubicar(datos["departamento"], p, parajes))]
                if len(halladas) == 1:
                    nombre, ubicacion = halladas[0]
                    datos.update(provincia=ubicacion.provincia, distrito=ubicacion.distrito,
                                 precision_geografica="tramo")
                    datos.update(centro_poblado=sitio["centro_poblado"] or nombre, lugar=sitio["lugar"])
                    lugar["aviso_lugar"] = "; ".join(filter(None, (
                        lugar["aviso_lugar"], f"distrito deducido de '{nombre}', confirmar")))
        # En todo un departamento los nombres de un tramo se repiten y señalan puntos lejanos.
        if not datos["provincia"]:
            datos.update(tramo_desde="", tramo_hasta="")
        aviso = f" ({lugar['aviso_lugar']})" if lugar["aviso_lugar"] else ""
        if decision == "accidente":
            datos.update(decision="incluir", observacion=f"{MARCA}: accidente{aviso}")
        else:
            datos.update(decision="revisar",
                         observacion=f"{MARCA}: posible accidente, falta confirmar{aviso}")
        publicada = fecha_local(publicacion.fecha_publicacion)
        if publicada and (hallada := fecha_del_hecho(texto, publicada)):
            datos.update(fecha_hecho=hallada[0].isoformat(), evidencia_fecha=hallada[1])
        # Los datos se copian tal como aparecen en el texto.
        plano = sin_tildes(texto)
        if hora := re.search(HORA, plano, re.I):
            datos["hora"] = hora.group().strip()
        if placa := re.search(PLACA, plano, re.I):
            datos["placa"] = placa.group(1)
        for patron in RUTA_KM:
            if via := re.search(patron, plano, re.I):
                datos.update(ruta_km=via.group(), ruta=via["ruta"], kilometro=via["km"],
                             precision_geografica="tramo")
                break
        return datos
