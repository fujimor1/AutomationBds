"""Extrae de la base del sistema de accidentes (SOLO LECTURA) las noticias reales del RSS de Áncash.

- negativos_abd.csv: sin ninguna señal de muerte violenta (ejemplos limpios de "no homicidio").
- por_revisar_abd.csv: con señales de muerte violenta; una persona decide cuáles son homicidio
  (columna 'es_homicidio': si / no) y el entrenamiento solo usa las que fueron contestadas.
"""
import csv
import sqlite3
import sys
from pathlib import Path

PROYECTO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROYECTO / "src"))

from homicidios_rss.dominio.senales import tiene_muerte_violenta  # noqa: E402
from homicidios_rss.infraestructura.texto import sin_html  # noqa: E402

BASE = Path(sys.argv[1]) if len(sys.argv) > 1 else (
    PROYECTO.parent / "incidentes/incidentes-rss/data/incidentes.sqlite3")
SALIDA = PROYECTO / "data" / "entrenamiento"
CAMPOS = ["enlace", "fecha", "titulo", "descripcion"]


def main():
    base = sqlite3.connect(BASE.as_uri() + "?mode=ro&immutable=1", uri=True)
    negativos, dudosos, vistos = [], [], set()
    for enlace, titulo, descripcion, fecha in base.execute(
            "select enlace, titulo, descripcion, fecha_publicacion from publicaciones "
            "where estado <> 'historico' and length(coalesce(descripcion, '')) > 40"):
        titulo, descripcion = sin_html(titulo or ""), sin_html(descripcion or "")
        texto = f"{titulo} {descripcion}"
        if enlace in vistos or len(texto) < 60:
            continue
        vistos.add(enlace)
        fila = {"enlace": enlace, "fecha": fecha, "titulo": titulo, "descripcion": descripcion}
        (dudosos if tiene_muerte_violenta(texto) else negativos).append(fila)
    SALIDA.mkdir(parents=True, exist_ok=True)
    with (SALIDA / "negativos_abd.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, CAMPOS)
        w.writeheader()
        w.writerows(negativos)
    destino = SALIDA / "por_revisar_abd.csv"
    previo = {}
    if destino.exists():  # no pisa lo que ya contestó una persona
        with destino.open(encoding="utf-8-sig", newline="") as f:
            previo = {r["enlace"]: r.get("es_homicidio", "") for r in csv.DictReader(f)}
    with destino.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, [*CAMPOS, "es_homicidio"])
        w.writeheader()
        w.writerows({**d, "es_homicidio": previo.get(d["enlace"], "")} for d in dudosos)
    print(f"negativos limpios: {len(negativos)} | por revisar: {len(dudosos)}")


if __name__ == "__main__":
    main()
