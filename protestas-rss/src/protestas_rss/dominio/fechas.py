"""Qué día fue la protesta."""
import datetime as dt
import re

from .reglas import plano

MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre")
DIAS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
CALLE = r"(a\.?\s*h\.?|urb\.?|jr\.?|jiron|av\.?|avenida|calle|pasaje|plaza|barrio|ley|norma|decreto)[^.]{0,12}$"


def fecha_hecho(texto: str, publicada: dt.datetime) -> dt.date:
    """La fecha escrita más cercana a la publicación, 'ayer', el día de la semana o el de publicación."""
    t, base = plano(texto), publicada.date()
    for m in re.finditer(r"\b(\d{1,2}) de (" + "|".join(MESES) + r"|setiembre)(?: de (20\d\d))?", t):
        if re.search(CALLE, t[:m.start()]):
            continue
        try:
            fecha = dt.date(int(m[3] or base.year), MESES.index(m[2]) + 1 if m[2] in MESES else 9, int(m[1]))
        except ValueError:
            continue
        if base - dt.timedelta(days=10) <= fecha <= base:
            return fecha
    if re.search(r"\bayer\b", t):
        return base - dt.timedelta(days=1)
    if m := re.search(r"\b(?:este|el|la manana del|la tarde del) (lunes|martes|miercoles|jueves|viernes|sabado|domingo)\b", t):
        return base - dt.timedelta(days=(base.weekday() - [plano(d) for d in DIAS].index(m[1])) % 7)
    return base
