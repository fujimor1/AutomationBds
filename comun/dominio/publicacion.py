"""Una noticia recibida, su enlace y su fecha."""
import datetime as dt
import html
import re
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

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
