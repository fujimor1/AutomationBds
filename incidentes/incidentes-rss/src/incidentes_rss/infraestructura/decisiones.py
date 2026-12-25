"""Bitácora de lo que decide una persona: sirve para reentrenar y para rehacer vistas previas."""
import csv
from datetime import datetime, timezone
from pathlib import Path

CAMPOS = ("fecha", "revisor", "accion", "enlace", "incidente", "titulo", "descripcion")


def ruta_de(base: Path) -> Path:
    return base.parent / "decisiones_personas.csv"


def anotar(base: Path, accion: str, revisor: str, publicacion, incidente: str) -> None:
    ruta = ruta_de(base)
    nuevo = not ruta.exists()
    with ruta.open("a", encoding="utf-8-sig" if nuevo else "utf-8", newline="") as archivo:
        escritor = csv.DictWriter(archivo, CAMPOS)
        if nuevo:
            escritor.writeheader()
        escritor.writerow(dict(fecha=datetime.now(timezone.utc).isoformat(), revisor=revisor, accion=accion,
                               enlace=publicacion.enlace, incidente=incidente,
                               titulo=publicacion.titulo, descripcion=publicacion.descripcion))


def leer(base: Path) -> list[dict]:
    ruta = ruta_de(base)
    if not ruta.exists():
        return []
    with ruta.open(encoding="utf-8-sig", newline="") as archivo:
        return list(csv.DictReader(archivo))
