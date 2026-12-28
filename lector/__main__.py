"""Desde la raíz del proyecto:  python -X utf8 -m lector [continuo | una | marcas]"""
import argparse
import logging

from comun.infraestructura.cerrojo import cerrojo

from . import reloj

LOG = logging.getLogger("lector")
BASE = reloj.RAIZ / "lector" / "data" / "noticias.sqlite3"


def mostrar(registro):
    for n in registro.ultimas():
        print(n["titulo"][:90] or n["enlace"])
        print("   " + " | ".join(f"{m}: {e}{f' ({d})' if d else ''}" for m, (e, d) in sorted(n["marcas"].items())))


def una_vuelta():
    """Carga los filtros, lee una vez y termina."""
    from postgres.subir import subir_sin_fallar

    from . import filtros as modulos
    from .registro import Registro
    from .reparto import repartir

    with cerrojo(BASE.with_suffix(".lector"), SystemExit("Ya hay una lectura en curso")):
        registro = Registro(BASE)
        try:
            filtros = modulos.cargar()
            publicaciones, fallos, total = modulos.leer_fuentes(filtros)
            for fallo in fallos:
                LOG.warning("%s: %s", fallo["origen"], fallo["mensaje"])
            LOG.info("Lectura: %s", repartir(registro, filtros, publicaciones, fallos, total))
            subir_sin_fallar()   # lo llenado que aún no esté en PostgreSQL
        finally:
            registro.cerrar()


def main():
    ap = argparse.ArgumentParser(prog="lector")
    ap.add_argument("comando", nargs="?", default="continuo", choices=["continuo", "una", "marcas"])
    comando = ap.parse_args().comando
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        if comando == "una":
            una_vuelta()
        elif comando == "marcas":
            from .registro import Registro

            registro = Registro(BASE)
            try:
                mostrar(registro)
            finally:
                registro.cerrar()
        else:
            with cerrojo(BASE.with_name("noticias.reloj"), SystemExit("El lector ya está encendido")):
                reloj.continuo()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
