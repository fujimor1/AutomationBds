"""Limpieza del texto, igual al entrenar y al clasificar."""
import re

from ..dominio.normalizar import sin_disfraz, sin_tildes


def para_modelo(texto: str) -> str:
    """Minúsculas, sin tildes, enlaces ni emojis; los números se vuelven 0."""
    texto = sin_disfraz(re.sub(r"https?://\S+", " ", sin_tildes(texto).casefold()))
    texto = re.sub(r"[^a-z0-9ñ ]+", " ", texto)
    return " ".join(re.sub(r"\d+", "0", texto).split())[:600]
