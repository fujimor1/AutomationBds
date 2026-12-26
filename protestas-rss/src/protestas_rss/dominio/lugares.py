"""Reconoce el lugar buscando nombres en los catálogos. Lo que no figura queda PENDIENTE."""
import re

import csv
from pathlib import Path

from comun.dominio.normalizar import sin_tildes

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

REGION = {"ancash", "peru"}
# "#CatacInforma", "#NoticiasHuaraz": el nombre de la página, no el lugar.
PAGINA = (r"#(?:(?:Noti|Radio|Prensa|Diario)\w*|\w+(?:Informa|Noticias|Digital|TV))\b"
          r"|\b[A-Z]\w+ (?:Peru|al Dia) Noticias\b")
ANTES_DE_LUGAR = "en|de|del|a|al|la|el|hacia|por|entre|via|ruta|carretera|distrito|provincia|ciudad"
NO_EXTREMO = "un|una|el|la|los|las|en|tras|con|se|ancash|peru"
# "pobladores del distrito de Llumpa", "el chofer era de Catac": de dónde es alguien.
ORIGEN = (r"\b(?:(?:era|eran|es|son)|(?:poblador|vecin|morador|habitante|comuner|residente|natural|"
          r"alcalde|alcaldesa|regidor|gobernador)\w*(?: (?:electo|electa|provincial|distrital))?)"
          r" (?:de|del)(?: la| el)?(?: (?:distrito|provincia|ciudad|localidad)(?: de| del)?)?\s*$")
ENLACE = r"(?:el|la|las|los|de|del|distrito|provincia|ciudad|ciudades|localidad)"
VIA_ENTRE = (r"\b(?:via|carretera|ruta|tramo|trayecto|autopista)"
             rf"(?: (?:que|une|unen|conecta|conectan|entre|desde|departamental|{ENLACE}))* ?$")
NEXO = rf" (?:(?:con|y|hacia|a|hasta) (?:{ENLACE} )*)?"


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

    def _menciones(self, texto: str) -> list[tuple[str, str]]:
        """Nombres de lugar y su papel: distrito, provincia, region, tramo, origen, rotulo, etiqueta o ""."""
        texto = re.sub(PAGINA, " ", sin_tildes(texto))
        texto = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", texto)  # #RioHuarmey
        texto = re.sub(r" ?[\u2010-\u2015\u2212] ?", " - ", texto)
        # "en #Casma" es parte de la frase; "#Casma #Accidente" es una etiqueta.
        texto = re.sub(rf"(?i)(\b(?:{ANTES_DE_LUGAR}) |- )#", r"\1", texto)
        palabras = [(m.group(), m.start()) for m in re.finditer(r"[A-Za-zÑñ0-9]+", texto)]
        halladas = []
        i = 0
        while i < len(palabras):
            for largo in range(5, 0, -1):
                tramo = palabras[i:i + largo]
                if len(tramo) < largo or not tramo[0][0][0].isupper():
                    continue
                nombre = " ".join(p.lower() for p, _ in tramo)
                if nombre in self.nombres:
                    inicio, fin = tramo[0][1], tramo[-1][1] + len(tramo[-1][0])
                    antes = texto[max(0, inicio - 70):inicio].lower()
                    etiqueta = antes.endswith("#")
                    antes = antes.replace("#", "")
                    # "Av. Gamarra" o "peaje Fortaleza" no son la jurisdicción.
                    if not re.search(r"\b(av|avenida|jr|jiron|calle|pasaje|psje|peaje)\b\.?\s*$", antes):
                        papel = self._papel(nombre, antes, texto[fin:].replace("#", ""))
                        halladas.append([nombre, papel or ("etiqueta" if etiqueta else ""), inicio, fin])
                    i += largo - 1
                    break
            i += 1
        # "vía Pativilca Huaraz", "carretera que une el distrito de Santa Cruz con la ciudad de Caraz".
        for uno, otro in zip(halladas, halladas[1:]):
            if (uno[0] != otro[0] and re.search(VIA_ENTRE, texto[max(0, uno[2] - 70):uno[2]].lower())
                    and re.fullmatch(NEXO, texto[uno[3]:otro[2]].lower())):
                uno[1] = otro[1] = "tramo"
        # "#Huaraz #Recuay" tras "vía Huaraz-Recuay" repite la ruta: no elige un extremo.
        extremos = {h[0] for h in halladas if h[1] == "tramo"}
        if len(extremos) > 1 and extremos <= {h[0] for h in halladas if h[1] == "etiqueta"}:
            for h in halladas:
                if h[1] == "etiqueta" and h[0] in extremos:
                    h[1] = "tramo"
        return [(nombre, papel) for nombre, papel, _, _ in halladas]

    @staticmethod
    def _papel(nombre: str, antes: str, despues: str) -> str:
        if re.search(ORIGEN, antes):
            return "origen"
        if contexto := re.search(r"(distrito|provincia|region|departamento)( de| del)?[\s:]*$", antes):
            return contexto.group(1)
        if nombre == "santa" and re.search(r"\bdel\s*$", antes):
            return "provincia"
        # "HUARAZ - Un accidente" y "Huaraz - Áncash" no son los extremos de una ruta.
        # "AAHH La Victoria - Huarmey" es un sitio y su ciudad; solo es ruta si habla de una vía.
        if nombre not in REGION and re.search(r"\b(via|carretera|ruta|tramo|trayecto|autopista)\b", antes) and (
                (m := re.search(r"(\w+) ?- ?$", antes)) and m.group(1) not in REGION
                or re.match(rf" ?- ?(?!(?:{NO_EXTREMO})\b)[a-z]", despues.lower())):
            return "tramo"
        if not re.search(r"\w", antes) and re.match(r"\s*\|\|", despues):
            return "rotulo"  # "#CATAC || Accidente..."
        return ""

    def reconocer(self, texto: str) -> dict:
        menciones = self._menciones(texto)
        explicito = any(n == "ancash" for n, _ in menciones)
        # Un nombre que solo existe en Áncash confirma la región de sus homónimos.
        en_region = explicito or any(
            n not in AMBIGUOS and all(c.startswith(ANCASH) for _, c, _ in self.nombres[n])
            for n, _ in menciones)
        propias, ajenas, ajena_expresa = [], set(), False
        for nombre, papel in menciones:
            opciones = self.nombres[nombre]
            de_ancash = [o for o in opciones if o[1].startswith(ANCASH)]
            # "La Libertad" es una región antes que un distrito de Huaraz.
            if papel != "distrito" and any(n == "departamento" and not c.startswith(ANCASH)
                                           for n, c, _ in opciones):
                de_ancash = []
                opciones = [o for o in opciones if o[0] == "departamento"]
            exclusivo = len(de_ancash) == len(opciones)
            seguro = nombre not in AMBIGUOS or papel not in ("", "etiqueta")
            if de_ancash and seguro and (exclusivo or en_region):
                propias.append((nombre, papel, de_ancash))
            elif not de_ancash and seguro and papel != "origen":
                departamentos = {o[1][:2] for o in opciones}
                if len(departamentos) == 1:
                    ajenas.add(self.por_codigo[departamentos.pop()])
                    ajena_expresa |= papel in ("provincia", "region", "departamento")
        resultado = dict(en_ancash=PENDIENTE, departamento=PENDIENTE, provincia=PENDIENTE,
                         distrito=PENDIENTE, aviso_lugar="", provincias_ruta=[])
        expresa = explicito or any(papel in ("distrito", "provincia") for _, papel, _ in propias)
        if not propias or (ajena_expresa and not expresa):
            if ajenas:
                resultado.update(en_ancash="no", departamento=" / ".join(sorted(ajenas)))
            return resultado
        resultado.update(en_ancash="si", departamento="Áncash")
        provincias, distritos = self._jurisdicciones(propias)
        if len(provincias) == 1:
            resultado["provincia"] = self.por_codigo[next(iter(provincias))]
            if len(distritos) == 1:
                resultado["distrito"] = self.por_codigo[next(iter(distritos))]
        else:
            # El hecho ocurrió en alguna de las provincias que une la ruta.
            resultado["provincias_ruta"] = sorted({
                self.por_codigo[c[:4]] for _, papel, opciones in propias if papel == "tramo"
                for nivel, c, _ in opciones if nivel != "departamento"})
        avisos = []
        if len(provincias) > 1 or len(distritos) > 1:
            avisos.append("varios lugares de Áncash")
        if ajenas:
            avisos.append("también menciona " + ", ".join(sorted(ajenas)))
        resultado["aviso_lugar"] = "; ".join(avisos)
        return resultado

    @staticmethod
    def _jurisdicciones(propias: list) -> tuple[set[str], set[str]]:
        """Provincias y distritos posibles; lo que el texto declara pesa más que lo que menciona."""
        extremos = {n for n, papel, _ in propias if papel == "tramo"}
        origenes = {n for n, papel, _ in propias if papel == "origen"}
        expresos, expresas = set(), set()  # "distrito de X", "provincia de X"
        sueltos, etiquetas = [], []        # (nombre, provincia, distrito)
        for nombre, papel, opciones in propias:
            niveles = {nivel: codigo for nivel, codigo, _ in opciones}
            if papel == "distrito" and "distrito" in niveles:
                expresos.add(niveles["distrito"])
                continue
            if papel == "provincia" and "provincia" in niveles:
                expresas.add(niveles["provincia"])
                continue
            if papel in ("tramo", "origen") or "departamento" in niveles:
                continue
            destino = etiquetas if papel == "etiqueta" else sueltos
            if "provincia" in niveles:
                # El nombre de la provincia no basta para asegurar el distrito.
                destino.append((nombre, niveles["provincia"], ""))
            elif "distrito" in niveles:
                # El extremo de una ruta, repetido en una etiqueta, solo orienta la provincia.
                distrito = "" if nombre in extremos and papel != "rotulo" else niveles["distrito"]
                destino.append((nombre, niveles["distrito"][:4], distrito))
        if expresos:
            return {d[:4] for d in expresos} | expresas, expresos
        if expresas:
            return expresas, {d for _, p, d in sueltos if d and p in expresas}
        # Una ruta con sus dos extremos conocidos en la misma provincia no sale de ella.
        rutas = {n: {c[:4] for nivel, c, _ in o if nivel != "departamento"}
                 for n, papel, o in propias if papel == "tramo"}
        de_ruta = set().union(*rutas.values()) if len(rutas) > 1 else set()
        # De dónde es una persona o qué etiquetas cierran la nota solo vale a falta de algo mejor.
        firmes, finales = ([s for s in grupo if s[0] not in origenes] for grupo in (sueltos, etiquetas))
        if not (firmes or finales) and len(de_ruta) == 1:
            return de_ruta, set()
        elegidos = firmes or finales or sueltos or etiquetas
        return {p for _, p, _ in elegidos}, {d for _, _, d in elegidos if d}
