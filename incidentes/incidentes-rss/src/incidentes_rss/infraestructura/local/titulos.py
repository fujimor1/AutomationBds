"""Un título legible a partir de lo que publican los medios, sin inventar palabras."""
import re
import unicodedata

from ...dominio.incidente import Publicacion
from .reglas import evaluar

# No terminan una oración: "la Lic. Ana".
ABREVIATURAS = "".join(rf"(?<!\b{a}\.)" for a in ("Lic", "LIC", "Sr", "Sra", "SR", "SRA", "Dr", "DR",
                                                    "Ing", "ING", "Av", "AV", "Jr", "JR", "km", "KM"))


def limpio(texto: str) -> str:
    texto = unicodedata.normalize("NFKC", texto).replace("*", "")
    texto = re.sub(r"\s*\|\s*(Diario|Radio)[^|]*$|\s*\|\s*[^|]*Noticias\s*$", "", texto)  # firma del medio
    texto = "".join(" " if unicodedata.category(c) in ("So", "Sk", "Cs", "Cf", "Co", "Cn")
                    or "︀" <= c <= "️" or c in "|‼⁉⃣" else c for c in texto)
    texto = re.sub(r"^(\W*#\w+(\W+[lI]\b)?)+", " ", texto.strip())  # etiquetas y separadores del inicio
    texto = texto.replace("#", "")
    texto = re.sub(r"^[^\w¿¡\"“]+", "", " ".join(texto.split()))
    return re.sub(r"\s*(\.\.\.|…)$", "", texto).strip(" -:")


def en_mayusculas(texto: str) -> bool:
    letras = [c for c in texto if c.isalpha()]
    return bool(letras) and sum(c.isupper() for c in letras) / len(letras) > 0.7


def oraciones(texto: str) -> list[str]:
    texto = unicodedata.normalize("NFKC", texto)
    texto = re.sub(r"(?<!^)(\s#\w+){2,}", ". ", texto)  # una tira de etiquetas separa ideas
    # Un titular en mayúsculas termina donde empieza la redacción normal.
    texto = re.sub(r"(?<=[A-ZÁÉÍÓÚÑ]{3}) (?=\W*[A-ZÁÉÍÓÚÑ][a-záéíóúñ]+ [a-záéíóúñ])", "\n", texto)
    return [o for o in (limpio(p) for p in re.split(rf"{ABREVIATURAS}(?<=[.!?])\s+|\n+", texto)) if o]


def sin_tildes(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", texto.casefold())
                   if not unicodedata.combining(c))


def _normalizar_mayusculas(titulo: str, cuerpo: str, nombres: dict[str, str]) -> str:
    """Pasa a minúsculas y devuelve la mayúscula a los nombres propios que el texto la usa."""
    cuerpo = unicodedata.normalize("NFKC", cuerpo)
    en_minuscula = set(re.findall(r"\b[a-záéíóúñ]+\b", cuerpo))
    propios = {p.lower(): p for p in re.findall(r"\b[A-ZÁÉÍÓÚÑ][a-záéíóúñ]+\b", cuerpo)
               if p.lower() not in en_minuscula}

    def palabra(m):
        baja = m.group().lower()
        return propios.get(baja) or nombres.get(sin_tildes(baja)) or baja

    titulo = re.sub(r"\w+", palabra, titulo)
    return re.sub(r"[^\W\d_]", lambda m: m.group().upper(), titulo, count=1)


def titulo_de(publicacion: Publicacion, nombres: dict[str, str] | None = None) -> str:
    propio = limpio(publicacion.titulo)
    cortado = publicacion.titulo.rstrip().endswith(("...", "…"))
    frases = oraciones(publicacion.descripcion or publicacion.titulo)
    if propio and not cortado:
        titulo = propio
    elif frases and en_mayusculas(frases[0]) and 20 <= len(frases[0]):
        titulo = frases[0]  # el titular completo que el medio escribió
    else:
        normales = [f for f in frases if 30 <= len(f) <= 220 and evaluar(f)[0]]
        titulo = normales[0] if normales else (frases[0] if frases else propio)
    if en_mayusculas(titulo):
        titulo = _normalizar_mayusculas(titulo, publicacion.descripcion, nombres or {})
    return titulo if len(titulo) <= 180 else titulo[:180].rsplit(" ", 1)[0] + "…"
