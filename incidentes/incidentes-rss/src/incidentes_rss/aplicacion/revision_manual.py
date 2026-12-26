import re
from dataclasses import asdict, replace
from datetime import date
from typing import Protocol

from ..dominio.deduplicacion import Coincidencia, comparar
from ..dominio.incidente import (
    PISTAS_EXTRA, Incidente, Motivo, normalizar, titulo_exportable,
)
from ..dominio.zonas import Cobertura, evaluar_zona
from .procesar_publicacion import evidencia_presente
from .puertos import CatalogoGeografico, Coordenadas, RespuestaInvalida

CAMPOS = {
    "motivo": ("Se interpretó mal el hecho", "Se clasificó otro hecho de la noticia"),
    "titulo": ("Resume otro hecho", "Incluye un dato incorrecto"),
    "fecha": ("Se tomó la fecha de publicación", "Se interpretó mal una fecha relativa", "La fuente no la precisa"),
    "departamento": ("Se eligió otro lugar mencionado", "La fuente no lo precisa"),
    "provincia": ("Se eligió otra jurisdicción", "La fuente no la precisa"),
    "distrito": ("Se eligió otro distrito mencionado", "Se confundieron dos lugares del mismo nombre"),
    "lugar": ("Se tomó el destino o el hospital", "No es el lugar del hecho", "La fuente no lo confirma"),
    "ruta_km": ("Se confundió la ruta o el kilómetro", "La fuente no lo confirma"),
    "referencia": ("La referencia corresponde a otro lugar", "La fuente no la confirma"),
    "coordenadas": ("El punto corresponde a otro lugar", "El punto es aproximado", "El punto no se puede verificar"),
}
JURISDICCION = ("departamento", "provincia", "distrito")
DETALLES_UBICACION = ("lugar", "ruta_km", "referencia")
OBLIGATORIOS = {"motivo", "titulo", "fecha", "departamento"}


class EstadoRevision(Protocol):
    def caso_revision(self, incidente_id: str) -> dict: ...
    def candidatos(self, incidente: Incidente, *, incluir_descartados: bool = True) -> list[Incidente]: ...
    def guardar_revision(self, incidente: Incidente, punto: Coordenadas | None, version: int,
                         estado: str, revisor: str, motivo: str, cambios: dict, pendientes: list[str]) -> int: ...


class AgenteRevision(Protocol):
    def sugerir(self, contexto: dict) -> dict: ...
    def proponer(self, ejemplos: list[dict]) -> dict: ...


def valores_revision(incidente: Incidente, punto: Coordenadas | None) -> dict:
    return {
        "motivo": incidente.motivo.value, "titulo": incidente.titulo,
        "fecha": None if incidente.fecha_publicacion else incidente.fecha.isoformat(),
        **{campo: getattr(incidente.ubicacion, campo) or None for campo in JURISDICCION},
        **{campo: incidente.detalles.get(campo) for campo in DETALLES_UBICACION},
        "coordenadas": asdict(punto) if punto else None,
    }


def coordenadas_revision(valor) -> Coordenadas | None:
    if valor is None:
        return None
    if not isinstance(valor, dict) or valor.keys() != {"latitud", "longitud", "fuente", "precision"}:
        raise ValueError("Indica latitud, longitud, fuente y precisión de las coordenadas")
    lat, lon = valor["latitud"], valor["longitud"]
    if (type(lat) not in (int, float) or not -90 <= lat <= 90
            or type(lon) not in (int, float) or not -180 <= lon <= 180
            or valor["precision"] not in ("exacta", "referencia", "administrativa")
            or not isinstance(valor["fuente"], str) or not valor["fuente"].strip()):
        raise ValueError("Coordenadas, fuente o precisión inválidas")
    return Coordenadas(lat, lon, valor["fuente"].strip(), valor["precision"])


def datos_revision(caso: dict) -> dict:
    incidente = caso["incidente"]
    ubicacion = incidente.ubicacion
    detalles = incidente.detalles
    provisionales = {}
    if not caso["exportado"] and caso["estado"] != "descartado":
        if incidente.fecha_publicacion:
            provisionales["fecha"] = f"Fecha de publicación como referencia · {incidente.fecha.isoformat()}"
        if not ubicacion.distrito:
            provisionales["distrito"] = f"Ubicación general · {ubicacion.provincia or ubicacion.departamento}"
        if not detalles.get("lugar") or detalles.get("precision_lugar") == "tramo" or "ubicacion_en_revision" in detalles:
            referencia = detalles.get("referencia") or detalles.get("ruta_km")
            if "ubicacion_en_revision" in detalles:
                provisionales["lugar"] = "Las fuentes discrepan sobre el lugar exacto"
            elif referencia or not detalles.get("lugar"):
                provisionales["lugar"] = "Referencia · " + (
                    referencia or ubicacion.distrito or ubicacion.provincia or ubicacion.departamento
                )
            else:
                provisionales["lugar"] = "Tramo reportado por la fuente"
        punto = caso["coordenadas"]
        if not punto or punto.precision != "exacta":
            provisionales["coordenadas"] = (
                "En búsqueda de un punto verificable" if not punto else "Punto aproximado · " + punto.fuente
            )
    titulo_excel = titulo_exportable(incidente.titulo, incidente.motivo,
                                    ubicacion.distrito or ubicacion.provincia or ubicacion.departamento,
                                    incidente.detalles, distrito=ubicacion.distrito, provincia=ubicacion.provincia)
    return {**caso, "incidente": incidente.id, "titulo_excel": titulo_excel, "provisionales": provisionales,
            "fecha_publicacion_provisional": incidente.fecha.isoformat() if incidente.fecha_publicacion else None,
            "valores": valores_revision(incidente, caso["coordenadas"]),
            "coordenadas": asdict(caso["coordenadas"]) if caso["coordenadas"] else None,
            "motivos_por_campo": CAMPOS}


class RevisarIncidente:
    def __init__(self, repositorio: EstadoRevision, catalogo: CatalogoGeografico, zonas: tuple[str, ...]):
        self.repositorio = repositorio
        self.catalogo = catalogo
        self.zonas = zonas

    def guardar(self, incidente_id: str, version: int, accion: str, revisor: str,
                campos: dict, motivo: str = "") -> int:
        estados = {"corregir": "requiere_correccion", "aprobar": "aprobado", "descartar": "descartado"}
        if (type(version) is not int or version < 0 or not isinstance(accion, str) or accion not in estados
                or not isinstance(revisor, str) or not revisor.strip() or not isinstance(motivo, str)
                or not isinstance(campos, dict) or not campos.keys() <= CAMPOS.keys()
                or (accion == "corregir" and not campos)
                or (accion == "descartar" and (not motivo.strip() or campos))):
            raise ValueError("Revisión inválida. Indica versión, acción, revisor y motivos de los cambios")
        caso = self.repositorio.caso_revision(incidente_id)
        if caso["version"] != version or caso["exportado"] or caso["estado"] == "descartado":
            raise ValueError("El incidente ya cambió o está cerrado. Carga su estado actual")
        anterior = caso["incidente"]
        if "modulo" in anterior.detalles:
            raise ValueError(f"Este registro se corrige en la BD de {anterior.detalles['modulo']}")
        if (anterior.motivo == Motivo.ACCIDENTE and caso["estado"] == "aprobado"
                and accion == "aprobar" and not campos):
            return version
        antes = valores_revision(anterior, caso["coordenadas"])
        valores = antes.copy()
        pendientes = set(caso["campos_pendientes"])
        fuentes = {fuente["enlace"]: fuente for fuente in caso["fuentes"]}
        cambios = {}
        for campo, cambio in campos.items():
            if (not isinstance(cambio, dict) or not cambio.keys() <= {"motivo", "valor", "enlace", "evidencia"}
                    or not isinstance(cambio.get("motivo"), str) or not cambio["motivo"].strip()):
                raise ValueError(f"Indica el motivo de corrección de {campo}")
            enlace, evidencia = cambio.get("enlace", ""), cambio.get("evidencia", "")
            if (not isinstance(enlace, str) or not isinstance(evidencia, str)
                    or (enlace and enlace not in fuentes)
                    or (evidencia and (not enlace or not evidencia_presente(evidencia, fuentes[enlace]["texto"])))):
                raise ValueError(f"La evidencia de {campo} debe figurar en una fuente vinculada")
            if "valor" not in cambio:
                pendientes.add(campo)
            else:
                valor = cambio["valor"]
                if campo != "coordenadas" and valor is not None:
                    if not isinstance(valor, str) or not valor.strip():
                        raise ValueError(f"El valor de {campo} debe ser texto o null")
                    valor = valor.strip()
                if valor is None and campo in OBLIGATORIOS:
                    raise ValueError(f"{campo} requiere un valor para el registro")
                valores[campo] = valor
                pendientes.discard(campo)
            cambios[campo] = {"motivo": cambio["motivo"].strip(), "enlace": enlace,
                              "evidencia": evidencia, "resuelto": "valor" in cambio}
            if campo in caso["sugerencias"]:
                cambios[campo]["sugerencia"] = caso["sugerencias"][campo]

        incidente, punto = self._aplicar(anterior, antes, valores, campos)
        if accion == "aprobar":
            if incidente.motivo != Motivo.ACCIDENTE:
                raise ValueError("La automatización solo aprueba accidentes vehiculares")
            if pendientes:
                raise ValueError("Quedan campos por resolver: " + ", ".join(sorted(pendientes)))
            if any(otro.id != incidente.id and comparar(incidente, otro) == Coincidencia.MISMO
                   for otro in self.repositorio.candidatos(incidente, incluir_descartados=False)):
                raise ValueError("La revisión coincide con otro incidente registrado")
        despues = valores_revision(incidente, punto)
        for campo in CAMPOS:
            if campo in cambios or antes[campo] != despues[campo]:
                cambios.setdefault(campo, {"motivo": "Ajuste derivado de la corrección geográfica",
                                           "enlace": "", "evidencia": "", "resuelto": True,
                                           "derivado": True})
                cambios[campo].update(anterior=antes[campo], posterior=despues[campo])
        return self.repositorio.guardar_revision(incidente, punto, version, estados[accion],
                                                revisor.strip(), motivo.strip(), cambios, sorted(pendientes))

    def _aplicar(self, incidente, antes, valores, campos):
        editados = {campo for campo in campos if "valor" in campos[campo]}
        if editados & set(JURISDICCION):
            ubicacion = self.catalogo.resolver(*(valores[campo] or "" for campo in JURISDICCION))
            if (evaluar_zona(ubicacion.ubigeo, self.zonas) != Cobertura.DENTRO
                    or any(valores[campo] and not getattr(ubicacion, campo) for campo in JURISDICCION)):
                raise ValueError("La jurisdicción debe ser válida y estar dentro de la cobertura")
        else:
            ubicacion = incidente.ubicacion
        detalles = incidente.detalles.copy()
        for campo in editados & set(DETALLES_UBICACION):
            if valores[campo] is None:
                detalles.pop(campo, None)
            else:
                detalles[campo] = valores[campo]
        if editados & {*DETALLES_UBICACION, *JURISDICCION}:
            # Las pistas automáticas dejan de valer cuando una persona corrige la ubicación.
            for campo in PISTAS_EXTRA:
                detalles.pop(campo, None)
        if editados & {"lugar", "ruta_km"}:
            detalles.pop("ubicacion_en_revision", None)
            if detalles.get("lugar") or detalles.get("ruta_km"):
                detalles["precision_lugar"] = "puntual" if detalles.get("lugar") else "tramo"
            else:
                detalles.pop("precision_lugar", None)
        cambio_ubicacion = (ubicacion != incidente.ubicacion
                            or any(valores[c] != antes[c] for c in DETALLES_UBICACION))
        punto = coordenadas_revision(valores["coordenadas"])
        if cambio_ubicacion and "coordenadas" not in editados:
            punto = None
        fecha = date.fromisoformat(valores["fecha"]) if valores["fecha"] else incidente.fecha
        return replace(incidente, motivo=Motivo(valores["motivo"]), titulo=valores["titulo"],
                       fecha=fecha, fecha_publicacion=incidente.fecha_publicacion and "fecha" not in editados,
                       ubicacion=ubicacion, detalles=detalles), punto


def sugerir_correccion(agente: AgenteRevision, caso: dict, campo: str, ejemplos: list[dict]) -> dict:
    valores = caso["valores"]
    tema = set(normalizar(valores["titulo"]).split())
    observaciones = [evento["cambios"][campo] for evento in caso["historial"][:10] if campo in evento["cambios"]]
    motivos_previos = {normalizar(observacion["motivo"]) for observacion in observaciones}
    pertinentes = sorted(
        (ejemplo for ejemplo in ejemplos if ejemplo["incidente_id"] != caso["incidente"]),
        key=lambda ejemplo: (
            normalizar(ejemplo["cambio"]["motivo"]) in motivos_previos,
            ejemplo["motivo"] == valores["motivo"],
            bool(valores.get("distrito") and ejemplo["distrito"] == valores["distrito"]),
            len(tema & set(normalizar(ejemplo["titulo"]).split())),
        ),
        reverse=True,
    )[:6]
    contexto = {"incidente": caso["incidente"], "version": caso["version"], "campo": campo,
                "valores": valores, "motivos": CAMPOS[campo],
                "fuentes": [{**fuente, "texto": fuente["texto"][:6000]} for fuente in caso["fuentes"][:8]],
                "observaciones": observaciones, "ejemplos_confirmados": pertinentes}
    resultado = agente.sugerir(contexto)
    if resultado["estado"] == "correccion":
        fuente = next((fuente for fuente in contexto["fuentes"] if fuente["enlace"] == resultado["enlace"]), None)
        # La cita literal conserva signos, separadores y cifras de coordenadas.
        cita = " ".join(resultado["evidencia"].split())
        if not cita or not fuente or cita not in " ".join(fuente["texto"].split()):
            raise RespuestaInvalida("La propuesta no cita evidencia verificable de una fuente vinculada")
        if campo == "coordenadas":
            decimales = r"[+-]?\d{1,3}[.,]\d+"
            numeros = re.fullmatch(rf"\s*({decimales})\s*[,; ]\s*({decimales})\s*", resultado["valor_sugerido"])
            citados = [float(valor.replace(",", ".")) for valor in re.findall(decimales, cita)]
            if not numeros:
                raise RespuestaInvalida("Las coordenadas propuestas deben figurar en la cita")
            latitud, longitud = (float(valor.replace(",", ".")) for valor in numeros.groups())
            if (latitud, longitud) not in zip(citados, citados[1:]):
                raise RespuestaInvalida("La cita debe contener el par latitud, longitud propuesto")
            valor = {"latitud": latitud, "longitud": longitud, "fuente": fuente["enlace"], "precision": "exacta"}
            try:
                coordenadas_revision(valor)
            except ValueError as error:
                raise RespuestaInvalida(str(error)) from error
            resultado = {**resultado, "valor_sugerido": valor}
    return {"incidente": caso["incidente"], "version": caso["version"], "campo": campo, **resultado}
