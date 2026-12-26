"""Los siete criterios con que se mide una protesta, tal como los puntúa la BD (hoja TABLA PUNTOS)."""
import re

from .reglas import plano, sin_figurados

# clave -> (columna de puntos, columna de texto, {opción: puntos}). La primera opción es la más baja.
CRITERIOS = {
    "tipo": ("TIPO", "TIPO2", {"PLANTÓN": 10, "MARCHA": 50, "BLOQUEO": 100}),
    "modo": ("MODO", "MODO2", {"PACÍFICO": 10, "MODERADO": 50, "VIOLENTO": 100}),
    "sujeto": ("SUJETO", "SUJETO2", {"INSTITUCIONES": 10, "CIVILES": 50, "ONGS, SINDICATOS": 100}),
    "duracion": ("DURACIÓN", "DURACIÓN2", {"HORAS": 10, "DÍAS": 50, "MES": 100}),
    "manifestantes": ("MANIFESTANTES", "MANIFESTANTES2",
                      # "MÁS DE 1000" no está en su tabla, pero lo usan con 100 puntos.
                      {"MENOS DE 100": 10, "100-1000": 50, "MÁS DE 1000": 100, "MÁS DE 10000": 100}),
    "humanos": ("RESULTADOS_HUMANOS", "RESULTADOS_HUMANOS2", {"SIN HERIDOS": 10, "HERIDOS": 50, "MUERTOS": 100}),
    "economicos": ("RESULTADOS_ECONMICOS", "RESULTADOS_ECONOMICOS2",
                   {"SIN AFECTACIÓN ECONÓMICA": 10, "DAÑOS MATERIALES PARTICULARES": 50, "AFECTACIÓN ECONÓMICA": 100}),
}
NOMBRES = dict(tipo="tipo", modo="modo", sujeto="sujeto", duracion="duración", manifestantes="manifestantes",
               humanos="heridos", economicos="daños")
GENTE = (r"(?:personas|pobladores|trabajador\w+|extrabajador\w+|manifestantes|comuneros|vecinos|docentes|maestros|"
         r"estudiantes|alumnos|pescadores|transportistas|agricultores|mineros|ciudadanos|familias|moradores|obreros)")
SINDICATOS = (r"\b(sindica\w+|sute\w*|sutep|frente de defensa|cgtp|ftccp|construccion civil|gremi\w+|federacion|fentup|"
              r"fenutssa|fedip|ong|ongs)\b")


def _manifestantes(t: str) -> str:
    cifras = [int(re.sub(r"\D", "", m)) for m in re.findall(rf"\b(\d{{1,3}}(?:[., ]\d{{3}})+|\d+) (?:\w+ )?{GENTE}\b", t)]
    mayor = max((c for c in cifras if c < 200_000), default=0)
    if re.search(rf"\bmiles de (?:\w+ )?{GENTE}", t):
        mayor = max(mayor, 1001)
    if re.search(rf"\b(cientos|centenares|un centenar) de (?:\w+ )?{GENTE}", t):
        mayor = max(mayor, 100)
    if mayor:
        return ("MÁS DE 10000" if mayor > 10_000 else "MÁS DE 1000" if mayor > 1000
                else "100-1000" if mayor >= 100 else "MENOS DE 100")
    return "MENOS DE 100" if re.search(r"\b(decenas|un grupo|algunos) de\b", t) else ""


def _duracion(t: str) -> str:
    if m := re.search(r"\b(?:paro|huelga|paralizacion|planton|medida)\b[^.]{0,30}?\b(\d+) (horas|dias)\b", t):
        return "DÍAS" if m[2] == "dias" or int(m[1]) > 24 else "HORAS"
    if re.search(r"\b(huelga|paro) (nacional |regional )?indefinid|\b(segundo|tercer|cuarto|quinto) dia (de|consecutivo)|"
                 r"\bllevan? (mas de )?(\d+|dos|tres|cuatro|cinco) dias\b", t):
        return "DÍAS"
    return "HORAS" if re.search(r"\b(esta manana|esta tarde|la manana de|durante la manana|hoy)\b", t) else ""


def leer(texto: str) -> tuple[dict, list[str]]:
    """(criterios, los que la noticia no dice y llevan el valor más bajo)."""
    t = sin_figurados(texto)
    c = {}
    if re.search(r"\b(bloque(o|a|an|aron|ando)|piquetes?|toma de (la )?(carretera|via|panamericana))\b", t):
        c["tipo"] = "BLOQUEO"
    elif re.search(r"\b(marchan?|marcharon|moviliz\w+|recorr\w+|pasacalle|caminata|pasean)\b", t):
        c["tipo"] = "MARCHA"
    elif re.search(r"\b(planton\w*|paro|huelga|protest\w+|vigilia|concentra\w+)\b", t):
        c["tipo"] = "PLANTÓN"
    if re.search(r"\b(enfrentamientos?|gas(es)? lacrimogen\w+|agredi\w+|apedre\w+|incendi\w+|saque\w+|destroz\w+|violent[ao]s?)\b", t):
        c["modo"] = "VIOLENTO"
    elif c.get("tipo") == "BLOQUEO" or re.search(r"\b(queman? llantas|momentos de tension|retienen|forcejeo|toma(n|ron)? (el |la )?(local|sede|municip\w+|campus))\b", t):
        c["modo"] = "MODERADO"
    elif re.search(r"\bpacific\w+\b", t):
        c["modo"] = "PACÍFICO"
    if re.search(SINDICATOS, t):
        c["sujeto"] = "ONGS, SINDICATOS"
    elif re.search(rf"\b{GENTE}|padres de familia|familiares|ambulantes|comerciantes|exlocadores\b", t):
        c["sujeto"] = "CIVILES"
    c["duracion"], c["manifestantes"] = _duracion(t), _manifestantes(t)
    # Solo heridos de la propia protesta: muchas protestan justamente por una muerte anterior.
    if m := re.search(r"\b(enfrentamiento\w*|protesta|desalojo|represion)\b[^.]{0,60}\b(dej\w+|hubo|reporta\w*|registra\w*)\b[^.]{0,40}"
                      r"\b(muert[oa]s?|fallecid[oa]s?|herid[oa]s?)\b", t):
        c["humanos"] = "HERIDOS" if m[3].startswith("herid") else "MUERTOS"
    if re.search(r"\bperdidas economicas\b", t):
        c["economicos"] = "AFECTACIÓN ECONÓMICA"
    elif re.search(r"\b(danos materiales|vidrios rotos|rompieron|destrozos)\b", t):
        c["economicos"] = "DAÑOS MATERIALES PARTICULARES"
    faltan = [k for k in CRITERIOS if not c.get(k)]
    for k in faltan:
        c[k] = next(iter(CRITERIOS[k][2]))
    return c, faltan


def puntaje(datos: dict) -> int:
    return sum(opciones[datos[k]] for k, (_, _, opciones) in CRITERIOS.items())


def impacto(puntos: int) -> str:
    """La misma fórmula de la columna CALIFICACIÓN."""
    return "Impacto bajo" if puntos < 319 else "Impacto medio" if 320 <= puntos <= 550 else "Impacto Alto" if puntos > 550 else ""


ENTES = {
    "Sindicato": SINDICATOS, "Docentes": r"\b(docentes|maestros|profesores)\b", "Pescadores": r"\bpescador\w*",
    "Transportistas": r"\b(transportistas|choferes|mototaxistas)\b", "Padres de familia": r"\bpadres de familia\b",
    "Estudiantes": r"\b(estudiantes|alumnos|universitarios)\b", "Agricultores": r"\bagricultores\b",
    "Mineros": r"\bmineros\b", "Comerciantes": r"\b(comerciantes|ambulantes)\b",
    "Trabajadores": r"\b(\w*trabajador\w*|obreros|exlocadores|locadores|empleados)\b", "Ciudadanos": "",
}


def ente(texto: str) -> str:
    """Quién protesta: el primero que nombra la noticia."""
    t = plano(texto)
    hallados = [(m.start(), nombre) for nombre, patron in ENTES.items() if patron and (m := re.search(patron, t))]
    return min(hallados)[1] if hallados else "Ciudadanos"


def medir(datos: dict) -> None:
    datos["puntaje"] = puntaje(datos)
    datos["impacto"] = impacto(datos["puntaje"])


def nota_faltan(faltan) -> str:
    return "La noticia no dice (va el valor más bajo): " + ", ".join(NOMBRES[k] for k in faltan)
