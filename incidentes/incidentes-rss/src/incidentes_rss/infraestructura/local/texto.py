import re
import unicodedata


def sin_tildes(texto: str) -> str:
    """Quita tildes y letras decorativas de Facebook, conservando mayúsculas."""
    plano = unicodedata.normalize("NFKD", texto or "")
    return "".join(c for c in plano if not unicodedata.combining(c))


def sin_disfraz(texto: str) -> str:
    """Facebook escribe "atrop3llad@" para evitar filtros."""
    texto = re.sub(r"(?<=[a-z])3(?=[a-z])|(?<=accident)3", "e", texto)
    return re.sub(r"(?<=[a-z])@(?![a-z]*\.)", "a", texto)


def para_modelo(texto: str) -> str:
    texto = sin_tildes(texto).lower()
    texto = re.sub(r"https?://\S+", " ", texto)
    texto = sin_disfraz(texto)
    texto = re.sub(r"\d", "0", texto)
    texto = re.sub(r"[^a-z0-9ñ ]+", " ", texto)
    # El inicio basta para saber el tema y acerca los textos largos a los del histórico.
    return " ".join(texto.split())[:400]
