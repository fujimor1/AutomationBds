import json
import logging
from dataclasses import replace
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from lxml import etree, html

from ..aplicacion.puertos import ErrorTemporal
from ..dominio.incidente import Publicacion
from .http import ErrorServicio, leer, leer_json

LOG = logging.getLogger(__name__)
TRACKING = {"fbclid", "gclid", "__tn__", "hoisted_section_header_type"}


def enlace_canonico(url: str) -> str:
    if not isinstance(url, str):
        return ""
    try:
        p = urlsplit(url.strip())
        host = p.hostname
        puerto = p.port
    except ValueError:
        return ""
    if p.scheme not in {"http", "https"} or not host or p.username or p.password:
        return ""
    servicio = host if puerto in (None, 80 if p.scheme == "http" else 443) else p.netloc
    esquema = p.scheme
    rastreadores = TRACKING
    if host in {"facebook.com", "m.facebook.com", "web.facebook.com", "www.facebook.com"}:
        servicio, esquema = "www.facebook.com", "https"
        rastreadores = TRACKING | {"ref"}
    parametros = sorted(
        (k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
        if k.lower() not in rastreadores and not k.lower().startswith(("utm_", "__cft__"))
    )
    return urlunsplit((esquema, servicio, p.path.rstrip("/") or "/", urlencode(parametros), ""))


def fecha_feed(valor: str) -> str:
    if not isinstance(valor, str):
        return ""
    try:
        return parsedate_to_datetime(valor).isoformat()
    except (ValueError, TypeError, OverflowError):
        return valor.strip()


def texto_html(valor: str) -> str:
    if not isinstance(valor, str) or not valor:
        return ""
    try:
        fragmento = html.fragment_fromstring(valor, create_parent=True)
        return " ".join(" ".join(fragmento.itertext()).split())
    except (etree.ParserError, ValueError):
        return valor.strip()


def desde_xml(datos: bytes, fuente: str):
    raiz = etree.fromstring(datos, etree.XMLParser(resolve_entities=False, no_network=True))
    if etree.QName(raiz).localname not in {"rss", "feed", "RDF"}:
        raise ErrorTemporal("La fuente no devolvió un documento RSS o Atom")
    for item in raiz.xpath("//*[local-name()='item' or local-name()='entry']"):
        enlace = next((
            nodo.get("href") or nodo.text or ""
            for nodo in item.xpath("./*[local-name()='link']")
            if nodo.get("rel", "alternate") == "alternate"
        ), "")
        enlace = enlace_canonico(enlace)
        if not enlace:
            continue
        campos = {etree.QName(n).localname: "".join(n.itertext()) for n in item if isinstance(n.tag, str)}
        descripcion = next((campos[c] for c in ("encoded", "content", "description", "summary")
                            if campos.get(c)), "")
        yield Publicacion(enlace, texto_html(campos.get("title", "")), texto_html(descripcion),
                          fecha_feed(campos.get("published") or campos.get("pubDate")
                                     or campos.get("updated") or campos.get("date", "")), fuente)


def desde_bundle(identificador: str, clave: str, secreto: str):
    url = f"https://api.rss.app/v1/bundles/{quote(identificador, safe='')}"
    datos = leer_json(Request(url, headers={"Authorization": f"Bearer {clave}:{secreto}"}))
    items = datos.get("items")
    if not isinstance(items, list):
        raise ErrorTemporal("La API de RSS.app no devolvió los items del paquete")
    for item in items:
        if not isinstance(item, dict):
            continue
        enlace = enlace_canonico(item.get("url") or "")
        if enlace:
            descripcion = item.get("description_text") or item.get("description_html") or ""
            yield Publicacion(enlace, texto_html(item.get("title") or ""), texto_html(descripcion),
                              fecha_feed(item.get("date_published") or ""),
                              datos.get("name") or identificador)


class RedireccionOriginal(HTTPRedirectHandler):
    def __init__(self, dominios: tuple[str, ...]):
        self.dominios = dominios

    def permitido(self, url: str) -> bool:
        partes = urlsplit(url)
        return (partes.scheme == "https" and partes.hostname in self.dominios
                and partes.port in (None, 443) and partes.username is None)

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not self.permitido(newurl):
            raise ErrorServicio("Destino original fuera de los dominios configurados")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class PaginaOriginal:
    def __init__(self, dominios: tuple[str, ...]):
        self.redireccion = RedireccionOriginal(dominios)
        self.abrir = build_opener(self.redireccion).open

    def ampliar(self, publicacion: Publicacion) -> Publicacion:
        adicional = self.texto_original(publicacion.enlace)
        if adicional and adicional not in publicacion.descripcion:
            return replace(publicacion, descripcion=publicacion.descripcion + "\n\n" + adicional)
        return publicacion

    def texto_original(self, enlace: str) -> str | None:
        articulo = self.publicacion(enlace)
        return articulo.descripcion if articulo else None

    def publicacion(self, enlace: str) -> Publicacion | None:
        if not self.redireccion.permitido(enlace):
            return None
        try:
            datos = leer(Request(enlace, headers={"User-Agent": "IncidentesRSS/0.1"}),
                         abrir=self.abrir, maximo=3_000_000)
            pagina = html.fromstring(datos)
            partes = []
            fecha = pagina.xpath("//meta[@property='article:published_time']/@content")
            titulo = pagina.xpath("//meta[@property='og:title']/@content | //article//h1/text()")
            for script in pagina.xpath("//script[@type='application/ld+json']/text()"):
                try:
                    nodos = [json.loads(script)]
                except ValueError:
                    continue
                while nodos:
                    nodo = nodos.pop()
                    if isinstance(nodo, list):
                        nodos.extend(nodo)
                    elif isinstance(nodo, dict):
                        if isinstance(nodo.get("articleBody"), str):
                            partes.append(nodo["articleBody"])
                        tipo = nodo.get("@type", "")
                        if not fecha and ("Article" in str(tipo) or "BlogPosting" in str(tipo)):
                            if isinstance(nodo.get("datePublished"), str):
                                fecha = [nodo["datePublished"]]
                        if "@graph" in nodo:
                            nodos.append(nodo["@graph"])
            if not partes:
                partes = [p.text_content() for p in pagina.xpath("//article//p | //main//p")]
            adicional = " ".join(" ".join(partes).split())[:16_000]
            if adicional:
                return Publicacion(enlace, titulo[0].strip() if titulo else "", adicional,
                                   fecha_feed(fecha[0]) if fecha else "", urlsplit(enlace).hostname or "")
        except (ErrorTemporal, ErrorServicio, etree.ParserError, ValueError) as error:
            LOG.info("Texto original no disponible: %s", error)
        return None
