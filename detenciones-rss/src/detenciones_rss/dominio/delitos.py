"""Lleva las muchas formas de escribir la columna DELITO a un conjunto fijo de categorías."""
import re

from comun.dominio.normalizar import sin_tildes

OTRO = "OTRO"
PENDIENTE = "PENDIENTE"
# Los únicos que se clasifican. El resto queda pendiente.
ACTIVOS = ("EXTORSIÓN", "TID", "TIAF", "HURTO", "ROBO", "HOMICIDIO")
# El orden importa: lo específico va antes ("tentativa de homicidio", "tenencia ... explosivos").
CATEGORIAS = [
    ("HOMICIDIO", r"homicidi|sicari|feminicid|parricid|asesinat"),
    ("DELITO SEXUAL", r"sexual|violacion|pornograf"),
    ("VIOLENCIA FAMILIAR", r"violencia familiar"),
    ("TIAF", r"\btiaf\b|\btie\b|tenencia ilegal de (armas|explosivos)"),
    ("TID", r"\btid\b|\bdrogas?\b|trafico ilicito"),
    ("EXTORSIÓN", r"extorsi"),
    ("SECUESTRO", r"secuestr"),
    ("ROBO", r"\brobo\b"),
    ("HURTO", r"\bhurto\b"),
    ("RECEPTACIÓN", r"receptaci"),
    ("MINERÍA ILEGAL", r"mineria"),
    ("ESTAFA", r"estafa"),
    ("TRATA DE PERSONAS", r"trata (de )?personas"),
    ("OMISIÓN DE ASISTENCIA FAMILIAR", r"omision (de|a la) asistencia"),
    ("CONDUCCIÓN EN EBRIEDAD", r"ebriedad|drogadiccion"),
    ("CONTRABANDO", r"contrabando"),
    ("USURPACIÓN", r"usurpaci"),
]


def categorias(valor) -> set[str]:
    """Categorías de una celda DELITO (puede nombrar varios delitos)."""
    texto = sin_tildes(str(valor or "")).lower().strip()
    if not texto or texto.startswith("desconocid"):
        return set()
    halladas = {nombre for nombre, patron in CATEGORIAS if re.search(patron, texto)}
    if "CONDUCCIÓN EN EBRIEDAD" in halladas:   # "drogadicción" no es tráfico de drogas
        halladas.discard("TID")
    return halladas or {OTRO}
