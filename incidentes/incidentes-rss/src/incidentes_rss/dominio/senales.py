"""Señales para saber si dos publicaciones cuentan el mismo accidente."""
import re
import unicodedata

from .incidente import normalizar

VACIAS = set("""para como este esta estos estas desde hasta entre sobre tras cuando donde quien segun
tambien pero porque durante mientras luego hacia contra ante bajo sin sus del las los una unos unas
accidente transito vehiculo vehicular noticia noticias video ultimo minuto ancash""".split())
NO_PERSONA = set("""hospital municipalidad policia nacional provincial distrital regional comisaria
fiscalia empresa transporte transportes turismo avenida jiron calle sector carretera centro salud
ancash huaraz chimbote santa casma huari yungay carhuaz pomabamba corongo recuay huarmey lima peru
bus camion auto moto accidente tragedia ultimo minuto directora director licenciada noticias diario
radio victor ramos guardia nueva nuevo san de del la las los el en a y tras deja ruta""".split())
PALABRA = r"[A-ZÁÉÍÓÚÑ][A-ZÁÉÍÓÚÑa-záéíóúñü]+"


def _plano(texto: str) -> str:
    return unicodedata.normalize("NFKC", texto).replace("*", "")


def contenido(texto: str) -> set[str]:
    texto = re.sub(r"https?://\S+|#\S+", " ", _plano(texto))
    return {p[:7] for p in normalizar(texto).split() if len(p) > 3 and p not in VACIAS}


def similitud(a: str, b: str) -> float:
    x, y = contenido(a), contenido(b)
    if min(len(x), len(y)) < 8:  # con muy pocas palabras el parecido no dice nada
        return 0.0
    return len(x & y) / len(x | y)


def personas(texto: str) -> set[str]:
    """Tres palabras seguidas con mayúscula inicial que no son lugares ni entidades."""
    halladas = set()
    for tramo in re.findall(rf"{PALABRA}(?: {PALABRA}){{2,5}}", _plano(texto)):
        if tramo.isupper():
            continue
        palabras = normalizar(tramo).split()
        for i in range(len(palabras) - 2):
            trio = palabras[i:i + 3]
            if not NO_PERSONA & set(trio):
                halladas.add(" ".join(trio))
    return halladas


def nombra(persona: str, texto: str) -> bool:
    return f" {persona} " in f" {normalizar(_plano(texto))} "


def empresas(texto: str) -> set[str]:
    patron = (rf"(?i:empresa(?: de transportes?)?|transportes|turismo) [\"“«]?"
              rf"({PALABRA}(?: {PALABRA})?)")
    salida = set()
    for nombre in re.findall(patron, _plano(texto)):
        nombre = normalizar(nombre)
        if len(nombre) > 3 and nombre.split()[0] not in {"de", "del", "interprovincial", "que"}:
            salida.add(nombre)
    return salida


def comparar_textos(nuevos: tuple[str, ...], previos: tuple[str, ...]) -> tuple[float, bool, bool]:
    """(parecido máximo, comparten una persona, comparten una empresa)."""
    a, b = "\n".join(nuevos), "\n".join(previos)
    parecido = max((similitud(x, y) for x in nuevos for y in previos), default=0.0)
    persona = any(nombra(p, b) for p in personas(a)) or any(nombra(p, a) for p in personas(b))
    return parecido, persona, bool(empresas(a) & empresas(b))
