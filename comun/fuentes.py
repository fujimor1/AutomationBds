"""De dónde salen las noticias: feeds RSS, paquetes de RSS.app, API de alertas o un CSV exportado."""
import csv
import datetime as dt
import html
import json
import logging
import os
import re
import urllib.request
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

from lxml import etree

LOG = logging.getLogger(__name__)
LIMA = dt.timezone(dt.timedelta(hours=-5))


@dataclass(frozen=True)
class Publicacion:
    enlace: str
    titulo: str
    descripcion: str
    fecha: str
    fuente: str

    @property
    def texto(self) -> str:
        return " ".join(p for p in (self.titulo, self.descripcion) if p)


def sin_html(valor) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", str(valor or ""))).split())


def enlace_canonico(url) -> str:
    """El mismo enlace escrito de dos formas debe verse igual (rastreadores, www de Facebook...)."""
    try:
        p = urlsplit(str(url or "").strip())
        host = p.hostname
    except ValueError:
        return ""
    if p.scheme not in ("http", "https") or not host:
        return ""
    fuera, servicio, esquema = {"fbclid", "gclid", "__tn__"}, p.netloc, p.scheme
    if host in ("facebook.com", "m.facebook.com", "web.facebook.com", "www.facebook.com"):
        servicio, esquema, fuera = "www.facebook.com", "https", fuera | {"ref"}
    consulta = sorted((k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
                      if k.lower() not in fuera and not k.lower().startswith(("utm_", "__cft__")))
    return urlunsplit((esquema, servicio, p.path.rstrip("/") or "/", urlencode(consulta), ""))


def fecha_publicacion(valor: str) -> dt.datetime:
    for leer in (lambda v: dt.datetime.fromisoformat(v.replace("Z", "+00:00")), parsedate_to_datetime,
                 lambda v: dt.datetime.strptime(v, "%b %d, %Y %I:%M %p")):
        try:
            d = leer(valor.strip())
            return d.astimezone(LIMA) if d.tzinfo else d.replace(tzinfo=LIMA)
        except (ValueError, TypeError, AttributeError):
            continue
    return dt.datetime.now(LIMA)


def _publicacion(enlace, titulo, descripcion, fecha, fuente):
    titulo, descripcion = sin_html(titulo), sin_html(descripcion)
    return Publicacion(enlace_canonico(enlace), titulo, "" if descripcion == titulo else descripcion,
                       str(fecha or "").strip(), fuente)


def _abrir(peticion):
    with urllib.request.urlopen(peticion, timeout=60) as respuesta:
        return respuesta.read(8_000_000)


def desde_feed(url: str):
    datos = _abrir(urllib.request.Request(url, headers={"User-Agent": "AutomatizacionBDs/1.0"}))
    raiz = etree.fromstring(datos, etree.XMLParser(resolve_entities=False, no_network=True))
    for item in raiz.xpath("//*[local-name()='item' or local-name()='entry']"):
        campos = {etree.QName(n).localname: "".join(n.itertext()) for n in item if isinstance(n.tag, str)}
        enlace = next((n.get("href") or n.text or "" for n in item.xpath("./*[local-name()='link']")
                       if n.get("rel", "alternate") == "alternate"), "")
        yield _publicacion(enlace, campos.get("title"),
                           next((campos[c] for c in ("encoded", "content", "description", "summary") if campos.get(c)), ""),
                           campos.get("published") or campos.get("pubDate") or campos.get("updated") or campos.get("date"), url)


def desde_bundle(identificador: str):
    clave, secreto = os.environ["RSS_API_KEY"], os.environ["RSS_API_SECRET"]
    datos = json.loads(_abrir(urllib.request.Request(
        f"https://api.rss.app/v1/bundles/{quote(identificador, safe='')}",
        headers={"Authorization": f"Bearer {clave}:{secreto}"})))
    for i in datos.get("items", []):
        yield _publicacion(i.get("url"), i.get("title"), i.get("description_text") or i.get("description_html"),
                           i.get("date_published"), datos.get("name") or identificador)


def desde_alertas(url: str):
    if urlsplit(url).scheme != "https":
        raise ValueError("La URL del API de alertas debe usar https")
    datos = json.loads(_abrir(urllib.request.Request(
        url, headers={"x-auth-token": os.environ["ALERTAS_API_TOKEN"], "ngrok-skip-browser-warning": "1"})))
    for a in datos.get("alertas", []):
        titulo, _, resto = str(a.get("contenido", "")).partition("\n\n")
        yield _publicacion(a.get("link"), titulo, resto, a.get("fecha"), "API de alertas")


def desde_csv(ruta):
    with Path(ruta).open(encoding="utf-8-sig", newline="") as archivo:
        for f in csv.DictReader(archivo):
            yield _publicacion(f.get("Link"), f.get("Title"), f.get("Plain Description") or f.get("Description"),
                               f.get("Date"), f.get("Author", ""))


def configuradas(cfg: dict):
    """Todas las fuentes de la configuración. Una que falla se avisa y no detiene a las demás."""
    rss, api = cfg.get("rss", {}), cfg.get("api", {})
    fuentes = [(desde_feed, u) for u in rss.get("feeds", [])] + [(desde_bundle, b) for b in rss.get("bundles", [])]
    if api.get("url"):
        fuentes.append((desde_alertas, api["url"]))
    if not fuentes:
        LOG.warning("No hay fuentes en config.toml ([rss] feeds o bundles)")
    for leer, origen in fuentes:
        try:
            yield from list(leer(origen))
        except KeyError as error:
            LOG.warning("Falta la variable de entorno %s; se omite %s", error, origen)
        except Exception as error:
            LOG.warning("No se pudo leer %s: %s", origen, error)
