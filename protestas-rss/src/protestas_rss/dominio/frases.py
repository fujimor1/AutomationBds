"""Extrae las frases de lugar de una noticia, tal como están escritas."""
import re
import unicodedata

M = "A-ZÁÉÍÓÚÑ"
PALABRA = rf"[{M}][{M}a-záéíóúñü]+"
NOMBRE = rf"{PALABRA}(?: (?:(?:de|del|la|las|los|el|DE|DEL|LA|LAS|LOS|EL) )*{PALABRA}){{0,3}}"
# Nombran a una entidad, no el lugar del hecho: "directora del Hospital de Huari".
INSTITUCION = (r"\b(?i:hospital|municipalidad|comisar[ií]a|fiscal[ií]a|corte|ugel|universidad|instituto|"
               r"centro de salud|red de salud|posta|compañ[ií]a de bomberos|serenazgo|diario|radio)\b"
               rf"(?:\s+(?:(?i:de|del|la|el|los)|{PALABRA}))*")
# A dónde iba o de dónde venía alguien.
DESTINO = (r"\b(?i:rumbo (?:a|hacia)|con destino (?:a|hacia)|procedente de|proveniente de|natural de|"
           r"(?:trasladad|evacuad|derivad)[oa]s? (?:a|al|hasta)|que viajaba (?:a|hacia)|"
           rf"viaja\w* (?:de|desde) {PALABRA} (?:a|hacia))\s+(?:(?i:el|la)\s+)?{NOMBRE}")
CORTES = {
    "a", "al", "con", "deja", "dejo", "en", "tras", "y", "rumbo", "se", "un", "una", "por", "que",
    "cuando", "donde", "fue", "esta", "este", "hoy", "ayer", "accidente", "bus", "camion", "auto",
    "provincia", "distrito", "region", "departamento", "fallece", "muere", "herido", "heridos",
}
GENERICOS = {
    "peru", "ancash", "lima", "horas", "estado", "vida", "plena", "total", "transito", "accidente",
    "emergencia", "las", "los", "el", "la", "este", "esta", "video", "vivo", "facebook", "essalud",
    "minuto", "ultimo", "zona", "lugar", "norte", "sur", "peligro", "tragedia", "urgente",
    "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
    "octubre", "noviembre", "diciembre", "lunes", "martes", "miercoles", "jueves", "viernes",
    "sabado", "domingo", "navidad",
}
SITIO = (r"(?i:sector|caser[ií]o|centro poblado|barrio|urbanizaci[oó]n|urb\.|anexo|puente|quebrada|"
         r"paraje|asentamiento humano|[oó]valo|curva de|cuesta de)")
VIA = r"(?i:avenida|av\.|jir[oó]n|jr\.|calle|v[ií]a de)"
TRAMO = (rf"(?i:carretera|v[ií]a|ruta|tramo|trayecto)(?: (?i:entre))? ({PALABRA}(?: {PALABRA})?)"
         rf" ?(?:[-–—]| (?i:y|hacia) ) ?({PALABRA}(?: {PALABRA})?)")


# "av. X con jr. Y", "esquina de X y Y": la segunda vía puede venir sin "jirón".
CRUCE = (rf"\b({VIA}) ((?:(?i:de|del) )?{NOMBRE})(?:,)? "
         r"(?i:cruce con|esquina con|intersecci[oó]n con|intersecci[oó]n de|con|y|e) "
         rf"(?:(?i:el|la) )?((?:{VIA} )?{NOMBRE})")
ESQUINA = (rf"(?i:cruce|esquina|intersecci[oó]n) (?i:de|entre) (?:(?i:las|los) )?"
           rf"((?:{VIA}|(?i:avenidas|jirones|calles)) )?({NOMBRE}) (?i:y|e|con) ((?:{VIA} )?{NOMBRE})")


def cruce_de(texto: str) -> dict:
    """Las dos vías de un cruce, tal como están escritas."""
    for patron in (CRUCE, ESQUINA):
        if m := re.search(patron, texto):
            primera, segunda = recortar(m.group(2)), recortar(m.group(3))
            if primera and segunda:
                tipo = (m.group(1) or "").strip()
                inicio = f"{tipo} {primera}" if patron == CRUCE else primera
                return {"via": inicio, "cruce": segunda}
    return {}


def simple(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto.casefold())
    return "".join(c for c in texto if not unicodedata.combining(c))


def limpiar(texto: str) -> str:
    """Quita lo que menciona lugares sin ser el sitio del hecho."""
    texto = unicodedata.normalize("NFKC", texto).replace("*", "")
    for patron in (DESTINO, INSTITUCION):
        texto = re.sub(patron, " | ", texto)
    return texto


def recortar(nombre: str) -> str:
    salida = []
    for palabra in nombre.split():
        if simple(palabra) in CORTES or (salida and simple(palabra) in SUCESOS):
            break
        salida.append(palabra)
    while salida and simple(salida[-1]) in {"de", "del", "la", "las", "los", "el"}:
        salida.pop()
    return " ".join(salida)


# "el sector Salud" es un rubro, no un paraje.
RUBROS = {"salud", "educacion", "publico", "privado", "agrario", "minero", "transporte", "energia",
          "interior", "justicia", "construccion", "turismo", "productivo", "pesquero"}


# Lo que sigue a "puente" o "sector" no puede ser el propio suceso: "Cambio Puente Despiste".
SUCESOS = {"despiste", "volcadura", "choque", "camion", "bus", "accidente", "atropello", "vehiculo"}


def _primera(patron: str, texto: str, ocupados: list[tuple[int, int]] = ()) -> tuple[str, str]:
    for m in re.finditer(rf"\b({patron}) ((?:(?i:de|del) )?)({NOMBRE})", texto):
        if any(desde <= m.start() < hasta for desde, hasta in ocupados):
            continue  # "Puente" es parte de un nombre ya leído, como "Cambio Puente"
        nombre = recortar(m.group(3))
        # "sector Cabra..." viene de un título cortado: se busca el nombre completo más adelante.
        if nombre and re.match(r"\s?(?:\.{3}|…)", texto[m.end():]):
            completo = re.search(rf"\b{re.escape(nombre)}\w*(?: {PALABRA})*(?!\w|\s?(?:\.{{3}}|…))",
                                 texto[m.end():], re.I)
            nombre = (recortar(completo.group()) if completo else "") or nombre
        primera = simple(nombre.split()[0]) if nombre else ""
        if nombre and primera not in SUCESOS and not (GENERICOS | RUBROS) & {simple(nombre),
                                                                           simple(nombre.split()[-1])}:
            return f"{m.group(1)} {m.group(2)}{nombre}", nombre
    return "", ""


def _referencias(texto: str) -> list[tuple[str, tuple[int, int]]]:
    """Puntos concretos: "frente a X", "a la altura de X"."""
    salida = []
    patron = (r"\b(?i:frente (?:a la|al|a)|a la altura (?:de la|del|de)) "
              rf"((?:{SITIO} (?:(?i:de|del) )?)?{NOMBRE})")
    for m in re.finditer(patron, texto):
        frase = recortar_frase(m.group(1))
        if frase and not (GENERICOS | SUCESOS) & set(simple(frase).split()):
            salida.append((frase, m.span(1)))
    return salida


def recortar_frase(frase: str) -> str:
    """Recorta el nombre sin perder el "centro poblado de" que lo introduce."""
    if m := re.match(rf"({SITIO} (?:(?i:de|del) )?)(.+)", frase):
        nombre = recortar(m.group(2))
        return m.group(1) + nombre if nombre else ""
    return recortar(frase)


def extraer(texto: str, administrativos: set[str]) -> tuple[dict, list[str]]:
    """Devuelve las pistas literales y los nombres que sirven para ubicar el distrito."""
    texto = limpiar(texto)
    pistas, nombres = {}, []
    puntos = _referencias(texto)
    paraje, nombre = _primera(SITIO, texto, [tramo for _, tramo in puntos])
    if paraje:
        pistas["centro_poblado"] = nombre
        nombres.append(nombre)
    via, _ = _primera(VIA, texto)
    if via:
        pistas["via"] = via
    cruce = cruce_de(texto)
    pistas.update(cruce)
    if m := re.search(TRAMO, texto):
        desde, hasta = recortar(m.group(1)), recortar(m.group(2))
        if desde and hasta:
            pistas.update(referencia=m.group(), tramo_desde=desde, tramo_hasta=hasta)
    punto = puntos[0][0] if puntos else ""
    if punto:
        nombres.append(re.sub(rf"^{SITIO} (?:(?i:de|del) )?", "", punto))
    # De lo más específico a lo más general: paraje, punto de referencia y, al final, la calle.
    if lugar := paraje or punto or cruce.get("via") or via:
        pistas["lugar"] = lugar
        if pistas.get("via") and lugar != pistas["via"]:
            pistas.setdefault("referencia", pistas["via"])
    # "en Conococha": solo nombres que no son ya una jurisdicción.
    for m in re.finditer(rf"\b(?i:en) ((?:{PALABRA})(?: {PALABRA})?)", texto):
        nombre = recortar(m.group(1))
        plano = simple(nombre)
        if (nombre and plano not in administrativos
                and not GENERICOS & set(plano.split()) and nombre not in nombres):
            nombres.append(nombre)
    return pistas, nombres[:4]
