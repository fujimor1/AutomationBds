import json
import logging
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from ..aplicacion.puertos import ErrorServicio, ErrorTemporal

LOG = logging.getLogger(__name__)


def leer(request: Request, *, abrir=urlopen, maximo=8_000_000, timeout=35) -> bytes:
    causa = ""
    for intento in range(3):
        espera = 2 ** intento
        try:
            with abrir(request, timeout=timeout) as respuesta:
                datos = respuesta.read(maximo + 1)
            if len(datos) > maximo:
                raise ErrorServicio("La respuesta supera el límite de tamaño")
            return datos
        except HTTPError as error:
            if error.code not in {408, 425, 429} and not 500 <= error.code <= 599:
                raise ErrorServicio(f"Respuesta HTTP {error.code}") from None
            causa = f"HTTP {error.code}"
            demora = error.headers.get("Retry-After", "")
            if demora.isdigit():
                espera = min(60, max(espera, int(demora)))
        except (URLError, TimeoutError, ConnectionError) as error:
            causa = type(error).__name__
        if intento < 2:
            time.sleep(espera)
    raise ErrorTemporal(f"Servicio temporalmente indisponible ({causa})")


def registrar_uso(respuesta: dict) -> None:
    """Anota el consumo que informa OpenAI, para poder cuadrarlo con la factura."""
    uso = respuesta.get("usage")
    if not isinstance(uso, dict) or "input_tokens" not in uso:
        return
    detalle = uso.get("input_tokens_details") or {}
    busquedas = sum(e.get("type") == "web_search_call" for e in respuesta.get("output", []))
    LOG.info("Consumo OpenAI modelo=%s entrada=%s cache=%s salida=%s busquedas=%d",
             respuesta.get("model"), uso["input_tokens"], detalle.get("cached_tokens", 0),
             uso.get("output_tokens"), busquedas)


def leer_json(request: Request, *, timeout=35) -> dict:
    try:
        resultado = json.loads(leer(request, timeout=timeout))
        if isinstance(resultado, dict):
            registrar_uso(resultado)
            return resultado
    except (ValueError, UnicodeError):
        pass
    raise ErrorTemporal("El servicio devolvió JSON inválido")
