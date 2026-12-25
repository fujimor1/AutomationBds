"""Compara el modelo configurado con las respuestas ya guardadas. Consume la API.

No modifica la base. La referencia es el modelo anterior, no una revisión humana:
revisa a mano las diferencias antes de sacar conclusiones.

Uso (desde incidentes-rss, con OPENAI_API_KEY definida):
    python herramientas/comparar_modelo.py --cantidad 100
"""
import argparse
import json
import logging
import os
import random
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))

from incidentes_rss.aplicacion.puertos import ErrorServicio, ErrorTemporal, RespuestaInvalida
from incidentes_rss.dominio.incidente import Publicacion
from incidentes_rss.infraestructura.clasificador_openai import ClasificadorOpenAI
from incidentes_rss.infraestructura.configuracion import Configuracion

CAMPOS = ("decision", "departamento", "provincia", "distrito", "fecha_hecho")


def cargar(base: Path) -> list:
    with closing(sqlite3.connect(base.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        filas = db.execute(
            """SELECT enlace, titulo, descripcion, fecha_publicacion, fuente, candidato
               FROM publicaciones WHERE candidato LIKE '%"decision"%'"""
        ).fetchall()
    return [(Publicacion(*fila[:5]), json.loads(fila[5])) for fila in filas]


def muestrear(casos: list, cantidad: int) -> list:
    """Hasta la mitad son casos no descartados: son pocos y los más importantes."""
    azar = random.Random(1)
    azar.shuffle(casos)
    importantes = [c for c in casos if c[1]["decision"] != "descartar"][:cantidad // 2]
    descartados = [c for c in casos if c[1]["decision"] == "descartar"]
    return importantes + descartados[:cantidad - len(importantes)]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--cantidad", type=int, default=100)
    parser.add_argument("--base", type=Path)
    args = parser.parse_args()
    clave = os.getenv("OPENAI_API_KEY")
    if not clave:
        print("Define OPENAI_API_KEY antes de ejecutar la comparación.")
        return 2
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    config = Configuracion.cargar(RAIZ / "config/automatizacion.toml")
    muestra = muestrear(cargar(args.base or config.base), args.cantidad)
    modelo = ClasificadorOpenAI(clave, config.modelo, config.esfuerzo)
    iguales = perdidos = fallos = 0
    for publicacion, anterior in muestra:
        try:
            nuevo = modelo.clasificar(publicacion)
        except ErrorServicio as error:
            print(f"Comparación detenida: {error}")
            return 2
        except (ErrorTemporal, RespuestaInvalida) as error:
            fallos += 1
            print(f"FALLO {publicacion.enlace}: {error}")
            continue
        distintos = [c for c in CAMPOS if anterior.get(c, "").casefold() != nuevo[c].casefold()]
        iguales += not distintos
        perdidos += anterior["decision"] == "incluir" and nuevo["decision"] == "descartar"
        if distintos:
            detalle = ", ".join(f"{c}: {anterior.get(c)!r} -> {nuevo[c]!r}" for c in distintos)
            print(f"DIFERENTE {publicacion.enlace}\n  {detalle}")
    print(f"\nModelo {config.modelo}: {len(muestra)} casos, {iguales} coinciden, "
          f"{perdidos} accidentes descartados, {fallos} fallos.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
