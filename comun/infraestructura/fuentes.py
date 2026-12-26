"""De dónde salen las noticias: feeds RSS, paquetes de RSS.app, API de alertas o un CSV exportado."""
import csv
import json
import logging
import os
import urllib.request
from pathlib import Path
from urllib.parse import quote, urlsplit

from lxml import etree

from ..dominio.errores import ErrorConfiguracion, ErrorDatos, clase_de, mensaje_de
from ..dominio.publicacion import Publicacion, enlace_canonico, sin_html
from .http import leer as leer_url

LOG = logging.getLogger(__name__)


def _variable(nombre: str) -> str:
    if valor := os.environ.get(nombre):
        return valor
    raise ErrorConfiguracion(f"Falta la variable de entorno {nombre}")


def _json(datos: bytes, lista: str) -> dict:
    try:
        contenido = json.loads(datos)
    except ValueError:
        contenido = None
    if not isinstance(contenido, dict) or not isinstance(contenido.get(lista), list):
        raise ErrorDatos("El servicio respondió algo que no es una lista de noticias")
    return contenido


def _publicacion(enlace, titulo, descripcion, fecha, fuente):
    titulo, descripcion = sin_html(titulo), sin_html(descripcion)
    return Publicacion(enlace_canonico(enlace), titulo, "" if descripcion == titulo else descripcion,
                       str(fecha or "").strip(), fuente)


def desde_feed(url: str):
    datos = leer_url(urllib.request.Request(url, headers={"User-Agent": "AutomatizacionBDs/1.0"}))
    try:
        raiz = etree.fromstring(datos, etree.XMLParser(resolve_entities=False, no_network=True))
    except etree.XMLSyntaxError:
        raise ErrorDatos("La respuesta no es un feed RSS") from None
    for item in raiz.xpath("//*[local-name()='item' or local-name()='entry']"):
        campos = {etree.QName(n).localname: "".join(n.itertext()) for n in item if isinstance(n.tag, str)}
        enlace = next((n.get("href") or n.text or "" for n in item.xpath("./*[local-name()='link']")
                       if n.get("rel", "alternate") == "alternate"), "")
        yield _publicacion(enlace, campos.get("title"),
                           next((campos[c] for c in ("encoded", "content", "description", "summary") if campos.get(c)), ""),
                           campos.get("published") or campos.get("pubDate") or campos.get("updated") or campos.get("date"), url)


def desde_bundle(identificador: str):
    clave, secreto = _variable("RSS_API_KEY"), _variable("RSS_API_SECRET")
    datos = _json(leer_url(urllib.request.Request(
        f"https://api.rss.app/v1/bundles/{quote(identificador, safe='')}",
        headers={"Authorization": f"Bearer {clave}:{secreto}"})), "items")
    for i in datos["items"]:
        yield _publicacion(i.get("url"), i.get("title"), i.get("description_text") or i.get("description_html"),
                           i.get("date_published"), datos.get("name") or identificador)


def desde_alertas(url: str):
    if urlsplit(url).scheme != "https":
        raise ErrorConfiguracion("La URL del API de alertas debe usar https")
    datos = _json(leer_url(urllib.request.Request(
        url, headers={"x-auth-token": _variable("ALERTAS_API_TOKEN"), "ngrok-skip-browser-warning": "1"})), "alertas")
    for a in datos["alertas"]:
        titulo, _, resto = str(a.get("contenido", "")).partition("\n\n")
        yield _publicacion(a.get("link"), titulo, resto, a.get("fecha"), "API de alertas")


def desde_csv(ruta):
    with Path(ruta).open(encoding="utf-8-sig", newline="") as archivo:
        for f in csv.DictReader(archivo):
            yield _publicacion(f.get("Link"), f.get("Title"), f.get("Plain Description") or f.get("Description"),
                               f.get("Date"), f.get("Author", ""))


def leer(cfg: dict) -> tuple[list[Publicacion], list[dict], int]:
    """(publicaciones, fallos, cuántas fuentes hay). Una fuente que falla no detiene a las demás."""
    rss, api = cfg.get("rss", {}), cfg.get("api", {})
    # El nombre se muestra en el front: sin la dirección del feed, que es privada.
    fuentes = [(desde_feed, u, f"Feed {n} ({urlsplit(u).hostname})") for n, u in enumerate(rss.get("feeds", []), 1)]
    fuentes += [(desde_bundle, b, f"Paquete {b}") for b in rss.get("bundles", [])]
    if api.get("url"):
        fuentes.append((desde_alertas, api["url"], "API de alertas"))
    publicaciones, fallos = [], []
    if not fuentes:
        fallos.append(dict(origen="config.toml", clase="configuracion", mensaje="No hay fuentes: completa [rss] feeds o bundles"))
    for leer_fuente, direccion, origen in fuentes:
        try:
            publicaciones += list(leer_fuente(direccion))
        except Exception as error:
            fallos.append(dict(origen=origen, clase=clase_de(error), mensaje=mensaje_de(error)))
            if clase_de(error) == "inesperado":
                LOG.exception("Fallo inesperado al leer %s", origen)
    return publicaciones, fallos, len(fuentes)
