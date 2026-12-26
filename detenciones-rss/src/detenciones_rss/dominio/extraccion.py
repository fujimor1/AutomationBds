"""Saca del texto los campos de una detención. Son reglas simples: lo que sale se revisa en el panel."""
import datetime as dt
import re

from comun.dominio.normalizar import legible, sin_tildes

DESC = "Desconocido"
PENDIENTE = "PENDIENTE"
MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre")
DIAS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
DETENCION = re.compile(r"\b(detien|detuv|detenid[oa]|detencion|captur|intervenid|intervin|arrest|aprehend|"
                       r"atrapad|cayo |caen |cayeron|desarticul)")
NUMEROS = dict(zip("un una uno dos tres cuatro cinco seis siete ocho nueve diez once doce".split(),
                   (1, 1, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12)))
CUANTOS = r"\b(\d{1,2}|" + "|".join(NUMEROS) + r")\b(?: presuntos?| presuntas?)? "
PERSONAS = (r"(integrantes|sujetos|personas|hombres?|varon(?:es)?|mujer(?:es)?|menores|ciudadanos|extranjeros|delincuentes|"
            r"detenid[oa]s|investigad[oa]s|jovenes|implicados)\b")
AUTORIDADES = {"depincri": "DEPINCRI", "divincri": "DIVINCRI", "areincri": "AREINCRI", "dirincri": "DIRINCRI",
               "divopus": "DIVOPUS", "gorex": "GOREX", "dirmeamb": "DIRMEAMB PNP", "areandro": "AREANDRO",
               "terna": "TERNA", "serenazgo": "SERENAZGO"}
NOMBRE_BANDA = r"(?:Los|Las) [A-ZÁÉÍÓÚÑ0-9][\wÁÉÍÓÚÑáéíóúñ]*(?: (?:(?:de|del|la|el|los|las|y) )*[A-ZÁÉÍÓÚÑ0-9][\wÁÉÍÓÚÑáéíóúñ]*){0,6}"
BANDA = (re.compile(r"(?i:banda|organizaci[oó]n)(?: (?i:criminal|delictiva))?(?: (?i:denominada|autodenominada|conocida como|llamada))?"
                    rf"[\s:,]*[\"“'«]?({NOMBRE_BANDA})"),
         re.compile(rf"[\"“«]({NOMBRE_BANDA})[\"”»]"))


def es_detencion(texto: str) -> bool:
    return bool(DETENCION.search(sin_tildes(legible(texto)).lower()))


def fecha_hecho(texto: str, publicada: dt.datetime) -> dt.date:
    """La fecha escrita cerca de la publicación, 'ayer'/'anteayer', el día de la semana o el de publicación."""
    t, base = sin_tildes(texto).lower(), publicada.date()
    for m in re.finditer(r"\b(\d{1,2}) de (" + "|".join(MESES) + r"|setiembre)(?: de (20\d\d))?", t):
        if re.search(r"(a\.?\s*h\.?|urb\.?|jr\.?|jiron|av\.?|avenida|calle|pasaje|plaza|barrio)\s*$", t[:m.start()]):
            continue   # "28 de Julio" como nombre de calle
        try:
            fecha = dt.date(int(m[3] or base.year), MESES.index(m[2]) + 1 if m[2] in MESES else 9, int(m[1]))
        except ValueError:
            continue
        if base - dt.timedelta(days=45) <= fecha <= base:
            return fecha
    for palabra, atras in (("anteayer", 2), ("ayer", 1)):
        if re.search(rf"\b{palabra}\b", t):
            return base - dt.timedelta(days=atras)
    if m := re.search(r"\b(?:este|el|la tarde del|la noche del) (lunes|martes|miercoles|jueves|viernes|sabado|domingo)\b", t):
        return base - dt.timedelta(days=(base.weekday() - [sin_tildes(d) for d in DIAS].index(m[1])) % 7)
    return base


def detenidos(texto: str) -> tuple:
    """(total, hombres, mujeres); total PENDIENTE si el texto no lo dice."""
    t = sin_tildes(legible(texto)).lower()
    grupos = [(NUMEROS.get(m[1]) or int(m[1]), m[2]) for m in re.finditer(CUANTOS + PERSONAS, t)]
    # El mayor y no la suma: el titular y el cuerpo suelen repetir la misma cifra.
    mujeres = max((n for n, g in grupos if g.startswith("mujer")), default=0)
    hombres = max((n for n, g in grupos if g.startswith(("hombre", "varon"))), default=0)
    total = max((n for n, g in grupos if not g.startswith(("mujer", "hombre", "varon", "menor"))), default=0)
    if not total:
        total = hombres + mujeres or max((n for n, _ in grupos), default=0)
    if not total:
        if re.search(r"\b(a (un|una)|un|una) (hombre|mujer|sujeto|persona|joven|adolescente|varon|ciudadan[oa]|extranjer[oa])\b", t):
            total = 1
        else:
            total = len(re.findall(r"\(\d{2}\)", t)) or (1 if re.search(r"\bdetenid[oa]\b|\bintervenid[oa]\b", t) else 0)
    if not total:
        return PENDIENTE, PENDIENTE, PENDIENTE
    if not hombres and not mujeres:
        mujeres = min(total, len(re.findall(r"\b(una|la) (mujer|joven detenida|ciudadana|extranjera)\b|\bdetenida\b", t)))
    mujeres = min(mujeres, total)
    return total, total - mujeres, mujeres


def banda(texto: str) -> str:
    """Solo si el texto la nombra como banda u organización, o entre comillas ("Los ... de ...")."""
    t = legible(texto)
    for patron in BANDA:
        if m := patron.search(t):
            return m[1].strip()
    return DESC


def autoridad(tipo: str) -> str:
    return AUTORIDADES.get(tipo, "PNP")


def palabras_clave(delito: str, distrito: str) -> str:
    return "".join(p.capitalize() for p in f"{sin_tildes(delito)} {distrito}".split())
