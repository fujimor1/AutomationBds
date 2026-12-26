"""Saca de la noticia los campos de BD_Homicidios con reglas simples (sin IA). Lo que no se puede leer queda 'Desconocido'."""
import datetime as dt
import re
import unicodedata
from pathlib import Path

from comun.dominio.lugares import PENDIENTE, Lugares, clave, limpiar
from comun.dominio.normalizar import legible

DESC = "Desconocido"
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MESES = {m: i for i, m in enumerate(["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "setiembre",
                                     "octubre", "noviembre", "diciembre"], 1)}
MESES["septiembre"] = 9
PROVINCIAS = ["Huaraz", "Aija", "Antonio Raimondi", "Asunción", "Bolognesi", "Carhuaz", "Carlos Fermín Fitzcarrald", "Casma", "Corongo",
              "Huari", "Huarmey", "Huaylas", "Mariscal Luzuriaga", "Ocros", "Pallasca", "Pomabamba", "Recuay", "Santa", "Sihuas", "Yungay"]
MOVILES = [
    ("Feminicidio", r"feminicid"),
    ("Sicariato", r"sicari|a sueldo|encargo|moto lineal|dispar\w+ (a|desde) .{0,25}moto|motorizados? .{0,40}dispar"),
    ("Extorsión", r"extorsi|cupos?\b|cobro de cupos?|exig[ií]an (dinero|s/)"),
    ("Minería Ilegal", r"miner[ií]a ilegal|mineros? informales?|socav[oó]n|campamento minero|laguna .{0,20}miner"),
    ("Robo", r"\brob[oó]|robar|asalt|arrebat|atraco|para robarle|rob[aó]ndole|cogoteo"),
    ("Ajuste de Cuentas", r"ajuste de cuentas|ajustes? de cuentas|venganza|banda rival|bandas? criminales"),
    ("Disputa personal", r"ri[ñn]a|pelea|gresca|trifulca|discusi[oó]n|disputa|reyerta|lo golpe[oó] hasta"),
    ("Pasional", r"celos|pasional|expareja|ex pareja|conviviente|su pareja|enamorad|esposa|esposo"),
    ("Castigo comunal", r"justicia comunal|ronderos?|castigo comunal|linchamiento"),
    ("Intervención legítima", r"intervenci[oó]n policial|enfrentamiento con (la )?polic|abatido|abatieron"),
    ("Parricidio", r"parricid|mat[oó] a su (padre|madre|hijo|hija)"),
]
FEM = re.compile(r"\b(mujer|se[ñn]ora|ciudadana|fallecida|asesinada|ni[ñn]a|joven (madre|mujer)|madre|adolescente (mujer)|ama de casa|obrera|estudiante .{0,10}ella|identificada|hallada|baleada|apu[ñn]alada|ultimada)\b", re.I)
MASC = re.compile(r"\b(hombre|var[oó]n|ciudadano|fallecido|asesinado|ni[ñn]o|obrero|sujeto|se[ñn]or|colectivero|mototaxista|conductor|motociclista|identificado|hallado|baleado|apu[ñn]alado|ultimado|joven)\b", re.I)
PAISES = [("Venezuela", r"venezolan"), ("Colombia", r"colombian"), ("Ecuador", r"ecuatorian"), ("Bolivia", r"bolivian"),
          ("República Dominicana", r"dominican"), ("Paraguay", r"paraguay"), ("Chile", r"chilen")]
NOMBRE = re.compile(r"(?:identificad[oa]s?\s+(?:como|con el nombre de)|se identific[oó] como|responde[n]? al nombre de|respond[ií]a al nombre de|"
                    r"de nombre|fue identificad[oa] como|v[ií]ctima(?: fue)?(?: identificad[oa] como)?|llamad[oa]|conocid[oa] como)\s+"
                    r"(?:(?:alias|a) )?[\"“‘']?((?:[A-ZÁÉÍÓÚÑ][\wáéíóúñ]+)(?:\s+(?:de|del|la|las|los|y)?\s*[A-ZÁÉÍÓÚÑ][\wáéíóúñ]+){1,4})")
NO_NOMBRE = {"Policía", "Nacional", "Fiscalía", "Ministerio", "Público", "Perú", "Chimbote", "Santa", "Ancash", "Áncash", "Huaraz", "Comisaría", "Hospital"}


def sin_tildes(t):
    return "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn")


def cargar_lugares(filas_bd):
    """{(distrito, provincia): (lat, lon)} a partir de las filas ya registradas de Áncash (pares reales y centros)."""
    acum = {}
    for provincia, distrito, lat, lon in filas_bd:
        if provincia and distrito:
            a = acum.setdefault((str(distrito).strip(), str(provincia).strip()), [0, 0, 0])
            if isinstance(lat, (int, float)) and isinstance(lon, (int, float)):
                a[0] += lat; a[1] += lon; a[2] += 1
    return {k: ((v[0] / v[2], v[1] / v[2]) if v[2] else None) for k, v in acum.items()}


_CATALOGO = None


def catalogo() -> Lugares:
    global _CATALOGO
    if _CATALOGO is None:
        _CATALOGO = Lugares(Path(__file__).resolve().parents[3] / "data" / "ubigeo.csv")
    return _CATALOGO


def en_ancash(texto):
    """'si', 'no' o PENDIENTE (no se reconoce ningún lugar)."""
    return catalogo().reconocer(limpiar(legible(texto)))["en_ancash"]


def hallar_lugar(texto, lugares):
    """(distrito, provincia) con la escritura de la BD; DESC en lo que no conste; None si no es de Áncash."""
    r = catalogo().reconocer(limpiar(legible(texto)))
    if r["en_ancash"] != "si":
        return None
    provincia, distrito = (DESC if r[c] == PENDIENTE else r[c] for c in ("provincia", "distrito"))
    for d, p in lugares:
        if clave(d) == clave(distrito) and clave(p) == clave(provincia):
            return d, p
    return distrito, provincia


# Palabras del hecho: una fecha o un "ayer" cuenta si está cerca de ellas.
SUCESO = r"asesin|mat[oó]|mataron|muri[oó]|muert|falleci|sin vida|balazo|dispar|atac|hecho|ocurri|hall|encontr|victim|crimen"


def _cerca_del_suceso(t, inicio, fin):
    return bool(re.search(SUCESO, t[max(0, inicio - 140):inicio] + " " + t[fin:fin + 200]))


def fecha_hecho(texto, publicada):
    """(fecha, nota). 'publicada' es datetime en hora de Lima."""
    t = sin_tildes(texto).lower()
    base = publicada.date()
    escritas = []
    for m in re.finditer(r"\b(\d{1,2}) de (" + "|".join(sin_tildes(x) for x in MESES) + r")(?: de (20\d\d))?", t):
        antes = t[max(0, m.start() - 30):m.start()]
        if re.search(r"(a\.?\s*h\.?|asentamiento humano|urb\.?|urbanizacion|jr\.?|jiron|av\.?|avenida|calle|pasaje|plaza|parque|colegio|i\.e\.|barrio|mercado)\s*$", antes):
            continue          # '25 de Mayo' como nombre de calle o barrio, no como fecha
        try:
            f = dt.date(int(m.group(3) or base.year), MESES.get(m.group(2), 9), int(m.group(1)))
        except (ValueError, TypeError):
            continue
        if base - dt.timedelta(days=45) <= f <= base:
            escritas.append((not _cerca_del_suceso(t, *m.span()), len(escritas), f))
    if escritas:
        return min(escritas)[2], "fecha escrita en la nota"
    if re.search(r"\banteayer\b", t):
        return base - dt.timedelta(days=2), "deducida: anteayer"
    if re.search(r"\bayer\b", t):
        return base - dt.timedelta(days=1), "deducida: ayer"
    if re.search(r"\banoche\b", t) and publicada.hour < 10:
        return base - dt.timedelta(days=1), "deducida: anoche"
    m = re.search(r"\beste (lunes|martes|miercoles|jueves|viernes|sabado|domingo)|\b(?:el|la noche del) (lunes|martes|miercoles|jueves|viernes|sabado|domingo)\b", t)
    if m:
        dia = [sin_tildes(x) for x in DIAS].index(m.group(1) or m.group(2))
        atras = (base.weekday() - dia) % 7
        return base - dt.timedelta(days=atras), "deducida: día de la semana"
    return base, "deducida: día de publicación"


def hora_con_fuente(texto):
    """(hora, fragmento) tomando la hora que dice la nota. Ignora cifras sueltas (dinero, decimales, fechas)."""
    t = sin_tildes(texto).lower()
    ctx = r"(?:a las|a la|alrededor de las|aproximadamente a las|cerca de las|a eso de las|sobre las|siendo las|pasadas las|pasadas la)\s+"
    patrones = [
        (rf"{ctx}(\d{{1,2}})[:.](\d{{2}})\s*(a\.?\s?m\.?|p\.?\s?m\.?|horas|hrs\.?|h\b)?", "hm"),
        (r"\b(\d{1,2}):(\d{2})\s*(a\.?\s?m\.?|p\.?\s?m\.?|horas|hrs\.?|h\b)", "hm"),
        (r"\b(\d{1,2})[.](\d{2})\s*(a\.?\s?m\.?|p\.?\s?m\.?|horas|hrs\.?)", "hm"),
        (rf"{ctx}(\d{{1,2}})\s*(a\.?\s?m\.?|p\.?\s?m\.?)", "h"),
        (rf"{ctx}(\d{{1,2}})\s*(?:horas|hrs\.?)?\s*(?:de la|del|en la)\s*(manana|tarde|noche|madrugada)", "hp"),
        (rf"{ctx}(\d{{1,2}})(?:\s*horas|\s*hrs\.?|\s*h\b)", "h0"),
    ]
    for patron, tipo in patrones:
        for m in re.finditer(patron, t):
            g = m.groups()
            if tipo == "hm":
                h, mi, suf = int(g[0]), int(g[1]), (g[2] or "")
            elif tipo == "h":
                h, mi, suf = int(g[0]), 0, g[1]
            elif tipo == "hp":
                h, mi, suf = int(g[0]), 0, {"manana": "am", "tarde": "pm", "noche": "pm", "madrugada": "am"}[g[1]]
                if g[1] == "noche" and h in (12,):
                    h, suf = 0, "am"
            else:
                h, mi, suf = int(g[0]), 0, "horas"
            if not (0 <= h <= 23 and 0 <= mi <= 59):
                continue
            if suf.startswith("p") and h < 12:
                h += 12
            if suf.startswith("a") and h == 12:
                h = 0
            if h > 12 and not suf:
                pass
            return dt.time(h, mi), " ".join(texto[max(0, m.start() - 15):m.end() + 15].split())
    return None, ""


def hora_hecho(texto):
    return hora_con_fuente(texto)[0]


def horario(hora, texto):
    if hora:
        h = hora.hour
        return "Madrugada" if h < 6 else "Mañana" if h < 12 else "Tarde" if h < 19 else "Noche"
    t = sin_tildes(texto).lower()
    for palabra, nombre in (("madrugada", "Madrugada"), ("anoche", "Noche"), ("noche", "Noche"), ("tarde", "Tarde"), ("manana", "Mañana")):
        if re.search(rf"\b{palabra}\b", t):
            return nombre
    return DESC


def edad(texto):
    m = re.search(r"\b(?:de )?(\d{1,2}) a[ñn]os\b|\((\d{1,2})\)|\b(\d{1,2}) a[ñn]os de edad", texto)
    if m:
        v = int(next(g for g in m.groups() if g))
        return v if 0 < v < 100 else DESC
    return DESC


def grupo_etario(e):
    if e == DESC:
        return DESC
    return "0 a 14" if e <= 14 else "15 a 34" if e <= 34 else "35 a 54" if e <= 54 else "55 a 74" if e <= 74 else "75 a más"


def sexo(texto):
    f, m = len(FEM.findall(texto)), len(MASC.findall(texto))
    return "F" if f > m else "M" if m > 0 else DESC


def nacionalidad(texto):
    t = sin_tildes(texto).lower()
    return next((pais for pais, patron in PAISES if re.search(patron, t)), "Perú")


def movil(texto):
    t = sin_tildes(texto).lower()
    return next((nombre for nombre, patron in MOVILES if re.search(sin_tildes(patron), t)), DESC)


def nombre_victima(texto):
    m = NOMBRE.search(texto)
    if not m:
        return DESC, DESC, DESC
    completo = " ".join(m.group(1).split())
    if completo.split()[0] in NO_NOMBRE:
        return DESC, DESC, DESC
    partes = completo.split()
    if len(partes) == 2:
        return completo, partes[0], partes[1]
    corte = len(partes) - 2
    while corte > 1 and partes[corte - 1].lower() in ("de", "del", "la", "las", "los", "y"):
        corte -= 1
    return completo, " ".join(partes[:corte]), " ".join(partes[corte:])


def lugar(texto):
    m = re.search(r"((?:en|cerca d[eao]l?|frente a|a la altura d[eal]l?|inmediaciones d[eal]l?|por)\s+(?:la |el |los |las )?"
                  r"(?:jr\.?|jir[oó]n|av\.?|avenida|calle|pasaje|psje\.?|a\.?h\.?|asentamiento humano|urb\.?|urbanizaci[oó]n|mz\.?|sector|caser[ií]o|barrio|"
                  r"km|carretera|playa|mercado|plaza|parque|paradero|puente|cerro|laguna|represa|colegio|i\.e\.|bocatoma|ovalo|óvalo|comisar[ií]a)\b"
                  r"[^.,;:\n]{2,80})", texto, re.I)
    if not m:
        return DESC
    return re.sub(r"^(en|por)\s+", "", " ".join(m.group(1).split()), flags=re.I).strip()


def extraer(texto, publicada, lugares):
    texto = legible(texto)
    comp, nom, ape = nombre_victima(texto)
    f, nota_f = fecha_hecho(texto, publicada)
    h, frag = hora_con_fuente(texto)
    e = edad(texto)
    sitio = hallar_lugar(texto, lugares)
    return {
        "fecha": f.isoformat(), "nota_fecha": nota_f, "hora": h.strftime("%H:%M") if h else DESC, "hora_fuente": frag, "horario": horario(h, texto),
        "nombre_com": comp, "nombre": nom, "apellido": ape, "sexo": sexo(texto), "edad": e, "grupo_etario": grupo_etario(e),
        "nacionalidad": nacionalidad(texto), "provincia": sitio[1] if sitio else DESC, "distrito": sitio[0] if sitio else DESC,
        "lugar": lugar(limpiar(texto)), "movil": movil(texto),
    }
