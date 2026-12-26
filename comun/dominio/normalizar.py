"""Normalización de texto común a las reglas y al modelo."""
import re
import unicodedata


def sin_tildes(texto: str) -> str:
    """Quita tildes y letras decorativas de Facebook (𝐀𝐒𝐄𝐒𝐈𝐍𝐀𝐍), conservando mayúsculas."""
    plano = unicodedata.normalize("NFKD", texto or "")
    return "".join(c for c in plano if not unicodedata.combining(c))


def sin_disfraz(texto: str) -> str:
    """Facebook escribe "mu3rt3", "s1car1o" o "vid@" para evitar filtros."""
    texto = re.sub(r"(?<=[A-Za-z])[34](?=[A-Za-z])", lambda m: "e" if m.group() == "3" else "a", texto)
    texto = re.sub(r"(?<=[A-Za-z])1(?=[A-Za-z])", "i", texto)
    return re.sub(r"(?<=[A-Za-z])@(?![A-Za-z]*\.)", "a", texto)


def legible(texto: str) -> str:
    """Letras normales y sin disfraces, con tildes y mayúsculas: lo que leen las reglas."""
    return sin_disfraz(unicodedata.normalize("NFKC", texto or ""))
