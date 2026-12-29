"""Decide si dos noticias cuentan el mismo accidente y las agrupa. Solo une lo que es claro."""
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from datetime import date
from math import log, sqrt

from .senales import empresas, nombra, personas

DIAS = 2  # los seguimientos ("tras nueve horas...") salen en los días siguientes
VEHICULOS = {
    "bus": r"\b(bus|omnibus|microbus|interprovincial)\b",
    "carga": r"\b(camion|trailer|volquete)\b",
    "moto": r"\b(moto|motocicleta|motociclista)\b",
    "mototaxi": r"\bmototaxi",
    "auto": r"\b(auto|automovil)\b",
    "camioneta": r"\bcamioneta\b",
    "ambulancia": r"\bambulancia\b",
}
ATROPELLO = r"\b(atropell\w+|arrollad\w+)"
SALIDA = r"\b(despist\w+|volcadura|volco|volcado|vuelca|abismo|cuneto)"
CHOQUE = r"\b(choque|choco|chocar|colision\w*|impact\w+)\b"
# "pasaje San Diego", "av. Pardo": la calle con su nombre dice más que una palabra suelta.
CALLE = r"\b(?:pasaje|psje|jiron|jr|avenida|av|calle)\b\.? +((?:(?:san|santa) +)?[a-zñ]{4,})"
# Etiquetas compuestas como #AlertaVial son el pie fijo de un medio, no datos del hecho.
PIE = r"#[A-ZÁÉÍÓÚÑ]?[a-záéíóúñ]+(?:[A-ZÁÉÍÓÚÑ][A-Za-záéíóúñ]*)+"
COMUNES = set("""ancash peru accidente transito vehiculo bus camion auto moto motocicleta camioneta
mototaxi empresa transportes provincia distrito region sector avenida carretera via calle jiron km
policia nacional serenazgo municipalidad hospital noticia ultimo minuto urgente video persona personas
pasajeros conductor herido heridos tragedia despiste volcadura choque atropello abismo momentos
viernes jueves sabado domingo lunes martes miercoles noviembre diciembre horas manana tarde noche
santa chimbote huaraz casma huari lima este esta cuando donde segun tras para como pero desde hasta
sobre entre quien sin una uno los las del por con que
comparte consideras informacion ciudadano ciudadanos reporta reportan reporte seguridad
noticia noticias alerta""".split())


def legible(texto: str) -> str:
    """Quita letras decorativas y disfraces como "4TR0P3LL0"."""
    texto = unicodedata.normalize("NFKC", texto).replace("*", "")

    def sin_disfraz(m):
        palabra = m.group()
        letras = sum(c.isalpha() for c in palabra)
        if letras < 3 or re.fullmatch(r"[A-Z]\d[A-Z]\d{3}", palabra):
            return palabra
        return palabra.translate(str.maketrans("0134", "oiea"))

    return re.sub(r"\b(?=\w*[A-Za-z])(?=\w*\d)\w+\b", sin_disfraz, texto)


def plano(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto.casefold())
    return "".join(c for c in texto if not unicodedata.combining(c))


@dataclass(frozen=True)
class Rasgos:
    fecha: date
    texto: str
    palabras: frozenset[str]
    propios: frozenset[str]
    vehiculos: frozenset[str]
    placas: frozenset[str]
    empresas: frozenset[str]
    personas: frozenset[str]
    atropello: bool
    salida: bool
    choque: bool
    calles: frozenset[str] = frozenset()


def rasgos(texto: str, fecha: date) -> Rasgos:
    claro = legible(texto)
    claro = re.sub(rf"https?://\S+|{PIE}", " ", claro)
    base = plano(re.sub(r"#", " ", claro))
    palabras = frozenset(p[:7] for p in re.findall(r"[a-zñ]{4,}", base) if p not in COMUNES)
    # Nombres propios: los que aparecen con mayúscula (incluidas las etiquetas #Yanac).
    propios = frozenset(
        p for p in (plano(m) for m in re.findall(r"\b[A-ZÁÉÍÓÚÑ][A-Za-zÁÉÍÓÚÑáéíóúñ]{3,}", claro))
        if p not in COMUNES and p[:7] in palabras
    )
    placas = frozenset(re.sub("-", "", p).upper() for p in
                       re.findall(r"\b([A-Z]\d[A-Z]-?\d{3}|[A-Z]{3}-\d{3})\b", claro))
    return Rasgos(
        fecha, claro, palabras, propios,
        frozenset(n for n, patron in VEHICULOS.items() if re.search(patron, base)),
        placas, frozenset(empresas(claro)), frozenset(personas(claro)),
        bool(re.search(ATROPELLO, base)), bool(re.search(SALIDA, base)),
        bool(re.search(CHOQUE, base)),
        frozenset(re.findall(CALLE, base)),
    )


def se_contradicen(a: Rasgos, b: Rasgos) -> bool:
    if abs((a.fecha - b.fecha).days) > DIAS:
        return True
    if a.placas and b.placas and not a.placas & b.placas:
        return True
    if a.empresas and b.empresas and not a.empresas & b.empresas:
        return True
    if a.vehiculos and b.vehiculos and not a.vehiculos & b.vehiculos:
        return True
    # Un atropello y un despiste sin atropello son hechos distintos.
    return (a.atropello and not b.atropello and b.salida) or (b.atropello and not a.atropello and a.salida)


def parecido(a: Rasgos, b: Rasgos, pesos: dict[str, float]) -> float:
    def norma(r):
        return sqrt(sum(pesos.get(p, 1.0) ** 2 for p in r.palabras)) or 1.0

    return sum(pesos.get(p, 1.0) ** 2 for p in a.palabras & b.palabras) / (norma(a) * norma(b))


def razon(a: Rasgos, b: Rasgos, pesos: dict[str, float]) -> str:
    """Por qué son el mismo hecho, en palabras; vacío si no es claro."""
    if se_contradicen(a, b):
        return ""
    cos = parecido(a, b, pesos)
    comunes = sorted(a.propios & b.propios)
    vehiculo = bool(a.vehiculos & b.vehiculos)
    # Compartir nombres solo cuenta si además cuentan la misma clase de suceso.
    suceso = (a.atropello and b.atropello) or (a.salida and b.salida) or (a.choque and b.choque)
    texto = f"texto parecido {cos:.0%}"
    nombres = "nombres en común: " + ", ".join(comunes[:5])
    if placas := a.placas & b.placas:
        return f"misma placa {', '.join(sorted(placas))} ({texto})"
    if (firmas := a.empresas & b.empresas) and vehiculo:
        return f"misma empresa «{min(firmas, key=len)}» y mismo tipo de vehículo ({texto})"
    gente = ([p for p in a.personas if nombra(p, b.texto)]
             + [p for p in b.personas if nombra(p, a.texto)])
    if gente:
        return f"nombran a la misma persona «{min(gente)}» ({texto})"
    if (calles := a.calles & b.calles) and suceso and vehiculo and cos >= 0.15:
        return f"mismo suceso y vehículo en la misma calle «{min(calles)}» ({texto})"
    if cos >= 0.40:
        return f"texto muy parecido {cos:.0%}"
    if suceso and vehiculo and ((cos >= 0.30 and comunes) or len(comunes) >= 3):
        return f"mismo suceso y vehículo; {nombres} ({texto})"
    if suceso and cos >= 0.15 and len(comunes) >= 2 and (vehiculo or a.atropello):
        return f"mismo suceso; {nombres} ({texto})"
    return ""


def mismo(a: Rasgos, b: Rasgos, pesos: dict[str, float]) -> float:
    """Cero si no es claro; en otro caso, la fuerza de la coincidencia."""
    if not razon(a, b, pesos):
        return 0.0
    return 1.0 + parecido(a, b, pesos) + len(a.propios & b.propios) / 10


def agrupar(elementos: list[Rasgos], razones: dict | None = None) -> list[list[int]]:
    """Grupos de posiciones; nunca junta dos noticias que se contradigan en placa o empresa.

    En `razones` se anota, por posición, con cuál coincidió y por qué.
    """
    veces = Counter(p for e in elementos for p in e.palabras)
    pesos = {p: log((1 + len(elementos)) / (1 + n)) + 1 for p, n in veces.items()}
    pares = sorted(
        ((fuerza, i, j) for i in range(len(elementos)) for j in range(i + 1, len(elementos))
         if (fuerza := mismo(elementos[i], elementos[j], pesos))), reverse=True,
    )
    grupo = list(range(len(elementos)))
    miembros = {i: [i] for i in grupo}
    for _, i, j in pares:
        a, b = grupo[i], grupo[j]
        if a == b:
            continue
        if any(_incompatibles(elementos[x], elementos[y]) for x in miembros[a] for y in miembros[b]):
            continue
        for x in miembros.pop(b):
            grupo[x] = a
            miembros[a].append(x)
        if razones is not None:
            motivo = razon(elementos[i], elementos[j], pesos)
            razones.setdefault(i, (j, motivo))
            razones.setdefault(j, (i, motivo))
    return [sorted(m) for m in miembros.values()]


def _incompatibles(a: Rasgos, b: Rasgos) -> bool:
    return bool(
        abs((a.fecha - b.fecha).days) > DIAS
        or (a.placas and b.placas and not a.placas & b.placas)
        or (a.empresas and b.empresas and not a.empresas & b.empresas)
    )
