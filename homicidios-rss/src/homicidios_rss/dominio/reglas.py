"""Frases que indican un homicidio concreto, y decisión combinada con el modelo (como en incidentes-rss)."""
import re

from comun.dominio.normalizar import sin_disfraz, sin_tildes

# Deben describir un hecho: "sicariato" o "crimen" sueltos aparecen en política y minería.
SENALES = [
    r"\basesin(an|aron|ad[oa]s?)\b", r"\basesinato (de|del|a)\b", r"\bfeminicid", r"\bacribill",
    r"\b(mat[oó]|mataron|matan) (a )?(balazos|tiros|puñaladas|golpes|su|un|una)\b",
    r"\ba (balazos|tiros|puñaladas)\b.{0,60}\b(muer|falleci|sin vida|acab)",
    r"\b(muer|muri|falleci|sin vida|acab\w* con la vida)\w*.{0,60}\b(balazos?|disparos?|apuñalad\w*|arma blanca)",
    r"\b(victima de (sicarios|un ataque armado)|sicarios? (acaban|matan|asesinan))\b",
    r"\b(lo|la) (mato|mataron)\b", r"\b(ultimad|degollad|estrangulad)[oa]", r"\blinchad[oa]", r"\bmuere balead[oa]",
    r"\b(restos humanos|cuerpos) .{0,40}\b(fosa|bocamina)",
]
# Usos de esas palabras que no son un homicidio.
FIGURADOS = [
    r"\basesin\w+ (de )?(la |el )?(democracia|reputacion|imagen|caracter)",
    r"\b(cifras?|estadisticas?|tasa) (oficiales )?de (homicidios|asesinatos)",
    r"\bhomicidios? culposos?\b",
]
# Muertes que no son homicidio: las decide una persona si además hay una frase clave.
DUDAS = r"\b(accidente|despiste|volcadura|atropell\w+|suicid\w+|se quito la vida|ahogad\w+|simulacro|pelicula|serie)\b"


def plano(texto: str) -> str:
    return sin_tildes(sin_disfraz(texto)).lower().replace("ñ", "n")


_SENALES = [plano(p) for p in SENALES]


def evaluar(texto: str) -> tuple[bool, bool]:
    """Devuelve (hay señal de homicidio, conviene que lo vea una persona)."""
    t = plano(texto)
    for patron in FIGURADOS:
        t = re.sub(patron, " ", t)
    senal = any(re.search(p, t) for p in _SENALES)
    return senal, bool(senal and re.search(DUDAS, t))


def decidir(probabilidad: float, texto: str) -> str:
    """'homicidio', 'revisar' o 'no'."""
    senal, dudoso = evaluar(texto)
    if senal and probabilidad >= 0.5 and not dudoso:
        return "homicidio"
    # Se prefiere revisar de más antes que perder un caso.
    if senal or probabilidad >= 0.75:
        return "revisar"
    return "no"
