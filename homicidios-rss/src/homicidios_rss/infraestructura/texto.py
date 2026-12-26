"""Limpieza de texto compartida por el entrenamiento y la clasificación."""
import html
import re
import unicodedata

from comun.dominio.normalizar import sin_disfraz

_ETIQUETAS = re.compile(r"<[^>]+>")
_ESPACIOS = re.compile(r"\s+")
_URL = re.compile(r"https?://\S+")
_NUMEROS = re.compile(r"\d+")


def sin_html(valor: str) -> str:
    """Quita etiquetas y entidades; conserva los saltos de línea como espacios."""
    valor = re.sub(r"<\s*(br|/p|/div)\s*/?>", " ", valor or "", flags=re.I)
    return _ESPACIOS.sub(" ", html.unescape(_ETIQUETAS.sub(" ", valor))).strip()


def sin_tildes(texto: str) -> str:
    letras = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in letras if not unicodedata.combining(c))


def para_modelo(texto: str) -> str:
    """Minúsculas, sin tildes, sin enlaces ni emojis; los números se vuelven 0. Solo el inicio."""
    texto = sin_disfraz(_URL.sub(" ", sin_tildes(texto).casefold()))
    texto = re.sub(r"[^\w\s]", " ", texto)
    # El inicio basta para saber el tema y acerca los artículos largos a las publicaciones cortas.
    return _ESPACIOS.sub(" ", _NUMEROS.sub("0", texto)).strip()[:400]
