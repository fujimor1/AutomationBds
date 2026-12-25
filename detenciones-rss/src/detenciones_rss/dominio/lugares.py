"""Portado de incidentes-rss. Reconoce el lugar buscando nombres en los catálogos. Lo que no figura queda PENDIENTE."""
import re

import csv
import unicodedata
from pathlib import Path

from .normalizar import sin_tildes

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


def limpiar(texto: str) -> str:
    """Quita lo que menciona lugares sin ser el sitio del hecho (hospital, destino, procedencia)."""
    texto = unicodedata.normalize("NFKC", texto).replace("*", "")
    for patron in (DESTINO, INSTITUCION):
        texto = re.sub(patron, " | ", texto)
    return texto


PENDIENTE = "PENDIENTE"
ANCASH = "02"
# Nombres que también son palabras o apellidos comunes: exigen "distrito de", "provincia de", etc.
AMBIGUOS = {
    "santa", "independencia", "llama", "progreso", "union", "grau", "bolognesi", "moro", "quillo",
    "pampas", "mirador", "casca", "musga", "santa rosa", "san luis", "san juan", "san pedro",
    "san marcos", "san nicolas", "santa cruz", "la merced", "la union", "pueblo libre",
    "mariscal luzuriaga", "antonio raymondi", "carlos fermin fitzcarrald", "ranrahirca",
    "conchucos", "san martin",
}


def clave(nombre: str) -> str:
    return " ".join(re.findall(r"[a-z0-9ñ]+", sin_tildes(nombre).lower()))


class Lugares:
    def __init__(self, ubigeo: Path):
        self.nombres: dict[str, list[tuple[str, str, str]]] = {}
        vistos = set()
        with ubigeo.open(encoding="utf-8-sig", newline="") as archivo:
            filas = list(csv.DictReader(archivo))
        for fila in filas:
            codigo = fila["ubigeo"]
            for nivel, largo, campo in (("departamento", 2, "departamento"),
                                        ("provincia", 4, "provincia"), ("distrito", 6, "distrito")):
                if (codigo[:largo], nivel) in vistos:
                    continue
                vistos.add((codigo[:largo], nivel))
                self.nombres.setdefault(clave(fila[campo]), []).append(
                    (nivel, codigo[:largo], fila[campo]))
        self.por_codigo = {c: n for opciones in self.nombres.values() for _, c, n in opciones}

    def _menciones(self, texto: str):
        texto = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", sin_tildes(texto))  # #RioHuarmey
        palabras = [(m.group(), m.start()) for m in re.finditer(r"[A-Za-zÑñ0-9]+", texto)]
        i = 0
        while i < len(palabras):
            for largo in range(5, 0, -1):
                tramo = palabras[i:i + largo]
                if len(tramo) < largo or not tramo[0][0][0].isupper():
                    continue
                nombre = " ".join(p.lower() for p, _ in tramo)
                if nombre in self.nombres:
                    antes = texto[max(0, tramo[0][1] - 30):tramo[0][1]].lower()
                    contexto = re.search(
                        r"(distrito|provincia|region|departamento)( de| del)?[\s#:]*$", antes)
                    del_santa = nombre == "santa" and re.search(r"\bdel[\s#]*$", antes)
                    # "Av. Gamarra" o "peaje Fortaleza" no son la jurisdicción.
                    via = re.search(r"\b(av|avenida|jr|jiron|calle|pasaje|psje|peaje)\b\.?[\s#]*$", antes)
                    fin = tramo[-1][1] + len(tramo[-1][0])
                    extremo = (re.search(r"\w ?- ?$", antes)
                               or re.match(r" ?- ?[A-Za-z]", texto[fin:]))
                    if contexto:
                        tipo = contexto.group(1)
                    else:
                        tipo = "provincia" if del_santa else "tramo" if extremo else ""
                    if not via:
                        yield nombre, tipo
                    i += largo - 1
                    break
            i += 1

    def reconocer(self, texto: str) -> dict:
        menciones = list(self._menciones(texto))
        ancash_explicito = any(n == "ancash" for n, _ in menciones)
        propias, ajenas = [], set()
        for nombre, contexto in menciones:
            opciones = self.nombres[nombre]
            de_ancash = [o for o in opciones if o[1].startswith(ANCASH)]
            exclusivo = len(de_ancash) == len(opciones)
            seguro = nombre not in AMBIGUOS or bool(contexto)
            if de_ancash and seguro and (exclusivo or ancash_explicito):
                propias.append((nombre, contexto, de_ancash))
            elif not de_ancash and seguro:
                departamentos = {o[1][:2] for o in opciones}
                if len(departamentos) == 1:
                    ajenas.add(self.por_codigo[departamentos.pop()])
        resultado = dict(en_ancash=PENDIENTE, departamento=PENDIENTE, provincia=PENDIENTE,
                         distrito=PENDIENTE, aviso_lugar="")
        if not propias:
            if ajenas:
                resultado.update(en_ancash="no", departamento=" / ".join(sorted(ajenas)))
            return resultado
        resultado.update(en_ancash="si", departamento="Áncash")
        provincias, distritos = set(), set()
        for nombre, contexto, opciones in propias:
            niveles = {nivel: codigo for nivel, codigo, _ in opciones}
            if contexto == "tramo":  # extremo de una ruta: no fija provincia ni distrito
                continue
            if "distrito" in niveles and (contexto == "distrito" or "provincia" not in niveles
                                          and "departamento" not in niveles):
                distritos.add(niveles["distrito"])
            elif "provincia" in niveles:
                # El nombre de la provincia no basta para asegurar el distrito.
                provincias.add(niveles["provincia"])
        provincias |= {d[:4] for d in distritos}
        if len(provincias) == 1:
            resultado["provincia"] = self.por_codigo[provincias.pop()]
        if len(distritos) == 1 and resultado["provincia"] != PENDIENTE:
            resultado["distrito"] = self.por_codigo[distritos.pop()]
        avisos = []
        if len(provincias) > 1 or len(distritos) > 1:
            avisos.append("varios lugares de Áncash")
        if ajenas:
            avisos.append("también menciona " + ", ".join(sorted(ajenas)))
        resultado["aviso_lugar"] = "; ".join(avisos)
        return resultado
