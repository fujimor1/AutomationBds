"""Descarga el texto de una noticia en un medio web (solo lectura, sin cuentas ni pagos)."""
import logging
import re
import urllib.request
from dataclasses import dataclass
from urllib.parse import urlparse

from lxml import html as lhtml

LOG = logging.getLogger(__name__)
AGENTE = "Mozilla/5.0 (compatible; AutomatizacionBDs/1.0; uso interno de investigacion)"
LIMITE_BYTES = 800_000
REDES = re.compile(r"(^|\.)(facebook|instagram|tiktok|x|twitter)\.com$|(^|\.)fb\.watch$")


@dataclass(frozen=True)
class Pagina:
    enlace: str
    titulo: str
    texto: str


def es_red_social(enlace: str) -> bool:
    return bool(REDES.search(urlparse(enlace).netloc.lower()))


def _decodificar(crudo: bytes, cabecera: str | None) -> str:
    candidatos = []
    if cabecera and (m := re.search(r"charset=([\w-]+)", cabecera, re.I)):
        candidatos.append(m.group(1))
    if m := re.search(rb"<meta[^>]+charset=[\"']?([\w-]+)", crudo[:4096], re.I):
        candidatos.append(m.group(1).decode("ascii", "ignore"))
    for codificacion in (*candidatos, "utf-8", "latin-1"):
        try:
            return crudo.decode(codificacion)
        except (LookupError, UnicodeDecodeError):
            continue
    return crudo.decode("utf-8", "replace")


def extraer(codigo: str) -> tuple[str, str]:
    """Devuelve (título, texto) del HTML. El texto reúne los párrafos largos."""
    documento = lhtml.fromstring(codigo)
    for sobrante in documento.xpath("//script|//style|//nav|//footer|//aside|//form|//noscript"):
        sobrante.drop_tree()
    titulo = ""
    if og := documento.xpath("//meta[@property='og:title']/@content"):
        titulo = og[0].strip()
    elif h1 := documento.xpath("//h1"):
        titulo = h1[0].text_content().strip()
    elif t := documento.xpath("//title"):
        titulo = t[0].text_content().strip()
    parrafos = documento.xpath("//article//p") or documento.xpath("//p")
    texto = " ".join(p for p in (x.text_content().strip() for x in parrafos) if len(p) > 60)
    return re.sub(r"\s+", " ", titulo), re.sub(r"\s+", " ", texto)


def descargar(enlace: str, *, espera: float = 15) -> Pagina:
    if es_red_social(enlace):
        raise ValueError("Las redes sociales no se descargan")
    peticion = urllib.request.Request(enlace, headers={"User-Agent": AGENTE})
    with urllib.request.urlopen(peticion, timeout=espera) as respuesta:
        crudo = respuesta.read(LIMITE_BYTES)
        cabecera = respuesta.headers.get("Content-Type")
    titulo, texto = extraer(_decodificar(crudo, cabecera))
    return Pagina(enlace, titulo, texto)


class PaginaOriginal:
    """El texto completo de la noticia, cuando el medio lo permite. Si falla, se sigue con lo que trae el RSS."""

    def __init__(self, maximo: int, *, sin_internet=False):
        self.maximo, self.sin_internet = maximo, sin_internet

    def texto(self, enlace: str) -> str:
        if self.sin_internet or es_red_social(enlace):
            return ""
        try:
            return descargar(enlace).texto[:self.maximo]
        except Exception as error:
            LOG.info("No se pudo leer la página original %s: %s", enlace, error)
            return ""
