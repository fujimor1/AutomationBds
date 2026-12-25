from enum import StrEnum

from .incidente import PISTAS_EXTRA, Incidente, Motivo, normalizar
from .senales import comparar_textos

# Parecido de texto: casi copia, y relacionado.
CASI_IGUAL = 0.6
RELACIONADO = 0.3


class Coincidencia(StrEnum):
    MISMO = "mismo"
    DUDOSO = "dudoso"
    DISTINTO = "distinto"


def normalizar_detalle(campo: str, valor: str) -> str:
    resultado = normalizar(valor)
    return resultado.replace(" ", "") if campo == "placa" else resultado


def lugar_mas_preciso(nuevo: Incidente, anterior: Incidente) -> bool:
    return (nuevo.detalles.get("precision_lugar") == "puntual"
            and anterior.detalles.get("precision_lugar") == "tramo")


def comparten_nombre(a: str, b: str) -> bool:
    genericas = {"sector", "avenida", "calle", "jiron", "puente", "barrio", "caserio", "centro",
                 "poblado", "carretera", "urbanizacion", "quebrada"}
    comunes = set(normalizar(a).split()) & set(normalizar(b).split())
    return any(len(p) > 3 and p not in genericas for p in comunes)


def discrepan_en_lugar(nuevo: Incidente, anterior: Incidente, campo: str) -> bool:
    previo, actual = anterior.detalles.get(campo), nuevo.detalles.get(campo)
    return bool(previo and actual and normalizar_detalle(campo, previo) != normalizar_detalle(campo, actual)
                and not (campo == "lugar" and comparten_nombre(previo, actual))
                and not lugar_mas_preciso(nuevo, anterior) and not lugar_mas_preciso(anterior, nuevo))


def fecha_flexible(incidente: Incidente) -> bool:
    """La fecha salió de la publicación: puede diferir en un día de la real."""
    return incidente.fecha_publicacion or "fecha_asumida" in incidente.detalles


def comparar(nuevo: Incidente, anterior: Incidente) -> Coincidencia:
    if nuevo.motivo != anterior.motivo:
        return Coincidencia.DISTINTO
    distancia = abs((nuevo.fecha - anterior.fecha).days)
    if distancia > (1 if fecha_flexible(nuevo) or fecha_flexible(anterior) else 0):
        return Coincidencia.DISTINTO

    accidente = nuevo.motivo == Motivo.ACCIDENTE
    parecido, persona, empresa = (comparar_textos(nuevo.textos, anterior.textos)
                                  if accidente else (0.0, False, False))
    a, b = nuevo.ubicacion.ubigeo, anterior.ubicacion.ubigeo
    if not (a.startswith(b) or b.startswith(a)):
        # Una zona mal reconocida no debe ocultar un repetido evidente: lo decide una persona.
        return Coincidencia.DUDOSO if persona or parecido >= CASI_IGUAL else Coincidencia.DISTINTO

    datos_nuevos, datos_previos = nuevo.detalles, anterior.detalles
    iguales = {
        campo for campo, valor in datos_nuevos.items()
        if normalizar_detalle(campo, valor)
        and normalizar_detalle(campo, valor) == normalizar_detalle(campo, datos_previos.get(campo, ""))
    }
    if nuevo.motivo == Motivo.PROTESTA:
        etapas = (datos_nuevos.get("etapa"), datos_previos.get("etapa"))
        if all(etapas) and etapas[0] != etapas[1]:
            return Coincidencia.DUDOSO

    hora_y_lugar = "hora" in iguales and bool({"lugar", "ruta_km"} & iguales)
    if (nuevo.motivo == Motivo.HOMICIDIO and "persona" in iguales
            and len(normalizar(datos_nuevos["persona"]).split()) >= 2):
        return Coincidencia.MISMO
    if nuevo.motivo == Motivo.HOMICIDIO and hora_y_lugar:
        personas = datos_nuevos.get("persona"), datos_previos.get("persona")
        if not all(personas) or "persona" in iguales:
            return Coincidencia.MISMO
    if accidente:
        placas = datos_nuevos.get("placa"), datos_previos.get("placa")
        otra_placa = all(placas) and "placa" not in iguales
        mismo_sitio = any(comparten_nombre(datos_nuevos.get(c, ""), datos_previos.get(c, ""))
                          for c in ("lugar", "centro_poblado"))
        if "placa" in iguales or hora_y_lugar:
            return Coincidencia.MISMO
        # Unir solo cuando es muy claro; ante la duda queda como sugerencia.
        if not otra_placa and (
            parecido >= CASI_IGUAL
            or (persona and (mismo_sitio or parecido >= RELACIONADO))
            or (empresa and mismo_sitio and parecido >= RELACIONADO)
        ):
            return Coincidencia.MISMO
        if persona or empresa or parecido >= RELACIONADO:
            return Coincidencia.DUDOSO
    if nuevo.motivo == Motivo.PROTESTA and hora_y_lugar and "reclamo" in iguales:
        return Coincidencia.MISMO

    palabras_nuevas = set(normalizar(nuevo.titulo).split())
    palabras_previas = set(normalizar(anterior.titulo).split())
    compartidas = palabras_nuevas & palabras_previas
    similitud = len(compartidas) / max(1, len(palabras_nuevas | palabras_previas))
    if iguales - {"etapa", "precision_lugar", "precision_coordenadas", "fecha_asumida", *PISTAS_EXTRA} or (
        len(compartidas) >= 3 and similitud >= 0.35
    ):
        return Coincidencia.DUDOSO
    if a == b and len(a) == 6 and distancia == 0:
        return Coincidencia.DUDOSO
    return Coincidencia.DISTINTO
