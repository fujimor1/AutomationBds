"""Lee noticias a partir de sus enlaces, con el mismo lector de páginas del sistema.

  python herramientas/cargar_enlaces.py data/enlaces_web.txt

Cada línea: fecha de publicación (AAAA-MM-DD) y enlace. Solo abre los dominios de
rss.dominios_original. El resultado queda en data/publicaciones_web.csv.
"""
import csv
import sys
from dataclasses import asdict
from pathlib import Path

PROYECTO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROYECTO / "src"))

from incidentes_rss.infraestructura.configuracion import Configuracion  # noqa: E402
from incidentes_rss.infraestructura.rss_app import PaginaOriginal, enlace_canonico  # noqa: E402

SALIDA = PROYECTO / "data" / "publicaciones_web.csv"


def main():
    config = Configuracion.cargar(PROYECTO / "config/automatizacion.toml")
    lector = PaginaOriginal(config.dominios_original)
    filas = {}
    if SALIDA.exists():
        with SALIDA.open(encoding="utf-8-sig", newline="") as archivo:
            filas = {f["enlace"]: f for f in csv.DictReader(archivo)}
    for linea in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines():
        if not linea.strip():
            continue
        fecha, enlace = linea.split()[:2]
        publicacion = lector.publicacion(enlace)
        if not publicacion:
            print("NO SE PUDO LEER:", enlace)
            continue
        fila = asdict(publicacion)
        fila["enlace"] = enlace_canonico(enlace)
        fila["fecha_publicacion"] = publicacion.fecha_publicacion or fecha + "T12:00:00"
        filas[fila["enlace"]] = fila
        print("leída:", fila["fecha_publicacion"][:16], "|", fila["titulo"][:70], "|", len(fila["descripcion"]), "letras")
    with SALIDA.open("w", encoding="utf-8-sig", newline="") as archivo:
        escritor = csv.DictWriter(archivo, ["enlace", "titulo", "descripcion", "fecha_publicacion", "fuente"])
        escritor.writeheader()
        escritor.writerows(filas.values())


if __name__ == "__main__":
    main()
