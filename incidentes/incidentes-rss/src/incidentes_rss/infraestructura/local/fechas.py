"""Cuándo ocurrió el accidente, solo si el texto lo dice."""
import re
import unicodedata
from datetime import date, timedelta

MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
         "octubre", "noviembre", "diciembre")
DIAS = r"(?:lunes|martes|mi[eé]rcoles|jueves|viernes|s[aá]bado|domingo)"
SUCESO = (r"accidente|4cc1d3nt3|acc1dente|siniestro|atropell|4tr0p3ll|despist|volc|choc|impact|"
          r"hecho|ocurri|falleci|perdi[oó] la vida|arrollad")
# Fechas de lo que pasó después, no del accidente.
DESPUES = r"(intervenid|ubicad|capturad|retirad|aniversario|audiencia|vence|prisi[oó]n)[^.]{0,40}$"
CON_MES = (rf"(?:(?:el |este |del )?(?:pasado )?(?:{DIAS},? )?)(?P<dia>\d{{1,2}}) de "
           rf"(?P<mes>{'|'.join(MESES)}|setiembre)(?: (?:de|del) (?P<ano>20\d\d))?")
RELATIVAS = (
    (r"\b(?:ayer|anoche)\b", 1),
    (r"\b(?:ma[nñ]ana|tarde|noche|madrugada) de hoy\b|\beste mediod[ií]a\b|"
     r"\b(?:hoy|esta (?:ma[nñ]ana|tarde|noche|madrugada))\b", 0),
)


def _cerca_del_suceso(texto: str, inicio: int, fin: int) -> bool:
    antes, despues = texto[max(0, inicio - 140):inicio], texto[fin:fin + 200]
    if re.search(DESPUES, antes, re.I):
        return False
    return bool(re.search(SUCESO, antes + " " + despues, re.I))


def fecha_del_hecho(texto: str, publicada: date) -> tuple[date, str] | None:
    """(fecha, frase literal) o nada. Manda una fecha escrita; después "ayer" u "hoy"."""
    texto = unicodedata.normalize("NFKC", texto)
    escritas = []
    for m in re.finditer(CON_MES, texto, re.I):
        mes = m["mes"].lower()
        numero = 9 if mes == "setiembre" else MESES.index(mes) + 1
        ano = int(m["ano"] or (publicada.year - (numero > publicada.month)))
        try:
            fecha = date(ano, numero, int(m["dia"]))
        except ValueError:
            continue
        if fecha <= publicada and (publicada - fecha).days <= 60 and _cerca_del_suceso(texto, *m.span()):
            escritas.append((fecha, m.group().strip()))
    if escritas:
        return min(escritas)
    for patron, dias in RELATIVAS:
        for m in re.finditer(patron, texto, re.I):
            if _cerca_del_suceso(texto, *m.span()):
                return publicada - timedelta(days=dias), m.group()
    return None
