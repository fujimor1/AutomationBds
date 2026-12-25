import json
from importlib.resources import files
from urllib.request import Request

from ..aplicacion.puertos import RespuestaInvalida
from ..aplicacion.revision_manual import CAMPOS
from .http import leer_json
from .parametros_modelo import parametros_modelo

AREAS = ("clasificacion", "geocodificacion", "deduplicacion")
RESPUESTA_CORRECCION = {
    "estado": {"type": "string", "enum": ["correccion", "sin_evidencia"]},
    "valor_sugerido": {"type": "string"},
    "motivo": {"type": "string"},
    "enlace": {"type": "string"},
    "evidencia": {"type": "string"},
}
RESPUESTA_MEJORA = {
    "area": {"type": "string", "enum": [*AREAS, "sin_patron"]},
    "campo": {"type": "string", "enum": ["", *CAMPOS]},
    "hallazgo": {"type": "string"},
    "cambio_propuesto": {"type": "string"},
    "prueba_sugerida": {"type": "string"},
    "ejemplos": {"type": "array", "items": {"type": "integer"}},
}


class AgenteRevisionOpenAI:
    def __init__(self, clave: str, modelo: str, esfuerzo: str, reglas: tuple[str, ...]):
        self.clave = clave
        self.modelo = modelo
        self.esfuerzo = esfuerzo
        recursos = files(__package__).joinpath("prompts")
        self.instrucciones = "\n\n".join((
            recursos.joinpath("revision_incidente.md").read_text("utf-8"),
            "Criterios vigentes de extracción:\n" + recursos.joinpath("clasificar_incidente.md").read_text("utf-8"),
            "Reglas adicionales de revisión:\n" + "\n".join(reglas),
        ))

    def sugerir(self, contexto: dict) -> dict:
        resultado = self._consultar("sugerir_correccion", contexto, RESPUESTA_CORRECCION)
        if (not resultado["motivo"] or (resultado["estado"] == "correccion"
                and not all(resultado[c] for c in ("valor_sugerido", "enlace", "evidencia")))):
            raise RespuestaInvalida("La sugerencia de revisión llegó incompleta")
        if resultado["estado"] == "sin_evidencia":
            resultado.update(valor_sugerido="", enlace="", evidencia="")
        return resultado

    def proponer(self, ejemplos: list[dict]) -> dict:
        if not ejemplos:
            return {"area": "sin_patron", "campo": "", "hallazgo": "Todavía no hay correcciones confirmadas",
                    "cambio_propuesto": "", "prueba_sugerida": "", "ejemplos": []}
        resultado = self._consultar("proponer_mejora", ejemplos, RESPUESTA_MEJORA)
        if resultado["area"] == "sin_patron":
            resultado.update(campo="", cambio_propuesto="", prueba_sugerida="")
        ejemplos_validos = {ejemplo["id"] for ejemplo in ejemplos
                            if not resultado["campo"] or ejemplo["campo"] == resultado["campo"]}
        if (not resultado["hallazgo"] or not set(resultado["ejemplos"]) <= ejemplos_validos
                or (resultado["area"] != "sin_patron" and not all(
                    resultado[c] for c in ("campo", "cambio_propuesto", "prueba_sugerida", "ejemplos")
                ))):
            raise RespuestaInvalida("La propuesta de mejora carece de respaldo en el historial")
        return resultado

    def _consultar(self, tarea: str, datos, propiedades: dict) -> dict:
        esquema = {"type": "object", "properties": propiedades, "required": list(propiedades),
                   "additionalProperties": False}
        cuerpo = {
            "model": self.modelo, "instructions": self.instrucciones,
            "input": json.dumps({"tarea": tarea, "datos": datos}, ensure_ascii=False),
            **parametros_modelo(self.modelo, self.esfuerzo), "store": False, "max_output_tokens": 3500,
            "text": {"format": {"type": "json_schema", "name": tarea, "strict": True, "schema": esquema}},
        }
        peticion = Request("https://api.openai.com/v1/responses", data=json.dumps(cuerpo).encode(),
                           headers={"Authorization": f"Bearer {self.clave}", "Content-Type": "application/json"})
        respuesta = leer_json(peticion)
        for item in respuesta.get("output", []):
            for contenido in item.get("content", []):
                if contenido.get("type") == "output_text":
                    return validar_resultado(contenido.get("text"), propiedades)
        raise RespuestaInvalida("El agente no devolvió un resultado completo")


def validar_resultado(texto: str, propiedades: dict) -> dict:
    try:
        resultado = json.loads(texto)
    except (TypeError, ValueError):
        raise RespuestaInvalida("El agente devolvió JSON inválido") from None
    if not isinstance(resultado, dict) or resultado.keys() != propiedades.keys():
        raise RespuestaInvalida("El agente devolvió campos incompatibles")
    for campo, tipo in propiedades.items():
        valor = resultado[campo]
        if tipo["type"] == "string" and isinstance(valor, str):
            resultado[campo] = valor.strip()
            if "enum" not in tipo or resultado[campo] in tipo["enum"]:
                continue
        if tipo["type"] == "array" and isinstance(valor, list) and all(type(id_) is int for id_ in valor):
            continue
        raise RespuestaInvalida(f"Valor inválido del agente en {campo}")
    return resultado


