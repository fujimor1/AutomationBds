from urllib.parse import urlsplit
from urllib.request import Request

from ..aplicacion.puertos import ErrorServicio, ErrorTemporal
from ..dominio.incidente import Publicacion
from .http import leer_json
from .rss_app import enlace_canonico, texto_html


def desde_api(url: str, token: str):
    if urlsplit(url).scheme != "https":
        raise ErrorServicio("La URL del API de alertas debe usar https")
    if not token:
        raise ErrorServicio("Falta la variable ALERTAS_API_TOKEN")
    datos = leer_json(Request(url, headers={"x-auth-token": token, "ngrok-skip-browser-warning": "1"}),
                      timeout=30)
    alertas = datos.get("alertas")
    if not isinstance(alertas, list):
        raise ErrorTemporal("El API no devolvi\u00f3 la lista de alertas")
    for alerta in alertas:
        if not isinstance(alerta, dict) or not all(
                isinstance(alerta.get(c), str) for c in ("contenido", "fecha", "link")):
            continue
        enlace = enlace_canonico(alerta["link"])
        if enlace:
            titulo, _, resto = alerta["contenido"].partition("\n\n")
            yield Publicacion(enlace, texto_html(titulo), texto_html(resto), alerta["fecha"],
                              urlsplit(enlace).hostname or "API de alertas")
