"""El titular de la noticia y las palabras que la distinguen."""
import re

from .lugares import clave
from comun.dominio.normalizar import legible

VACIAS = set("""para como este esta estos estas desde hasta entre sobre tras cuando donde quien segun tambien pero porque
durante mientras luego hacia contra ante bajo ancash noticia noticias video ultimo minuto lunes martes miercoles jueves
viernes sabado domingo diciembre noviembre protesta protestan realizan realizo realizaron exigen exigir grupo hechos
trabajadores pobladores vecinos medida paro planton marcha""".split())


def palabras(texto: str) -> list[str]:
    return sorted({p[:7] for p in clave(legible(texto)).split() if len(p) > 3 and not p.isdigit() and p not in VACIAS})


def titulo_de(titular: str, descripcion: str) -> str:
    """El titular, completo aunque RSS.app lo recorte con "..."."""
    titulo = titular.strip()
    # "TRABAJADORES HACEN PLANTÓN ✅️Desde esta mañana...": el titular es el tramo en mayúsculas.
    todas = (descripcion or titulo).split()
    alto = next((i for i, w in enumerate(todas) if sum(c.islower() for c in w) >= 2), len(todas))
    if len(" ".join(todas[:alto])) >= 30:
        corte = todas[:alto]
        if alto < len(todas) and re.fullmatch(r"\W*[A-ZÁÉÍÓÚÑ][a-zñ]?", corte[-1]):
            corte = corte[:-1]   # el "A" o "Un" con que empieza la frase siguiente
        return re.sub(r"[^\w\s.!?\"”)»]+$", "", " ".join(corte)).strip()[:300]
    if re.search(r"(\.{3}|…)$", titulo) and descripcion:
        frase = re.split(r"(?<=[a-záéíóú0-9][.!?])\s|\n", descripcion.strip())[0]
        titulo = frase if len(frase) <= 250 else frase[:250].rsplit(" ", 1)[0]
    return titulo
