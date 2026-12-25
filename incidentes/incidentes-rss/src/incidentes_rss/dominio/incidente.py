import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from enum import StrEnum


class Motivo(StrEnum):
    ACCIDENTE = "ACCIDENTE VEHICULAR"
    HOMICIDIO = "HOMICIDIO"
    PROTESTA = "PROTESTA"


def normalizar(texto: str) -> str:
    letras = unicodedata.normalize("NFKD", texto.casefold())
    sin_tildes = "".join(letra for letra in letras if not unicodedata.combining(letra))
    return " ".join(re.findall(r"[^\W_]+", sin_tildes))


# Pistas de ubicación que el clasificador extrae de forma literal.
PISTAS_LITERALES = ("via", "cruce", "centro_poblado", "tramo_desde", "tramo_hasta")
# Datos que solo sirven para geocodificar y se conservan para los reintentos.
PISTAS_EXTRA = (*PISTAS_LITERALES, "ruta", "kilometro", "coordenadas_texto",
                "fuente_publicacion", "contexto_ubicacion")


def pistas_de(detalles: dict[str, str], titulo: str = "") -> dict[str, str]:
    campos = ("lugar", "referencia", "ruta_km", *PISTAS_EXTRA)
    pistas = {campo: detalles[campo] for campo in campos if detalles.get(campo)}
    pistas["precision_geografica"] = detalles.get("precision_lugar", "tramo")
    pistas["contexto"] = "\n".join(p for p in (titulo, detalles.get("contexto_ubicacion", "")) if p)
    return pistas


def titulo_exportable(titulo: str, motivo: str, zona: str, detalles: dict[str, str],
                      *, distrito: str, provincia: str) -> str:
    lugar = detalles.get("lugar")
    if "ubicacion_en_revision" in detalles:
        titulo = motivo.capitalize()
        if zona:
            titulo += f" en {zona}"
    elif lugar and f" {normalizar(lugar)} " not in f" {normalizar(titulo)} ":
        titulo += f" ({lugar})"
    if detalles.get("precision_coordenadas") == "administrativa":
        alcance = "distrital" if distrito else "provincial" if provincia else "departamental"
        titulo += f" [Coordenadas aproximadas a nivel {alcance}]"
    elif detalles.get("precision_coordenadas") == "referencia":
        titulo += " [Coordenadas de referencia]"
    return titulo


@dataclass(frozen=True)
class Publicacion:
    enlace: str
    titulo: str
    descripcion: str
    fecha_publicacion: str
    fuente: str

    @property
    def texto(self) -> str:
        return "\n\n".join(parte for parte in (self.titulo, self.descripcion) if parte)


@dataclass(frozen=True)
class Ubicacion:
    ubigeo: str
    departamento: str
    provincia: str = ""
    distrito: str = ""


@dataclass(frozen=True)
class Incidente:
    id: str
    motivo: Motivo
    fecha: date
    ubicacion: Ubicacion
    titulo: str
    enlace: str
    detalles: dict[str, str]
    fecha_publicacion: bool = False
    # Textos de sus fuentes: solo sirven para comparar, no se guardan aquí.
    textos: tuple[str, ...] = ()
