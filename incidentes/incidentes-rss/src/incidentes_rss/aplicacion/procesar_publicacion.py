from datetime import date, datetime, timedelta, timezone
from uuid import uuid4

from ..dominio.deduplicacion import Coincidencia, comparar, discrepan_en_lugar, fecha_flexible
from ..dominio.incidente import (
    PISTAS_LITERALES, Incidente, Motivo, Publicacion, normalizar, pistas_de,
)
from ..dominio.ventana_busqueda import VentanaBusqueda
from ..dominio.zonas import Cobertura, evaluar_zona
from .puertos import (
    CatalogoGeografico, Clasificador, FuenteOriginal, Geocodificador, Repositorio,
    RespuestaInvalida,
)


def fecha_local(fecha: str) -> date | None:
    try:
        marca = datetime.fromisoformat(fecha)
        if marca.tzinfo is not None:
            marca = marca.astimezone(timezone(timedelta(hours=-5)))
        return marca.date()
    except ValueError:
        return None


def evidencia_presente(evidencia: str, texto: str) -> bool:
    cita = normalizar(evidencia)
    return bool(cita) and f" {cita} " in f" {normalizar(texto)} "


class ProcesarPublicacion:
    def __init__(self, clasificador: Clasificador, catalogo: CatalogoGeografico,
                 geocodificador: Geocodificador, repositorio: Repositorio,
                 original: FuenteOriginal, zonas: tuple[str, ...],
                 usar_fecha_publicacion: bool = False, ventana_busqueda: VentanaBusqueda | None = None):
        self.clasificador = clasificador
        self.catalogo = catalogo
        self.geocodificador = geocodificador
        self.repositorio = repositorio
        self.original = original
        self.zonas = zonas
        self.usar_fecha_publicacion = usar_fecha_publicacion
        self.ventana_busqueda = ventana_busqueda

    def ejecutar(self, publicacion: Publicacion) -> str:
        publicada = fecha_local(publicacion.fecha_publicacion)
        if self.ventana_busqueda and not self.ventana_busqueda.cubre(publicada):
            return self._finalizar(publicacion, "descartado", "Publicación fuera de las fechas de búsqueda", {})
        vinculado = self.repositorio.incidente_vinculado(publicacion.enlace)
        if vinculado and not self.repositorio.seguimiento_abierto(vinculado.id):
            return self._finalizar(publicacion, "vinculado", "Seguimiento cerrado", {}, vinculado.id)
        objetivos = self.repositorio.objetivos_seguimiento(publicacion.enlace)
        if objetivos and not any(self.repositorio.seguimiento_abierto(id_) for id_ in objetivos):
            return self._finalizar(publicacion, "descartado", "Seguimiento cerrado", {})
        if not publicacion.texto.strip():
            return self._finalizar(publicacion, "revision", "RSS sin texto", {})
        datos = self.clasificador.clasificar(publicacion)
        if vinculado is None and (datos["decision"] == "revisar" or (
            datos["decision"] == "incluir"
            and (not datos["departamento"] or not datos["fecha_hecho"]
                 or datos["precision_geografica"] == "administrativa")
        )):
            ampliada = self.original.ampliar(publicacion)
            if ampliada.texto != publicacion.texto:
                adicional = ampliada.descripcion.removeprefix(publicacion.descripcion).strip()
                self.repositorio.guardar_texto_original(publicacion.enlace, adicional)
                publicacion = ampliada
                datos = self.clasificador.clasificar(publicacion)
        decision = datos["decision"]
        if decision == "revisar" and vinculado is None and datos.get("origen") == "local":
            return self._revisar_posible(publicacion, datos, publicada)
        if decision == "revisar":
            return self._finalizar(publicacion, "revision", datos["observacion"], datos)
        if decision == "descartar":
            return self._finalizar(publicacion, "descartado", datos["observacion"], datos)
        if not evidencia_presente(datos["evidencia_hecho"], publicacion.texto):
            raise RespuestaInvalida("La evidencia del hecho no figura en el texto")
        if evidencia_presente(datos["evidencia_ubicacion"], publicacion.texto):
            ubicacion = self.catalogo.resolver(
                datos["departamento"], datos["provincia"], datos["distrito"]
            )
        elif vinculado and not any(datos[c] for c in ("departamento", "provincia", "distrito")):
            ubicacion = vinculado.ubicacion
        else:
            return self._finalizar(publicacion, "revision", "Sin evidencia de ubicación", datos)
        if vinculado and vinculado.ubicacion.ubigeo.startswith(ubicacion.ubigeo):
            ubicacion = vinculado.ubicacion
        cobertura = evaluar_zona(ubicacion.ubigeo, self.zonas)
        if cobertura == Cobertura.FUERA:
            return self._finalizar(publicacion, "descartado", "Fuera de cobertura", datos)
        if cobertura == Cobertura.INSUFICIENTE:
            return self._finalizar(publicacion, "revision", "Cobertura sin confirmar", datos)
        fecha = None
        if evidencia_presente(datos["evidencia_fecha"], publicacion.texto):
            try:
                fecha = date.fromisoformat(datos["fecha_hecho"])
            except ValueError:
                pass
        if fecha and publicada and fecha > publicada and datos["etapa"] != "convocado":
            return self._finalizar(publicacion, "revision", "Fecha posterior a la publicación", datos)
        if fecha and self.ventana_busqueda and not self.ventana_busqueda.cubre(fecha):
            return self._finalizar(publicacion, "descartado", "Accidente fuera de las fechas de búsqueda", datos)
        es_respaldo = asumida = False
        if fecha is None and vinculado:
            fecha = vinculado.fecha
            es_respaldo = vinculado.fecha_publicacion
            asumida = "fecha_asumida" in vinculado.detalles
        elif fecha is None and (datos["motivo"] == Motivo.ACCIDENTE or self.usar_fecha_publicacion):
            fecha = publicada
            # Con la regla activada, la fecha de publicación vale como fecha del hecho.
            asumida = self.usar_fecha_publicacion
            es_respaldo = not asumida
        if fecha is None:
            return self._finalizar(publicacion, "revision", "Fecha del hecho sin confirmar", datos)

        detalles = {}
        for campo in ("lugar", "referencia", "ruta_km", "hora", "persona", "placa", "reclamo"):
            valor = datos.get(campo, "")
            if valor and evidencia_presente(valor, publicacion.texto):
                detalles[campo] = valor
        if normalizar(detalles.get("lugar", "")) in {
            normalizar(ubicacion.departamento), normalizar(ubicacion.provincia),
            normalizar(ubicacion.distrito),
        }:
            detalles.pop("lugar", None)
        detalles["etapa"] = datos["etapa"]
        if asumida:
            detalles["fecha_asumida"] = "1"
        if detalles.get("lugar") or detalles.get("ruta_km"):
            detalles["precision_lugar"] = datos["precision_geografica"]
        for campo in PISTAS_LITERALES:
            valor = datos.get(campo, "")
            if valor and evidencia_presente(valor, publicacion.texto):
                detalles[campo] = valor
        if evidencia_presente(datos["evidencia_ubicacion"], publicacion.texto):
            detalles["contexto_ubicacion"] = datos["evidencia_ubicacion"]
        if ("ruta_km" in detalles and datos["ruta"] and datos["kilometro"]
                and evidencia_presente(datos["ruta"], datos["ruta_km"])
                and evidencia_presente(datos["kilometro"], datos["ruta_km"])):
            detalles.update(ruta=datos["ruta"], kilometro=datos["kilometro"])
        if datos["coordenadas_texto"] and datos["coordenadas_texto"] in publicacion.texto:
            detalles["coordenadas_texto"] = datos["coordenadas_texto"]
            detalles["fuente_publicacion"] = publicacion.enlace
        pistas = {**pistas_de(detalles, datos["titulo"]),
                  "precision_geografica": datos["precision_geografica"]}
        incidente = Incidente(uuid4().hex, Motivo(datos["motivo"]), fecha, ubicacion,
                              datos["titulo"], publicacion.enlace, detalles, es_respaldo,
                              (publicacion.texto,))
        if vinculado:
            if (incidente.motivo != vinculado.motivo
                    or (incidente.fecha != vinculado.fecha and not fecha_flexible(vinculado))
                    or not ubicacion.ubigeo.startswith(vinculado.ubicacion.ubigeo)):
                return self._finalizar(publicacion, "revision", "La actualización contradice el incidente", datos)
            return self._vincular(incidente, datos, pistas, vinculado)
        coincidencias = []
        dudosos = []
        for anterior in self.repositorio.candidatos(incidente):
            coincidencia = comparar(incidente, anterior)
            if coincidencia == Coincidencia.MISMO:
                coincidencias.append(anterior)
            if coincidencia == Coincidencia.DUDOSO:
                dudosos.append(anterior.id)
        if len(coincidencias) == 1 and (not objetivos or coincidencias[0].id in objetivos):
            return self._vincular(incidente, datos, pistas, coincidencias[0])
        if coincidencias or dudosos:
            datos["posibles_duplicados"] = [anterior.id for anterior in coincidencias] + dudosos
            return self._finalizar(publicacion, "revision", "Posible incidente duplicado", datos)
        if objetivos:
            return self._finalizar(publicacion, "descartado", "Otro hecho en la búsqueda de seguimiento", datos)

        coordenadas = self.geocodificador.buscar(ubicacion, pistas)
        self.repositorio.registrar_incidente(incidente, datos, coordenadas)
        return "registrado"

    def _revisar_posible(self, publicacion: Publicacion, datos: dict, publicada: date | None) -> str:
        """Un caso dudoso se une solo si es claramente un accidente ya registrado."""
        ubicacion = self.catalogo.resolver(datos["departamento"], datos["provincia"], datos["distrito"])
        if publicada and evaluar_zona(ubicacion.ubigeo, self.zonas) == Cobertura.DENTRO:
            detalles = {c: datos[c] for c in ("lugar", "centro_poblado", "hora", "placa")
                        if datos.get(c) and evidencia_presente(datos[c], publicacion.texto)}
            incidente = Incidente(uuid4().hex, Motivo.ACCIDENTE, publicada, ubicacion, datos["titulo"],
                                  publicacion.enlace, detalles, True, (publicacion.texto,))
            hallados = [(comparar(incidente, anterior), anterior)
                        for anterior in self.repositorio.candidatos(incidente)]
            mismos = [anterior for c, anterior in hallados if c == Coincidencia.MISMO]
            if len(mismos) == 1:
                pistas = {**pistas_de(detalles, datos["titulo"]),
                          "precision_geografica": datos["precision_geografica"]}
                return self._vincular(incidente, datos, pistas, mismos[0])
            posibles = [anterior.id for c, anterior in hallados if c != Coincidencia.DISTINTO]
            if posibles:
                datos["posibles_duplicados"] = posibles
        return self._finalizar(publicacion, "revision", datos["observacion"], datos)

    def _vincular(self, incidente: Incidente, datos: dict, pistas: dict, anterior: Incidente) -> str:
        coordenadas = None
        if self.repositorio.seguimiento_abierto(anterior.id):
            ubicacion = max((incidente.ubicacion, anterior.ubicacion), key=lambda u: len(u.ubigeo))
            desacuerdo = "ubicacion_en_revision" in anterior.detalles or any(
                discrepan_en_lugar(incidente, anterior, campo)
                for campo in ("lugar", "ruta_km")
            )
            coordenadas = (self.geocodificador.respaldo_administrativo(ubicacion) if desacuerdo
                           else self.geocodificador.buscar(ubicacion, pistas))
        self.repositorio.vincular(incidente, datos, anterior, coordenadas)
        return "vinculado"

    def _finalizar(self, publicacion: Publicacion, estado: str, motivo: str,
                   datos: dict, incidente_id: str | None = None) -> str:
        self.repositorio.finalizar(publicacion.enlace, estado, motivo, datos, incidente_id)
        return estado
