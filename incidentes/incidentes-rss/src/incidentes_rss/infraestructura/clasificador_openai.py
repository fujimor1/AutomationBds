import json
from importlib.resources import files
from urllib.request import Request

from ..aplicacion.puertos import RespuestaInvalida
from ..dominio.incidente import PISTAS_LITERALES, Motivo, Publicacion
from .http import leer_json
from .parametros_modelo import parametros_modelo

ENUMS = {
    "decision": ["incluir", "descartar", "revisar"],
    "motivo": ["", Motivo.ACCIDENTE.value],
    "precision_geografica": ["puntual", "tramo", "administrativa", "desconocida"],
    "etapa": ["", "ocurrido", "seguimiento"],
}
CAMPOS = (
    "titulo", "fecha_hecho", "departamento", "provincia", "distrito", "lugar", "referencia", "ruta_km",
    "ruta", "kilometro", "coordenadas_texto", "hora", "persona", "placa", "reclamo", "evidencia_hecho",
    "evidencia_ubicacion", "evidencia_fecha", "observacion", *PISTAS_LITERALES,
)
PROPIEDADES = {campo: {"type": "string"} for campo in (*ENUMS, *CAMPOS)}
for campo, opciones in ENUMS.items():
    PROPIEDADES[campo]["enum"] = opciones
ESQUEMA = {
    "type": "object",
    "properties": PROPIEDADES,
    "required": list(PROPIEDADES),
    "additionalProperties": False,
}


def validar_respuesta(respuesta: dict) -> dict:
    for item in respuesta.get("output", []):
        for contenido in item.get("content", []):
            if contenido.get("type") == "refusal":
                return {**dict.fromkeys(PROPIEDADES, ""), "decision": "revisar",
                        "observacion": "El clasificador no pudo interpretar el contenido"}
            if contenido.get("type") != "output_text":
                continue
            try:
                datos = json.loads(contenido["text"])
            except (KeyError, TypeError, ValueError):
                raise RespuestaInvalida("La respuesta del modelo no es JSON") from None
            if (not isinstance(datos, dict) or datos.keys() != PROPIEDADES.keys()
                    or any(not isinstance(valor, str) for valor in datos.values())):
                raise RespuestaInvalida("El modelo devolvió campos incompatibles")
            datos = {campo: valor.strip() for campo, valor in datos.items()}
            if any(datos[campo] not in valores for campo, valores in ENUMS.items()):
                raise RespuestaInvalida("El modelo devolvió una categoría incompatible")
            if datos["decision"] == "incluir" and not all(
                datos[campo] for campo in ("motivo", "titulo", "evidencia_hecho")
            ):
                raise RespuestaInvalida("Faltan campos obligatorios del incidente")
            if datos["decision"] != "incluir" and datos["motivo"]:
                raise RespuestaInvalida("El motivo solo se asigna a accidentes confirmados")
            return datos
    raise RespuestaInvalida("El modelo no devolvió un resultado completo")


class ClasificadorOpenAI:
    def __init__(self, clave: str, modelo: str, esfuerzo: str):
        self.clave = clave
        self.modelo = modelo
        self.esfuerzo = esfuerzo
        self.prompt = files(__package__).joinpath("prompts", "clasificar_incidente.md").read_text("utf-8")

    def clasificar(self, publicacion: Publicacion) -> dict:
        entrada = json.dumps({"fecha_publicacion": publicacion.fecha_publicacion,
                              "texto": publicacion.texto[:24_000]}, ensure_ascii=False)
        cuerpo = {
            "model": self.modelo,
            "instructions": self.prompt,
            "input": entrada,
            **parametros_modelo(self.modelo, self.esfuerzo),
            "store": False,
            "max_output_tokens": 3500,
            "text": {"format": {"type": "json_schema", "name": "incidente",
                                "strict": True, "schema": ESQUEMA}},
        }
        peticion = Request("https://api.openai.com/v1/responses",
                           data=json.dumps(cuerpo).encode(),
                           headers={"Authorization": f"Bearer {self.clave}",
                                    "Content-Type": "application/json"})
        for intento in range(2):
            try:
                return validar_respuesta(leer_json(peticion))
            except RespuestaInvalida:
                if intento:
                    raise
        raise AssertionError("El bucle de clasificación debe devolver o lanzar un error")
