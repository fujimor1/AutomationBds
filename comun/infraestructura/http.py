"""Peticiones a los servicios de noticias, con reintentos cortos y el fallo ya clasificado."""
import time
import urllib.error
import urllib.request
from http.client import HTTPException

from ..dominio.errores import ErrorConfiguracion, ErrorDatos, ErrorTemporal

INTENTOS, MAXIMO, ESPERA = 3, 8_000_000, 30


def leer(peticion: urllib.request.Request, *, dormir=time.sleep) -> bytes:
    causa = ""
    for intento in range(INTENTOS):
        pausa = 2 ** intento
        try:
            with urllib.request.urlopen(peticion, timeout=ESPERA) as respuesta:
                return respuesta.read(MAXIMO)
        except urllib.error.HTTPError as error:
            if error.code in (401, 402, 403):
                raise ErrorConfiguracion(f"El servicio no aceptó la clave o el plan (HTTP {error.code})") from None
            if error.code in (404, 410):
                raise ErrorConfiguracion(f"La fuente no existe (HTTP {error.code}): revisa config.toml") from None
            if error.code not in (408, 425, 429) and error.code < 500:
                raise ErrorDatos(f"El servicio rechazó la petición (HTTP {error.code})") from None
            causa = f"HTTP {error.code}"
            pedida = (error.headers or {}).get("Retry-After") or ""
            pausa = min(30, max(pausa, int(pedida))) if pedida.isdigit() else pausa
        except (OSError, HTTPException) as error:   # sin red, tiempo agotado, conexión cortada
            causa = type(getattr(error, "reason", None) or error).__name__
        if intento < INTENTOS - 1:
            dormir(pausa)
    raise ErrorTemporal(f"El servicio no responde ({causa}). Se volverá a intentar")
